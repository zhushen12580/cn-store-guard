from pathlib import Path

import pytest

from cnguard.android import AndroidFacts, collect
from cnguard.checks import evaluate
from cnguard.project import Evidence
from cnguard.rules import load_data_types

DATA_TYPES = load_data_types()
MANIFEST = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.example.p">\n'
            '    <application android:name=".App" />\n</manifest>\n')
SRC = "app/src/main/java/com/example/p/Api.kt"

# 每种有 android_apis 的信息类型一行示例代码。
SAMPLES = {
    "device_id": "val imei = tm.getImei(0)",
    "android_id": "Settings.Secure.getString(cr, Settings.Secure.ANDROID_ID)",
    "mac": "val mac = wifiInfo.getMacAddress()",
    "serial": "val sn = Build.getSerial()",
    "app_list": "val apps = pm.getInstalledApplications(0)",
    "process_list": "am.getRunningAppProcesses()",
    "clipboard": "val clip = cm.getPrimaryClip()",
    "location": "lm.requestLocationUpdates(provider, 0L, 0f, listener)",
    "camera": "val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)",
    "microphone": "val rec = AudioRecord(source, rate, ch, fmt, size)",
    "contacts": "cr.query(ContactsContract.Contacts.CONTENT_URI, null, null, null, null)",
    "sms": 'cr.query(Uri.parse("content://sms/inbox"), null, null, null, null)',
    "call_log": "cr.query(CallLog.Calls.CONTENT_URI, null, null, null, null)",
    "photos": "cr.query(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, null, null, null, null)",
    "bluetooth": "val bt = BluetoothAdapter.getDefaultAdapter()",
    "calendar": "cr.query(CalendarContract.Events.CONTENT_URI, null, null, null, null)",
}


def scan(root, files):
    for name, content in {"app/src/main/AndroidManifest.xml": MANIFEST, **files}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, "utf-8")
    return collect(root, {}, DATA_TYPES)


def test_samples_cover_every_android_type():
    assert set(SAMPLES) == {k for k, t in DATA_TYPES.items() if t["android_apis"]}


@pytest.mark.parametrize("type_id", sorted(SAMPLES))
def test_each_type_detected(tmp_path, type_id):
    facts = scan(tmp_path, {SRC: f"fun f() {{\n    {SAMPLES[type_id]}\n}}\n"})
    assert facts.api_calls == {type_id: [Evidence(SRC, 2, SAMPLES[type_id])]}


def test_java_and_kotlin_property_forms(tmp_path):
    facts = scan(tmp_path, {
        "app/src/main/java/A.java": "String s = Build.SERIAL;\nClipData c = cm.getPrimaryClip();\n",
        "app/src/main/java/B.kt": ("val c = clipboard.primaryClip\nval imei = tm.imei\nval imsi = tm.subscriberId\n"
                                   "val mac = wifiInfo.macAddress\nval hw = nif.hardwareAddress\n"
                                   "val ps = am.runningAppProcesses\nval id = user.deviceId\n"),
    })
    assert {k: [(e.file, e.line) for e in v] for k, v in facts.api_calls.items()} == {
        "serial": [("app/src/main/java/A.java", 1)],
        "clipboard": [("app/src/main/java/A.java", 2), ("app/src/main/java/B.kt", 1)],
        "device_id": [("app/src/main/java/B.kt", 2), ("app/src/main/java/B.kt", 3)],
        "mac": [("app/src/main/java/B.kt", 4), ("app/src/main/java/B.kt", 5)],
        "process_list": [("app/src/main/java/B.kt", 6)],
    }


def test_clipboard_writes_not_reported(tmp_path):
    facts = scan(tmp_path, {SRC: ('cm.primaryClip = ClipData.newPlainText("a", s)\ncm.setPrimaryClip(clip)\n'
                                  "if (cm.primaryClip == null) return\n")})
    assert facts.api_calls == {"clipboard": [Evidence(SRC, 3, "if (cm.primaryClip == null) return")]}


def test_test_dirs_comments_imports_and_xml_ignored(tmp_path):
    facts = scan(tmp_path, {
        "app/src/test/java/T.kt": "val id = Settings.Secure.ANDROID_ID\n",
        "app/src/androidTest/java/T.kt": "pm.getInstalledPackages(0)\n",
        SRC: "import android.provider.ContactsContract\n// tm.getImei(0)\n/* cm.getPrimaryClip() */\n",
        "app/src/main/res/values/strings.xml": "<resources><string name=\"a\">ANDROID_ID</string></resources>\n",
    })
    assert facts.api_calls == {}


