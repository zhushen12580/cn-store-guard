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


def test_empty_pages_is_recognized_and_reported(tmp_path):
    (tmp_path / "app.json").write_text('{"pages":[]}', "utf-8")
    code, doc = scan_json(tmp_path)
    assert code == 1 and doc["project_types"] == ["miniprogram"]
    scan = by_id(doc, "SCAN-001")
    assert scan["status"] == "red" and [(e["file"], e["line"]) for e in scan["evidence"]] == [("app.json", 1)]
    assert "pages" in scan["evidence"][0]["text"]
    assert by_id(doc, "MP-001")["status"] == "green"


def test_guide_paragraphs_do_not_join_into_keyword(tmp_path):
    mp = make_mp(tmp_path / "mp", '{"pages":["pages/index/index"],"requiredPrivateInfos":["getLocation"]}')
    (tmp_path / "guide.html").write_text("<p>位</p><p>置</p>", "utf-8")
    code, doc = scan_json(mp, "--policy", tmp_path / "guide.html")
    assert code == 1 and by_id(doc, "MP-006")["status"] == "red"
    (tmp_path / "guide.html").write_text("<p>我们收集<b>位</b>置信息</p>", "utf-8")
    code, doc = scan_json(mp, "--policy", tmp_path / "guide.html")
    assert code == 0 and by_id(doc, "MP-006")["status"] == "green"


def test_multiline_location_call_is_undeclared(tmp_path):
    mp = make_mp(tmp_path / "mp", '{"pages":["pages/index/index"]}')
    (mp / "pages/index/index.js").write_text("Page({ onLoad() { wx.getLocation\n({ type: 'gcj02' }) } })", "utf-8")
    code, rep = scan_json(mp)
    f = by_id(rep, "MP-001")
    assert code == 1 and f["status"] == "red"
    assert [(e["file"], e["line"]) for e in f["evidence"]] == [("pages/index/index.js", 1)]


def test_miniprogram_root_outside_target_exits_2(tmp_path):
    make_mp(tmp_path / "sibling", '{"pages":["pages/index/index"]}')
    (tmp_path / "target").mkdir()
    (tmp_path / "target/project.config.json").write_text('{"miniprogramRoot":"../sibling"}', "utf-8")
    r = run_scan(tmp_path / "target", "--format", "json")
    assert r.returncode == 2 and r.stdout == "" and "Traceback" not in r.stderr
    assert r.stderr.strip() == "project.config.json 的 miniprogramRoot 指向扫描目录之外：../sibling"
