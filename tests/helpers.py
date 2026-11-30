import os, subprocess, sys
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
