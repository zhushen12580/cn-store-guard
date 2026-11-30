import pytest

from helpers import ROOT, by_id, ev_texts, make_shop, run_scan, scan_json
from cnguard.checks import NO_POLICY_NOTE, SOFT_NOTE

DEMO = "examples/android-demo"
POLICY = "examples/android-demo/privacy-policy.html"
EXTRA = "我们集成了极光推送和高德定位 SDK；拍照功能需要使用相机权限。"


def triples(doc):
    return [(f["id"], f["status"], f["evidence"]) for f in doc["findings"]]


def test_no_policy_manual():
    code, doc = scan_json(DEMO)
    for rid in ("AND-020", "AND-021", "AND-022"):
        assert (by_id(doc, rid)["status"], by_id(doc, rid)["message"]) == ("manual", NO_POLICY_NOTE)
    out = run_scan(DEMO).stdout
    assert "[人工核查] AND-020" in out and f"说明：{NO_POLICY_NOTE}" in out


def test_policy_a():
    code, doc = scan_json(DEMO, "--policy", POLICY)
    assert code == 1 and doc["policy_files"] == [POLICY]
    sdk = by_id(doc, "AND-021")
    assert sdk["status"] == "red" and "极光推送" in ev_texts(sdk)
    assert any("高德" in t for t in ev_texts(sdk)) and not any("友盟" in t for t in ev_texts(sdk))
    perm = by_id(doc, "AND-020")
    assert perm["status"] == "red" and ev_texts(perm) == ["android.permission.CAMERA（相机）"]
    assert perm["evidence"][0]["file"] == "app/src/main/AndroidManifest.xml"
    assert by_id(doc, "AND-022")["status"] == "green"
    r = run_scan(DEMO, "--policy", POLICY)
    assert r.returncode == 1 and f"隐私政策：{POLICY}（关键词比对）" in r.stdout.splitlines()[:4]


def test_policy_html_obeys_wording_contract():
    text = (ROOT / POLICY).read_text("utf-8")
    text.encode("gbk")
    for word in ("友盟", "腾讯 Bugly", "位置信息", "设备识别码（IMEI）", "Android ID", "已安装应用列表", "剪贴板"):
        assert word in text, word
    for word in ("相机", "摄像头", "拍照", "极光", "jpush", "jiguang", "高德", "amap"):
        assert word not in text.lower(), word


def test_policy_gbk_same(tmp_path):
    gbk = tmp_path / "p-gbk.html"
    gbk.write_text((ROOT / POLICY).read_text("utf-8"), "gbk")
    assert triples(scan_json(DEMO, "--policy", gbk)[1]) == triples(scan_json(DEMO, "--policy", POLICY)[1])


@pytest.mark.parametrize("enc", ["utf-8", "utf-16"])
def test_policy_merge(tmp_path, enc):
    extra = tmp_path / "extra.txt"
    extra.write_text(EXTRA, enc)
    code, doc = scan_json(DEMO, "--policy", POLICY, "--policy", extra)
    assert [by_id(doc, rid)["status"] for rid in ("AND-020", "AND-021")] == ["green", "green"]
    assert doc["policy_files"] == [POLICY, str(extra)]


def test_policy_missing(tmp_path):
    r = run_scan(DEMO, "--policy", "不存在.txt")
    assert r.returncode == 2 and "隐私政策文件不存在：不存在.txt" in r.stderr and "Traceback" not in r.stderr
    docx = tmp_path / "policy.docx"
    docx.write_bytes(b"PK\x03\x04")
    r = run_scan(DEMO, "--policy", docx)
    assert r.returncode == 2 and "不支持的隐私政策格式：" in r.stderr and "请另存为 .txt、.md 或 .html" in r.stderr
    assert r.stdout == "" and "Traceback" not in r.stderr


def test_shop_story_3(tmp_path):
    shop = make_shop(tmp_path / "shop")
    policy = shop / "policy.txt"
    code, doc = scan_json(shop, "--policy", policy)
    pre = by_id(doc, "AND-002")
    assert pre["status"] == "red"
    assert [f"{e['file']}:{e['line']}" for e in pre["evidence"]] == ["app/src/main/java/com/example/shop/ShopApp.kt:1"]
    assert (by_id(doc, "AND-021")["status"], ev_texts(by_id(doc, "AND-021"))) == ("red", ["极光推送"])
    assert by_id(doc, "AND-020")["status"] == "green" and code == 1

    make_shop(shop, fixed=True)
    code, doc = scan_json(shop, "--policy", policy)
    assert (by_id(doc, "AND-002")["status"], by_id(doc, "AND-002")["message"]) == ("yellow", SOFT_NOTE)
    assert by_id(doc, "AND-021")["status"] == "green" and code == 0
    r = run_scan(shop, "--policy", policy)
    assert r.returncode == 0 and "红 0" in r.stdout


def test_other_module_debug_remove_keeps_release_permission(tmp_path):
    root = make_shop(tmp_path)
    (root / "policy.txt").write_text("我们使用极光推送 SDK 向您发送通知。\n", "utf-8")
    (root / "other/src/debug").mkdir(parents=True)
    (root / "other/src/debug/AndroidManifest.xml").write_text(
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
        'xmlns:tools="http://schemas.android.com/tools"><uses-permission '
        'android:name="android.permission.ACCESS_FINE_LOCATION" tools:node="remove"/></manifest>\n', "utf-8")
    code, doc = scan_json(root, "--policy", root / "policy.txt")
    perm = by_id(doc, "AND-020")
    assert code == 1 and perm["status"] == "red"
    assert [e["file"] for e in perm["evidence"]] == ["app/src/main/AndroidManifest.xml"]
    assert "android.permission.ACCESS_FINE_LOCATION" in [p["name"] for p in doc["inventory"]["android"]["permissions"]]
