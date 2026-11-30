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


def _manual(params: dict, ctx: Context) -> Outcome:
    return Outcome("manual")


CHECKS: dict[str, Callable[[dict, Context], Outcome]] = {
    "pre_consent": _pre_consent,
    "manual": _manual,
}
# 新增检查时三张表都要登记，rules.validate_rules 据此校验规则文件。
REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {"pre_consent": ("target",), "manual": ()}
PARAM_ENUMS: dict[str, dict[str, set[str]]] = {"pre_consent": {"target": {"sensitive_api", "sdk_init"}}}
CHECK_PLATFORMS: dict[str, set[str]] = {"pre_consent": {"android"}, "manual": {"android", "miniprogram", "common"}}


def _applies(platform: str, android, mp) -> bool:
    if platform == "common":
        return android is not None or mp is not None
    return {"android": android, "miniprogram": mp}[platform] is not None


def evaluate(rules: list[dict], android, mp, policy: str | None, catalog: dict, data_types: dict) -> list[Finding]:
    """按规则文件顺序求值；不适用当前工程的规则不输出。"""
    out = []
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
