import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_readme_documents_usage_and_existing_examples():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.rstrip().splitlines()[-1] == "Built with Claude Code & Codex"

    for required in (
        r"skills\shangjia-audit\scripts\scan.py examples\android-demo",
        "python -m pytest",
        "--format json",
        r".claude\skills",
        r".agents\skills",
        "not legal advice",
        "anchor to that line",
    ):
        assert required in readme

    example_paths = re.findall(r"\bexamples[\\/][\w.\\/-]+", readme)
    assert example_paths
    for path in example_paths:
        assert (ROOT / path.replace("\\", "/")).exists(), path


def test_env_example_documents_every_env_var_the_scanner_reads():
    src = "\n".join(p.read_text("utf-8") for p in (ROOT / "skills/shangjia-audit/scripts").rglob("*.py"))
    used = set(re.findall(r"""(?:environ(?:\.get)?|getenv)[(\[]\s*["'](\w+)""", src))
    example = (ROOT / ".env.example").read_text("utf-8")
    assert used == {"NO_COLOR", "PYTHONIOENCODING"}
    for name in used:
        assert re.search(rf"^#\s*{name}=", example, re.M), name  # 可选项写成注释，运行 CLI 不需要 .env
