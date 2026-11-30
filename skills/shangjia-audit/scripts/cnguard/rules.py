"""加载并校验 data/ 下的规则库、SDK 目录和信息类型表。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import UsageError
from .checks import CHECK_PLATFORMS, CHECKS, PARAM_ENUMS, REQUIRED_PARAMS, SCAN_RULE
from .project import read_text

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
STORES = ("huawei", "xiaomi", "oppo", "vivo", "yingyongbao", "wechat")
_FIELDS = {"id": str, "title": str, "platform": str, "stores": list, "category": str, "severity": str,
           "check": str, "params": dict, "detection": str, "fix": str, "references": list}
_ENUMS = {"platform": ("android", "miniprogram", "common"), "severity": ("red", "yellow")}
# 各平台收进 facts.files 的文件后缀（android.collect、miniprogram.collect），source_pattern 的 extensions 只能从中选。
_SCANNED = {"android": (".java", ".kt", ".xml"), "miniprogram": (".js", ".ts", ".wxml")}


def load_json(path: Path, what: str) -> dict:
    path = Path(path)
    if not path.is_file():
        raise UsageError(f"{what}不存在：{path}")
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as e:
        raise UsageError(f"{what}无法解析：{path} 第 {e.lineno} 行：{e.msg}") from None
    except (ValueError, RecursionError):  # 超长整数、嵌套过深
        raise UsageError(f"{what}无法解析：{path}") from None
    except OSError:
        raise UsageError(f"{what}无法读取：{path}") from None


def _rule_error(rule: dict, seen: set, sources: dict, data_types: dict) -> str | None:
    """返回第一个错误的说明（不含「规则 <id>：」前缀），没有错误返回 None。"""
    for f, typ in _FIELDS.items():
        if f not in rule:
            return f"缺少字段 {f}"
        if not isinstance(rule[f], typ):
            return f"字段 {f} 的值 {rule[f]} 不合法"
    if rule["id"] in seen:
        return "ID 重复"
    if rule["id"] == SCAN_RULE["id"]:  # 报告里会出现两条同 ID 的结果
        return f"ID {SCAN_RULE['id']} 为内置规则保留"
    for f, allowed in _ENUMS.items():
        if rule[f] not in allowed:
            return f"字段 {f} 的值 {rule[f]} 不合法"
    bad = [s for s in rule["stores"] if s not in STORES]
    if bad:
        return f"字段 stores 的值 {bad[0]} 不合法"
    check, params = rule["check"], rule["params"]
    if check not in CHECKS:
        return f"未知的检查类型 {check}"
    if rule["platform"] not in CHECK_PLATFORMS[check]:
        return f"检查 {check} 不能用于 {rule['platform']} 平台"
    for p in REQUIRED_PARAMS[check]:
        if p not in params:
            return f"检查 {check} 缺少参数 {p}"
    for p, allowed in {**PARAM_ENUMS.get(check, {}), "data_type": data_types.keys()}.items():
        if p in params and not (isinstance(params[p], str) and params[p] in allowed):
            return f"参数 {p} 的值 {params[p]} 不合法"
    if not rule["references"]:
        return "references 至少需要一条"
    for ref in rule["references"]:
        if not isinstance(ref, dict):
            return f"字段 references 的值 {ref} 不合法"
        if not isinstance(ref.get("source"), str) or ref["source"] not in sources:
            return f"依据 {ref.get('source')} 不在 sources 中"
    perms = params.get("permissions", [])
    # 权限名必须写全称（含 .），否则永远匹配不到，规则会悄悄判绿。
    if not isinstance(perms, list) or ("permissions" in params and not perms) \
            or not all(isinstance(p, str) and "." in p for p in perms):
        return f"参数 permissions 的值 {perms} 不合法"
    patterns = params.get("patterns", [])
    if not isinstance(patterns, list) or ("patterns" in params and not patterns):
        return f"参数 patterns 的值 {patterns} 不合法"
    exts = params.get("extensions")
    if "extensions" in params and not (isinstance(exts, list) and exts and all(isinstance(e, str) and e for e in exts)):
        return f"参数 extensions 的值 {exts} 不合法"
    scanned = _SCANNED.get(rule["platform"], ())
    # 不在 facts.files 里的后缀永远匹配不到，规则会悄悄判绿。
    bad = [e for e in exts or [] if e.lower() not in scanned]
    if bad:
        return f"参数 extensions 的值 {bad[0]} 不合法（{rule['platform']} 只扫描 {'、'.join(scanned)}）"
    bad = [p for p in patterns if not _compiles(p)]
    return f"正则无法编译：{bad[0]}" if bad else None


def _compiles(pattern) -> bool:
    try:
        re.compile(pattern)
    except (re.error, TypeError, ValueError, OverflowError, RecursionError):  # ValueError：如 (?a)(?u) 标志冲突
        return False
    return True


def validate_rules(doc: dict, data_types: dict) -> None:
    """遇到第一个错误就抛 UsageError，信息里带规则 ID 和字段。"""
    if not isinstance(doc, dict) or doc.get("schema_version") != 1:
        raise UsageError("规则文件格式错误：顶层必须是 schema_version 为 1 的对象")
    if not isinstance(doc.get("sources"), dict) or not isinstance(doc.get("rules"), list):
        raise UsageError("规则文件格式错误：缺少 sources 对象或 rules 数组")
    for sid, src in doc["sources"].items():
        if not isinstance(src, dict) or not src.get("title") or not isinstance(src["title"], str):
            raise UsageError(f"依据 {sid}：缺少 title")
        if not isinstance(src.get("doc_no", ""), str):
            raise UsageError(f"依据 {sid}：doc_no 必须是字符串")
    seen: set[str] = set()
    for n, rule in enumerate(doc["rules"], 1):
        if not isinstance(rule, dict):
            raise UsageError(f"规则文件格式错误：rules 第 {n} 项不是对象")
        err = _rule_error(rule, seen, doc["sources"], data_types)
        if err:
            raise UsageError(f"规则 {rule.get('id') or f'#{n}'}：{err}")
        seen.add(rule["id"])


def load_rules(path: Path | None = None, data_types: dict | None = None) -> dict:
    """{"schema_version","sources","rules"}；path 为 None 时用默认规则文件。"""
    doc = load_json(DATA_DIR / "rejection-patterns.json" if path is None else path, "规则文件")
    validate_rules(doc, load_data_types() if data_types is None else data_types)
    return doc


def _by_id(entries: list[dict], fields: tuple[str, ...], what: str) -> dict[str, dict]:
    """按 id 建索引，并确认 fields 里的正则都能编译。"""
    for e in entries:
        for p in (p for f in fields for p in e.get(f, [])):
            if not _compiles(p):
                raise UsageError(f"{what}无效：{e['id']} 的正则无法编译：{p}")
    return {e["id"]: e for e in entries}


def load_catalog() -> dict[str, dict]:
    doc = load_json(DATA_DIR / "sdk-catalog.json", "SDK 目录")
    return _by_id(doc["sdks"], ("init_patterns", "compliant_patterns"), "SDK 目录")


def load_data_types() -> dict[str, dict]:
    doc = load_json(DATA_DIR / "data-types.json", "信息类型表")
    return _by_id(doc["types"], ("android_apis",), "信息类型表")
