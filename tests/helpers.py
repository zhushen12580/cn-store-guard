import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / "skills" / "shangjia-audit" / "scripts" / "scan.py"

def run_scan(*args, cwd=ROOT, env=None, encoding="utf-8", script=SCAN):
    """以子进程运行 scan.py；env 里值为 None 的键会被删除。"""
    full = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    full.pop("NO_COLOR", None)
    for k, v in (env or {}).items():
        full.pop(k, None) if v is None else full.__setitem__(k, v)
    p = subprocess.run([sys.executable, str(script), *map(str, args)], cwd=cwd, env=full,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    return subprocess.CompletedProcess(p.args, p.returncode,
                                       p.stdout.decode(encoding, "replace"),
                                       p.stderr.decode(encoding, "replace"))

SHOP_APP = "class ShopApp : Application() { override fun onCreate() { super.onCreate(); JPushInterface.init(this) } }"
SHOP_MANIFEST = """<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.example.shop">
    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"/>
    <application android:name=".ShopApp"/>
</manifest>
"""

def make_shop(root, fixed=False):
    """按 spec 故事 3 写出 shop 工程；fixed=True 时是整改后的版本。"""
    root = Path(root)
    app = SHOP_APP.replace("JPushInterface.init(this)", "if (PrivacyStore.isAgreed(this)) JPushInterface.init(this)") if fixed else SHOP_APP
    policy = "我们会在您使用附近门店功能时收集您的位置信息。\n"
    if fixed:
        policy += "我们使用极光推送 SDK 向您发送通知。\n"
    for name, content in {
        "app/src/main/AndroidManifest.xml": SHOP_MANIFEST,
        "app/src/main/java/com/example/shop/ShopApp.kt": app + "\n",
        "app/build.gradle": "dependencies { implementation 'cn.jiguang.sdk:jpush:5.4.0' }\n",
        "policy.txt": policy,
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, "utf-8")
    return root

def line_of(path, needle):
    """needle 第一次出现的行号（从 1 开始）。"""
    lines = Path(path).read_text("utf-8").splitlines()
    return next(i for i, line in enumerate(lines, 1) if needle in line)

def scan_json(*args, **kw):
    """以 --format json 运行 scan.py，返回 (退出码, 解析后的报告)。"""
    r = run_scan(*args, "--format", "json", **kw)
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, json.loads(r.stdout)

def by_id(report, rule_id):
    found = [f for f in report["findings"] if f["id"] == rule_id]
    assert found, f"报告里没有 {rule_id}"
    return found[0]

def ev_texts(finding):
    return [e["text"] for e in finding["evidence"]]
