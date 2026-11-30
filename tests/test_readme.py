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
    ):
        assert required in readme

    example_paths = re.findall(r"\bexamples[\\/][\w.\\/-]+", readme)
    assert example_paths
    for path in example_paths:
        assert (ROOT / path.replace("\\", "/")).exists(), path
