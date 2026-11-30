import json
from pathlib import Path
from cnguard.android import AndroidFacts
from cnguard.checks import Finding
from cnguard.project import Evidence
from cnguard.report import Report, build_inventory, render_json
from cnguard.rules import load_catalog

RULE = {"id": "AND-002", "title": "同意隐私政策前初始化第三方 SDK", "platform": "android", "severity": "red",
        "category": "consent", "stores": ["huawei"], "fix": "同意后再初始化",
        "references": [{"source": "miit-164"}, {"source": "tc260-sdk"}]}
SOURCES = {"miit-164": {"title": "专项整治通知", "doc_no": "工信部信管函〔2020〕164号"},
           "tc260-sdk": {"title": "SDK 安全指引", "doc_no": ""}}
EV = Evidence("app/DemoApp.kt", 25, "JPushInterface.init(this)", "经 initPush() 调用")


def test_render_json_shape():
    report = Report("examples/android-demo", ["android"], [], [Finding(RULE, "red", (EV,), "")], SOURCES, {})
    out = render_json(report)
    assert "同意隐私政策前" in out and "\\u" not in out
    doc = json.loads(out)
    assert list(doc) == ["schema_version", "tool", "version", "target", "project_types", "policy_files",
                         "summary", "findings", "inventory"]
    assert (doc["schema_version"], doc["tool"], doc["version"]) == (1, "cn-store-guard", "0.1.0")
    assert doc["summary"] == {"red": 1, "yellow": 0, "green": 0, "manual": 0}
    f = doc["findings"][0]
    assert f["status"] == "red" and f["severity"] == "red" and f["stores"] == ["huawei"] and f["fix"] == "同意后再初始化"
    assert f["evidence"] == [{"file": "app/DemoApp.kt", "line": 25, "text": "JPushInterface.init(this)",
                              "note": "经 initPush() 调用"}]
    assert f["references"] == [
        {"source": "miit-164", "title": "专项整治通知", "doc_no": "工信部信管函〔2020〕164号", "clause": ""},
        {"source": "tc260-sdk", "title": "SDK 安全指引", "doc_no": "", "clause": ""}]


def test_render_json_keeps_long_evidence():
    long = Evidence("a.kt", 1, "x" * 200)
    doc = json.loads(render_json(Report("t", ["android"], [], [Finding(RULE, "red", (long,), "")], SOURCES, {})))
    assert doc["findings"][0]["evidence"][0]["text"] == "x" * 200


def test_build_inventory():
    gradle = Evidence("app/build.gradle", 1, "implementation 'cn.jiguang.sdk:jpush:5.4.0'")
    perm = Evidence("app/src/main/AndroidManifest.xml", 3, "android.permission.CAMERA")
    facts = AndroidFacts(Path("."), sdks={"jpush": [gradle]}, permissions={"android.permission.CAMERA": [perm]})
    inv = build_inventory(facts, None, load_catalog())
    assert inv == {"android": {
        "sdks": [{"id": "jpush", "name": "极光推送", "vendor": "极光",
                  "evidence": [{"file": "app/build.gradle", "line": 1, "text": gradle.text, "note": ""}]}],
        "permissions": [{"name": "android.permission.CAMERA",
                         "evidence": [{"file": perm.file, "line": 3, "text": perm.text, "note": ""}]}]}}
    assert build_inventory(None, None, load_catalog()) == {}
