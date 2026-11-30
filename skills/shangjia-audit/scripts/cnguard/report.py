"""报告渲染。"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass

from . import TOOL, VERSION
from .checks import Finding
from .project import Evidence

TITLE = f"{TOOL} {VERSION} · 上架前隐私合规扫描"
DISCLAIMER = "本报告由静态规则生成，仅供自查，不构成法律意见。"
STATUS_LABEL = {"red": "红", "yellow": "黄", "green": "绿", "manual": "人工核查"}
PLATFORM_LABEL = {"android": "Android", "miniprogram": "微信小程序", "common": "通用"}
STORE_LABEL = {"huawei": "华为", "xiaomi": "小米", "oppo": "OPPO", "vivo": "vivo", "yingyongbao": "应用宝", "wechat": "微信"}
_TYPE_STORES = {"android": ("huawei", "xiaomi", "oppo", "vivo", "yingyongbao"), "miniprogram": ("wechat",)}
MAX_EVIDENCE = 10
_MAX_TEXT = 80
_COLOR = {"red": "\x1b[31m", "yellow": "\x1b[33m", "green": "\x1b[32m", "manual": "\x1b[36m"}
_SECTIONS = ("android", "miniprogram", "common")


@dataclass(frozen=True)
class Report:
    target: str
    project_types: list[str]
    policy_files: list[str]
    findings: list[Finding]
    sources: dict
    inventory: dict


def summarize(findings) -> dict[str, int]:
    counts = dict.fromkeys(STATUS_LABEL, 0)
    for f in findings:
        counts[f.status] += 1
    return counts


def _loc(ev: Evidence) -> str:
    return f"{ev.file}:{ev.line}" if ev.line else ev.file


def _evidence(ev: Evidence) -> str:
    text = ev.text if len(ev.text) <= _MAX_TEXT else ev.text[:_MAX_TEXT] + "…"
    return f"  {_loc(ev)}  {text}" + (f"（{ev.note}）" if ev.note else "")


def _refs(rule: dict, sources: dict) -> str:
    if not rule["references"]:  # 只有内置的 SCAN-001
        return "内置规则（文件无法解析时无法构建或上传）"
    docs = [sources[r["source"]] for r in rule["references"]]
    return "；".join(d.get("doc_no") or f"《{d['title']}》" for d in docs)


def _header(report: Report) -> list[str]:
    kinds = " + ".join(f"{PLATFORM_LABEL[t]}；适用 {'/'.join(STORE_LABEL[s] for s in _TYPE_STORES[t])}"
                       for t in report.project_types)
    c = summarize(report.findings)
    lines = [TITLE, f"目标：{report.target}（{kinds}）"]
    if report.policy_files:
        lines.append(f"隐私政策：{'、'.join(report.policy_files)}（关键词比对）")
    lines += [f"结果：红 {c['red']} · 黄 {c['yellow']} · 绿 {c['green']} · 人工核查 {c['manual']}", ""]
    return lines


def _tag(status: str, color: bool) -> str:
    tag = f"[{STATUS_LABEL[status]}]"
    return f"{_COLOR[status]}{tag}\x1b[0m" if color else tag


def _findings(findings: list[Finding], sources: dict, color: bool) -> list[str]:
    by = {s: [f for f in findings if f.status == s] for s in STATUS_LABEL}
    lines = []
    for f in by["red"] + by["yellow"]:
        lines.append(f"{_tag(f.status, color)} {f.rule['id']} {f.rule['title']}")
        lines += [_evidence(ev) for ev in f.evidence[:MAX_EVIDENCE]]
        if len(f.evidence) > MAX_EVIDENCE:
            lines.append(f"  … 另有 {len(f.evidence) - MAX_EVIDENCE} 处（完整列表见 --format json）")
        if f.message:
            lines.append(f"  说明：{f.message}")
        lines += [f"  依据：{_refs(f.rule, sources)}", f"  修复：{f.rule['fix']}", ""]
    for f in by["manual"]:
        lines.append(f"{_tag('manual', color)} {f.rule['id']} {f.rule['title']}")
        if f.message:
            lines.append(f"  说明：{f.message}")
    if by["manual"]:
        lines.append("")
    if by["green"]:
        lines += [f"{_tag('green', color)} 通过 {len(by['green'])} 项：{' '.join(f.rule['id'] for f in by['green'])}", ""]
    return lines


def _items(title: str, items: list[dict]) -> list[str]:
    """清单区块：每项只显示第一条证据的位置。"""
    lines = [f"{title}（{len(items)}）：" + ("" if items else "无")]
    for it in items:
        ev = Evidence(**it["evidence"][0])
        lines.append(f"  {it['name']}  {_loc(ev)}" + (f"（{ev.note}）" if ev.note else ""))
    return lines


def _inventory(inv: dict) -> list[str]:
    lines = []
    if "android" in inv:
        lines += _items("检测到的第三方 SDK", inv["android"]["sdks"]) + _items("声明的权限", inv["android"]["permissions"])
    if "miniprogram" in inv:
        declared = "、".join(inv["miniprogram"]["required_private_infos"]) or "无"
        lines.append(f"小程序声明的隐私接口（requiredPrivateInfos）：{declared}")
        lines += _items("小程序调用的隐私接口", inv["miniprogram"]["apis"])
    return lines + [""] if lines else lines


def render_text(report: Report, color: bool = False) -> str:
    """只识别到一种工程时不分段；两种都有时按平台分段。段内按 红 → 黄 → 人工核查 → 绿 排序。"""
    lines = _header(report)
    if len(report.project_types) > 1:
        for p in _SECTIONS:
            part = [f for f in report.findings if f.rule["platform"] == p]
            if part:
                lines += [f"—— {PLATFORM_LABEL[p]} ——", ""] + _findings(part, report.sources, color)
    else:
        lines += _findings(report.findings, report.sources, color)
    lines += _inventory(report.inventory)
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def enable_vt() -> bool:
    """Windows 上为 stdout 开启 VT（ANSI）模式；失败返回 False。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetStdHandle.restype = wintypes.HANDLE
        handle = kernel32.GetStdHandle(-11)
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def use_color(stream, no_color: bool, environ) -> bool:
    if no_color or environ.get("NO_COLOR") or not stream.isatty():
        return False
    return enable_vt()


