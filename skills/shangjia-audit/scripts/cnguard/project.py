"""工程识别、文件遍历、文本读取与去注释。"""
from __future__ import annotations

import bisect
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import UsageError

SKIP_DIRS = frozenset({"build", ".gradle", ".git", "node_modules", "miniprogram_npm", ".idea"})

# 字符串字面量和注释放进同一个正则，字符串原样保留，注释才会被替换。
# ponytail: Kotlin 原始字符串 """、模板里嵌套引号（"${f("//")}"）和 JS 正则字面量里的 // 可能误判，需要时再写词法器。
_C_RE = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|(//[^\n]*|/\*.*?\*/)',
    re.DOTALL,
)
_XML_RE = re.compile(r"(<!--.*?-->)", re.DOTALL)


@dataclass(frozen=True)
class Evidence:
    file: str
    line: int
    text: str
    note: str = ""


@dataclass(frozen=True)
class Project:
    root: Path
    android: bool
    mp_root: Path | None

    @property
    def types(self) -> list[str]:
        return [t for t, on in (("android", self.android), ("miniprogram", self.mp_root is not None)) if on]


def read_text(path: Path) -> str:
    """UTF-16 BOM → UTF-8（含 BOM）→ GB18030 → UTF-8 replace；换行统一成 \\n。"""
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        for enc in ("utf-8-sig", "gb18030"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                pass
        else:
            text = data.decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _blank(m: re.Match) -> str:
    # 只替换注释（第 1 组），非换行字符换成空格，行号和列号都不变。
    return re.sub(r"[^\n]", " ", m.group(1)) if m.group(1) else m.group(0)


def strip_comments(text: str, style: str) -> str:
    """style 为 "c"（Java/Kotlin/JS/TS）或 "xml"。"""
    return (_C_RE if style == "c" else _XML_RE).sub(_blank, text)


def line_of(text: str) -> Callable[[int], int]:
    """返回「下标 → 行号（从 1 开始）」的函数；同一文本查多次时不必每次从头数换行。"""
    starts = [m.end() for m in re.finditer("\n", text)]
    return lambda pos: bisect.bisect_right(starts, pos) + 1


def rel(path: Path, root: Path) -> str:
    return Path(path).relative_to(root).as_posix()


def iter_files(root: Path, suffixes: tuple[str, ...] = ()) -> list[Path]:
    """递归列出文件，跳过 root 下面的 SKIP_DIRS；后缀不区分大小写，为空时返回全部。"""
    wanted = tuple(s.lower() for s in suffixes)
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        found += [Path(dirpath, f) for f in filenames if not wanted or f.lower().endswith(wanted)]
    return sorted(found, key=lambda p: rel(p, root))


def _load_json(path: Path):
    """读不到或解析失败时返回 None，不抛异常。"""
    try:
        return json.loads(read_text(path))
    except (OSError, ValueError, RecursionError):
        return None


def _mp_root(root: Path) -> Path | None:
    config = root / "project.config.json"
    conf = _load_json(config) if config.is_file() else None
    sub = conf.get("miniprogramRoot") if isinstance(conf, dict) else None
    # 微信要求相对路径；带盘符或根的值不可信，证据路径也无法相对目标目录。
    base = root / sub if isinstance(sub, str) and sub.strip() and not Path(sub).anchor else root
    if not base.resolve().is_relative_to(root.resolve()):
        raise UsageError(f"project.config.json 的 miniprogramRoot 指向扫描目录之外：{sub}")
    app = base / "app.json"
    if not app.is_file():
        return None
    if config.is_file() or _has_pages(app) or iter_files(base, (".wxml",)):
        return base
    return None


def _has_pages(app: Path) -> bool:
    """app.json 有 pages 键（值有问题由扫描报出）；无法解析时看原文，好让扫描用 SCAN-001 报出解析错误。"""
    data = _load_json(app)
    if data is not None:
        return isinstance(data, dict) and "pages" in data
    try:
        return re.search(r'"pages"\s*:', read_text(app)) is not None
    except OSError:
        return False


def detect(root: Path) -> Project:
    root = Path(root)
    if not root.exists():
        raise UsageError(f"路径不存在：{root}")
    if not root.is_dir():
        raise UsageError(f"路径不是目录：{root}")
    android = any(p.name == "AndroidManifest.xml" for p in iter_files(root, (".xml",)))
    mp_root = _mp_root(root)
    if not android and mp_root is None:
        raise UsageError("未识别到 Android 工程或微信小程序")
    return Project(root, android, mp_root)
