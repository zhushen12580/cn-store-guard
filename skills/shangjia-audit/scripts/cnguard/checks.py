"""检查类型注册表与规则求值：检查函数只读 Facts，不做文件 I/O。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from .project import Evidence

CONSENT_RE = re.compile(r"(?i)agree|consent|privacy|accept|同意|隐私")
SOFT_NOTE = "检测到同意判断，请人工确认同意前不会执行"
NO_POLICY_NOTE = "使用 --policy 提供隐私政策文本以自动比对"
MANIFEST_FAIL_NOTE = "AndroidManifest.xml 解析失败"
APPJSON_FAIL_NOTE = "app.json 解析失败"

_STATUS = {"soft": "yellow", "pass": "green", "manual": "manual"}  # hit 取规则的 severity


@dataclass(frozen=True)
class Outcome:
    status: str  # hit | soft | pass | manual
    evidence: tuple[Evidence, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class Context:
    facts: object
    policy: str | None
    catalog: dict
    data_types: dict


@dataclass(frozen=True)
class Finding:
    rule: dict
    status: str  # red | yellow | green | manual
    evidence: tuple[Evidence, ...]
    message: str


def _pre_consent(params: dict, ctx: Context) -> Outcome:
    """入口片段里的敏感调用或 SDK 初始化：有片段没有同意判断就是 hit，全在有同意判断的片段里是 soft。"""
    if not ctx.facts.manifest_ok:
        return Outcome("manual", note=MANIFEST_FAIL_NOTE)
    if params["target"] == "sensitive_api":
        groups = [(t.get("android_apis", []), []) for t in ctx.data_types.values()]
    else:
        groups = [(s.get("init_patterns", []), s.get("compliant_patterns", [])) for s in ctx.catalog.values()]

    def matches(line: str) -> bool:
        return any(any(re.search(p, line) for p in pats) and not any(re.search(c, line) for c in ok)
                   for pats, ok in groups)

    hits, unguarded = [], False
    for snippet in ctx.facts.entry_snippets:
        found = [ev for ev in snippet if matches(ev.text)]
        if found:
            hits += found
            unguarded = unguarded or not any(CONSENT_RE.search(ev.text) for ev in snippet)
    if not hits:
        return Outcome("pass")
    return Outcome("hit" if unguarded else "soft", tuple(hits))


def _manifest_permission(params: dict, ctx: Context) -> Outcome:
    """声明了 params["permissions"] 中任一权限（全称）就是 hit，证据是全部声明位置。"""
    if not ctx.facts.manifest_ok:
        return Outcome("manual", note=MANIFEST_FAIL_NOTE)
    evs = tuple(ev for p in params["permissions"] for ev in ctx.facts.permissions.get(p, []))
    return Outcome("hit", evs) if evs else Outcome("pass")


def _sensitive_api(params: dict, ctx: Context) -> Outcome:
    evs = tuple(ctx.facts.api_calls.get(params["data_type"], []))
    return Outcome("hit", evs) if evs else Outcome("pass")


def _source_pattern(params: dict, ctx: Context) -> Outcome:
    """后缀属于 extensions 的文件里，任一行匹配任一 pattern 就是 hit，证据是全部命中行。"""
    pats, exts = [re.compile(p) for p in params["patterns"]], tuple(e.lower() for e in params["extensions"])
    evs = tuple(Evidence(r, i, line.strip()) for r, lines in ctx.facts.files.items() if r.lower().endswith(exts)
                for i, line in enumerate(lines, 1) if any(p.search(line) for p in pats))
    return Outcome("hit", evs) if evs else Outcome("pass")


def _text_absent(params: dict, ctx: Context) -> Outcome:
    pats = [re.compile(p) for p in params["patterns"]]
    if any(p.search(line) for lines in ctx.facts.files.values() for line in lines for p in pats):
        return Outcome("pass")
    return Outcome("hit", note=f"未在源码和资源文件中找到：{'、'.join(params['patterns'])}")


def _manual(params: dict, ctx: Context) -> Outcome:
    return Outcome("manual")


CHECKS: dict[str, Callable[[dict, Context], Outcome]] = {
    "pre_consent": _pre_consent,
    "manifest_permission": _manifest_permission,
    "sensitive_api": _sensitive_api,
    "source_pattern": _source_pattern,
    "text_absent": _text_absent,
    "manual": _manual,
}
# 新增检查时三张表都要登记，rules.validate_rules 据此校验规则文件。
REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {"pre_consent": ("target",), "manifest_permission": ("permissions",),
                                               "sensitive_api": ("data_type",),
                                               "source_pattern": ("patterns", "extensions"),
                                               "text_absent": ("patterns",), "manual": ()}
PARAM_ENUMS: dict[str, dict[str, set[str]]] = {"pre_consent": {"target": {"sensitive_api", "sdk_init"}}}
_BOTH = {"android", "miniprogram"}
CHECK_PLATFORMS: dict[str, set[str]] = {"pre_consent": {"android"}, "manifest_permission": {"android"},
                                        "sensitive_api": _BOTH, "source_pattern": _BOTH, "text_absent": _BOTH,
                                        "manual": {"android", "miniprogram", "common"}}

# 内置规则：不在规则文件里，不走 validate_rules，只在有文件解析失败时输出。
SCAN_RULE: dict = {
    "id": "SCAN-001", "title": "文件无法解析", "platform": "common",
    "stores": ["huawei", "xiaomi", "oppo", "vivo", "yingyongbao", "wechat"], "category": "build", "severity": "red",
    "check": "builtin", "detection": "AndroidManifest.xml 或 app.json 无法解析时，安装包无法构建或上传；依赖该文件的规则改为人工核查。",
    "fix": "按报错行号修正文件语法后重新扫描", "references": [],
}


def _applies(platform: str, android, mp) -> bool:
    if platform == "common":
        return android is not None or mp is not None
    return {"android": android, "miniprogram": mp}[platform] is not None


def evaluate(rules: list[dict], android, mp, policy: str | None, catalog: dict, data_types: dict) -> list[Finding]:
    """按规则文件顺序求值；不适用当前工程的规则不输出。有文件解析失败时先输出 SCAN-001。"""
    errors = tuple(ev for facts in (android, mp) if facts is not None for ev in facts.parse_errors)
    out = [Finding(SCAN_RULE, "red", errors, "")] if errors else []
    for rule in rules:
        platform = rule["platform"]
        if not _applies(platform, android, mp):
            continue
        facts = {"android": android, "miniprogram": mp}.get(platform)
        outcome = CHECKS[rule["check"]](rule.get("params", {}), Context(facts, policy, catalog, data_types))
        status = rule["severity"] if outcome.status == "hit" else _STATUS[outcome.status]
        message = outcome.note or {"soft": SOFT_NOTE, "manual": rule["detection"]}.get(outcome.status, "")
        out.append(Finding(rule, status, outcome.evidence, message))
    return out
