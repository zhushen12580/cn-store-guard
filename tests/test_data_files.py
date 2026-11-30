import json
import re

from cnguard.rules import DATA_DIR

FIELDS = ("id", "name", "vendor", "gradle", "imports", "files", "init_patterns", "compliant_patterns", "policy_names")
SDKS = json.loads((DATA_DIR / "sdk-catalog.json").read_text("utf-8"))["sdks"]


def test_catalog_size():
    assert len(SDKS) >= 20
    assert sum(1 for s in SDKS if s["init_patterns"]) >= 8


def test_catalog_fields():
    for s in SDKS:
        assert tuple(s) == FIELDS, s["id"]
        assert all(isinstance(s[f], str) and s[f] for f in FIELDS[:3]), s["id"]
        assert all(isinstance(s[f], list) and all(isinstance(x, str) and x for x in s[f]) for f in FIELDS[3:]), s["id"]
        assert s["policy_names"] and all(n == n.lower() for n in s["policy_names"]), s["id"]
        for p in s["init_patterns"] + s["compliant_patterns"]:
            re.compile(p)
    assert len({s["id"] for s in SDKS}) == len(SDKS)
