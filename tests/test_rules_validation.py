import copy
import json

import pytest

from cnguard import UsageError, rules
from cnguard.checks import CHECK_PLATFORMS, CHECKS, PARAM_ENUMS, REQUIRED_PARAMS
from cnguard.rules import load_catalog, load_data_types, load_json, load_rules, validate_rules

DATA_TYPES = {"android_id": {"id": "android_id", "android_apis": [r"\bANDROID_ID\b"]}}
RULE = {"id": "T-001", "title": "测试规则", "platform": "common", "stores": ["huawei"], "category": "test",
        "severity": "yellow", "check": "manual", "params": {}, "detection": "人工确认", "fix": "照做",
        "references": [{"source": "s1"}]}


def minimal():
    return {"schema_version": 1, "sources": {"s1": {"title": "测试依据"}}, "rules": [copy.deepcopy(RULE)]}


def rule(**kw):
    return lambda d: d["rules"][0].update(kw)


def drop(field):
    return lambda d: d["rules"][0].pop(field)


CASES = [
    ("schema", lambda d: d.update(schema_version=2), "规则文件格式错误："),
    ("no-sources", lambda d: d.pop("sources"), "规则文件格式错误："),
    ("no-rules", lambda d: d.pop("rules"), "规则文件格式错误："),
    ("rule-not-object", lambda d: d["rules"].append("x"), "规则文件格式错误："),
    ("source-title", lambda d: d["sources"]["s1"].pop("title"), "依据 s1：缺少 title"),
    ("source-doc-no", lambda d: d["sources"]["s1"].update(doc_no=164), "依据 s1：doc_no 必须是字符串"),
    ("missing-field", drop("fix"), "规则 T-001：缺少字段 fix"),
    ("missing-id", drop("id"), "规则 #1：缺少字段 id"),
    ("duplicate", lambda d: d["rules"].append(copy.deepcopy(RULE)), "规则 T-001：ID 重复"),
    ("reserved-id", rule(id="SCAN-001"), "规则 SCAN-001：ID SCAN-001 为内置规则保留"),
    ("platform", rule(platform="ios"), "规则 T-001：字段 platform 的值 ios 不合法"),
    ("severity", rule(severity="green"), "规则 T-001：字段 severity 的值 green 不合法"),
    ("stores", rule(stores=["huawei", "apple"]), "规则 T-001：字段 stores 的值 apple 不合法"),
    ("params-type", rule(params=[]), "规则 T-001：字段 params 的值 [] 不合法"),
    ("unknown-check", rule(check="no_such_check"), "规则 T-001：未知的检查类型 no_such_check"),
    ("check-platform", rule(check="pre_consent", params={"target": "sdk_init"}),
     "规则 T-001：检查 pre_consent 不能用于 common 平台"),
    ("missing-param", rule(platform="android", check="pre_consent"), "规则 T-001：检查 pre_consent 缺少参数 target"),
    ("param-enum", rule(platform="android", check="pre_consent", params={"target": "foo"}),
     "规则 T-001：参数 target 的值 foo 不合法"),
    ("data-type", rule(params={"data_type": "nope"}), "规则 T-001：参数 data_type 的值 nope 不合法"),
    ("refs-empty", rule(references=[]), "规则 T-001：references 至少需要一条"),
    ("refs-source", rule(references=[{"source": "nope"}]), "规则 T-001：依据 nope 不在 sources 中"),
    ("refs-not-object", rule(references=["s1"]), "规则 T-001：字段 references 的值 s1 不合法"),
    ("regex", rule(params={"patterns": ["ok", "("]}), "规则 T-001：正则无法编译：("),
    ("regex-overflow", rule(params={"patterns": ["a{4294967296}"]}), "规则 T-001：正则无法编译：a{4294967296}"),
    ("patterns-type", rule(params={"patterns": "abc"}), "规则 T-001：参数 patterns 的值 abc 不合法"),
    ("permissions-type", rule(platform="android", check="manifest_permission", params={"permissions": "CAMERA"}),
     "规则 T-001：参数 permissions 的值 CAMERA 不合法"),
    ("permissions-short-name", rule(platform="android", check="manifest_permission", params={"permissions": ["CAMERA"]}),
     "规则 T-001：参数 permissions 的值 ['CAMERA'] 不合法"),
    ("permissions-empty", rule(platform="android", check="manifest_permission", params={"permissions": []}),
     "规则 T-001：参数 permissions 的值 [] 不合法"),
    ("manifest-permission-platform", rule(check="manifest_permission", params={"permissions": []}),
     "规则 T-001：检查 manifest_permission 不能用于 common 平台"),
    ("patterns-empty", rule(platform="android", check="text_absent", params={"patterns": []}),
     "规则 T-001：参数 patterns 的值 [] 不合法"),
    ("extensions-type", rule(platform="android", check="source_pattern", params={"patterns": ["a"], "extensions": ".kt"}),
     "规则 T-001：参数 extensions 的值 .kt 不合法"),
    ("extensions-item", rule(platform="android", check="source_pattern", params={"patterns": ["a"], "extensions": [1]}),
     "规则 T-001：参数 extensions 的值 [1] 不合法"),
    ("regex-flags", rule(params={"patterns": ["(?a)(?u)x"]}), "规则 T-001：正则无法编译：(?a)(?u)x"),
    ("extensions-unscanned", rule(platform="android", check="source_pattern", params={"patterns": ["a"], "extensions": [".KT", ".gradle"]}),
     "规则 T-001：参数 extensions 的值 .gradle 不合法（android 只扫描 .java、.kt、.xml）"),
    ("source-pattern-common",rule(check="source_pattern", params={"patterns": ["a"], "extensions": [".kt"]}),
     "规则 T-001：检查 source_pattern 不能用于 common 平台"),
]


