import re
from helpers import by_id, make_shop, run_scan, scan_json


def block(lines, title):
    """以 title 开头的那一行之后、到下一个不缩进的行为止的内容行。"""
    i = next(i for i, l in enumerate(lines) if l.startswith(title))
    out = []
    for l in lines[i + 1:]:
        if not l.startswith("  "):
            break
        out.append(l)
    return out


def test_story_1_full():
    r = run_scan("examples/android-demo")
    assert r.returncode == 1 and "Traceback" not in r.stderr and "\x1b[" not in r.stdout
    lines = r.stdout.splitlines()
    nonblank = [l for l in lines if l.strip()]
    assert nonblank[0].startswith("cn-store-guard 0.1.0 · ")
    assert "Android" in nonblank[1] and "华为/小米/OPPO/vivo/应用宝" in nonblank[1]
    assert re.fullmatch(r"结果：红 \d+ · 黄 \d+ · 绿 \d+ · 人工核查 \d+", nonblank[2])
    sdks = block(lines, "检测到的第三方 SDK（")
    for name in ("友盟", "Bugly", "极光推送", "高德"):
        assert any(name in l and "app/build.gradle:" in l for l in sdks), name
    assert all("app/build.gradle:" in l for l in sdks)
    assert any("android.permission.CAMERA" in l for l in block(lines, "声明的权限（"))
    heads = [i for i, l in enumerate(lines) if l.startswith(("[红]", "[黄]"))]
    assert heads
    for i in heads:
        body = block(lines, lines[i])
        assert any(l.startswith("  依据：") for l in body) and any(l.startswith("  修复：") for l in body), lines[i]
    assert nonblank[-1] == "本报告由静态规则生成，仅供自查，不构成法律意见。"


def test_no_color_flag_and_env():
    for args, env in ((["--no-color"], None), ([], {"NO_COLOR": "1"})):
        r = run_scan("examples/android-demo", *args, env=env)
        assert r.returncode == 1 and "\x1b[" not in r.stdout and "[红]" in r.stdout


def test_mixed_project(tmp_path):
    (tmp_path / "project.config.json").write_text('{"miniprogramRoot":"miniprogram/"}', "utf-8")
    page = tmp_path / "miniprogram/pages/index/index.js"
    page.parent.mkdir(parents=True)
    (tmp_path / "miniprogram/app.json").write_text('{"pages":["pages/index/index"]}', "utf-8")
    page.write_text("Page({ onLoad() { wx.getLocation({ type: 'gcj02' }) } })\n", "utf-8")
    make_shop(tmp_path / "android")
    code, doc = scan_json(tmp_path)
    assert code == 1 and doc["project_types"] == ["android", "miniprogram"]
    assert by_id(doc, "MP-001")["evidence"][0]["file"] == "miniprogram/pages/index/index.js"
    out = run_scan(tmp_path).stdout
    assert out.index("—— Android ——") < out.index("—— 微信小程序 ——") < out.index("—— 通用 ——")
    assert "小程序调用的隐私接口（1）：" in out and "  getLocation  miniprogram/pages/index/index.js:1" in out
