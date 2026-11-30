from pathlib import Path

from cnguard.android import collect
from cnguard.project import Evidence
from cnguard.rules import load_catalog

from helpers import ROOT

CATALOG = load_catalog()
MANIFEST = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.example.p">\n'
            '    <application android:name=".App" />\n</manifest>\n')


def scan(root, files):
    for name, content in {"app/src/main/AndroidManifest.xml": MANIFEST, **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, "utf-8") if isinstance(content, str) else (root / name).write_bytes(content)
    return collect(root, CATALOG, {})


def test_groovy_dependency(tmp_path):
    facts = scan(tmp_path, {"app/build.gradle": "dependencies {\n    implementation 'cn.jiguang.sdk:jpush:5.4.0'\n}\n"})
    assert facts.sdks == {"jpush": [Evidence("app/build.gradle", 2, "implementation 'cn.jiguang.sdk:jpush:5.4.0'")]}


def test_kts_configurations(tmp_path):
    facts = scan(tmp_path, {"app/build.gradle.kts": (
        "dependencies {\n"
        '    implementation("com.umeng.umsdk:common:9.6.8")\n'
        '    api ("com.tencent.bugly:crashreport:4.1.9")\n'
        '    compileOnly("com.amap.api:location:6.4.0")\n'
        '    debugImplementation("cn.jiguang.sdk:jpush:5.4.0")\n'
        "}\n")})
    assert {k: [ev.line for ev in v] for k, v in facts.sdks.items()} == {"umeng": [2], "bugly": [3], "amap": [4], "jpush": [5]}


def test_version_catalog_three_forms(tmp_path):
    toml = ("[versions]\n"
            'jpush = "5.4.0"\n'
            "\n"
            "[libraries]\n"
            'umeng = "com.umeng.umsdk:common:9.6.8"\n'
            'jpush = { module = "cn.jiguang.sdk:jpush", version.ref = "jpush" }\n'
            'bugly = { group = "com.tencent.bugly", name = "crashreport", version = "4.1.9" }\n'
            'appcompat = "androidx.appcompat:appcompat:1.6.1"\n')
    facts = scan(tmp_path, {"gradle/libs.versions.toml": toml})
    assert {k: [(ev.file, ev.line) for ev in v] for k, v in facts.sdks.items()} == {
        "umeng": [("gradle/libs.versions.toml", 5)],
        "jpush": [("gradle/libs.versions.toml", 6)],
        "bugly": [("gradle/libs.versions.toml", 7)]}
    assert facts.parse_errors == []


def test_broken_version_catalog_is_parse_error(tmp_path):
    facts = scan(tmp_path, {"sub/gradle/libs.versions.toml": "[libraries]\numeng = \n"})
    assert facts.sdks == {}
    assert [(ev.file, ev.line) for ev in facts.parse_errors] == [("sub/gradle/libs.versions.toml", 2)]
    assert facts.parse_errors[0].text.startswith("libs.versions.toml 无法解析：")
    assert facts.manifest_ok


def test_libs_jar_by_file_name(tmp_path):
    facts = scan(tmp_path, {"app/libs/AMap_Location_V6.4.0.jar": b"PK\x03\x04"})
    assert [(ev.file, ev.line) for ev in facts.sdks["amap"]] == [("app/libs/AMap_Location_V6.4.0.jar", 0)]


def test_import_prefix(tmp_path):
    facts = scan(tmp_path, {"app/src/main/java/com/example/p/App.kt": (
        "package com.example.p\n\nimport com.tencent.bugly.crashreport.CrashReport\n")})
    assert facts.sdks == {"bugly": [Evidence("app/src/main/java/com/example/p/App.kt", 3,
                                             "import com.tencent.bugly.crashreport.CrashReport")]}


def test_androidx_and_commented_out_ignored(tmp_path):
    facts = scan(tmp_path, {"app/build.gradle": (
        "dependencies {\n"
        "    implementation 'androidx.appcompat:appcompat:1.6.1'\n"
        "    // implementation 'cn.jiguang.sdk:jpush:5.4.0'\n"
        "    /* implementation 'com.umeng.umsdk:common:9.6.8' */\n"
        "}\n")})
    assert facts.sdks == {}


def test_sources_appended_in_order(tmp_path):
    facts = scan(tmp_path, {
        "app/src/main/java/com/example/p/App.kt": "import com.amap.api.location.AMapLocationClient\n",
        "app/libs/amap-3d.aar": b"PK",
        "app/build.gradle": "dependencies { implementation 'com.amap.api:location:6.4.0' }\n",
    })
    assert [ev.file for ev in facts.sdks["amap"]] == [
        "app/build.gradle", "app/libs/amap-3d.aar", "app/src/main/java/com/example/p/App.kt"]


def test_demo_sdks():
    facts = collect(ROOT / "examples" / "android-demo", CATALOG, {})
    assert {"umeng", "bugly", "jpush", "amap"} <= set(facts.sdks)
