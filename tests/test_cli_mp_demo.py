import shutil

from helpers import ROOT, by_id, ev_texts, line_of, run_scan, scan_json

DEMO = ROOT / "examples" / "miniprogram-demo"


def test_mp_demo_story_4a():
    code, rep = scan_json("examples/miniprogram-demo", "--policy", "examples/miniprogram-demo/privacy-guide.txt")
    assert rep["project_types"] == ["miniprogram"]
    mp1 = by_id(rep, "MP-001")
    line = line_of(DEMO / "pages/index/index.js", "wx.getLocation")
    assert mp1["status"] == "red" and ("pages/index/index.js", line) in [(e["file"], e["line"]) for e in mp1["evidence"]]
    mp6 = by_id(rep, "MP-006")
    assert mp6["status"] == "red" and set(ev_texts(mp6)) == {"剪贴板", "相册/相机"}
    for rid in ("MP-004", "MP-005", "MP-007"):
        assert by_id(rep, rid)["status"] == "yellow", rid
    for rid in ("MP-002", "MP-003", "MP-008"):
        assert by_id(rep, rid)["status"] == "green", rid
    assert code == 1


def test_mp_demo_broken_copy(tmp_path):
    mp = tmp_path / "mp-broken"
    shutil.copytree(DEMO, mp)
    text = (mp / "app.json").read_text("utf-8").rstrip()
    assert text.endswith("}")
    (mp / "app.json").write_text(text[:-1], "utf-8")
    code, rep = scan_json(mp)
    scan = by_id(rep, "SCAN-001")
    assert code == 1 and scan["status"] == "red"
    ev = scan["evidence"][0]
    assert ev["file"] == "app.json" and ev["line"] > 0 and ev["text"].startswith("app.json 无法解析")
    for rid in ("MP-001", "MP-002", "MP-003", "MP-004"):
        f = by_id(rep, rid)
        assert f["status"] == "manual" and f["message"] == "app.json 解析失败", rid
    r = run_scan(mp)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert f"app.json:{ev['line']}" in r.stdout and "[人工核查] MP-001" in r.stdout


def test_mp_clean():
    code, rep = scan_json("tests/fixtures/miniprogram-clean")
    assert code == 0 and rep["summary"]["red"] == 0 and rep["summary"]["yellow"] == 0
    assert by_id(rep, "MP-005")["status"] == "green"


def test_mp_inventory():
    _, rep = scan_json("examples/miniprogram-demo")
    apis = rep["inventory"]["miniprogram"]["apis"]
    assert {"getLocation", "getClipboardData", "chooseMedia"} <= {a["name"] for a in apis}
    assert all(a["evidence"] for a in apis)
    assert rep["inventory"]["miniprogram"]["required_private_infos"] == []