def rule(check, **params):
    return {"id": "R-1", "title": "R-1", "platform": "android", "severity": "yellow", "check": check,
            "params": params, "detection": "", "fix": "", "references": []}


def run(rule_, **facts):
    f = evaluate([rule_], AndroidFacts(root=Path("."), **facts), None, None, {}, DATA_TYPES)[0]
    return f.status, f.evidence, f.message


EV = Evidence("a.kt", 3, "Settings.Secure.ANDROID_ID")


def test_sensitive_api_hit_and_pass():
    assert run(rule("sensitive_api", data_type="android_id"), api_calls={"android_id": [EV]}) == ("yellow", (EV,), "")
    assert run(rule("sensitive_api", data_type="mac"), api_calls={"android_id": [EV]}) == ("green", (), "")


FILES = {"app/A.kt": ["val a = 1", "web.setWebContentsDebuggingEnabled(true)"],
         "app/B.java": ["web.setWebContentsDebuggingEnabled(true);"],
         "app/res/values/strings.xml": ["<string>隐私政策</string>"]}


def test_source_pattern_hit_and_pass():
    r = rule("source_pattern", patterns=[r"setWebContentsDebuggingEnabled\(true\)"], extensions=[".kt"])
    assert run(r, files=FILES) == ("yellow", (Evidence("app/A.kt", 2, "web.setWebContentsDebuggingEnabled(true)"),), "")
    r = rule("source_pattern", patterns=[r"setWebContentsDebuggingEnabled\(true\)"], extensions=[".xml"])
    assert run(r, files=FILES) == ("green", (), "")


def test_text_absent_hit_and_pass():
    assert run(rule("text_absent", patterns=["隐私政策", "(?i)privacy[ _-]?policy"]), files=FILES)[0] == "green"
    assert run(rule("text_absent", patterns=["隐私协议", "(?i)privacy[ _-]?policy"]), files=FILES) == (
        "yellow", (), "未在源码和资源文件中找到：隐私协议、(?i)privacy[ _-]?policy")


def test_source_pattern_matches_across_lines():
    # 和 wx 接口调用一样，跨行写的调用也要命中，证据指向开始的行；^ 仍按行锚定。
    files = {"p/a.js": ["const x = 1", "wx.getClipboardData", "  ({ success() {} }); wx.getClipboardData()"]}
    r = rule("source_pattern", patterns=[r"wx\.getClipboardData\s*\(", r"^\s*\(\{"], extensions=[".js"])
    assert run(r, files=files) == ("yellow", (Evidence("p/a.js", 2, "wx.getClipboardData"),
                                              Evidence("p/a.js", 3, "({ success() {} }); wx.getClipboardData()")), "")


def test_source_pattern_leading_whitespace_skips_blank_lines():
    # 开头的 \s* 会吃掉前面空行的换行，证据要指向第一个非空白字符所在的行，而不是空行。
    files = {"app/A.kt": ["", "", "  web.setWebContentsDebuggingEnabled(true)"]}
    r = rule("source_pattern", patterns=[r"^\s*web\.setWebContentsDebuggingEnabled\(true\)"], extensions=[".kt"])
    assert run(r, files=files) == ("yellow", (Evidence("app/A.kt", 3, "web.setWebContentsDebuggingEnabled(true)"),), "")


def test_source_pattern_absolute_anchors_stay_per_line():
    # 已有自定义规则里的 \A、\Z 一直按行锚定，跨行匹配不能让它们只认文件开头和结尾。
    files = {"app/A.kt": ["", "  web.setWebContentsDebuggingEnabled(true)", "val a = 1"]}
    r = rule("source_pattern", patterns=[r"\A[ \t]*web\.setWebContentsDebuggingEnabled\(true\)\Z"], extensions=[".kt"])
    assert run(r, files=files) == ("yellow", (Evidence("app/A.kt", 2, "web.setWebContentsDebuggingEnabled(true)"),), "")


def test_source_pattern_empty_file_has_no_lines_to_report():
    # 能匹配空串的规则遇到空文件时不出证据；收集器把空文件存成 [""]（"".split("\n")）。
    files = {"app/E.kt": [""], "app/A.kt": ["val a = 1"]}
    r = rule("source_pattern", patterns=["^"], extensions=[".kt"])
    assert run(r, files=files) == ("yellow", (Evidence("app/A.kt", 1, "val a = 1"),), "")
