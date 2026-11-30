"""加载 data/ 下的规则库、SDK 目录和信息类型表。"""
from __future__ import annotations

import json
from pathlib import Path

from . import UsageError
from .project import read_text

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_json(path: Path, what: str) -> dict:
    path = Path(path)
    if not path.is_file():
        raise UsageError(f"{what}不存在：{path}")
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as e:
        raise UsageError(f"{what}无法解析：{path} 第 {e.lineno} 行：{e.msg}") from None


def load_rules(path: Path | None = None, data_types: dict | None = None) -> dict:
    """{"schema_version","sources","rules"}；校验由任务 6 加上。"""
    return load_json(path or DATA_DIR / "rejection-patterns.json", "规则文件")


def load_catalog() -> dict[str, dict]:
    return {s["id"]: s for s in load_json(DATA_DIR / "sdk-catalog.json", "SDK 目录")["sdks"]}


def load_data_types() -> dict[str, dict]:
    return {t["id"]: t for t in load_json(DATA_DIR / "data-types.json", "信息类型表")["types"]}