def _evs(evidence) -> list[dict]:
    return [asdict(ev) for ev in evidence]


def build_inventory(android, mp, catalog: dict, data_types: dict | None = None) -> dict:
    """识别到的 SDK、权限和小程序隐私接口清单（已是 JSON 结构）；只包含识别到的工程类型。
    小程序的 apis 只列 data_types 里 mp_apis 出现过的调用。"""
    inv = {}
    if android is not None:
        inv["android"] = {
            "sdks": [{"id": sid, "name": catalog[sid]["name"], "vendor": catalog[sid]["vendor"], "evidence": _evs(evs)}
                     for sid, evs in android.sdks.items()],
            "permissions": [{"name": name, "evidence": _evs(evs)} for name, evs in android.permissions.items()],
        }
    if mp is not None:
        mp_apis = {a for t in (data_types or {}).values() for a in t.get("mp_apis", [])}
        inv["miniprogram"] = {
            "required_private_infos": mp.required_private_infos,
            "apis": [{"name": name, "evidence": _evs(evs)} for name, evs in mp.calls.items() if name in mp_apis],
        }
    return inv


def _finding_json(f: Finding, sources: dict) -> dict:
    r = f.rule
    refs = [{"source": x["source"], "title": sources[x["source"]]["title"],
             "doc_no": sources[x["source"]].get("doc_no", ""), "clause": x.get("clause", "")} for x in r["references"]]
    return {"id": r["id"], "title": r["title"], "platform": r["platform"], "status": f.status,
            "severity": r["severity"], "category": r["category"], "stores": r["stores"], "message": f.message,
            "evidence": _evs(f.evidence), "references": refs, "fix": r["fix"]}


def render_rules(rules: list[dict], fmt: str) -> str:
    """--list-rules：text 每条一行「ID  红|黄  自动|人工  标题」，不带表头；json 输出规则数组。"""
    if fmt == "json":
        return json.dumps(rules, ensure_ascii=False, indent=2)
    return "\n".join(f"{r['id']}  {STATUS_LABEL[r['severity']]}  {'人工' if r['check'] == 'manual' else '自动'}  {r['title']}"
                     for r in rules)


def render_json(report: Report) -> str:
    """字段名供 CI 和 Agent 解析，不得改名；证据不截断。"""
    return json.dumps({
        "schema_version": 1, "tool": TOOL, "version": VERSION, "target": report.target,
        "project_types": report.project_types, "policy_files": report.policy_files,
        "summary": summarize(report.findings),
        "findings": [_finding_json(f, report.sources) for f in report.findings],
        "inventory": report.inventory,
    }, ensure_ascii=False, indent=2)
