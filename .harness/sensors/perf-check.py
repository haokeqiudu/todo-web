#!/usr/bin/env python3
# 性能传感器原型（2026-12-22 场景实验）：只测本地可测指标——文件体积与
# 纯函数 Node 基准。不测真实网络/渲染/冷启动，数字不代表生产性能。
# 预算为预注册上限（基线 + 余量），超预算 FAIL；基准耗时只报告不判 FAIL
# （机器差异大，判 FAIL 会误报），体积判 FAIL。
# 用法：python3 .harness/sensors/perf-check.py；退出码 0 全过，1 超预算。
import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
BUDGETS = {  # 字节，2026-12-22 基线 + 约 10% 余量，预注册
    "index.html": 33000,
    "inline_script": 22000,
    "api_total": 17500,
}
passed = failed = 0

def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS " + name + ((" -- " + detail) if detail else ""))
    else:
        failed += 1
        print("FAIL " + name + ((" -- " + detail) if detail else ""))

html = (ROOT / "index.html").read_bytes()
check("index.html 体积", len(html) <= BUDGETS["index.html"],
      f"{len(html)}B / 预算 {BUDGETS['index.html']}B")
scripts = re.findall(rb"<script>(.*?)</script>", html, re.S)
inline = sum(len(s) for s in scripts)
check("内联脚本体积", inline <= BUDGETS["inline_script"],
      f"{inline}B / 预算 {BUDGETS['inline_script']}B")
api_files = sorted((ROOT / "api").rglob("*.js"))
api_total = sum(p.stat().st_size for p in api_files)
check("api 文件总体积", api_total <= BUDGETS["api_total"],
      f"{api_total}B / 预算 {BUDGETS['api_total']}B（{len(api_files)} 个文件）")

# 纯函数基准：抽取前端 parseTags/nextRepeatDate/addDays/addMonths/fmt 原文跑 Node
src = html.decode("utf-8")
def extract(name):
    m = re.search(r"function\s+" + name + r"\s*\(", src)
    if not m:
        return None
    brace = src.find("{", m.end())
    depth = 0
    for i in range(brace, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[m.start():i + 1]
    return None

funcs = {n: extract(n) for n in ["parseTags", "fmt", "addDays", "addMonths", "nextRepeatDate"]}
if any(v is None for v in funcs.values()):
    check("抽取基准函数", False, "有函数抽取失败")
else:
    bench = "\n".join(funcs.values()) + r"""
function bench(name, fn, n) {
  const t0 = process.hrtime.bigint();
  let acc = 0;
  for (let i = 0; i < n; i++) acc += fn(i).length;
  const ms = Number(process.hrtime.bigint() - t0) / 1e6;
  return {name, n, ms: Math.round(ms * 100) / 100, acc};
}
console.log(JSON.stringify([
  bench("parseTags 字符串", () => parseTags("工作,生活,工作,123456789,学习,运动,阅读"), 20000),
  bench("parseTags 数组", () => parseTags(["工作", "生活", "工作", "学习"]), 20000),
  bench("nextRepeatDate 每月", () => nextRepeatDate("2026-01-31", "每月", "2026-12-22"), 20000),
]));
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as t:
        t.write(bench)
        tmp = t.name
    try:
        r = subprocess.run(["node", tmp], capture_output=True, text=True, timeout=30)
    finally:
        pathlib.Path(tmp).unlink(missing_ok=True)
    if r.returncode != 0:
        check("纯函数基准执行", False, (r.stderr or "").strip().splitlines()[-1] if r.stderr else "")
    else:
        for b in json.loads(r.stdout.strip().splitlines()[-1]):
            print(f"INFO 基准 {b['name']}: {b['n']} 次 {b['ms']}ms（只报告，不判 FAIL）")
        check("纯函数基准执行", True)

print("---")
print(f"性能传感器汇总: PASS {passed} / FAIL {failed}")
sys.exit(1 if failed else 0)
