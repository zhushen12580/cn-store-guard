from helpers import SHOP_APP, SHOP_MANIFEST, make_shop

from cnguard.android import collect, entry_snippet, extract_body
from cnguard.project import Evidence

SHOP_KT = "app/src/main/java/com/example/shop/ShopApp.kt"
MANIFEST = "app/src/main/AndroidManifest.xml"
NS = 'xmlns:android="http://schemas.android.com/apk/res/android"'
LAUNCHER = """<intent-filter>
        <action android:name="android.intent.action.MAIN"/>
        <category android:name="android.intent.category.LAUNCHER"/>
      </intent-filter>"""

DEMO = """class DemoApp : Application() {
    override fun onCreate() {
        super.onCreate()
        UMConfigure.init(this, "k")
        initPush()
    }
    private fun initPush() {
        JPushInterface.init(this)
        deeper()
    }
    private fun deeper() {
        Bugly.init(this)
    }
}
"""


def write(path, content, enc="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, enc)
    return path


def body(text, name):
    span = extract_body(text, name)
    return None if span is None else text[span[0]:span[1]]


def test_extract_body_kotlin_one_line():
    b = body(SHOP_APP, "onCreate")
    assert "JPushInterface.init(this)" in b and "class ShopApp" not in b


def test_extract_body_java_brace_next_line():
    assert "init();" in body("public void onCreate()\n{\n  super.onCreate();\n  init();\n}\n", "onCreate")


def test_extract_body_kotlin_multiline_params():
    assert "setup()" in body("override fun onCreate(\n  savedInstanceState: Bundle?\n) {\n  setup()\n}", "onCreate")


def test_extract_body_expression_body():
    assert "JPushInterface.init(this)" in body("private fun initPush() = JPushInterface.init(this)\n", "initPush")


def test_extract_body_expression_body_on_next_line():
    assert "JPushInterface.init(this)" in body("private fun initPush() =\n    JPushInterface.init(this)\n", "initPush")


def test_extract_body_return_type_and_throws():
    assert "a()" in body("override fun onCreate(b: Bundle?): Unit {\n a()\n}", "onCreate")
    assert "b();" in body("protected void onCreate(Bundle b) throws Exception {\n b();\n}", "onCreate")


def test_extract_body_call_is_not_declaration():
    assert extract_body("fun a() { onCreate() }", "onCreate") is None


def test_extract_body_else_if_is_not_declaration():
    assert extract_body("fun x() { if (a) { } else if (b) { y() } }", "if") is None


def test_extract_body_super_call_is_not_declaration():
    assert extract_body("fun a() {\n  super.onCreate()\n}", "onCreate") is None


def test_extract_body_braces_in_strings():
    text = 'fun onCreate() {\n  log("{")\n  a()\n}\nfun other() {\n  b()\n}\n'
    b = body(text, "onCreate")
    assert "a()" in b and "b()" not in b


def test_entry_snippet_expands_one_level():
    ev = entry_snippet(DEMO, "a/DemoApp.kt")
    note = "经 initPush() 调用"
    assert Evidence("a/DemoApp.kt", 4, 'UMConfigure.init(this, "k")', "") in ev
    assert Evidence("a/DemoApp.kt", 8, "JPushInterface.init(this)", note) in ev
    assert Evidence("a/DemoApp.kt", 9, "deeper()", note) in ev
    assert not any("Bugly.init(this)" in e.text for e in ev)


def test_entry_snippet_without_oncreate_is_empty():
    assert entry_snippet("class A {\n  fun b() { c() }\n}\n", "a/A.kt") == []


def test_collect_shop_entry(tmp_path):
    facts = collect(make_shop(tmp_path), {}, {})
    assert facts.manifest_ok is True
    assert len(facts.entry_snippets) == 1
    assert any(e.file == SHOP_KT and e.line == 1 and "JPushInterface.init(this)" in e.text
               for e in facts.entry_snippets[0])


def test_collect_launcher_activity_fully_qualified(tmp_path):
    write(tmp_path / MANIFEST, f"""<manifest {NS} package="com.x">
  <application>
    <activity android:name="com.x.MainActivity" android:exported="true">
      {LAUNCHER}
    </activity>
    <activity android:name="com.x.OtherActivity"/>
  </application>
</manifest>""")
    write(tmp_path / "app/src/main/java/com/x/MainActivity.java",
          "public class MainActivity extends Activity {\n"
          "    @Override\n    protected void onCreate(Bundle b)\n    {\n"
          "        super.onCreate(b);\n        Bugly.init(this);\n    }\n}\n")
    write(tmp_path / "app/src/main/java/com/x/OtherActivity.java",
          "public class OtherActivity extends Activity {\n  void onCreate(Bundle b) { x(); }\n}\n")
    facts = collect(tmp_path, {}, {})
    assert len(facts.entry_snippets) == 1
    assert any(e.line == 6 and e.text == "Bugly.init(this);" for e in facts.entry_snippets[0])


def test_collect_activity_alias_target(tmp_path):
    write(tmp_path / MANIFEST, f"""<manifest {NS}><application>
    <activity android:name=".MainActivity"/>
    <activity-alias android:name=".Alias" android:targetActivity=".MainActivity">{LAUNCHER}</activity-alias>
</application></manifest>""")
    write(tmp_path / "app/src/main/java/MainActivity.kt", "class MainActivity { override fun onCreate() { go() } }")
    assert len(collect(tmp_path, {}, {}).entry_snippets) == 1


def test_collect_class_found_by_content(tmp_path):
    write(tmp_path / MANIFEST, f'<manifest {NS}><application android:name=".ShopApp"/></manifest>')
    write(tmp_path / "app/src/main/java/Apps.kt", "class ShopApp : Application() {\n  override fun onCreate() {\n    go()\n  }\n}\n")
    facts = collect(tmp_path, {}, {})
    assert facts.entry_snippets == [[Evidence("app/src/main/java/Apps.kt", 3, "go()")]]


def test_collect_skips_test_sources_and_comments(tmp_path):
    make_shop(tmp_path)
    write(tmp_path / SHOP_KT, "class ShopApp : Application() {\n  override fun onCreate() {\n"
                              "    // 同意\n    JPushInterface.init(this) /* 隐私 */\n  }\n}\n")
    write(tmp_path / "app/src/test/java/ShopApp.kt", "class ShopApp { fun onCreate() { testOnly() } }")
    write(tmp_path / "app/src/androidTest/java/X.kt", "class X")
    write(tmp_path / "app/src/testDebug/java/Y.kt", "class Y")
    facts = collect(tmp_path, {}, {})
    assert not any(k for k in facts.files if "/src/test" in k or "/src/androidTest" in k)
    assert SHOP_KT in facts.files and "app/src/main/AndroidManifest.xml" in facts.files
    assert len(facts.entry_snippets) == 1
    ev = facts.entry_snippets[0]
    assert [e.text for e in ev] == ["JPushInterface.init(this)"]
    assert not any("同意" in e.text or "隐私" in e.text or "testOnly" in e.text for e in ev)


def test_collect_broken_manifest(tmp_path):
    write(tmp_path / MANIFEST, "<manifest>\n<application>")
    facts = collect(tmp_path, {}, {})
    assert facts.manifest_ok is False
    err = facts.parse_errors[0]
    assert err.file == MANIFEST and err.line >= 1
    assert err.text.startswith("AndroidManifest.xml 无法解析")


def test_collect_xml_declaration_and_bom(tmp_path):
    make_shop(tmp_path)
    write(tmp_path / MANIFEST, '<?xml version="1.0" encoding="utf-8"?>\n' + SHOP_MANIFEST, "utf-8-sig")
    facts = collect(tmp_path, {}, {})
    assert facts.manifest_ok is True and len(facts.entry_snippets) == 1


def test_collect_entry_class_missing(tmp_path):
    write(tmp_path / MANIFEST, f'<manifest {NS}><application android:name=".Missing"/></manifest>')
    write(tmp_path / "app/src/main/java/A.kt", "class A { fun onCreate() { a() } }")
    facts = collect(tmp_path, {}, {})
    assert facts.entry_snippets == [] and facts.manifest_ok is True


def test_collect_placeholder_name_does_not_crash(tmp_path):
    write(tmp_path / MANIFEST, f'<manifest {NS}><application android:name="${{applicationName}}"/></manifest>')
    assert collect(tmp_path, {}, {}).entry_snippets == []


def test_entry_snippet_does_not_expand_member_calls():
    text = "class A {\n  fun onCreate() {\n    client.start()\n  }\n  fun start() {\n    Bugly.init(this)\n  }\n}\n"
    assert [e.text for e in entry_snippet(text, "a/A.kt")] == ["client.start()"]


def test_collect_entry_without_oncreate_adds_no_snippet(tmp_path):
    write(tmp_path / MANIFEST, f'<manifest {NS}><application><activity android:name=".MainActivity">'
                               f'{LAUNCHER}</activity></application></manifest>')
    write(tmp_path / "android/app/src/main/kotlin/MainActivity.kt", "class MainActivity: FlutterActivity()\n")
    assert collect(tmp_path, {}, {}).entry_snippets == []


def test_collect_prefers_file_named_after_class(tmp_path):
    make_shop(tmp_path)
    write(tmp_path / "app/src/main/java/a/Docs.kt", 'val s = "class ShopApp"\n')
    assert len(collect(tmp_path, {}, {}).entry_snippets) == 1


def test_extract_body_kotlin_extension_function():
    text = "fun a() { super.initSdk() }\nprivate fun Application.initSdk() {\n  JPushInterface.init(this)\n}\n"
    assert "JPushInterface.init(this)" in body(text, "initSdk")


def test_extract_body_expression_body_block():
    text = "private fun initSdk() = run {\n    JPushInterface.init(this)\n}\nfun other() {\n  b()\n}\n"
    b = body(text, "initSdk")
    assert "JPushInterface.init(this)" in b and "b()" not in b


def test_extract_body_delegation_and_record_are_not_declarations():
    assert extract_body("class App : Application(), Foo by Bar() {\n  fun x() {}\n}", "Bar") is None
    assert extract_body("record Point(int x, int y) {\n  void a() {}\n}", "Point") is None


def test_collect_empty_class_name_is_ignored(tmp_path):
    write(tmp_path / MANIFEST, f'<manifest {NS}><application android:name="com.x."/></manifest>')
    write(tmp_path / "app/src/main/java/A.kt", "class A { fun onCreate() { a() } }")
    assert collect(tmp_path, {}, {}).entry_snippets == []


def test_entry_snippet_expands_this_receiver_call():
    text = ("class ShopApp : Application() { override fun onCreate() { this.initPush() }; "
            "fun initPush() { JPushInterface.init(this) } }\n")
    assert Evidence("a/ShopApp.kt", 1, "JPushInterface.init(this)", "经 initPush() 调用") in entry_snippet(text, "a/ShopApp.kt")


def test_collect_same_simple_name_resolved_by_module(tmp_path):
    # 没有 package 可比时（相对类名、Manifest 无 package 属性、源码无 package 行），取 Manifest 所在模块里的类。
    for mod in ("alpha", "beta"):
        write(tmp_path / f"{mod}/src/main/AndroidManifest.xml", f'<manifest {NS}><application android:name=".App"/></manifest>')
        write(tmp_path / f"{mod}/src/main/java/App.kt", f"class App {{ fun onCreate() {{ {mod}() }} }}")
    texts = sorted(e.file + ":" + e.text for s in collect(tmp_path, {}, {}).entry_snippets for e in s)
    assert texts == ["alpha/src/main/java/App.kt:alpha()", "beta/src/main/java/App.kt:beta()"]


def test_collect_entry_package_wins_over_module(tmp_path):
    # 入口类在库模块里：全限定名的 package 优先于「同模块」，app 模块里同名不同包的类不算。
    write(tmp_path / MANIFEST, f'<manifest {NS} package="com.x"><application android:name="com.core.App"/></manifest>')
    write(tmp_path / "app/src/main/java/com/x/App.kt", "package com.x\nclass App { fun onCreate() { wrong() } }")
    write(tmp_path / "core/src/main/java/com/core/App.java",
          "package com.core;\nclass App { void onCreate() { right(); } }")
    assert [[e.text for e in s] for s in collect(tmp_path, {}, {}).entry_snippets] == [["right();"]]
