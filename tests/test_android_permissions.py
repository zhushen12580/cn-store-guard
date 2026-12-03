from pathlib import Path

import pytest

from cnguard.android import AndroidFacts, collect
from cnguard.checks import MANIFEST_FAIL_NOTE, evaluate
from cnguard.project import Evidence

MANIFEST = "app/src/main/AndroidManifest.xml"
MERGED = "app/build/intermediates/merged_manifests/debug/AndroidManifest.xml"
HEAD = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    xmlns:tools="http://schemas.android.com/tools" package="com.example.p">\n')
CAMERA = "android.permission.CAMERA"
PHONE = "android.permission.READ_PHONE_STATE"


def write(root, files):
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, "utf-8")
    return root


def rule(rid, *perms):
    return {"id": rid, "title": rid, "platform": "android", "severity": "yellow", "check": "manifest_permission",
            "params": {"permissions": list(perms)}, "detection": f"{rid} 的检测说明", "fix": "", "references": []}


def test_collects_both_tags_with_lines(tmp_path):
    facts = collect(write(tmp_path, {MANIFEST: HEAD + (
        f'    <uses-permission android:name="{CAMERA}" />\n'
        '    <uses-permission-sdk-23\n'
        f'        android:name="{PHONE}" />\n'
        '</manifest>\n')}), {}, {})
    assert facts.permissions == {
        CAMERA: [Evidence(MANIFEST, 3, f'<uses-permission android:name="{CAMERA}" />')],
        PHONE: [Evidence(MANIFEST, 5, f'android:name="{PHONE}" />')],
    }


def test_tools_remove_and_comments_ignored(tmp_path):
    facts = collect(write(tmp_path, {MANIFEST: HEAD + (
        f'    <uses-permission android:name="{PHONE}" tools:node="remove" />\n'
        f'    <!-- <uses-permission android:name="{CAMERA}" /> -->\n'
        f'    <uses-permission android:name="{CAMERA}" />\n'
        '</manifest>\n')}), {}, {})
    assert list(facts.permissions) == [CAMERA]
    assert [ev.line for ev in facts.permissions[CAMERA]] == [5]


def test_merged_manifest_permissions_but_not_entries(tmp_path):
    app = "class ShopApp : Application() { override fun onCreate() { JPushInterface.init(this) } }\n"
    facts = collect(write(tmp_path, {
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
        MERGED: HEAD + (f'    <uses-permission android:name="{CAMERA}" />\n'
                        f'    <uses-permission android:name="{PHONE}" />\n'
                        '    <application android:name="com.example.p.ShopApp" />\n</manifest>\n'),
        "app/src/main/java/com/example/p/ShopApp.kt": app,
    }), {}, {})
    assert [(ev.file, ev.note) for ev in facts.permissions[CAMERA]] == [(MANIFEST, ""), (MERGED, "合并清单")]
    assert [(ev.file, ev.line, ev.note) for ev in facts.permissions[PHONE]] == [(MERGED, 4, "合并清单")]
    assert facts.permissions[PHONE][0].file.startswith("app/build/intermediates/")
    assert facts.entry_snippets == [] and MERGED not in facts.files and facts.manifest_ok


def test_broken_merged_manifest_is_skipped(tmp_path):
    facts = collect(write(tmp_path, {
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
        "app/build/intermediates/merged_manifest/debug/processDebugMainManifest/AndroidManifest.xml": HEAD,
        "node_modules/x/build/intermediates/merged_manifests/AndroidManifest.xml":
            HEAD + f'    <uses-permission android:name="{PHONE}" />\n</manifest>\n',
    }), {}, {})
    assert list(facts.permissions) == [CAMERA] and facts.manifest_ok and facts.parse_errors == []


def test_merged_manifest_path_that_is_a_directory(tmp_path):
    write(tmp_path, {MANIFEST: HEAD + "</manifest>\n"})
    (tmp_path / MERGED).mkdir(parents=True)
    assert collect(tmp_path, {}, {}).permissions == {}


