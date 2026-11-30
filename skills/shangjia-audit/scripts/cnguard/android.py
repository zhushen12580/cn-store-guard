"""Android 事实收集：源码、Manifest 入口与 onCreate 片段。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .project import Evidence, iter_files, read_text, rel, strip_comments

NS = "{http://schemas.android.com/apk/res/android}"
KEYWORDS = frozenset("return new else throw case if while for when switch catch class by record".split())
_STR_RE = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
# 方法名后的 `: 返回类型` 或 `throws …`，之后必须是 `{`（方法体）或 `=`（表达式体）。
_TAIL_RE = re.compile(r"\s*(?::[^{=;\n]*|throws\b[^{;]*)?\s*([{=])(?!=)")
_CALL_RE = re.compile(r"(\.\s*)?\b(\w+)\s*\(")  # 第 1 组非空表示 a.b() 形式
_WS = re.compile(r"\s*")
_TEST_DIR = re.compile(r"(?:^|/)src/(?:test|androidTest)(?:[A-Z]\w*)?/")
_XML_DECL = re.compile(r"\A\s*<\?xml.*?\?>", re.DOTALL)


@dataclass
class AndroidFacts:
    root: Path
    files: dict[str, list[str]] = field(default_factory=dict)
    permissions: dict[str, list[Evidence]] = field(default_factory=dict)
    sdks: dict[str, list[Evidence]] = field(default_factory=dict)
    api_calls: dict[str, list[Evidence]] = field(default_factory=dict)
    entry_snippets: list[list[Evidence]] = field(default_factory=list)
    parse_errors: list[Evidence] = field(default_factory=list)
    manifest_ok: bool = True


def _mask(text: str) -> str:
    """字符串字面量内容换成空格（长度不变），括号配对时不受 "{" 之类的干扰。"""
    return _STR_RE.sub(lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[-1], text)


def _close(s: str, i: int, open_: str, close: str) -> int:
    """s[i] 是 open_，返回与之配对的 close 下标；不配对时返回 len(s)。"""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == open_:
            depth += 1
        elif s[j] == close:
            depth -= 1
            if depth == 0:
                return j
    return len(s)


def extract_body(text: str, name: str) -> tuple[int, int] | None:
    """找到方法 name 的第一个声明，返回方法体（不含大括号）或表达式体的 (start, end)。"""
    # ponytail: 正则加括号配对，不是 AST；类型和方法名须在同一行，以免把 Kotlin 无分号的上一行当成返回类型。
    masked = _mask(text)
    # 前缀：返回类型或 fun（第 1 组）、泛型的 >、数组的 ]、Kotlin 扩展函数的 `fun 类型.`
    decl = re.compile(rf"(?:\b(\w+)|(?<!-)[>\]]|\bfun[ \t][^(\n=]*\.)[ \t]*\b{re.escape(name)}\s*\(")
    for m in decl.finditer(masked):
        if m.group(1) in KEYWORDS:
            continue
        tail = _TAIL_RE.match(masked, _close(masked, m.end() - 1, "(", ")") + 1)
        if not tail:
            continue
        start = tail.end(1)
        if tail.group(1) == "{":
            return start, _close(masked, start - 1, "{", "}")
        # 表达式体取到行尾；该行有 `{`（如 `= run {`）时取到配对的 `}`。
        start = _WS.match(masked, start).end()
        end = masked.find("\n", start)
        end = len(masked) if end < 0 else end
        brace = masked.find("{", start, end)
        return start, end if brace < 0 else min(len(masked), _close(masked, brace, "{", "}") + 1)
    return None


def _lines(text: str, span: tuple[int, int], file: str, note: str) -> list[Evidence]:
    s, e = span
    first = text.count("\n", 0, s) + 1
    return [Evidence(file, first + i, part.strip(), note)
            for i, part in enumerate(text[s:e].split("\n")) if part.strip()]


def _calls(text: str, span: tuple[int, int]) -> list[str]:
    """片段里直接调用的方法名（不含 a.b() 形式），按首次出现排序、去重。"""
    body = _mask(text)[span[0]:span[1]]
    names = [m.group(2) for m in _CALL_RE.finditer(body) if not m.group(1) and m.group(2) not in KEYWORDS]
    return list(dict.fromkeys(names))


def entry_snippet(text: str, rel_path: str, method: str = "onCreate") -> list[Evidence]:
    """method 的方法体各行，加上它直接调用的同文件方法（只展开一层）。"""
    span = extract_body(text, method)
    if span is None:
        return []
    out = _lines(text, span, rel_path, "")
    # ponytail: 每个被调方法都全文找一次声明，耗时约为 调用数×文件大小；真慢了再一次性建「方法名→声明」索引。
    for name in _calls(text, span):
        sub = extract_body(text, name) if name != method else None
        if sub:
            out += _lines(text, sub, rel_path, f"经 {name}() 调用")
    return out


def _entry_names(manifest: ET.Element) -> list[str]:
    """application 的类名，以及带 MAIN/LAUNCHER 的 activity（含 activity-alias 的目标）的简单类名。"""
    app = manifest.find("application")
    names = [app.get(NS + "name")] if app is not None else []
    for el in manifest.iter():
        if el.tag not in ("activity", "activity-alias"):
            continue
        for f in el.iter("intent-filter"):
            actions = {a.get(NS + "name") for a in f.iter("action")}
            cats = {c.get(NS + "name") for c in f.iter("category")}
            if "android.intent.action.MAIN" in actions and "android.intent.category.LAUNCHER" in cats:
                names.append(el.get(NS + "targetActivity") or el.get(NS + "name"))
    return [c for c in (n.rsplit(".", 1)[-1] for n in names if n) if c]


def _find_class(files: dict[str, list[str]], name: str) -> str | None:
    srcs = [r for r in files if r.endswith((".java", ".kt"))]
    by_name = next((r for r in srcs if Path(r).stem == name), None)
    if by_name:
        return by_name
    pat = re.compile(rf"\bclass\s+{re.escape(name)}\b")
    return next((r for r in srcs if pat.search("\n".join(files[r]))), None)


def collect(root: Path, catalog: dict[str, dict], data_types: dict[str, dict]) -> AndroidFacts:
    root = Path(root)
    files = {}
    for p in iter_files(root, (".java", ".kt", ".xml")):
        r = rel(p, root)
        if not _TEST_DIR.search(r):
            files[r] = strip_comments(read_text(p), "xml" if r.lower().endswith(".xml") else "c").split("\n")

    names, errors = [], []
    for r, lines in files.items():
        if r.rsplit("/", 1)[-1] != "AndroidManifest.xml":
            continue
        text = _XML_DECL.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), "\n".join(lines))
        try:
            names += _entry_names(ET.fromstring(text))
        except ET.ParseError as e:
            errors.append(Evidence(r, e.position[0], f"AndroidManifest.xml 无法解析：{e}"))

    snippets, seen = [], set()
    for name in names:
        r = _find_class(files, name)
        if r and r not in seen:
            seen.add(r)
            snippet = entry_snippet("\n".join(files[r]), r)
            if snippet:
                snippets.append(snippet)
    return AndroidFacts(root, files=files, entry_snippets=snippets, parse_errors=errors, manifest_ok=not errors)
