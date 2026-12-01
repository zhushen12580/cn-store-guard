import json, os, shutil, subprocess, sys
from coverage import CoverageData
from helpers import ROOT, run_scan

SKILL_DIR = ROOT / "skills" / "shangjia-audit"
SKILL_MD = SKILL_DIR / "SKILL.md"
TRIGGERS = ("上架", "隐私合规", "华为", "小米", "OPPO", "vivo", "应用宝", "微信小程序", "同意前采集", "SDK", "隐私政策")
WORKFLOW = ("确认工程路径和政策文件", "运行", "先按红、再按黄解释问题（带文件:行号）",
            "提出修改方案，用户确认后才改文件", "把人工核查项逐条交给用户确认", "输出整改清单表格")


def frontmatter(text):
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    return dict(line.split(": ", 1) for line in lines[1:end])


def check_frontmatter(text):
    meta = frontmatter(text)
    assert set(meta) == {"name", "description"}
    assert meta["name"] == "shangjia-audit"
    assert 0 < len(meta["description"]) <= 1024
    for word in TRIGGERS:
        assert word in meta["description"], word


def test_frontmatter():
    check_frontmatter(SKILL_MD.read_text("utf-8"))


def test_body():
    text = SKILL_MD.read_text("utf-8")
    assert len(text.splitlines()) <= 150
    for word in ("scan.py", "--format json", "python3", "退出码", "未经用户确认不修改文件", "不构成法律意见",
                 "summary", "findings", "evidence", "fix", "inventory", "| 级别 | 规则 | 位置 | 问题 | 修改建议 | 状态 |"):
        assert word in text, word
    body = text[text.index("工作流"):]
    positions = [body.index(phrase) for phrase in WORKFLOW]
    assert positions == sorted(positions), positions


def test_skill_dir_is_self_contained(tmp_path):
    copies = [tmp_path / "agenthome" / home / "skills" / "shangjia-audit" for home in (".claude", ".agents")]
    for dest in copies:
        shutil.copytree(SKILL_DIR, dest, ignore=shutil.ignore_patterns("__pycache__"))
        out = tmp_path / "r.json"
        out.unlink(missing_ok=True)
        r = run_scan(ROOT / "examples/android-demo", "--format", "json", "-o", out,
                     cwd=tmp_path, script=dest / "scripts" / "scan.py",
                     env={k: None for k in os.environ if k.startswith("COV_CORE_")})
        assert r.returncode == 1, r.stderr
        assert "Traceback" not in r.stderr
        assert json.loads(out.read_text("utf-8"))["summary"]["red"] >= 1
    texts = [(dest / "SKILL.md").read_text("utf-8") for dest in copies]
    assert texts[0] == texts[1]
    check_frontmatter(texts[0])


def test_coverage_ignores_skill_copies(tmp_path):
    """自定义 --basetemp 跑覆盖率时，技能副本不能计入（定向复查 878d852）。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("COV_CORE_")}
    env.update(COVERAGE_FILE=str(tmp_path / ".coverage"), PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "--basetemp", str(tmp_path / "bt"), "--cov=cnguard", "--cov-report=term",
                        "tests/test_skill.py::test_skill_dir_is_self_contained"],
                       cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "agenthome" not in r.stdout, r.stdout
    data = CoverageData(str(tmp_path / ".coverage"))
    data.read()
    assert not [f for f in data.measured_files() if "agenthome" in f], sorted(data.measured_files())
