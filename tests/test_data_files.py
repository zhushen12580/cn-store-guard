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


TYPE_FIELDS = ("id", "name", "android_permissions", "android_apis", "mp_apis", "policy_keywords")
TYPES = {t["id"]: t for t in json.loads((DATA_DIR / "data-types.json").read_text("utf-8"))["types"]}
LOCATION_APIS = ["getFuzzyLocation", "getLocation", "onLocationChange", "startLocationUpdate",
                 "startLocationUpdateBackground", "chooseLocation", "choosePoi", "chooseAddress"]


def test_data_types_required_ids():
    assert {"device_id", "android_id", "mac", "serial", "app_list", "process_list", "clipboard", "location",
            "camera", "microphone", "contacts", "sms", "call_log", "storage", "photos", "phone_number",
            "bluetooth", "calendar"} <= set(TYPES)


def test_data_types_key_values():
    assert TYPES["photos"]["name"] == "相册/相机" and TYPES["clipboard"]["name"] == "剪贴板"
    assert "相机" in TYPES["camera"]["policy_keywords"]
    assert TYPES["location"]["mp_apis"] == LOCATION_APIS
    assert TYPES["android_id"]["android_apis"] == [r"\bANDROID_ID\b"]
    assert "android.permission.READ_PHONE_STATE" in TYPES["device_id"]["android_permissions"]
    assert TYPES["phone_number"]["mp_apis"] == ["open-type:getPhoneNumber", "open-type:getRealtimePhoneNumber"]


def test_data_types_fields():
    for t in TYPES.values():
        assert tuple(t) == TYPE_FIELDS, t["id"]
        assert isinstance(t["name"], str) and t["name"], t["id"]
        assert all(isinstance(t[f], list) and all(isinstance(x, str) and x for x in t[f]) for f in TYPE_FIELDS[2:])
        assert all(p.startswith("android.permission.") for p in t["android_permissions"]), t["id"]
        for p in t["android_apis"]:
            re.compile(p)
        assert t["policy_keywords"] and all(k == k.lower() for k in t["policy_keywords"]), t["id"]


RULES_DOC = json.loads((DATA_DIR / "rejection-patterns.json").read_text("utf-8"))
RULES = {r["id"]: r for r in RULES_DOC["rules"]}
SOURCES = RULES_DOC["sources"]
# spec「必备规则」：ID → (severity, check, params 子集)
REQUIRED = {
    "AND-001": ("red", "pre_consent", {"target": "sensitive_api"}),
    "AND-002": ("red", "pre_consent", {"target": "sdk_init"}),
    "AND-003": ("yellow", "sensitive_api", {"data_type": "device_id"}),
    "AND-004": ("yellow", "sensitive_api", {"data_type": "android_id"}),
    "AND-005": ("yellow", "sensitive_api", {"data_type": "mac"}),
    "AND-006": ("yellow", "sensitive_api", {"data_type": "app_list"}),
    "AND-007": ("yellow", "sensitive_api", {"data_type": "clipboard"}),
    "AND-008": ("yellow", "sensitive_api", {"data_type": "serial"}),
    "AND-009": ("yellow", "sensitive_api", {"data_type": "process_list"}),
    "AND-010": ("yellow", "manifest_permission", {}),
    "AND-011": ("yellow", "manifest_permission", {}),
    "AND-012": ("yellow", "manifest_permission", {}),
    "AND-013": ("yellow", "manifest_permission", {}),
    "AND-020": ("red", "policy_undisclosed", {"subject": "permission"}),
    "AND-021": ("red", "policy_undisclosed", {"subject": "sdk"}),
    "AND-022": ("red", "policy_undisclosed", {"subject": "data_type"}),
    "AND-023": ("yellow", "text_absent", {}),
    "MP-001": ("red", "mp_private_info_undeclared", {}),
    "MP-002": ("red", "mp_location_conflict", {}),
    "MP-003": ("red", "mp_background_location", {}),
    "MP-004": ("yellow", "mp_permission_desc", {}),
    "MP-005": ("yellow", "mp_privacy_authorization", {}),
    "MP-006": ("red", "policy_undisclosed", {"subject": "data_type"}),
    "MP-007": ("yellow", "source_pattern", {}),
    "MP-008": ("yellow", "source_pattern", {}),
}
SPEC_DOC_NO = {
    "miit-164": "工信部信管函〔2020〕164号", "cac-191": "国信办秘字〔2019〕191号", "cac-14": "国信办秘字〔2021〕14号",
    "gbt-41391": "GB/T 41391-2022", "miit-26": "工信部信管函〔2023〕26号", "miit-105": "工信部信管〔2023〕105号",
}


def test_rule_counts():
    assert 30 <= len(RULES_DOC["rules"]) <= 50
    assert sum(1 for r in RULES_DOC["rules"] if r["check"] != "manual") >= 20
    assert len(RULES) == len(RULES_DOC["rules"])


def test_required_rules():
    for rid, (severity, check, params) in REQUIRED.items():
        r = RULES[rid]
        assert (r["severity"], r["check"]) == (severity, check), rid
        assert params.items() <= r["params"].items(), rid
    perms = {rid: set(RULES[rid]["params"]["permissions"]) for rid in ("AND-010", "AND-011", "AND-012", "AND-013")}
    assert "android.permission.QUERY_ALL_PACKAGES" in perms["AND-010"]
    assert "android.permission.READ_PHONE_STATE" in perms["AND-011"]
    assert "android.permission.ACCESS_BACKGROUND_LOCATION" in perms["AND-012"]
    assert {"android.permission.READ_SMS", "android.permission.READ_CALL_LOG"} <= perms["AND-013"]
    assert any(re.search(p, "wx.getClipboardData({") for p in RULES["MP-007"]["params"]["patterns"])
    for call in ("wx.getUserProfile({", "wx.getUserInfo({"):
        assert any(re.search(p, call) for p in RULES["MP-008"]["params"]["patterns"]), call


def test_every_rule_has_fix_and_resolvable_refs():
    for r in RULES_DOC["rules"]:
        assert r["fix"].strip() and r["detection"].strip(), r["id"]
        assert r["references"], r["id"]
        for ref in r["references"]:
            assert ref["source"] in SOURCES, (r["id"], ref)
            assert "clause" not in ref, r["id"]
    for r in RULES_DOC["rules"]:
        if r["check"] == "manual":
            assert r["severity"] == "yellow" and r["params"] == {}, r["id"]


def test_sources_cover_spec_documents():
    assert {"miit-164", "cac-191", "cac-14", "pipl", "gbt-41391", "tc260-sdk", "tc260-perm", "miit-26",
            "miit-105", "wx-privacy", "wx-appjson"} <= set(SOURCES)
    for sid, doc_no in SPEC_DOC_NO.items():
        assert SOURCES[sid]["doc_no"] == doc_no, sid
    assert SOURCES["cac-14"]["title"] == "常见类型移动互联网应用程序必要个人信息范围规定"
    assert SOURCES["miit-26"]["title"] == "工业和信息化部关于进一步提升移动互联网应用服务能力的通知"
    used = {ref["source"] for r in RULES_DOC["rules"] for ref in r["references"]}
    assert used == set(SOURCES)


def test_gen_items_present():
    titles = " ".join(r["title"] for r in RULES_DOC["rules"] if r["id"].startswith("GEN-"))
    for word in ("备案", "4 次", "注销", "撤回", "拒绝权限", "摇一摇", "个性化推荐", "SDK 清单", "默认勾选",
                 "ContentProvider", "隐私保护指引"):
        assert word in titles, word
