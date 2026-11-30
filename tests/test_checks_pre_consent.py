from pathlib import Path
from cnguard.android import AndroidFacts
from cnguard.checks import MANIFEST_FAIL_NOTE, SOFT_NOTE, evaluate
from cnguard.project import Evidence

CATALOG = {
    "umeng": {"id": "umeng", "init_patterns": [r"UMConfigure\.\w*[iI]nit\("], "compliant_patterns": [r"UMConfigure\.preInit\("]},
    "jpush": {"id": "jpush", "init_patterns": [r"JPushInterface\.init\("], "compliant_patterns": []},
}
DATA_TYPES = {"android_id": {"id": "android_id", "android_apis": [r"\bANDROID_ID\b"]}}


def rule(rid, check="pre_consent", platform="android", **params):
    return {"id": rid, "title": rid, "platform": platform, "severity": "red", "check": check,
            "params": params, "detection": f"{rid} 的检测说明", "fix": "", "references": []}


AND001 = rule("AND-001", target="sensitive_api")
AND002 = rule("AND-002", target="sdk_init")


def run(*snippets, rules=(AND001, AND002), manifest_ok=True):
    facts = AndroidFacts(root=Path("."), entry_snippets=[list(s) for s in snippets], manifest_ok=manifest_ok)
    return {f.rule["id"]: f for f in evaluate(list(rules), facts, None, None, CATALOG, DATA_TYPES)}


def test_sdk_init_without_consent_is_red():
    ev = Evidence("a.kt", 3, "UMConfigure.init(this)")
    f = run([ev])["AND-002"]
    assert f.status == "red" and f.evidence == (ev,) and f.message == ""


def test_sdk_init_with_consent_is_yellow():
    f = run([Evidence("a.kt", 1, "if (PrivacyStore.isAgreed(this)) JPushInterface.init(this)")])["AND-002"]
    assert f.status == "yellow" and f.message == SOFT_NOTE


def test_compliant_line_is_ignored():
    f = run([Evidence("a.kt", 1, "UMConfigure.preInit(this)")])["AND-002"]
    assert f.status == "green" and f.evidence == ()


def test_sensitive_api_target():
    res = run([Evidence("a.kt", 5, "Settings.Secure.getString(cr, Settings.Secure.ANDROID_ID)")])
    assert res["AND-001"].status == "red" and res["AND-001"].evidence[0].line == 5
    assert res["AND-002"].status == "green"


def test_red_wins_across_snippets():
    a = Evidence("a.kt", 2, "JPushInterface.init(this)")
    b = Evidence("b.kt", 7, "if (agreed) UMConfigure.init(this)")
    f = run([a], [b])["AND-002"]
    assert f.status == "red" and f.evidence == (a, b)


def test_all_hits_in_consent_snippets_is_yellow():
    a = [Evidence("a.kt", 1, "if (!consent()) return"), Evidence("a.kt", 2, "JPushInterface.init(this)", "经 x() 调用")]
    assert run(a)["AND-002"].status == "yellow"


def test_manifest_failure_is_manual():
    res = run([Evidence("a.kt", 3, "UMConfigure.init(this)")], manifest_ok=False)
    assert {res[i].status for i in res} == {"manual"} and res["AND-002"].message == MANIFEST_FAIL_NOTE


def test_manual_rule_uses_detection():
    gen = rule("GEN-001", check="manual", platform="common")
    f = run(rules=[gen])["GEN-001"]
    assert f.status == "manual" and f.message == gen["detection"]


def test_inapplicable_platform_skipped():
    mp = rule("MP-X", check="manual", platform="miniprogram")
    res = run(rules=[AND002, mp])
    assert list(res) == ["AND-002"]


def test_common_rule_needs_some_project():
    gen = rule("GEN-001", check="manual", platform="common")
    assert evaluate([gen], None, None, None, CATALOG, DATA_TYPES) == []
