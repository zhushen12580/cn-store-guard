"""读取 --policy 隐私政策文件，规范化成用于关键词比对的文本。"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from . import UsageError
from .project import read_text

POLICY_SUFFIXES = (".txt", ".md", ".html", ".htm")
# 块级元素和换行前后补换行，免得「<p>位</p><p>置</p>」拼成「位置」；行内标签不补。
_BLOCKS = frozenset("address article aside blockquote br caption dd div dl dt figcaption figure footer form h1 h2 h3 "
                    "h4 h5 h6 header hr li main nav ol p pre section table tbody td tfoot th thead title tr ul".split())


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        self._skip += tag in ("script", "style")
        if tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """去标签、解码实体，<script>/<style> 里的内容不要。"""
    p = _Text()
    # 3.11 的 _markupbase 遇到不认识的 <![（如 <![ if …]>）会抛 AssertionError；按普通文本处理。
    p.feed(html.replace("<![", "&lt;!["))
    p.close()
    # 行内标签之间不加分隔符：中文政策常把关键词拆进 <strong> 等行内标签，「<b>位</b>置信息」要能拼回「位置信息」。
    return "".join(p.parts)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def load_policy(paths: list[Path]) -> str:
    """逐个校验并读取，HTML 先去标签，规范化后用换行拼接。"""
    texts = []
    for p in map(Path, paths):
        if not p.is_file():
            raise UsageError(f"隐私政策文件不存在：{p}")
        if p.suffix.lower() not in POLICY_SUFFIXES:
            raise UsageError(f"不支持的隐私政策格式：{p}（请另存为 .txt、.md 或 .html）")
        try:
            text = read_text(p)
        except OSError:
            raise UsageError(f"隐私政策文件无法读取：{p}") from None
        texts.append(normalize(html_to_text(text) if p.suffix.lower() in (".html", ".htm") else text))
    return "\n".join(texts)


def mentions(policy: str, keywords: list[str]) -> bool:
    return any(k.lower() in policy for k in keywords)
