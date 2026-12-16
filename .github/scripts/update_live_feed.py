#!/usr/bin/env python3
"""Rebuild the LIVE FEED block of the profile README from recent public commits.

Runs in GitHub Actions (see .github/workflows/update-readme.yml). Only public,
non-fork, non-archived repos are read, so private/client work never leaks.
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone

USER = os.environ.get("GH_USER", "LibertyMrape")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("README_PATH", "README.md")
MAX_ITEMS = int(os.environ.get("MAX_ITEMS", "8"))
SKIP_REPOS = {USER.lower()}  # profile repo itself
BOTS = ("github-actions", "dependabot", "[bot]")
START, END = "<!--LIVE_FEED:START-->", "<!--LIVE_FEED:END-->"


def api(path):
    req = urllib.request.Request(f"https://api.github.com{path}")
    req.add_header("Accept", "application/vnd.github+json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    repos = api(f"/users/{USER}/repos?type=owner&sort=pushed&per_page=100")
    repos = [r for r in repos if not r["fork"] and not r["archived"] and not r["private"]
             and r["name"].lower() not in SKIP_REPOS]
    commits = []
    for r in repos[:12]:
        try:
            data = api(f"/repos/{USER}/{r['name']}/commits?sha={r['default_branch']}&per_page=10")
        except Exception as e:  # empty repo etc.
            print(f"skip {r['name']}: {e}", file=sys.stderr)
            continue
        for c in data:
            author = ((c.get("author") or {}).get("login") or c["commit"]["author"]["name"] or "").lower()
            if any(b in author for b in BOTS):
                continue
            msg = c["commit"]["message"].splitlines()[0].strip()
            if msg.lower().startswith("merge "):
                continue
            commits.append({
                "repo": r["name"],
                "msg": msg if len(msg) <= 64 else msg[:61] + "...",
                "sha": c["sha"][:7],
                "url": c["html_url"],
                "date": c["commit"]["committer"]["date"],
            })
    commits.sort(key=lambda c: c["date"], reverse=True)
    per_repo, picked = {}, []
    for c in commits:  # max 2 per repo so one busy repo can't flood the feed
        if per_repo.get(c["repo"], 0) < 2:
            per_repo[c["repo"]] = per_repo.get(c["repo"], 0) + 1
            picked.append(c)
    commits = picked[:MAX_ITEMS]
    if not commits:
        print("no commits found; leaving README untouched")
        return

    width = max(len(c["repo"]) for c in commits)
    lines = ["```bash", "cmdr@liberty:~$ tail -f ~/ops/live_feed.log"]
    for c in commits:
        d = datetime.fromisoformat(c["date"].replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
        lines.append(f"[{d}]  {c['repo']:<{width}}  {c['sha']}  {c['msg']}")
    lines.append("```")
    seen, firsts = set(), []
    for c in commits:
        if c["repo"] not in seen:
            seen.add(c["repo"]); firsts.append(c)
    links = " · ".join(f"[`{c['repo']}@{c['sha']}`]({c['url']})" for c in firsts[:4])
    lines.append(f"<sub>auto-synced by GitHub Actions on every push · latest: {links}</sub>")
    block = f"{START}\n" + "\n".join(lines) + f"\n{END}"

    with open(README, encoding="utf-8") as f:
        text = f.read()
    if START not in text or END not in text:
        sys.exit(f"markers {START} / {END} not found in {README}")
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, text, flags=re.S)
    if new != text:
        with open(README, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("README updated")
    else:
        print("README already up to date")


if __name__ == "__main__":
    main()
