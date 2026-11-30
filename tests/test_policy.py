from pathlib import Path

import pytest

from cnguard import UsageError
from cnguard.android import AndroidFacts
from cnguard.checks import CHECKS, MANIFEST_FAIL_NOTE, NO_POLICY_NOTE, Context, evaluate
from cnguard.policy import html_to_text, load_policy, mentions, normalize
from cnguard.project import Evidence
from cnguard.rules import load_catalog, load_data_types

CATALOG, DATA_TYPES = load_catalog(), load_data_types()
MANIFEST = "app/src/main/AndroidManifest.xml"
SRC = "app/src/main/java/A.kt"
CAMERA, LOCATION, NET = ("android.permission.CAMERA", "android.permission.ACCESS_FINE_LOCATION",
                         "android.permission.INTERNET")


def test_html_drops_script_style_and_decodes_entities():
    text = normalize(html_to_text('<script>var a="极光"</script><style>.amap{}</style><p>友盟&nbsp;SDK&amp;Umeng</p>'))
    assert "友盟 sdk&umeng" in text and "极光" not in text and "amap" not in text


@pytest.mark.parametrize("html", ["<p><![ if !supportLists]>友盟<![endif]></p>", "<![foo[ x ]]>友盟", "友盟<![-"])
def test_html_marked_sections_do_not_crash(html):
    # 3.11 的 HTMLParser 遇到不认识的 <![ 会抛 AssertionError。
    assert "友盟" in html_to_text(html)


def test_normalize_collapses_whitespace_and_lowercases():
    assert normalize("  JPush\n\t SDK  ") == " jpush sdk "


def test_mentions_ignores_case():
    assert mentions("我们使用 jpush 推送", ["JPush"])
    assert not mentions("我们使用友盟", ["极光", "jpush"])


@pytest.mark.parametrize("enc", ["gbk", "utf-16"])
def test_load_policy_reads_gbk_and_utf16(tmp_path, enc):
    p = tmp_path / "p.html"
    p.write_text("<p>我们集成了极光推送 SDK</p>", enc)
    assert "极光推送 sdk" in load_policy([p])


def test_load_policy_merges_files(tmp_path):
    (tmp_path / "a.txt").write_text("友盟", "utf-8")
    (tmp_path / "b.md").write_text("# 第三方 SDK\n高德定位", "utf-8")
    policy = load_policy([tmp_path / "a.txt", tmp_path / "b.md"])
    assert mentions(policy, ["友盟"]) and mentions(policy, ["高德"])


def test_load_policy_errors(tmp_path):
    with pytest.raises(UsageError, match="^隐私政策文件不存在：.*不存在.txt$"):
        load_policy([tmp_path / "不存在.txt"])
    doc = tmp_path / "政策.DOCX"
    doc.write_bytes(b"PK\x03\x04")
    with pytest.raises(UsageError) as e:
        load_policy([doc])
    assert str(e.value) == f"不支持的隐私政策格式：{doc}（请另存为 .txt、.md 或 .html）"


def rule(subject):
    return {"id": "P-1", "title": "P-1", "platform": "android", "severity": "red", "check": "policy_undisclosed",
            "params": {"subject": subject}, "detection": "", "fix": "", "references": []}


def run(subject, policy, **facts):
    f = evaluate([rule(subject)], AndroidFacts(root=Path("."), **facts), None, policy, CATALOG, DATA_TYPES)[0]
    return f.status, [(e.file, e.line, e.text) for e in f.evidence], f.message


PERMS = {NET: [Evidence(MANIFEST, 3, "net")], LOCATION: [Evidence(MANIFEST, 4, "loc")],
         CAMERA: [Evidence(MANIFEST, 5, "cam"), Evidence("lib/AndroidManifest.xml", 2, "cam")]}


def test_permission_subject():
    assert run("permission", "我们收集位置信息", permissions=PERMS) == (
        "red", [(MANIFEST, 5, f"{CAMERA}（相机）")], "")
    assert run("permission", "位置；拍照", permissions=PERMS)[0] == "green"
    merged = {CAMERA: [Evidence("app/build/m/AndroidManifest.xml", 6, "cam", "合并清单")]}
    f = evaluate([rule("permission")], AndroidFacts(root=Path("."), permissions=merged), None, "", CATALOG, DATA_TYPES)
    assert f[0].evidence[0].note == "合并清单"  # 来源标注保留，用户能看出权限来自 SDK


def test_sdk_subject():
    sdks = {"umeng": [Evidence("app/build.gradle", 2, "u")], "jpush": [Evidence("app/build.gradle", 3, "j")]}
    # 检查拿到的是 load_policy 规范化后的文本。
    assert run("sdk", normalize("我们使用 UMENG 统计"), sdks=sdks) == ("red", [("app/build.gradle", 3, "极光推送")], "")
    assert run("sdk", normalize("友盟、JIGUANG"), sdks=sdks)[0] == "green"


def test_data_type_subject():
    calls = {"android_id": [Evidence(SRC, 7, "ANDROID_ID")], "clipboard": [Evidence(SRC, 9, "clip")]}
    assert run("data_type", "android id", api_calls=calls) == ("red", [(SRC, 9, "剪贴板")], "")
    assert run("data_type", "android id、剪切板", api_calls=calls)[0] == "green"


def test_no_policy_is_manual():
    for subject in ("permission", "sdk", "data_type"):
        assert run(subject, None, permissions=PERMS) == ("manual", [], NO_POLICY_NOTE)


def test_permission_manual_when_manifest_broken():
    assert run("permission", "位置", manifest_ok=False) == ("manual", [], MANIFEST_FAIL_NOTE)
    assert run("sdk", "", manifest_ok=False)[0] == "green"


@pytest.mark.parametrize("subject", ["permission", "sdk", "data_type"])
def test_missing_facts_attribute_counts_as_empty(subject):
    # 小程序 Facts 没有 permissions/sdks 这些属性，按空处理。
    assert CHECKS["policy_undisclosed"]({"subject": subject}, Context(object(), "", {}, {})).status == "pass"


def test_html_block_elements_keep_a_separator():
    assert "位置" not in normalize(html_to_text("<p>位</p><p>置</p>"))
    assert "位置" not in normalize(html_to_text("<li>位</li>置<br>位<br/>置"))
    assert "位置信息" in normalize(html_to_text("<p>我们收集<b>位</b><span>置</span>信息</p>"))
