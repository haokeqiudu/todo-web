#!/usr/bin/env python3
# 行为传感器：把组件纯逻辑做成可执行断言，补快传感器静态形状检查的盲区
# （排序/日期推算/标签去重等逻辑错误）。Python 标准库驱动：从组件源码抽取
# 函数原文与归一表达式原文，拼成 Node 脚本在 /tmp 执行，不改组件代码。
# 抽取失败直接 FAIL（函数被改名/删除时传感器必须报出来，不静默跳过）。
# 断言语义以 index.html 与 api 实际代码为准；2026-12-22 实验一轮起，
# deadline 日历合法性与数组入参 parseTags 一致性按正确语义断言（见自验报告）。
# 用法：python3 .harness/sensors/behavior-check.py；退出码 0 全过，1 有失败。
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
    return p.read_text(encoding="utf-8") if p.exists() else ""

def extract_function(src, name):
    """按花括号配平抽取 function name(...) {...} 原文；找不到返回 None。"""
    m = re.search(r"function\s+" + re.escape(name) + r"\s*\(", src)
    if not m:
        return None
    start = m.start()
    brace = src.find("{", m.end())
    if brace < 0:
        return None
    depth = 0
    for i in range(brace, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
    return None

def extract_expr(src, pattern):
    m = re.search(pattern, src)
    return m.group(1) if m else None

html = read("index.html")
api_todos = read("api/todos.js")
api_id = read("api/todos/[id].js")

# 前端纯函数（改名防与 api 版 parseTags 冲突）
fe_funcs = {}
for name in ["parseTags", "priorityRank", "fmt", "addDays", "addMonths",
             "nextRepeatDate", "normNote", "toLocal", "fromLocal"]:
    fe_funcs[name] = extract_function(html, name)
    check("抽取前端函数 " + name, fe_funcs[name] is not None)

api_parse_tags = extract_function(api_todos, "parseTags")
check("抽取 api/todos.js parseTags", api_parse_tags is not None)
api_id_parse_tags = extract_function(api_id, "parseTags")
check("抽取 api/todos/[id].js parseTags", api_id_parse_tags is not None)

# api 内联归一表达式原文（handler 里，不是独立函数）
prio_expr = extract_expr(api_todos, r"const priority = (\(body\.priority[^;]*);")
check("抽取 api priority 归一表达式", prio_expr is not None)
repeat_expr = extract_expr(api_todos, r"const repeat_rule = (\(body\.repeat_rule[^;]*);")
check("抽取 api repeat_rule 归一表达式", repeat_expr is not None)
api_norm_deadline = extract_function(api_todos, "normDeadline")
check("抽取 api/todos.js normDeadline", api_norm_deadline is not None)
api_id_norm_deadline = extract_function(api_id, "normDeadline")
check("抽取 api/todos/[id].js normDeadline", api_id_norm_deadline is not None)
api_norm_note = extract_function(api_todos, "normNote")
check("抽取 api/todos.js normNote", api_norm_note is not None)
api_id_norm_note = extract_function(api_id, "normNote")
check("抽取 api/todos/[id].js normNote", api_id_norm_note is not None)

if failed:
    print("---")
    print(f"行为传感器汇总: PASS {passed} / FAIL {failed}（抽取失败，断言未跑）")
    sys.exit(1)

fe_code = "\n".join(
    (fe_funcs[n].replace("function " + n, "function fe_" + n, 1)
     .replace("addDays(", "fe_addDays(").replace("addMonths(", "fe_addMonths(")
     .replace("fmt(", "fe_fmt(").replace("normNote(", "fe_normNote("))
    for n in ["parseTags", "priorityRank", "fmt", "addDays", "addMonths",
              "nextRepeatDate", "normNote", "toLocal", "fromLocal"])
# 上面批量替换会把函数声明名也二次替换，修正声明行
fe_code = re.sub(r"function fe_fe_", "function fe_", fe_code)

node_script = fe_code + "\n" + api_parse_tags.replace(
    "function parseTags", "function apiParseTags", 1) + "\n" + api_id_parse_tags.replace(
    "function parseTags", "function apiIdParseTags", 1) + "\n" + api_norm_deadline.replace(
    "function normDeadline", "function apiNormDeadline", 1) + "\n" + api_id_norm_deadline.replace(
    "function normDeadline", "function apiIdNormDeadline", 1) + "\n" + api_norm_note.replace(
    "function normNote", "function apiNormNote", 1) + "\n" + api_id_norm_note.replace(
    "function normNote", "function apiIdNormNote", 1) + r"""
const results = [];
function eq(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  results.push({name, ok, detail: ok ? "" : "got=" + JSON.stringify(got) + " want=" + JSON.stringify(want)});
}
// 前端 parseTags（字符串路径：去重/截断8字/上限5）
eq("fe parseTags 空串", fe_parseTags(""), []);
eq("fe parseTags null", fe_parseTags(null), []);
eq("fe parseTags 去重", fe_parseTags("a,b,a"), ["a", "b"]);
eq("fe parseTags 空格与空项", fe_parseTags(" a , ,b "), ["a", "b"]);
eq("fe parseTags 超8字截断", fe_parseTags("123456789"), ["12345678"]);
eq("fe parseTags 上限5个", fe_parseTags("1,2,3,4,5,6"), ["1", "2", "3", "4", "5"]);
eq("fe parseTags 数组入参去重", fe_parseTags([" a ", "", "a"]), ["a"]);
eq("fe parseTags 数组入参超8字截断", fe_parseTags(["123456789"]), ["12345678"]);
eq("fe parseTags 数组入参上限5个", fe_parseTags(["1", "2", "3", "4", "5", "6"]), ["1", "2", "3", "4", "5"]);
eq("fe parseTags 数组截断后去重", fe_parseTags(["123456789", "123456780"]), ["12345678"]);
// api parseTags（两处副本同语义）
eq("api parseTags 去重", apiParseTags("x,y,x"), ["x", "y"]);
eq("api parseTags 非字符串非数组", apiParseTags(123), []);
eq("api parseTags 超8字截断", apiParseTags("123456789"), ["12345678"]);
eq("api[id] parseTags 去重", apiIdParseTags("x,y,x"), ["x", "y"]);
eq("api[id] parseTags 上限5个", apiIdParseTags("1,2,3,4,5,6"), ["1", "2", "3", "4", "5"]);
eq("api parseTags 数组入参去重", apiParseTags([" x ", "", "x"]), ["x"]);
eq("api parseTags 数组入参超8字截断", apiParseTags(["123456789"]), ["12345678"]);
eq("api parseTags 数组入参上限5个", apiParseTags(["1", "2", "3", "4", "5", "6"]), ["1", "2", "3", "4", "5"]);
eq("api[id] parseTags 数组入参去重", apiIdParseTags([" x ", "", "x"]), ["x"]);
eq("api[id] parseTags 数组入参超8字截断", apiIdParseTags(["123456789"]), ["12345678"]);
eq("api[id] parseTags 数组入参上限5个", apiIdParseTags(["1", "2", "3", "4", "5", "6"]), ["1", "2", "3", "4", "5"]);
// priorityRank
eq("priorityRank 高=0", fe_priorityRank("高"), 0);
eq("priorityRank 中=1", fe_priorityRank("中"), 1);
eq("priorityRank 低=2", fe_priorityRank("低"), 2);
eq("priorityRank 非法=1（按中）", fe_priorityRank("紧急"), 1);
eq("priorityRank undefined=1", fe_priorityRank(undefined), 1);
// 日期推算
eq("addDays 跨月", fe_addDays("2026-01-31", 1), "2026-02-01");
eq("addDays 闰年2月", fe_addDays("2024-02-28", 1), "2024-02-29");
eq("addDays 跨年", fe_addDays("2026-12-31", 1), "2027-01-01");
eq("addDays 每周+7", fe_addDays("2026-12-22", 7), "2026-12-29");
eq("addMonths 月末钳制 1/31->2/28", fe_addMonths("2026-01-31"), "2026-02-28");
eq("addMonths 闰年月末 1/31->2/29", fe_addMonths("2024-01-31"), "2024-02-29");
eq("addMonths 跨年", fe_addMonths("2026-12-15"), "2027-01-15");
eq("fmt 补零", fe_fmt(new Date(2026, 0, 5)), "2026-01-05");
// nextRepeatDate
eq("nextRepeatDate 无截止=null", fe_nextRepeatDate(null, "每天", "2026-12-22"), null);
eq("nextRepeatDate 每天推进到未来", fe_nextRepeatDate("2026-12-20", "每天", "2026-12-22"), "2026-12-23");
eq("nextRepeatDate 每周推进到未来", fe_nextRepeatDate("2026-12-01", "每周", "2026-12-22"), "2026-12-29");
eq("nextRepeatDate 每月月末钳制", fe_nextRepeatDate("2026-01-31", "每月", "2026-02-01"), "2026-02-28");
// toLocal/fromLocal 往返
const row = {id: "i1", content: "写报告", done: 1, priority: "高",
             deadline: "2026-12-25", tags: ["工作"], repeat_rule: "每周"};
eq("toLocal/fromLocal 往返", fe_fromLocal(fe_toLocal(row)),
   {content: "写报告", done: true, priority: "高", deadline: "2026-12-25",
    tags: ["工作"], repeat_rule: "每周", note: ""});
eq("toLocal 旧数据无 note 备注为空", fe_toLocal({content: "x", done: 0})["备注"], "");
eq("toLocal/fromLocal note 往返", fe_fromLocal(fe_toLocal({content: "x", done: 0, note: " 记得带伞 "})).note, "记得带伞");
eq("fe normNote 去空白", fe_normNote("  hi  "), "hi");
eq("fe normNote 非字符串归空", fe_normNote(123), "");
eq("fe normNote null 归空", fe_normNote(null), "");
eq("fe normNote 截断200字", fe_normNote("a".repeat(250)).length, 200);
eq("api normNote 去空白", apiNormNote("  hi  "), "hi");
eq("api normNote 非字符串归空", apiNormNote({}), "");
eq("api normNote 截断200字", apiNormNote("b".repeat(201)).length, 200);
eq("api[id] normNote 去空白", apiIdNormNote("  hi  "), "hi");
eq("api[id] normNote undefined 归空", apiIdNormNote(undefined), "");
eq("api[id] normNote 截断200字", apiIdNormNote("c".repeat(300)).length, 200);
eq("toLocal 无截止=null", fe_toLocal({content: "x", done: 0})["截止日期"], null);
// api 归一表达式（原文求值）
function normPriority(body) { return __PRIO__; }
function normRepeat(body) { return __REPEAT__; }
function normDeadline(body) { return apiNormDeadline(body.deadline); }
eq("api priority 高保留", normPriority({priority: "高"}), "高");
eq("api priority 低保留", normPriority({priority: "低"}), "低");
eq("api priority 中保留", normPriority({priority: "中"}), "中");
eq("api priority 非法归中", normPriority({priority: "紧急"}), "中");
eq("api priority 缺失归中", normPriority({}), "中");
eq("api repeat 每天保留", normRepeat({repeat_rule: "每天"}), "每天");
eq("api repeat 非法归不重复", normRepeat({repeat_rule: "每小时"}), "不重复");
eq("api deadline 合法保留", normDeadline({deadline: "2026-12-25"}), "2026-12-25");
eq("api deadline 闰年2月29保留", normDeadline({deadline: "2024-02-29"}), "2024-02-29");
eq("api deadline 格式错归 null", normDeadline({deadline: "2026/12/25"}), null);
eq("api deadline 空归 null", normDeadline({deadline: ""}), null);
eq("api deadline 月份13归 null", normDeadline({deadline: "2026-13-45"}), null);
eq("api deadline 2月30归 null", normDeadline({deadline: "2026-02-30"}), null);
eq("api deadline 非闰年2月29归 null", normDeadline({deadline: "2026-02-29"}), null);
eq("api deadline 4月31归 null", normDeadline({deadline: "2026-04-31"}), null);
eq("api[id] deadline 合法保留", apiIdNormDeadline("2026-12-25"), "2026-12-25");
eq("api[id] deadline 月份13归 null", apiIdNormDeadline("2026-13-45"), null);
eq("api[id] deadline 2月30归 null", apiIdNormDeadline("2026-02-30"), null);
eq("api[id] deadline 空归 null", apiIdNormDeadline(""), null);
eq("api[id] deadline null归 null", apiIdNormDeadline(null), null);
console.log(JSON.stringify(results));
"""
node_script = (node_script.replace("__PRIO__", prio_expr)
               .replace("__REPEAT__", repeat_expr))

with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as t:
    t.write(node_script)
    tmp = t.name
try:
    r = subprocess.run(["node", tmp], capture_output=True, text=True, timeout=30)
finally:
    pathlib.Path(tmp).unlink(missing_ok=True)

if r.returncode != 0:
    check("行为断言脚本执行", False, (r.stderr or "").strip().splitlines()[-1] if r.stderr else "")
else:
    for item in json.loads(r.stdout.strip().splitlines()[-1]):
        check("行为: " + item["name"], item["ok"], item["detail"])

print("---")
print(f"行为传感器汇总: PASS {passed} / FAIL {failed}")
sys.exit(1 if failed else 0)
