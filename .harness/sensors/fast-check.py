#!/usr/bin/env python3
# todo-web 快传感器：确定性、秒级、仅标准库、无网络。
# 为什么用 Python 而非 JS：package.json 写坏时 Node 拒绝启动 JS 传感器，
# 连 FAIL 都报不出来（试点故障注入 F3 实测）。传感器运行时必须独立于被测组件配置。
# 用法：python3 .harness/sensors/fast-check.py；退出码 0 全过，1 有失败。
import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
passed = failed = 0

def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS " + name)
    else:
        failed += 1
        print("FAIL " + name + ((" -- " + detail) if detail else ""))

def read(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.exists() else None

# 1. package.json 合法性与脚本引用
pkg = None
try:
    pkg = json.loads(read("package.json") or "")
except Exception:
    pkg = None
check("package.json 是合法 JSON", pkg is not None, "" if pkg else "JSON 解析失败")
if pkg:
    check("package.json 声明 @supabase/supabase-js 依赖",
          bool((pkg.get("dependencies") or {}).get("@supabase/supabase-js")))
    bad = ""
    for k, v in (pkg.get("scripts") or {}).items():
        for part in re.findall(r"node\s+([^\s&;|]+\.js)", str(v)):
            if not (ROOT / part).exists():
                bad = f"{k} -> {part}"
    check("package.json scripts 引用的本地文件都存在", not bad, bad)
    if pkg.get("main"):
        check("package.json main 文件存在", (ROOT / pkg["main"]).exists(), pkg["main"])

# 2. API 路由：存在、语法、导出形状、响应形状、鉴权守卫
routes = [
    ("api/todos.js", ["{ todos:", "{ todo:"], ["'GET'", "'POST'"], True),
    ("api/todos/[id].js", ["{ todo:", "{ ok: true }"], ["'PATCH'", "'DELETE'"], True),
    ("api/auth/login.js", ["access_token"], ["'POST'"], False),
    ("api/auth/register.js", ["needsConfirmation"], ["'POST'"], False),
    ("api/auth/logout.js", ["{ ok: true }"], ["'POST'"], False),
    ("api/auth/forgot-password.js", ["{ ok: true }"], ["'POST'"], False),
]
for rel, shapes, methods, auth in routes:
    src = read(rel)
    check("路由文件存在 " + rel, src is not None)
    if src is None:
        continue
    # 语法检查把副本放 /tmp，避免被测目录 package.json 影响 node 启动
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as t:
        t.write(src)
        tmp = t.name
    r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    pathlib.Path(tmp).unlink(missing_ok=True)
    check("JS 语法 " + rel, r.returncode == 0, (r.stderr or "").splitlines()[0] if r.returncode else "")
    check("导出形状 module.exports = async " + rel, bool(re.search(r"module\.exports\s*=\s*async", src)))
    for s in shapes:
        check(f"响应形状含 {s} 于 {rel}", s in src)
    for m in methods:
        check(f"方法处理 {m} 于 {rel}", ("req.method === " + m) in src or ("req.method !== " + m) in src)
    if auth:
        check("鉴权守卫 getUser 于 " + rel, "getUser(req)" in src and "401" in src)
        check("user_id 隔离过滤于 " + rel, ".eq('user_id', user.id)" in src or "user_id: user.id" in src)
        check("不信任前端 user_id 于 " + rel, "body.user_id" not in src)
    check("无硬编码密钥形状于 " + rel, not re.search(r"eyJ[A-Za-z0-9_-]{20,}", src))

# 3. index.html 关键结构
html = read("index.html")
check("index.html 存在", html is not None)
if html:
    for dom_id in ["auth-view", "auth-email", "auth-password", "login-btn", "register-btn",
                   "app-view", "todo-input", "add-button", "todo-list", "search-input",
                   "stats", "tag-list", "undo-button", "logout-btn"]:
        check("关键 DOM id #" + dom_id, f'id="{dom_id}"' in html)
    scripts = [s for s in re.findall(r"<script[^>]*>([\s\S]*?)</script>", html) if s.strip()]
    check("index.html 有内联脚本", len(scripts) > 0, f"共 {len(scripts)} 段")
    for i, s in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as t:
            t.write(s)
            tmp = t.name
        r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
        pathlib.Path(tmp).unlink(missing_ok=True)
        check(f"内联脚本语法 #{i}", r.returncode == 0, (r.stderr or "").splitlines()[0] if r.returncode else "")
    fetch_paths = re.findall(r'(?:fetch|api)\(\s*"([^"]+)"', html)
    bad_paths = [p for p in fetch_paths if not p.startswith("/api/")]
    check("前端 fetch/api 路径全部为同域 /api", bool(fetch_paths) and not bad_paths,
          f"共 {len(fetch_paths)} 处" + (("，异常: " + ",".join(bad_paths)) if bad_paths else ""))
    check("前端无 Supabase 直连配置",
          not re.search(r"supabase\.co|SUPABASE_URL|SUPABASE_ANON|SUPABASE_SERVICE|createClient|service_role", html))
    check("前端无硬编码密钥形状", not re.search(r"eyJ[A-Za-z0-9_-]{20,}", html))

# 4. 子传感器：manifest schema 校验 + 行为断言（v0.1 接入）
for sub, label in [("manifest-check.py", "manifest schema 校验"), ("behavior-check.py", "行为传感器")]:
    r = subprocess.run([sys.executable, str(ROOT / ".harness" / "sensors" / sub)],
                       capture_output=True, text=True)
    tail = [l for l in r.stdout.splitlines() if "汇总" in l]
    check(label + "全过", r.returncode == 0, tail[-1] if tail else (r.stderr or "")[:120])

print("---")
print(f"快传感器汇总: PASS {passed} / FAIL {failed}")
sys.exit(1 if failed else 0)
