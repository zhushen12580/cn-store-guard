from helpers import by_id, run_scan, scan_json

BROKEN = "tests/fixtures/android-broken-manifest"


def test_broken_manifest_json():
    code, doc = scan_json(BROKEN)
    assert code == 1
    scan = by_id(doc, "SCAN-001")
    assert doc["findings"][0] is scan and scan["status"] == "red" and scan["references"] == []
    assert [(e["file"], e["line"] > 0) for e in scan["evidence"]] == [("app/src/main/AndroidManifest.xml", True)]
    for rid in ("AND-001", "AND-002", "AND-010"):
        assert (by_id(doc, rid)["status"], by_id(doc, rid)["message"]) == ("manual", "AndroidManifest.xml 解析失败")


def test_broken_manifest_text():
    r = run_scan(BROKEN)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert "[红] SCAN-001" in r.stdout and "AndroidManifest.xml 无法解析" in r.stdout
    assert "依据：内置规则（文件无法解析时无法构建或上传）" in r.stdout


def test_demo_permission_rules():
    code, doc = scan_json("examples/android-demo")
    assert [by_id(doc, rid)["status"] for rid in ("AND-010", "AND-011", "AND-012")] == ["yellow", "yellow", "green"]
    assert by_id(doc, "AND-011")["evidence"][0]["file"] == "app/src/main/AndroidManifest.xml"
    perms = [p["name"] for p in doc["inventory"]["android"]["permissions"]]
    assert "android.permission.CAMERA" in perms and "android.permission.INTERNET" in perms
