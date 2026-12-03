"""检查类型注册表与规则求值：检查函数只读 Facts，不做文件 I/O。"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable

from .miniprogram import LOCATION_APIS, SCOPE_LOCATION_APIS
from .policy import mentions
from .project import Evidence, line_of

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
    """后缀属于 extensions 的文件里匹配任一 pattern 就是 hit，证据是命中的各行。
    先逐行匹配（\\A、\\Z、^、$ 都按行锚定，和原来的规则写法一致），再在整个文件上匹配（^ 和 $ 仍按行），
    补上跨行写的调用；整文件匹配的证据取匹配中第一个非空白字符所在的行，开头的 \\s* 吃掉的空行不算。"""
    pats = [re.compile(p, re.MULTILINE) for p in params["patterns"]]
    exts = tuple(e.lower() for e in params["extensions"])
    evs = []
    for r, lines in ctx.facts.files.items():
        text = "\n".join(lines)
        if text and r.lower().endswith(exts):  # 空文件（收集时是 [""]）没有可作证据的行
            line = line_of(text)
            hit = {i for i, s in enumerate(lines, 1) if any(p.search(s) for p in pats)}
            hit |= {line(m.end() - len(m[0].lstrip())) for p in pats for m in p.finditer(text)}
            evs += [Evidence(r, i, lines[i - 1].strip()) for i in sorted(hit)]
    return Outcome("hit", tuple(evs)) if evs else Outcome("pass")


def _text_absent(params: dict, ctx: Context) -> Outcome:
    pats = [re.compile(p) for p in params["patterns"]]
    if any(p.search(line) for lines in ctx.facts.files.values() for line in lines for p in pats):
        return Outcome("pass")
    return Outcome("hit", note=f"未在源码和资源文件中找到：{'、'.join(params['patterns'])}")


def _policy_undisclosed(params: dict, ctx: Context) -> Outcome:
    """已声明的权限、识别到的 SDK 或敏感调用的信息类型，政策里一个关键词都没有出现就记一条证据。"""
    if ctx.policy is None:
        return Outcome("manual", note=NO_POLICY_NOTE)
    facts, subject = ctx.facts, params["subject"]
    items = []  # (声明位置, 关键词, 证据文本)
    if subject == "permission":
        if not getattr(facts, "manifest_ok", True):
            return Outcome("manual", note=MANIFEST_FAIL_NOTE)
        for perm, evs in getattr(facts, "permissions", {}).items():
            types = [t for t in ctx.data_types.values() if perm in t.get("android_permissions", [])]
            if types:  # 映射不到信息类型的权限（如 INTERNET）不参与
                items.append((evs, [k for t in types for k in t["policy_keywords"]],
                              f"{perm}（{'、'.join(t['name'] for t in types)}）"))
    elif subject == "sdk":
        items = [(evs, ctx.catalog[s]["policy_names"], ctx.catalog[s]["name"])
                 for s, evs in getattr(facts, "sdks", {}).items()]
    else:
        items = [(evs, ctx.data_types[t]["policy_keywords"], ctx.data_types[t]["name"])
                 for t, evs in getattr(facts, "api_calls", {}).items()]
    evs = tuple(replace(e[0], text=text) for e, kws, text in items if not mentions(ctx.policy, kws))
    return Outcome("hit", evs) if evs else Outcome("pass")


def _mp_check(find: Callable) -> Callable[[dict, Context], Outcome]:
    """小程序 app.json 检查：app.json 解析失败时 manual；find(facts) 返回证据，非空即 hit。"""
    def check(params: dict, ctx: Context) -> Outcome:
        if not ctx.facts.app_json_ok:
            return Outcome("manual", note=APPJSON_FAIL_NOTE)
        evs = tuple(find(ctx.facts))
        return Outcome("hit", evs) if evs else Outcome("pass")
    return check


def _calls(facts, apis) -> list[Evidence]:
    return sorted((ev for a in apis for ev in facts.calls.get(a, [])), key=lambda e: (e.file, e.line))


def _location_conflict(facts) -> list[Evidence]:
    if {"getFuzzyLocation", "getLocation"} <= set(facts.required_private_infos):
        return [Evidence(facts.app_json, facts.app_json_lines.get("requiredPrivateInfos", 1),
                         "requiredPrivateInfos 同时声明了 getFuzzyLocation 和 getLocation")]
    return []


def _location_desc_missing(facts) -> list[Evidence]:
    scope = facts.permission.get("scope.userLocation")
    desc = scope.get("desc") if isinstance(scope, dict) else None
    return [] if isinstance(desc, str) and desc.strip() else _calls(facts, SCOPE_LOCATION_APIS)


def _privacy_authorization(params: dict, ctx: Context) -> Outcome:
    """调用了隐私接口（mp_apis）却没有任何隐私授权处理就是 hit，证据是全部隐私接口调用位置。"""
    if ctx.facts.privacy_handled:
        return Outcome("pass")
    evs = sorted({ev for evs in ctx.facts.api_calls.values() for ev in evs}, key=lambda e: (e.file, e.line))
    return Outcome("hit", tuple(evs)) if evs else Outcome("pass")


def _manual(params: dict, ctx: Context) -> Outcome:
    return Outcome("manual")


CHECKS: dict[str, Callable[[dict, Context], Outcome]] = {
    "pre_consent": _pre_consent,
    "manifest_permission": _manifest_permission,
    "sensitive_api": _sensitive_api,
    "source_pattern": _source_pattern,
    "text_absent": _text_absent,
    "policy_undisclosed": _policy_undisclosed,
    "mp_private_info_undeclared": _mp_check(
        lambda f: _calls(f, [a for a in LOCATION_APIS if a not in f.required_private_infos])),
    "mp_location_conflict": _mp_check(_location_conflict),
    "mp_background_location": _mp_check(
        lambda f: [] if "location" in f.background_modes else _calls(f, ["startLocationUpdateBackground"])),
    "mp_permission_desc": _mp_check(_location_desc_missing),
    "mp_privacy_authorization": _privacy_authorization,
    "manual": _manual,
}
_MP_CHECKS = ("mp_private_info_undeclared", "mp_location_conflict", "mp_background_location", "mp_permission_desc",
              "mp_privacy_authorization")
# 新增检查时三张表都要登记，rules.validate_rules 据此校验规则文件。
REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {"pre_consent": ("target",), "manifest_permission": ("permissions",),
                                               "sensitive_api": ("data_type",),
                                               "source_pattern": ("patterns", "extensions"),
                                               "text_absent": ("patterns",), "policy_undisclosed": ("subject",),
                                               "manual": (), **dict.fromkeys(_MP_CHECKS, ())}
PARAM_ENUMS: dict[str, dict[str, set[str]]] = {"pre_consent": {"target": {"sensitive_api", "sdk_init"}},
                                               "policy_undisclosed": {"subject": {"permission", "sdk", "data_type"}}}
_BOTH = {"android", "miniprogram"}
CHECK_PLATFORMS: dict[str, set[str]] = {"pre_consent": {"android"}, "manifest_permission": {"android"},
                                        "sensitive_api": _BOTH, "source_pattern": _BOTH, "text_absent": _BOTH,
                                        "policy_undisclosed": _BOTH, "manual": {"android", "miniprogram", "common"},
                                        **{c: {"miniprogram"} for c in _MP_CHECKS}}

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
