import copy
import json
import shutil

import pytest

from helpers import ROOT, by_id, line_of, scan_json

DEMO = ROOT / "examples/android-demo"
SRC = "app/src/main/java/com/example/demo"


def test_demo_sensitive_api_rules():
    code, rep = scan_json("examples/android-demo")
    assert code == 1
    f = by_id(rep, "AND-004")
    assert f["status"] == "yellow"
    assert [(e["file"], e["line"]) for e in f["evidence"]] == [(f"{SRC}/DemoApp.kt", line_of(DEMO / SRC / "DemoApp.kt", "ANDROID_ID"))]
    for rid, needle in (("AND-006", "getInstalledPackages"), ("AND-007", "primaryClip")):
        f = by_id(rep, rid)
        assert f["status"] == "yellow", rid
        assert [(e["file"], e["line"]) for e in f["evidence"]] == [(f"{SRC}/MainActivity.kt", line_of(DEMO / SRC / "MainActivity.kt", needle))]
    for rid in ("AND-003", "AND-005", "AND-008", "AND-009", "AND-023"):
        assert by_id(rep, rid)["status"] == "green", rid


def test_android_clean_is_clean():
    code, rep = scan_json("tests/fixtures/android-clean")
    assert code == 0
    assert rep["summary"]["red"] == 0 and rep["summary"]["yellow"] == 0, [
        (f["id"], f["status"]) for f in rep["findings"] if f["status"] in ("red", "yellow")]


def test_and023_when_no_privacy_text(tmp_path):
    shutil.copytree(DEMO, tmp_path / "demo")
    strings = tmp_path / "demo/app/src/main/res/values/strings.xml"
    strings.write_text('<resources><string name="a">x</string></resources>\n', "utf-8")
    f = by_id(scan_json(tmp_path / "demo")[1], "AND-023")
    assert f["status"] == "yellow" and f["evidence"] == [] and f["message"].startswith("未在源码和资源文件中找到：隐私政策、")
    for wording in ("《隐私权政策》", "《个人信息保护政策》"):
        strings.write_text(f'<resources><string name="a">{wording}</string></resources>\n', "utf-8")
        assert by_id(scan_json(tmp_path / "demo")[1], "AND-023")["status"] == "green", wording


def test_custom_rule_from_file(tmp_path):
    doc = json.loads((ROOT / "skills/shangjia-audit/data/rejection-patterns.json").read_text("utf-8"))
    x = copy.deepcopy(next(r for r in doc["rules"] if r["id"] == "AND-004"))
    x.update(id="X-001", check="source_pattern", severity="yellow",
             params={"patterns": ["setWebContentsDebuggingEnabled\\(true\\)"], "extensions": [".java", ".kt"]})
    doc["rules"].append(x)
    rules = tmp_path / "my-rules.json"
    rules.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    demo2 = tmp_path / "demo2"
    shutil.copytree(DEMO, demo2)
    kt = demo2 / SRC / "MainActivity.kt"
    text = kt.read_text("utf-8")
    kt.write_text(text + "webView.setWebContentsDebuggingEnabled(true)\n", "utf-8")
    code, rep = scan_json(demo2, "--rules", rules)
    f = by_id(rep, "X-001")
    assert f["status"] == "yellow"
    assert [(e["file"], e["line"]) for e in f["evidence"]] == [(f"{SRC}/MainActivity.kt", text.count("\n") + 1)]


CALL = "web.setWebContentsDebuggingEnabled(true)"


def scan_x001(tmp_path, pattern):
    """android-clean 加上 A.kt（首行为空、第 2 行是缩进的调用）和空文件 E.kt，追加 source_pattern 规则 X-001 后扫描。"""
    doc = json.loads((ROOT / "skills/shangjia-audit/data/rejection-patterns.json").read_text("utf-8"))
    x = copy.deepcopy(next(r for r in doc["rules"] if r["id"] == "AND-004"))
    x.update(id="X-001", check="source_pattern", severity="yellow", params={"patterns": [pattern], "extensions": [".kt"]})
    doc["rules"].append(x)
    rules = tmp_path / "anchor-rules.json"
    rules.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    proj = tmp_path / "anchors"
    shutil.copytree(ROOT / "tests/fixtures/android-clean", proj)
    (proj / "app/src/main/java/A.kt").write_text("\n  " + CALL + "\n", "utf-8")
    (proj / "app/src/main/java/E.kt").write_text("", "utf-8")
    code, rep = scan_json(proj, "--rules", rules)
    f = by_id(rep, "X-001")
    return code, f["status"], [(e["file"], e["line"], e["text"]) for e in f["evidence"]]


@pytest.mark.parametrize("pattern", [r"\A[ \t]*web\.setWebContentsDebuggingEnabled\(true\)\Z",
                                     r"^\s*web\.setWebContentsDebuggingEnabled\(true\)"],
                         ids=["absolute-anchors", "leading-whitespace"])
def test_custom_rule_anchors_stay_per_line(tmp_path, pattern):
    # 定向复查 536e755（\A、\Z）和 ed04b1c（开头的 \s*）的场景：已有自定义规则按行锚定，证据指向第 2 行。
    assert scan_x001(tmp_path, pattern) == (0, "yellow", [("app/src/main/java/A.kt", 2, CALL)])


def test_custom_rule_matching_empty_string_skips_empty_files(tmp_path):
    code, status, evs = scan_x001(tmp_path, "^")
    assert (code, status) == (0, "yellow")
    assert ("app/src/main/java/A.kt", 2, CALL) in evs
    assert not any(f.endswith("E.kt") for f, _, _ in evs)