def test_remove_in_app_manifest_drops_library_declaration(tmp_path):
    facts = collect(write(tmp_path, {
        "app/build.gradle": "plugins { id 'com.android.application' }\n",
        MANIFEST: HEAD + f'    <uses-permission android:name="{PHONE}" tools:node="remove" />\n</manifest>\n',
        "mylib/src/main/AndroidManifest.xml": HEAD + (f'    <uses-permission android:name="{PHONE}" />\n'
                                                      f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n'),
    }), {}, {})
    assert list(facts.permissions) == [CAMERA]


def test_gt_inside_attribute_keeps_name_line(tmp_path):
    facts = collect(write(tmp_path, {MANIFEST: HEAD + (
        '    <uses-permission tools:ignore="a>b"\n'
        f'        android:name="{CAMERA}" />\n</manifest>\n')}), {}, {})
    assert [ev.line for ev in facts.permissions[CAMERA]] == [4]


def run(facts, *rules):
    return {f.rule["id"]: f for f in evaluate(list(rules), facts, None, None, {}, {})}


def test_manifest_permission_check():
    ev = Evidence(MANIFEST, 3, f'<uses-permission android:name="{PHONE}" />')
    facts = AndroidFacts(root=Path("."), permissions={PHONE: [ev]})
    res = run(facts, rule("P-1", PHONE, CAMERA), rule("P-2", CAMERA))
    assert res["P-1"].status == "yellow" and res["P-1"].evidence == (ev,)
    assert res["P-2"].status == "green" and res["P-2"].evidence == ()
    broken = run(AndroidFacts(root=Path("."), manifest_ok=False), rule("P-1", PHONE))["P-1"]
    assert broken.status == "manual" and broken.message == MANIFEST_FAIL_NOTE


def test_parse_errors_emit_scan001_first():
    err = Evidence(MANIFEST, 4, "AndroidManifest.xml 无法解析：mismatched tag")
    facts = AndroidFacts(root=Path("."), parse_errors=[err], manifest_ok=False)
    out = evaluate([rule("P-1", PHONE)], facts, None, None, {}, {})
    assert [(f.rule["id"], f.status) for f in out] == [("SCAN-001", "red"), ("P-1", "manual")]
    assert out[0].evidence == (err,)
    assert [f.rule["id"] for f in evaluate([rule("P-1", PHONE)], AndroidFacts(root=Path(".")), None, None, {}, {})] \
        == ["P-1"]


@pytest.mark.parametrize("remover", ["other/src/debug/AndroidManifest.xml", "app/src/debug/AndroidManifest.xml",
                                     "app/src/huaweiDebug/AndroidManifest.xml", "other/src/main/AndroidManifest.xml",
                                     "other/src/release/AndroidManifest.xml"])
def test_remove_outside_release_build_of_module_keeps_declaration(tmp_path, remover):
    # debug 等源码集不进发布包；库模块或其他模块的 remove 也不作用于本模块的声明。
    facts = collect(write(tmp_path, {
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
        remover: HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n',
        "app/build.gradle": "plugins { alias(libs.plugins.android.application) }\n",
        "other/build.gradle": "apply plugin: 'com.android.library'\n",
    }), {}, {})
    assert [(ev.file, ev.line) for ev in facts.permissions[CAMERA]] == [(MANIFEST, 3)]


@pytest.mark.parametrize("remover", [MANIFEST, "app/src/release/AndroidManifest.xml"])
def test_remove_in_release_build_of_same_module_drops_declaration(tmp_path, remover):
    facts = collect(write(tmp_path, {
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
        "app/src/debug/AndroidManifest.xml": HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
        remover: HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n',
    }), {}, {})
    assert CAMERA not in facts.permissions


CATALOG = ('[versions]\nagp = "8.5.0"\n\n[plugins]\n'
           'mobile = { id = "com.android.application", version.ref = "agp" }\n'
           'my-app = "com.android.application:8.5.0"\n'
           'mobile-lib = { id = "com.android.library", version.ref = "agp" }\n')


@pytest.mark.parametrize("catalog", ["gradle/libs.versions.toml", "feature/gradle/libs.versions.toml"])
@pytest.mark.parametrize("plugin", ["alias(libs.plugins.mobile)", "alias libs.plugins.my.app"])
def test_catalog_alias_app_keeps_declaration_against_other_app_remove(tmp_path, catalog, plugin):
    # feature 通过版本目录别名应用 com.android.application，是独立的应用，app 的 remove 不作用于它。
    facts = collect(write(tmp_path, {
        catalog: CATALOG,
        "app/build.gradle.kts": 'plugins { id("com.android.application") }\n',
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n',
        "feature/build.gradle.kts": f"plugins {{ {plugin} }}\n",
        "feature/src/main/AndroidManifest.xml": HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
    }), {}, {})
    assert [(ev.file, ev.line) for ev in facts.permissions[CAMERA]] == [("feature/src/main/AndroidManifest.xml", 3)]


@pytest.mark.parametrize("plugin", ["alias(libs.plugins.mobile)", "alias(libs.plugins.my.app)"])
def test_catalog_alias_app_remove_drops_library_declaration(tmp_path, plugin):
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": CATALOG,
        "app/build.gradle.kts": f'plugins {{ {plugin} }}\ndependencies {{ implementation(project(":mylib")) }}\n',
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n',
        "mylib/build.gradle.kts": "plugins { alias(libs.plugins.mobile.lib) }\n",
        "mylib/src/main/AndroidManifest.xml": HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
    }), {}, {})
    assert CAMERA not in facts.permissions


