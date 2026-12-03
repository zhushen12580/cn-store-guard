import re
from helpers import ROOT, by_id, line_of, make_shop, run_scan, scan_json
from cnguard.checks import SOFT_NOTE

DEMO_APP = ROOT / "examples/android-demo/app/src/main/java/com/example/demo/DemoApp.kt"


def test_demo_reports_pre_consent_red():
    r = run_scan("examples/android-demo")
    out, lines = r.stdout, [l for l in r.stdout.splitlines() if l.strip()]
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert lines[0].startswith("cn-store-guard 0.1.0")
    assert "Android" in lines[1] and "华为/小米/OPPO/vivo/应用宝" in lines[1]
    assert any(l.startswith("结果：红 ") and "人工核查" in l for l in lines[:4])
    assert "[红] AND-001" in out and "[红] AND-002" in out
    assert f"DemoApp.kt:{line_of(DEMO_APP, 'Settings.Secure.ANDROID_ID')}" in out
    assert "UMConfigure.init" in out and "JPushInterface.init(this)（经 initPush() 调用）" in out
    assert "依据：工信部信管函〔2020〕164号" in out and "修复：" in out
    assert "不构成法律意见" in lines[-1]


def test_demo_report_layout():
    out = run_scan("examples/android-demo").stdout
    lines = out.splitlines()
    assert lines[1] == "目标：examples/android-demo（Android；适用 华为/小米/OPPO/vivo/应用宝）"
    assert re.fullmatch(r"结果：红 \d+ · 黄 \d+ · 绿 \d+ · 人工核查 \d+", lines[2]) and lines[3] == ""
    assert not any(l.startswith("隐私政策：") for l in lines)
    # 红在人工核查之前；80 字符以上的证据被截断；没有文号的依据显示《title》。
    assert out.index("[红] AND-002") < out.index("[人工核查] GEN-001")
    um = line_of(DEMO_APP, "UMConfigure.init")
    assert f"  app/src/main/java/com/example/demo/DemoApp.kt:{um}  UMConfigure.init(this, " in out
    assert next(l for l in lines if f"DemoApp.kt:{um}" in l).endswith("…")
    assert "依据：工信部信管函〔2020〕164号；国信办秘字〔2019〕191号；《网络安全标准实践指南" in out


def test_shop_fix_and_rescan(tmp_path):
    shop = make_shop(tmp_path / "shop")
    r = run_scan(shop)
    assert r.returncode == 1 and "app/src/main/java/com/example/shop/ShopApp.kt:1" in r.stdout
    make_shop(shop, fixed=True)
    r = run_scan(shop)
    assert r.returncode == 0 and "[黄] AND-002" in r.stdout
    assert SOFT_NOTE in r.stdout and "红 0" in r.stdout
    assert re.search(r"^\[绿\] 通过 \d+ 项：.*\bAND-001\b", r.stdout, re.M)


def test_missing_path_exit_2():
    r = run_scan("no-such-dir")
    assert r.returncode == 2 and "路径不存在：" in r.stderr and "Traceback" not in r.stderr


def test_unrecognized_dir_exit_2(tmp_path):
    r = run_scan(tmp_path)
    assert r.returncode == 2 and "未识别到 Android 工程或微信小程序" in r.stderr and "Traceback" not in r.stderr


def test_this_receiver_call_reports_pre_consent(tmp_path):
    root = make_shop(tmp_path)
    (root / "app/src/main/java/com/example/shop/ShopApp.kt").write_text(
        "class ShopApp : Application() { override fun onCreate() { this.initPush() }; "
        "fun initPush() { JPushInterface.init(this) } }\n", "utf-8")
    code, doc = scan_json(root)
    f = by_id(doc, "AND-002")
    assert code == 1 and f["status"] == "red"
    assert [(e["file"], e["line"], e["text"]) for e in f["evidence"]] == [
        ("app/src/main/java/com/example/shop/ShopApp.kt", 1, "JPushInterface.init(this)")]


def test_same_simple_entry_name_in_two_app_modules(tmp_path):
    # 两个应用模块的入口都叫 App：按 package 和模块各自解析，beta 的同意前初始化不能被 alpha 的 App.kt 挡掉。
    for mod, body in (("alpha", "super.onCreate()"), ("beta", "super.onCreate()\n        JPushInterface.init(this)")):
        pkg = f"com.example.{mod}"
        (tmp_path / mod / "src/main/java/com/example" / mod).mkdir(parents=True)
        (tmp_path / mod / "src/main/AndroidManifest.xml").write_text(
            f'<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{pkg}">'
            f'<application android:name="{pkg}.App"/></manifest>\n', "utf-8")
        (tmp_path / mod / f"src/main/java/com/example/{mod}/App.kt").write_text(
            f"package {pkg}\n\nclass App : Application() {{\n    override fun onCreate() {{\n        {body}\n    }}\n}}\n",
            "utf-8")
    code, doc = scan_json(tmp_path)
    f = by_id(doc, "AND-002")
    assert code == 1 and f["status"] == "red"
    assert [(e["file"], e["line"], e["text"]) for e in f["evidence"]] == [
        ("beta/src/main/java/com/example/beta/App.kt", 6, "JPushInterface.init(this)")]
