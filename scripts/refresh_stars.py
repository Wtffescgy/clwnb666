#!/usr/bin/env python3
"""Refresh GitHub star counts into stars.json (run weekly by GitHub Actions)."""
import concurrent.futures
import datetime
import json
import os
import pathlib
import re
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
        ["git", "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
         "commit", "-m", "Sync latest App IPA"],
        cwd=ROOT, capture_output=True, text=True)
    print((r.stdout or r.stderr or "").strip()[:200])
    if r.returncode == 0:
        p = subprocess.run(["git", "push"], cwd=ROOT, capture_output=True, text=True)
        print("push rc", p.returncode, (p.stdout or p.stderr or "").strip()[:200])

CATEGORY_LABELS = {
    "ios": "iOS 折腾",
    "jailbreak": "越狱 · 注入",
    "sign": "签名 · 侧载",
    "game": "游戏 · 模拟器",
    "media": "影视 · 音乐",
    "read": "阅读 · 漫画",
    "ai": "AI 工具",
    "net": "网络 · 代理",
    "dev": "开发 · 终端",
    "social": "社交 · 社区",
    "tool": "工具 · 效率",
    "selfhost": "自托管",
    "watch": "手表应用",
    "web": "网页收藏",
}
CATEGORY_ORDER = ["all"] + list(CATEGORY_LABELS.keys())


def commit_files(files, message):
    subprocess.run(["git", "add"] + files, cwd=ROOT)
    r = subprocess.run(
        ["git", "-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
         "commit", "-m", message],
        cwd=ROOT, capture_output=True, text=True)
    if r.returncode == 0:
        subprocess.run(["git", "push"], cwd=ROOT, capture_output=True, text=True)


def apply_site_category_patch():
    changed = []
    arr_js = "const CATS=[" + ",".join(
        '{k:"%s",l:"%s"}' % (k, "全部" if k == "all" else CATEGORY_LABELS[k]) for k in CATEGORY_ORDER
    ) + "];"
    obj_js = "var CATS = { " + ", ".join(
        '%s: "%s"' % (k, v) for k, v in CATEGORY_LABELS.items()
    ) + " };"
    p = ROOT / "site-opt-1.js"
    if p.exists():
        s = p.read_text(encoding="utf-8")
        s2, n = re.subn(r"const CATS=\[.*?\];", arr_js, s, count=1, flags=re.S)
        if n and s2 != s:
            p.write_text(s2, encoding="utf-8")
            changed.append(str(p.relative_to(ROOT)))
    for name in ("app.html", "admin.html"):
        p = ROOT / name
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        s2, n = re.subn(r"var CATS = \{.*?\};", obj_js, s, count=1, flags=re.S)
        if name == "admin.html":
            opts = "".join('<option value="%s">%s</option>' % (k, v) for k, v in CATEGORY_LABELS.items())
            s2, n2 = re.subn(r'(<select id="f_c">)(.*?)(</select>)', lambda m: m.group(1) + "\n            " + opts + "\n          " + m.group(3), s2, count=1, flags=re.S)
            n = n and n2
        if n and s2 != s:
            p.write_text(s2, encoding="utf-8")
            changed.append(str(p.relative_to(ROOT)))
    if changed:
        print("Category patch updated:", ", ".join(changed))
        commit_files(changed, "Update app categories on site")
    else:
        print("Category patch already applied")

ADMIN_SECURITY_JS = """
    // —— 安全加固：登录失败限速、闲置自动退出、防嵌入 ——
    var FAIL_KEY = "clw_admin_fail_v1";
    function getGateLock() {
      try { return JSON.parse(localStorage.getItem(FAIL_KEY) || "null") || { n: 0, until: 0 }; } catch (e) { return { n: 0, until: 0 }; }
    }
    function setGateLock(o) { try { localStorage.setItem(FAIL_KEY, JSON.stringify(o)); } catch (e) {} }
    function gateLockedMs() { var g = getGateLock(); return Math.max(0, (g.until || 0) - Date.now()); }
    var IDLE_MS = 15 * 60 * 1000;
    var idleTimer = 0;
    function resetIdle() {
      if (idleTimer) clearTimeout(idleTimer);
      if (!session || !$("adminView") || $("adminView").hidden) return;
      idleTimer = setTimeout(function () {
        try { localStorage.removeItem(AUTH_KEY); } catch (e) {}
        session = null;
        showLogin("太久没操作，已自动退出，请重新登录。");
      }, IDLE_MS);
    }
    ["mousemove", "keydown", "click", "touchstart"].forEach(function (ev) { document.addEventListener(ev, resetIdle, { passive: true }); });
    try { if (window.top !== window.self) window.top.location = window.self.location; } catch (e) {}
"""


def apply_admin_security_patch():
    p = ROOT / "admin.html"
    if not p.exists():
        return
    s = p.read_text(encoding="utf-8")
    orig = s
    if 'name="robots"' not in s:
        s = s.replace(
            '<meta charset="utf-8" />',
            '<meta charset="utf-8" />\n  <meta name="robots" content="noindex,nofollow,noarchive" />\n  <meta name="referrer" content="no-referrer" />',
            1,
        )
    s = s.replace('placeholder="admin@clwnb666.dpdns.org"', 'placeholder="输入管理员邮箱"', 1)
    s = s.replace('var AUTH_KEY = "clw_auth_v1";', 'var AUTH_KEY = "clw_admin_session_v1";', 1)
    s = s.replace(
        '$("adminWho").textContent = "当前登录：" + (u.email || "管理员") + "（管理员）";',
        '$("adminWho").textContent = "当前登录：管理员";\n      try { setGateLock({ n: 0, until: 0 }); } catch (e) {}\n      resetIdle();',
        1,
    )
    if "clw_admin_fail_v1" not in s:
        s = s.replace("    function api(path, opt) {", ADMIN_SECURITY_JS.strip("\n") + "\n\n    function api(path, opt) {", 1)
    s = s.replace(
        '      if (!email || !pw) { $("loginMsg").textContent = "请输入邮箱和密码"; return; }',
        '      var waitMs = gateLockedMs();\n      if (waitMs > 0) { $("loginMsg").textContent = "密码错误次数太多，请 " + Math.ceil(waitMs / 60000) + " 分钟后再试。"; return; }\n      if (!email || !pw) { $("loginMsg").textContent = "请输入邮箱和密码"; return; }',
        1,
    )
    s = s.replace(
        '''        }).catch(function (err) {
          $("loginMsg").textContent = err.message || "登录失败";
        }).then(function () {''',
        '''        }).catch(function (err) {
          var msg = err.message || "登录失败";
          if (msg.indexOf("不是管理员") < 0) {
            var g = getGateLock();
            g.n = (g.n || 0) + 1;
            if (g.n >= 5) { g.until = Date.now() + Math.min(15 * 60 * 1000, 60 * 1000 * Math.pow(2, g.n - 5)); }
            setGateLock(g);
            if (g.n >= 5) msg = "密码错误次数太多，请 " + Math.ceil((g.until - Date.now()) / 60000) + " 分钟后再试。";
          }
          $("loginMsg").textContent = msg;
        }).then(function () {''',
        1,
    )
    if s != orig:
        p.write_text(s, encoding="utf-8")
        print("Admin security patch applied")
        commit_files([str(p.relative_to(ROOT))], "Harden admin page")
    else:
        print("Admin security patch already applied")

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
    apply_site_category_patch()
    apply_admin_security_patch()
    sync_ipa()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