@pytest.mark.parametrize("catalog", ["", "[plugins\n", "[plugins]\nmobile = 3\n"])
def test_library_alias_or_bad_catalog_is_not_app(tmp_path, catalog):
    # mobile-lib 的访问器 libs.plugins.mobile.lib 不能当成 mobile；目录缺失、损坏或写法不对时按库模块处理。
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": catalog or CATALOG,
        "app/build.gradle.kts": 'plugins { id("com.android.application") }\n',
        MANIFEST: HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n',
        "feature/build.gradle.kts": "plugins { alias(libs.plugins.mobile.lib) }\n" if not catalog else
                                    "plugins { alias(libs.plugins.mobile) }\n",
        "feature/src/main/AndroidManifest.xml": HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n',
    }), {}, {})
    assert CAMERA not in facts.permissions


LIB_DECL = HEAD + f'    <uses-permission android:name="{CAMERA}" />\n</manifest>\n'
APP_REMOVE = HEAD + f'    <uses-permission android:name="{CAMERA}" tools:node="remove" />\n</manifest>\n'


@pytest.mark.parametrize("lib, dep, extra", [
    ("mylib", 'implementation(project(":mylib"))', {}),
    ("mylib", "implementation project(path: ':mylib')", {}),
    ("my-lib", "implementation(projects.myLib)", {}),
    ("mylib", 'implementation(project(":ui"))', {"ui/build.gradle.kts": 'dependencies { api(project(":mylib")) }\n'}),
])
def test_library_shared_with_app_that_keeps_permission(tmp_path, lib, dep, extra):
    # app 和 feature 都打包 lib，只有 app remove；feature 的安装包里仍有该权限。
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": CATALOG,
        "app/build.gradle.kts": 'plugins { id("com.android.application") }\n'
                                f'dependencies {{ implementation(project(":{lib}")) }}\n',
        MANIFEST: APP_REMOVE,
        "feature/build.gradle.kts": f"plugins {{ alias(libs.plugins.mobile) }}\ndependencies {{ {dep} }}\n",
        "feature/src/main/AndroidManifest.xml": HEAD + "</manifest>\n",
        f"{lib}/build.gradle.kts": 'plugins { id("com.android.library") }\n',
        f"{lib}/src/main/AndroidManifest.xml": LIB_DECL,
        **extra,
    }), {}, {})
    assert [(ev.file, ev.line) for ev in facts.permissions[CAMERA]] == [(f"{lib}/src/main/AndroidManifest.xml", 3)]


@pytest.mark.parametrize("lib, dep", [("mylib", 'implementation(project(":mylib"))'),
                                      ("my-lib", "implementation(projects.myLib)")])
def test_library_used_only_by_removing_app_is_dropped(tmp_path, lib, dep):
    # feature 是另一个应用，但不打包 lib，所以 app 的 remove 足以去掉 lib 的声明。
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": CATALOG,
        "app/build.gradle.kts": f'plugins {{ id("com.android.application") }}\ndependencies {{ {dep} }}\n',
        MANIFEST: APP_REMOVE,
        "feature/build.gradle.kts": "plugins { alias(libs.plugins.mobile) }\n",
        "feature/src/main/AndroidManifest.xml": HEAD + "</manifest>\n",
        f"{lib}/build.gradle.kts": 'plugins { id("com.android.library") }\n',
        f"{lib}/src/main/AndroidManifest.xml": LIB_DECL,
    }), {}, {})
    assert CAMERA not in facts.permissions


APPLY_FALSE = ["alias(libs.plugins.mobile) apply false", 'id("com.android.application") version "8.5.0" apply false',
               "id 'com.android.application' version '8.5.0' apply(false)"]


@pytest.mark.parametrize("declared", APPLY_FALSE)
def test_apply_false_remover_is_library(tmp_path, declared):
    # apply false 只声明插件，不应用；remover 是库模块，它的 remove 不作用于另一个库模块。
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": CATALOG,
        "app/build.gradle.kts": f'plugins {{ {declared}; id("com.android.library") }}\n',
        MANIFEST: APP_REMOVE,
        "mylib/build.gradle.kts": 'plugins { id("com.android.library") }\n',
        "mylib/src/main/AndroidManifest.xml": LIB_DECL,
    }), {}, {})
    assert [ev.file for ev in facts.permissions[CAMERA]] == ["mylib/src/main/AndroidManifest.xml"]


