#!/usr/bin/env python3
"""Refresh GitHub star counts into stars.json (run weekly by GitHub Actions)."""
import concurrent.futures
import datetime
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

SB_URL = "https://awkjfkjkdigjqfztvwzk.supabase.co"
SB_ANON = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImF3a2pma2prZGlnanFmenR2d3prIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTc3NzI3MzksImV4cCI6MjExMzM0ODczOX0.qD19ujrZ2GM-YlUq7JXZTkzYZNSvQhmFUxjzN-GOevE"
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "stars.json"


def get_json(url, headers, timeout=20):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def app_repos():
    rows = get_json(
        SB_URL + "/rest/v1/apps?select=r",
        {"apikey": SB_ANON, "Authorization": "Bearer " + SB_ANON, "Accept": "application/json"},
    )
    return sorted({row["r"] for row in rows if row.get("r")})


def repo_info(repo):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "clwnb666-stars-bot"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        data = get_json("https://api.github.com/repos/" + repo, headers)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return repo, {"missing": True}
        return repo, None
    except Exception:
        return repo, None
    if not isinstance(data, dict) or data.get("stargazers_count") is None:
        return repo, None
    info = {
        "s": data.get("stargazers_count", 0),
        "up": (data.get("pushed_at") or "")[:10],
        "archived": bool(data.get("archived")),
    }
    return repo, info


def sync_ipa():
    """Pull the latest App IPA from site storage into downloads/ and commit it."""
    url = SB_URL + "/storage/v1/object/public/site-assets/downloads/ClwnbApp-unsigned.ipa"
    dst = ROOT / "downloads" / "ClwnbApp-unsigned.ipa"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "clwnb666-stars-bot"})
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = resp.read()
    except Exception as exc:
        print("IPA download failed:", exc, file=sys.stderr)
        return
    if not data.startswith(b"PK") or len(data) < 100000:
        print("IPA download invalid, skip")
        return
    if dst.exists() and dst.is_dir():
        print("IPA path is a directory, skip")
        return
    if dst.exists() and dst.read_bytes() == data:
        print("IPA unchanged", len(data))
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    subprocess.run(["git", "add", str(dst)], cwd=ROOT)
    r = subprocess.run(
        [
            "git",
            "-c",
            "user.name=github-actions[bot]",
            "-c",
            "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit",
            "-m",
            "Sync latest App IPA",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    print((r.stdout or r.stderr or "").strip()[:200])
    if r.returncode == 0:
        p = subprocess.run(["git", "push"], cwd=ROOT, capture_output=True, text=True)
        print("push rc", p.returncode, (p.stdout or p.stderr or "").strip()[:200])


def main():
    try:
        repos = app_repos()
    except Exception as exc:
        print("Could not load app list:", exc, file=sys.stderr)
        return 1
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("repos", {})
        except Exception:
            old = {}
    merged = dict(old)
    updated = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for repo, info in pool.map(repo_info, repos):
            if info is not None:
                merged[repo] = info
                updated += 1
    OUT.write_text(
        json.dumps(
            {
                "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "repos": merged,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    print(f"Repos: {len(repos)}, refreshed: {updated}, total saved: {len(merged)}")
    sync_ipa()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
