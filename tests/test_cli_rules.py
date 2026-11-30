import copy
import json

from helpers import ROOT, by_id, run_scan, scan_json

DEFAULT_RULES = ROOT / "skills/shangjia-audit/data/rejection-patterns.json"


def default_doc():
    return json.loads(DEFAULT_RULES.read_text("utf-8"))


def write(tmp_path, doc, name="my-rules.json"):
    f = tmp_path / name
    f.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    return f


def test_unknown_check_exit_2(tmp_path):
    doc = default_doc()
    x = copy.deepcopy(next(r for r in doc["rules"] if r["id"] == "AND-002"))
    x.update(id="X-001", check="no_such_check")
    doc["rules"].append(x)
    r = run_scan("examples/android-demo", "--rules", write(tmp_path, doc))
    assert r.returncode == 2
    assert "规则 X-001：未知的检查类型 no_such_check" in r.stderr
    assert "Traceback" not in r.stderr and r.stdout == ""


def test_rules_file_missing(tmp_path):
    r = run_scan("examples/android-demo", "--rules", tmp_path / "nope.json")
    assert r.returncode == 2 and "规则文件不存在：" in r.stderr and "Traceback" not in r.stderr


def test_rules_file_bad_json(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text('{"schema_version": 1,\n "rules": [\n', "utf-8")
    r = run_scan("examples/android-demo", "--rules", f)
    assert r.returncode == 2 and "Traceback" not in r.stderr
    assert "规则文件无法解析：" in r.stderr and "第 " in r.stderr


def test_rules_replace_default(tmp_path):
    doc = default_doc()
    doc["rules"] = [r for r in doc["rules"] if r["id"] != "AND-001"]
    code, report = scan_json("examples/android-demo", "--rules", write(tmp_path, doc, "我的 规则.json"))
    assert code == 1
    assert "AND-001" not in {f["id"] for f in report["findings"]}
    assert by_id(report, "AND-002")["status"] == "red"


def test_lone_surrogate_in_rules_written_to_file(tmp_path):
    doc = default_doc()
    doc["rules"][0]["title"] = "坏字符"
    f = tmp_path / "r.json"
    f.write_text(json.dumps(doc, ensure_ascii=False).replace("坏字符", "\\ud800"), "utf-8")
    r = run_scan("examples/android-demo", "--rules", f, "-o", tmp_path / "out.txt")
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert "AND-001" in (tmp_path / "out.txt").read_text("utf-8")


def test_help_mentions_rules():
    assert "用指定的规则文件整体替换默认规则" in run_scan("-h").stdout


def test_custom_rule_cannot_reuse_builtin_scan001(tmp_path):
    doc = default_doc()
    x = copy.deepcopy(next(r for r in doc["rules"] if r["id"] == "AND-002"))
    x.update(id="SCAN-001")
    doc["rules"].append(x)
    r = run_scan("examples/android-demo", "--rules", write(tmp_path, doc))
    assert r.returncode == 2 and r.stdout == "" and "Traceback" not in r.stderr
    assert "规则 SCAN-001：ID SCAN-001 为内置规则保留" in r.stderr