def test_minimal_doc_valid():
    validate_rules(minimal(), DATA_TYPES)


@pytest.mark.parametrize("mutate,message", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_invalid_rules(mutate, message):
    doc = minimal()
    mutate(doc)
    with pytest.raises(UsageError) as exc:
        validate_rules(doc, DATA_TYPES)
    assert str(exc.value).startswith(message) if message.endswith("：") else str(exc.value) == message


def test_top_level_not_object():
    with pytest.raises(UsageError, match="^规则文件格式错误："):
        validate_rules([], DATA_TYPES)


def test_check_tables_registered_together():
    assert CHECKS.keys() == REQUIRED_PARAMS.keys() == CHECK_PLATFORMS.keys() and PARAM_ENUMS.keys() <= CHECKS.keys()


@pytest.mark.parametrize("text", ['{"x": ' + "1" * 5000 + "}", "[" * 100000 + "]" * 100000], ids=["bigint", "deep"])
def test_load_json_unparseable_without_line(tmp_path, text):
    f = tmp_path / "r.json"
    f.write_text(text, "utf-8")
    with pytest.raises(UsageError, match="^规则文件无法解析："):
        load_json(f, "规则文件")


def test_default_rules_valid():
    doc = load_rules(None, load_data_types())
    assert {"AND-001", "AND-002"} <= {r["id"] for r in doc["rules"]}


def test_load_rules_validates_custom_file(tmp_path):
    doc = minimal()
    doc["rules"][0]["check"] = "no_such_check"
    f = tmp_path / "r.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    with pytest.raises(UsageError, match="未知的检查类型 no_such_check"):
        load_rules(f, DATA_TYPES)


def _data_dir(tmp_path, monkeypatch, name, doc):
    (tmp_path / name).write_text(json.dumps(doc), "utf-8")
    monkeypatch.setattr(rules, "DATA_DIR", tmp_path)


def test_catalog_bad_regex(tmp_path, monkeypatch):
    _data_dir(tmp_path, monkeypatch, "sdk-catalog.json",
              {"schema_version": 1, "sdks": [{"id": "x", "init_patterns": ["X\\.init\\("], "compliant_patterns": ["["]}]})
    with pytest.raises(UsageError) as exc:
        load_catalog()
    assert str(exc.value) == "SDK 目录无效：x 的正则无法编译：["


def test_data_types_bad_regex(tmp_path, monkeypatch):
    _data_dir(tmp_path, monkeypatch, "data-types.json",
              {"schema_version": 1, "types": [{"id": "mac", "android_apis": ["getMacAddress\\("]}]})
    assert "mac" in load_data_types()
    _data_dir(tmp_path, monkeypatch, "data-types.json",
              {"schema_version": 1, "types": [{"id": "mac", "android_apis": ["getMac("]}]})
    with pytest.raises(UsageError) as exc:
        load_data_types()
    assert str(exc.value) == "信息类型表无效：mac 的正则无法编译：getMac("


def test_load_json_unreadable(tmp_path, monkeypatch):
    f = tmp_path / "r.json"
    f.write_text("{}", "utf-8")

    def deny(path):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(rules, "read_text", deny)
    with pytest.raises(UsageError, match="^规则文件无法读取："):
        load_json(f, "规则文件")
