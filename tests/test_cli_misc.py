import copy, json, os, re, shutil, subprocess, sys
import pytest
from helpers import ROOT, SCAN, run_scan, scan_json

DEMO = ROOT / "examples" / "android-demo"
DEFAULT_RULES = ROOT / "skills/shangjia-audit/data/rejection-patterns.json"
LINE_RE = re.compile(r"^[A-Z]+-\d{3}  [红黄]  (自动|人工)  \S")


def test_help_chinese():
    r = run_scan("-h")
    assert r.returncode == 0
    for word in ("--policy", "--format", "-o", "--rules", "--no-color", "--list-rules", "--version", "示例", "用法"):
        assert word in r.stdout, word
    assert "国内应用市场与微信小程序上架前的隐私合规静态扫描" in r.stdout
    assert sum(line.startswith("  python ") for line in r.stdout.splitlines()) >= 2


def test_list_rules_text():
    r = run_scan("--list-rules")
    assert r.returncode == 0 and "Traceback" not in r.stderr
    lines = r.stdout.splitlines()
    bad = [line for line in lines if not LINE_RE.match(line)]
    assert not bad, bad
    assert 30 <= len(lines) <= 50
    assert sum("  自动  " in line for line in lines) >= 20


def test_list_rules_json():
    r = run_scan("--list-rules", "--format", "json")
    assert r.returncode == 0
    rules = json.loads(r.stdout)
    assert isinstance(rules, list)
    assert len(rules) == len(run_scan("--list-rules").stdout.splitlines())


def test_list_rules_ignores_path():
    r = run_scan("不存在的目录", "--list-rules")
    assert r.returncode == 0 and r.stdout.startswith("AND-001  ")


def test_list_rules_with_custom_rules(tmp_path):
    doc = json.loads(DEFAULT_RULES.read_text("utf-8"))
    x = copy.deepcopy(next(r for r in doc["rules"] if r["id"] == "AND-004"))
    x.update(id="X-001", check="source_pattern", severity="yellow", title="开启了 WebView 调试",
             params={"patterns": ["setWebContentsDebuggingEnabled\\(true\\)"], "extensions": [".java", ".kt"]})
    doc["rules"].append(x)
    f = tmp_path / "my-rules.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    r = run_scan("--list-rules", "--rules", f)
    assert r.returncode == 0
    assert "X-001  黄  自动  开启了 WebView 调试" in r.stdout.splitlines()


def test_input_errors(tmp_path):
    (tmp_path / "empty").mkdir()
    (tmp_path / "a.txt").write_text("x", "utf-8")
    cases = [
        (run_scan(tmp_path / "nope"), "路径不存在："),
        (run_scan(tmp_path / "empty"), "未识别到 Android 工程或微信小程序"),
        (run_scan(tmp_path / "a.txt"), "路径不是目录："),
        (run_scan(), "用法"),
    ]
    for r, msg in cases:
        assert r.returncode == 2, (msg, r.stderr)
        assert msg in r.stderr and "Traceback" not in r.stderr, r.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="cmd 的 < NUL 只在 Windows 上有")
def test_stdin_nul_cmd():
    p = subprocess.run(f'"{sys.executable}" "{SCAN}" examples\\android-demo < NUL', shell=True, cwd=ROOT,
                       capture_output=True, timeout=120)
    assert p.returncode == 1 and b"Traceback" not in p.stderr


def test_unicode_space_path(tmp_path):
    copy_dir = tmp_path / "我的 工程"
    shutil.copytree(DEMO, copy_dir)

    def key(report):
        return [(f["id"], f["status"], f["evidence"]) for f in report["findings"]]

    (c1, a), (c2, b) = scan_json(DEMO), scan_json(copy_dir)
    assert c1 == c2 == 1
    assert key(a) == key(b)


def test_gbk_stdout_does_not_crash(tmp_path):
    files = {
        "app/src/main/AndroidManifest.xml":
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.example.e">\n'
            '    <application android:name=".EmojiApp"/>\n</manifest>\n',
        "app/src/main/java/com/example/e/EmojiApp.kt":
            "class EmojiApp : Application() {\n    override fun onCreate() {\n        super.onCreate()\n"
            '        val s = "😀"; Settings.Secure.getString(cr, Settings.Secure.ANDROID_ID)\n    }\n}\n',
    }
    for name, content in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content, "utf-8")
    r = run_scan(tmp_path, env={"PYTHONIOENCODING": "gbk"}, encoding="gbk")
    assert r.returncode == 1, r.stderr
    assert "UnicodeEncodeError" not in r.stderr and "Traceback" not in r.stderr
    assert "[红] AND-001" in r.stdout and "EmojiApp.kt:4" in r.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="需要 Windows PowerShell 控制台")
def test_utf8_powershell_pipeline():
    command = """
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        $report = & $env:TEST_PYTHON $env:TEST_SCAN examples/android-demo | Out-String
        if ($LASTEXITCODE -ne 1 -or !$report.Contains('[红] AND-002') -or
            $report.Contains([char]27)) { exit 11 }
        $errorText = & $env:TEST_PYTHON $env:TEST_SCAN 2>&1 | Out-String
        if ($LASTEXITCODE -ne 2 -or !$errorText.Contains('用法')) { exit 12 }
        exit 0
    """
    env = {**os.environ, "TEST_PYTHON": sys.executable, "TEST_SCAN": str(SCAN)}
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    p = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], cwd=ROOT,
                       startupinfo=startup, creationflags=subprocess.CREATE_NEW_CONSOLE,
                       env=env, capture_output=True, timeout=30)
    assert p.returncode == 0, p.stderr
