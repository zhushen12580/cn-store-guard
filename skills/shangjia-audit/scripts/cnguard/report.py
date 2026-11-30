"""报告渲染。"""
from __future__ import annotations

import json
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
_MAX_TEXT = 80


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


def _evidence(ev: Evidence) -> str:
    text = ev.text if len(ev.text) <= _MAX_TEXT else ev.text[:_MAX_TEXT] + "…"
    loc = f"{ev.file}:{ev.line}" if ev.line else ev.file
    return f"  {loc}  {text}" + (f"（{ev.note}）" if ev.note else "")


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


def render_text(report: Report, color: bool = False) -> str:
    lines = _header(report)
    by = {s: [f for f in report.findings if f.status == s] for s in STATUS_LABEL}
    for f in by["red"] + by["yellow"]:
        lines.append(f"[{STATUS_LABEL[f.status]}] {f.rule['id']} {f.rule['title']}")
        lines += [_evidence(ev) for ev in f.evidence]
        if f.message:
            lines.append(f"  说明：{f.message}")
        lines += [f"  依据：{_refs(f.rule, report.sources)}", f"  修复：{f.rule['fix']}", ""]
    for f in by["manual"]:
        lines.append(f"[人工核查] {f.rule['id']} {f.rule['title']}")
        if f.message:
            lines.append(f"  说明：{f.message}")
    if by["manual"]:
        lines.append("")
    if by["green"]:
        lines += [f"[绿] 通过 {len(by['green'])} 项：{' '.join(f.rule['id'] for f in by['green'])}", ""]
    lines.append(DISCLAIMER)
    return "\n".join(lines)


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


def render_json(report: Report) -> str:
    """字段名供 CI 和 Agent 解析，不得改名；证据不截断。"""
    return json.dumps({
        "schema_version": 1, "tool": TOOL, "version": VERSION, "target": report.target,
        "project_types": report.project_types, "policy_files": report.policy_files,
        "summary": summarize(report.findings),
        "findings": [_finding_json(f, report.sources) for f in report.findings],
        "inventory": report.inventory,
    }, ensure_ascii=False, indent=2)
