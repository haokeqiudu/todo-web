#!/usr/bin/env python3
# manifest schema 校验器：Python 标准库实现，运行时独立于被测组件。
# 标准库无 YAML 解析器，故内置受限子集解析：仅支持本 manifest 用到的
# 缩进映射、标量列表、int/bool/字符串标量与行尾注释。不支持锚点/多行字符串/流式集合，
# 遇到不支持的语法直接 FAIL，不静默误读。manifest 仍是唯一真源，格式不变。
# 用法：python3 .harness/sensors/manifest-check.py；退出码 0 全过，1 有失败。
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
HARNESS = ROOT / ".harness"
passed = failed = 0

def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS " + name)
    else:
        failed += 1
        print("FAIL " + name + ((" -- " + detail) if detail else ""))

def strip_comment(line):
    # 行尾注释：' #' 之后截断（本 manifest 的值内不含 ' #'）
    idx = line.find(" #")
    return line[:idx] if idx >= 0 else line

def parse_scalar(raw):
    raw = raw.strip()
    if raw in ("true", "false"):
        return raw == "true"
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw

def parse_yaml_subset(text):
    """缩进映射 + 标量列表的受限解析；不支持的构造抛 ValueError。"""
    lines = []
    for raw in text.splitlines():
        line = strip_comment(raw).rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "\t" in line:
            raise ValueError("不支持 tab 缩进")
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line.strip()))
    pos = 0

    def parse_block(indent):
        nonlocal pos
        if pos >= len(lines):
            return None
        if lines[pos][1].startswith("- "):
            out = []
            while pos < len(lines) and lines[pos][0] == indent and lines[pos][1].startswith("- "):
                out.append(parse_scalar(lines[pos][1][2:]))
                pos += 1
            return out
        out = {}
        while pos < len(lines) and lines[pos][0] == indent and not lines[pos][1].startswith("- "):
            content = lines[pos][1]
            m = re.match(r"^([A-Za-z0-9_]+):(.*)$", content)
            if not m:
                raise ValueError("无法解析行: " + content)
            key, rest = m.group(1), m.group(2).strip()
            pos += 1
            if rest:
                if rest[0] in "[{&*|>":
                    raise ValueError("不支持的 YAML 构造: " + rest)
                out[key] = parse_scalar(rest)
            elif pos < len(lines) and lines[pos][0] > indent:
                out[key] = parse_block(lines[pos][0])
            else:
                out[key] = None
        return out

    result = parse_block(0)
    if pos != len(lines):
        raise ValueError("缩进结构不一致，停在第 %d 个有效行" % (pos + 1))
    return result

# 1. schema 文件本身合法且带版本
schema = None
try:
    schema = json.loads((HARNESS / "manifest.schema.json").read_text(encoding="utf-8"))
except Exception as e:
    check("manifest.schema.json 是合法 JSON", False, str(e))
if schema:
    check("manifest.schema.json 是合法 JSON", True)
    check("schema 带 schema_version", isinstance(schema.get("schema_version"), int))

# 2. manifest 可解析
manifest = None
try:
    manifest = parse_yaml_subset((HARNESS / "manifest.yaml").read_text(encoding="utf-8"))
    check("manifest.yaml 可解析（受限子集）", isinstance(manifest, dict))
except Exception as e:
    check("manifest.yaml 可解析（受限子集）", False, str(e))

if isinstance(manifest, dict) and schema:
    props = schema.get("properties", {})

    def enum_of(*path):
        node = props
        for p in path:
            node = node.get(p, {}).get("properties", {}) if p != path[-1] else node.get(p, {})
        return node.get("enum", [])

    for field in schema.get("required", []):
        check("必填字段存在: " + field, field in manifest and manifest[field] not in (None, "", []))

    check("version 为 >=1 整数",
          isinstance(manifest.get("version"), int) and manifest["version"] >= 1,
          repr(manifest.get("version")))

    comp = manifest.get("component") or {}
    check("component.name 非空字符串", isinstance(comp.get("name"), str) and bool(comp["name"]))
    check("component.archetype 在枚举内",
          comp.get("archetype") in enum_of("component", "archetype"),
          repr(comp.get("archetype")))
    check("component.risk_level 在枚举内",
          comp.get("risk_level") in enum_of("component", "risk_level"),
          repr(comp.get("risk_level")))

    ep = manifest.get("entrypoints") or {}
    check("entrypoints.frontend 非空", isinstance(ep.get("frontend"), str) and bool(ep["frontend"]))
    check("entrypoints.api 非空列表",
          isinstance(ep.get("api"), list) and len(ep["api"]) >= 1
          and all(isinstance(x, str) and x for x in ep["api"]))

    cmd = manifest.get("commands") or {}
    for k in ("fast_sensors", "slow_sensors"):
        check("commands." + k + " 非空", isinstance(cmd.get(k), str) and bool(cmd[k]))

    for k in ("invariants", "forbidden"):
        v = manifest.get(k)
        check(k + " 非空字符串列表",
              isinstance(v, list) and len(v) >= 1 and all(isinstance(x, str) and x for x in v),
              repr(v)[:80])

    aut = manifest.get("autonomy") or {}
    for k in ("default", "release"):
        check("autonomy." + k + " 形如 L0-L3",
              isinstance(aut.get(k), str) and bool(re.match(r"^L[0-3]", aut[k])),
              repr(aut.get(k)))

    acc = manifest.get("acceptance") or {}
    check("acceptance.fast_sensors_must_pass 为 true", acc.get("fast_sensors_must_pass") is True)
    check("acceptance.critical_errors_allowed 为 >=0 整数",
          isinstance(acc.get("critical_errors_allowed"), int) and acc["critical_errors_allowed"] >= 0,
          repr(acc.get("critical_errors_allowed")))

    led = manifest.get("ledger") or {}
    check("ledger.record_requested_vs_effective 为 true",
          led.get("record_requested_vs_effective") is True)
    check("ledger.env_facts_source 在枚举内",
          led.get("env_facts_source") in enum_of("ledger", "env_facts_source"),
          repr(led.get("env_facts_source")))

print("---")
print(f"manifest 校验汇总: PASS {passed} / FAIL {failed}")
sys.exit(1 if failed else 0)