@pytest.mark.parametrize("declared", APPLY_FALSE)
def test_apply_false_dependency_is_library(tmp_path, declared):
    facts = collect(write(tmp_path, {
        "gradle/libs.versions.toml": CATALOG,
        "app/build.gradle.kts": 'plugins { alias(libs.plugins.mobile) }\ndependencies { implementation(project(":mylib")) }\n',
        MANIFEST: APP_REMOVE,
        "mylib/build.gradle.kts": f'plugins {{ {declared}\n    id("com.android.library")\n}}\n',
        "mylib/src/main/AndroidManifest.xml": LIB_DECL,
    }), {}, {})
    assert CAMERA not in facts.permissions


@pytest.mark.parametrize("declared, remover, kept", [
    ("release", "main", True), ("huawei", "main", True), ("huaweiRelease", "release", True),
    ("huawei", "release", False), ("main", "release", False),
])
def test_remove_only_hides_lower_priority_source_sets(tmp_path, declared, remover, kept):
    # 清单合并按 main < 渠道 < release < 渠道Release 的优先级，remove 不作用于优先级更高的声明（review F-a448bf82ef28）。
    decl = f"app/src/{declared}/AndroidManifest.xml"
    facts = collect(write(tmp_path, {
        "app/build.gradle": "plugins { id 'com.android.application' }\n",
        f"app/src/{remover}/AndroidManifest.xml": APP_REMOVE,
        decl: LIB_DECL,
    }), {}, {})
    assert [(ev.file, ev.line) for ev in facts.permissions.get(CAMERA, [])] == ([(decl, 3)] if kept else [])


@pytest.mark.parametrize("dep", [
    'testImplementation(project(":mylib"))', "androidTestImplementation project(':mylib')",
    'debugImplementation(project(":mylib"))', "compileOnly(projects.mylib)", '"testFixturesApi"(project(":mylib"))',
    '"freeDebugImplementation"(project(":mylib"))',
    # Gradle 的 add(配置名, 依赖) 写法（review F-45de7861c1e9）
    'add("testImplementation", project(":mylib"))', "add 'debugImplementation', project(':mylib')",
])
def test_non_release_dependency_does_not_package_library(tmp_path, dep):
    # feature 只在测试、debug 或编译期依赖 mylib，发布包里没有 mylib，app 的 remove 就足以去掉声明（review F-a9d0f44b9e92）。
    facts = collect(write(tmp_path, {
        "app/build.gradle.kts": 'plugins { id("com.android.application") }\ndependencies { implementation(project(":mylib")) }\n',
        MANIFEST: APP_REMOVE,
        "feature/build.gradle.kts": f'plugins {{ id("com.android.application") }}\ndependencies {{ {dep} }}\n',
        "feature/src/main/AndroidManifest.xml": HEAD + "</manifest>\n",
        "mylib/build.gradle.kts": 'plugins { id("com.android.library") }\n',
        "mylib/src/main/AndroidManifest.xml": LIB_DECL,
    }), {}, {})
    assert CAMERA not in facts.permissions


@pytest.mark.parametrize("dep", ['runtimeOnly(project(":mylib"))', '"freeReleaseImplementation"(project(":mylib"))',
                                 "api project(':mylib')", "latestImplementation project(':mylib')",
                                 'add("implementation", project(":mylib"))'])
def test_release_dependency_packages_library(tmp_path, dep):
    # 渠道名里含 test 字样（latest）不等于测试配置，仍会打包 mylib。
    facts = collect(write(tmp_path, {
        "app/build.gradle.kts": 'plugins { id("com.android.application") }\ndependencies { implementation(project(":mylib")) }\n',
        MANIFEST: APP_REMOVE,
        "feature/build.gradle.kts": f'plugins {{ id("com.android.application") }}\ndependencies {{ {dep} }}\n',
        "feature/src/main/AndroidManifest.xml": HEAD + "</manifest>\n",
        "mylib/build.gradle.kts": 'plugins { id("com.android.library") }\n',
        "mylib/src/main/AndroidManifest.xml": LIB_DECL,
    }), {}, {})
    assert [ev.file for ev in facts.permissions[CAMERA]] == ["mylib/src/main/AndroidManifest.xml"]
