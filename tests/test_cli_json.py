import json, re
from helpers import run_scan, scan_json, by_id

TOP_KEYS = {"schema_version", "tool", "version", "target", "project_types", "policy_files",
            "summary", "findings", "inventory"}


def test_json_to_file(tmp_path):
    out = tmp_path / "out.json"
    r = run_scan("examples/android-demo", "--format", "json", "-o", out)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert r.stdout.strip().splitlines() == [f"已写入 {out}"]
    raw = out.read_bytes().decode("utf-8")
    assert "\\u" not in raw and "同意隐私政策" in raw
    doc = json.loads(raw)
    assert TOP_KEYS <= set(doc) and set(doc["summary"]) == {"red", "yellow", "green", "manual"}
    assert doc["project_types"] == ["android"] and doc["policy_files"] == [] and "android" in doc["inventory"]
    files = [e["file"] for f in doc["findings"] for e in f["evidence"]]
    assert files and all("\\" not in p and not p.startswith("/") and not re.match(r"^[A-Za-z]:", p) for p in files)


def test_json_stdout():
    code, rep = scan_json("examples/android-demo")
    assert code == 1
    f = by_id(rep, "AND-002")
    assert f["status"] == "red"
    assert any(e["text"] == "JPushInterface.init(this)" and e["note"] == "经 initPush() 调用" for e in f["evidence"])
    assert by_id(rep, "GEN-001")["status"] == "manual"


def test_text_to_file(tmp_path):
    out = tmp_path / "t.txt"
    r = run_scan("examples/android-demo", "-o", out)
    assert r.returncode == 1 and r.stdout.strip().splitlines() == [f"已写入 {out}"]
    text = out.read_text("utf-8")
    assert "[红] AND-002" in text and "\x1b[" not in text and "不构成法律意见" in text


def test_output_dir_missing(tmp_path):
    out = tmp_path / "nope" / "o.json"
    r = run_scan("examples/android-demo", "--format", "json", "-o", out)
    assert r.returncode == 2 and "无法写入输出文件：" in r.stderr and "Traceback" not in r.stderr
    assert not out.exists()


def test_bad_format_exit_2():
    r = run_scan("examples/android-demo", "--format", "xml")
    assert r.returncode == 2 and "Traceback" not in r.stderr
