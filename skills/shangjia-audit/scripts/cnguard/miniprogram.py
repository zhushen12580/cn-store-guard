"""微信小程序事实收集：app.json 声明、wx 接口调用、组件与隐私授权标记。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .project import Evidence, iter_files, line_of, read_text, rel, strip_comments

LOCATION_APIS = ("getFuzzyLocation", "getLocation", "onLocationChange", "startLocationUpdate",
                 "startLocationUpdateBackground", "chooseLocation", "choosePoi", "chooseAddress")
SCOPE_LOCATION_APIS = ("getLocation", "getFuzzyLocation", "onLocationChange", "startLocationUpdate",
                       "startLocationUpdateBackground")
_PRIVACY_MARKERS = ("onNeedPrivacyAuthorization", "requirePrivacyAuthorize", "getPrivacySetting",
                    "open-type:agreePrivacyAuthorization")
_WX_CALL = re.compile(r"\bwx\s*\.\s*(\w+)\s*\(")
_OPEN_TYPE = re.compile(r"""open-type\s*=\s*["']([^"']+)["']""")
_COMPONENT = re.compile(r"<(camera|live-pusher|voip-room)\b")
_APP_KEYS = ("pages", "requiredPrivateInfos", "requiredBackgroundModes", "permission")
PAGES_INVALID = "app.json 配置错误：pages 必须是非空的页面路径数组"


@dataclass
class MiniProgramFacts:
    root: Path
    files: dict[str, list[str]] = field(default_factory=dict)
    calls: dict[str, list[Evidence]] = field(default_factory=dict)
    api_calls: dict[str, list[Evidence]] = field(default_factory=dict)
    required_private_infos: list[str] = field(default_factory=list)
    background_modes: list[str] = field(default_factory=list)
    permission: dict = field(default_factory=dict)
    app_json_lines: dict[str, int] = field(default_factory=dict)
    privacy_handled: bool = False
    parse_errors: list[Evidence] = field(default_factory=list)
    app_json_ok: bool = True
    app_json: str = "app.json"  # app.json 相对目标目录的路径，用作证据位置


def _names(text: str) -> list[tuple[int, str]]:
    """(行号, 名称)，按行排列。在整个文件上匹配，wx.getLocation 和括号之间换行也能找到，行号取开始的行。"""
    found = [(m.start(), m.group(1)) for m in _WX_CALL.finditer(text)]
    found += [(m.start(), f"open-type:{v.strip()}") for m in _OPEN_TYPE.finditer(text)
              for v in m.group(1).split("|") if v.strip()]
    found += [(m.start(), f"component:{m.group(1)}") for m in _COMPONENT.finditer(text)]
    line = line_of(text)
    # 稳定排序：同一行里仍是调用、open-type、组件的顺序；同一行重复只记一次。
    return list(dict.fromkeys(sorted(((line(pos), name) for pos, name in found), key=lambda x: x[0])))


def _strings(value) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def collect(target: Path, mp_root: Path, data_types: dict[str, dict]) -> MiniProgramFacts:
    target, mp_root = Path(target), Path(mp_root)
    facts = MiniProgramFacts(mp_root, app_json=rel(mp_root / "app.json", target))
    for p in iter_files(mp_root, (".js", ".ts", ".wxml")):
        r = rel(p, target)
        text = strip_comments(read_text(p), "xml" if r.lower().endswith(".wxml") else "c")
        facts.files[r] = lines = text.split("\n")
        for i, name in _names(text):
            facts.calls.setdefault(name, []).append(Evidence(r, i, lines[i - 1].strip()))
    facts.privacy_handled = any(m in facts.calls for m in _PRIVACY_MARKERS)
    for tid, t in data_types.items():
        evs = sorted((ev for api in t.get("mp_apis", []) for ev in facts.calls.get(api, [])),
                     key=lambda e: (e.file, e.line))
        if evs:
            facts.api_calls[tid] = evs

    error = None
    try:
        text = read_text(mp_root / "app.json")
        data = json.loads(text)
    except json.JSONDecodeError as e:
        error = Evidence(facts.app_json, e.lineno, f"app.json 无法解析：{e.msg}")
    except (OSError, ValueError, RecursionError):  # 读不到、超长整数、嵌套过深
        error = Evidence(facts.app_json, 0, "app.json 无法解析")
    else:
        if not isinstance(data, dict):
            error = Evidence(facts.app_json, 1, "app.json 无法解析：顶层必须是 JSON 对象")
    if error:
        facts.parse_errors.append(error)
        facts.app_json_ok = False
        return facts
    lines = text.split("\n")
    facts.app_json_lines = {k: next((i for i, line in enumerate(lines, 1) if f'"{k}"' in line), 1) for k in _APP_KEYS}
    pages = data.get("pages")
    if not (isinstance(pages, list) and pages and all(isinstance(p, str) and p for p in pages)):
        # 没有页面就无法编译上传，按 SCAN-001 报红；其余字段照常检查。
        facts.parse_errors.append(Evidence(facts.app_json, facts.app_json_lines["pages"], PAGES_INVALID))
    facts.required_private_infos = _strings(data.get("requiredPrivateInfos"))
    facts.background_modes = _strings(data.get("requiredBackgroundModes"))
    facts.permission = data["permission"] if isinstance(data.get("permission"), dict) else {}
    return facts
