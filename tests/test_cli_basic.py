import runpy, sys
import pytest
from helpers import SCAN, run_scan

def test_version_prints_tool_and_version():
    r = run_scan("--version")
    assert r.returncode == 0 and "cn-store-guard 0.1.0" in r.stdout

def test_no_args_prints_usage_and_exits_2():
    r = run_scan()
    assert r.returncode == 2 and "用法" in r.stdout + r.stderr

def test_old_python_is_rejected(monkeypatch, capsys):
    monkeypatch.setattr(sys, "version_info", (3, 10, 0))
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(SCAN), run_name="__main__")
    assert e.value.code == 2 and "需要 Python 3.11+" in capsys.readouterr().err

def test_cnguard_importable():
    import cnguard
    assert (cnguard.TOOL, cnguard.VERSION) == ("cn-store-guard", "0.1.0")
