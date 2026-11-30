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
