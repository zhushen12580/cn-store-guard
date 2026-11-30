from helpers import by_id, run_scan, scan_json

INDEX_JS = "Page({ onLoad() { wx.getLocation({ type: 'gcj02' }) } })"


def make_mp(root, app):
    (root / "pages/index").mkdir(parents=True, exist_ok=True)
    (root / "app.json").write_text(app, "utf-8")
    (root / "pages/index/index.js").write_text(INDEX_JS, "utf-8")
    return root


def test_independent_mp_story_4b(tmp_path):
    mp = make_mp(tmp_path / "mp", '{"pages":["pages/index/index"]}')
    code, rep = scan_json(mp)
    f = by_id(rep, "MP-001")
    assert code == 1 and rep["project_types"] == ["miniprogram"]
    assert f["status"] == "red" and [(e["file"], e["line"]) for e in f["evidence"]] == [("pages/index/index.js", 1)]
    text = run_scan(mp).stdout
    target = next(line for line in text.splitlines() if line.startswith("目标："))
    assert "微信小程序" in target and "适用 微信" in target and "[红] MP-001" in text

    make_mp(mp, '{"pages":["pages/index/index"],"requiredPrivateInfos":["getLocation"]}')
    code, rep = scan_json(mp)
    assert code == 0 and by_id(rep, "MP-001")["status"] == "green"

    make_mp(mp, '{"pages":["pages/index/index"],"requiredPrivateInfos":["getLocation","getFuzzyLocation"]}')
    code, rep = scan_json(mp)
    f = by_id(rep, "MP-002")
    assert code == 1 and f["status"] == "red" and f["evidence"][0]["file"] == "app.json"


def test_broken_app_json(tmp_path):
    mp = make_mp(tmp_path / "mp", '{\n  "pages": ["pages/index/index"]\n')
    (mp / "project.config.json").write_text("{}", "utf-8")
    code, rep = scan_json(mp)
    scan = by_id(rep, "SCAN-001")
    assert code == 1 and scan["status"] == "red"
    assert scan["evidence"][0]["file"] == "app.json" and scan["evidence"][0]["line"] > 0
    for rid in ("MP-001", "MP-002", "MP-003", "MP-004"):
        f = by_id(rep, rid)
        assert f["status"] == "manual" and f["message"] == "app.json 解析失败", rid
    r = run_scan(mp)
    assert r.returncode == 1 and "Traceback" not in r.stderr and "[红] SCAN-001" in r.stdout
