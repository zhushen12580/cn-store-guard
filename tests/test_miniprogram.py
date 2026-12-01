import json
from pathlib import Path

import pytest

from cnguard.checks import APPJSON_FAIL_NOTE, evaluate
from cnguard.miniprogram import LOCATION_APIS, PAGES_INVALID, SCOPE_LOCATION_APIS, MiniProgramFacts, collect
from cnguard.project import Evidence
from cnguard.rules import load_data_types

DATA_TYPES = load_data_types()
APP = '{"pages":["pages/index/index"]}'


def write(path: Path, text: str, encoding="utf-8") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding)
    return path


def mp(tmp_path, js="", wxml="", app=APP, root="", app_encoding="utf-8"):
    base = tmp_path / root if root else tmp_path
    write(base / "app.json", app, app_encoding)
    if js:
        write(base / "pages/index/index.js", js)
    if wxml:
        write(base / "pages/index/index.wxml", wxml)
    return collect(tmp_path, base, DATA_TYPES)


def test_constants():
    assert set(LOCATION_APIS) == {"getFuzzyLocation", "getLocation", "onLocationChange", "startLocationUpdate",
                                  "startLocationUpdateBackground", "chooseLocation", "choosePoi", "chooseAddress"}
    assert set(SCOPE_LOCATION_APIS) == {"getLocation", "getFuzzyLocation", "onLocationChange", "startLocationUpdate",
                                        "startLocationUpdateBackground"}


def test_wx_call_line(tmp_path):
    f = mp(tmp_path, js="Page({\n  onLoad() {\n    wx.getLocation({type:'gcj02'})\n  }\n})\n")
    assert f.calls["getLocation"] == [Evidence("pages/index/index.js", 3, "wx.getLocation({type:'gcj02'})")]
    assert f.files["pages/index/index.js"][2].strip() == "wx.getLocation({type:'gcj02'})"


def test_commented_call_ignored(tmp_path):
    f = mp(tmp_path, js="// wx.getLocation(\n/* wx.getClipboardData() */\n",
           wxml="<!-- <camera/> -->\n")
    assert f.calls == {} and f.api_calls == {}


def test_open_type_split_and_privacy_handled(tmp_path):
    f = mp(tmp_path, wxml='<button open-type="getPhoneNumber|agreePrivacyAuthorization">同意</button>\n')
    assert set(f.calls) == {"open-type:getPhoneNumber", "open-type:agreePrivacyAuthorization"}
    assert f.privacy_handled is True
    assert f.api_calls["phone_number"][0].line == 1


@pytest.mark.parametrize("js", ["wx.onNeedPrivacyAuthorization(r => r())", "wx.requirePrivacyAuthorize({})",
                                "wx.getPrivacySetting({})"])
def test_privacy_markers(tmp_path, js):
    assert mp(tmp_path, js=js).privacy_handled is True


def test_no_privacy_marker(tmp_path):
    assert mp(tmp_path, js="wx.getLocation({})").privacy_handled is False


def test_camera_component(tmp_path):
    f = mp(tmp_path, wxml='<view>\n<camera device-position="back"></camera>\n</view>\n')
    assert f.calls["component:camera"] == [Evidence("pages/index/index.wxml", 2, '<camera device-position="back"></camera>')]
    assert "camera" in f.api_calls


def test_api_calls_mapped(tmp_path):
    f = mp(tmp_path, js="wx.getLocation({})\nwx.getClipboardData({})\nwx.request({})\n")
    assert set(f.api_calls) == {"location", "clipboard"}
    assert f.api_calls["clipboard"] == [Evidence("pages/index/index.js", 2, "wx.getClipboardData({})")]
    assert "request" in f.calls


def test_miniprogram_root_prefix(tmp_path):
    f = mp(tmp_path, js="wx.getLocation({})", root="miniprogram")
    assert list(f.files) == ["miniprogram/pages/index/index.js"]
    assert f.app_json == "miniprogram/app.json"
    assert f.calls["getLocation"][0].file == "miniprogram/pages/index/index.js"


def test_miniprogram_npm_skipped(tmp_path):
    write(tmp_path / "miniprogram_npm/lib/index.js", "wx.getLocation({})")
    f = mp(tmp_path, js="Page({})")
    assert list(f.files) == ["pages/index/index.js"] and "getLocation" not in f.calls


def test_ts_and_other_suffixes(tmp_path):
    write(tmp_path / "utils/loc.ts", "export const f = () => wx.getLocation({})\n")
    write(tmp_path / "utils/readme.md", "wx.getClipboardData()")
    f = mp(tmp_path)
    assert list(f.files) == ["utils/loc.ts"] and set(f.calls) == {"getLocation"}


def test_app_json_fields_and_lines(tmp_path):
    app = json.dumps({"pages": ["p"], "requiredPrivateInfos": ["getLocation"],
                      "requiredBackgroundModes": ["location"],
                      "permission": {"scope.userLocation": {"desc": "推荐门店"}}}, ensure_ascii=False, indent=2)
    f = mp(tmp_path, app=app)
    assert f.app_json_ok and f.parse_errors == []
    assert f.required_private_infos == ["getLocation"] and f.background_modes == ["location"]
    assert f.permission == {"scope.userLocation": {"desc": "推荐门店"}}
    lines = app.split("\n")
    assert f.app_json_lines["requiredPrivateInfos"] == next(i for i, l in enumerate(lines, 1) if "requiredPrivateInfos" in l)
    assert f.app_json_lines["permission"] > f.app_json_lines["requiredBackgroundModes"] > 1


def test_app_json_missing_keys(tmp_path):
    f = mp(tmp_path)
    assert f.required_private_infos == [] and f.background_modes == [] and f.permission == {}
    assert f.app_json_lines["requiredPrivateInfos"] == 1


def test_app_json_utf8_bom(tmp_path):
    f = mp(tmp_path, app='{"pages":["p"],"requiredPrivateInfos":["getLocation"]}', app_encoding="utf-8-sig")
    assert f.app_json_ok and f.required_private_infos == ["getLocation"]


def test_app_json_utf16_crlf(tmp_path):
    (tmp_path / "app.json").write_bytes('{\r\n"pages":["p"],\r\n"requiredPrivateInfos":["getLocation"]\r\n}'.encode("utf-16"))
    f = collect(tmp_path, tmp_path, DATA_TYPES)
    assert f.app_json_ok and f.required_private_infos == ["getLocation"] and f.app_json_lines["requiredPrivateInfos"] == 3


def test_broken_app_json(tmp_path):
    bad = '{\n  "pages": ["pages/index/index"]\n'
    with pytest.raises(json.JSONDecodeError) as e:
        json.loads(bad)
    f = mp(tmp_path, app=bad)
    assert f.app_json_ok is False and len(f.parse_errors) == 1
    ev = f.parse_errors[0]
    assert ev.file == "app.json" and ev.line == e.value.lineno and ev.text.startswith("app.json 无法解析")


@pytest.mark.parametrize("app", ["[]", "[" * 100000 + "]" * 100000], ids=["array", "deep"])
def test_non_object_app_json_is_parse_error(tmp_path, app):
    f = mp(tmp_path, app=app)
    assert f.app_json_ok is False and f.parse_errors[0].text.startswith("app.json 无法解析")


def test_malformed_field_types_are_ignored(tmp_path):
    f = mp(tmp_path, app='{"requiredPrivateInfos":"getLocation","requiredBackgroundModes":null,"permission":[]}')
    assert f.app_json_ok and f.required_private_infos == [] and f.background_modes == [] and f.permission == {}


# ---- 检查 ----

def rule(rid, check):
    return {"id": rid, "title": rid, "platform": "miniprogram", "severity": "red", "check": check,
            "params": {}, "detection": "", "fix": "", "references": []}


CALL = Evidence("pages/index/index.js", 3, "wx.getLocation({})")
BG = Evidence("pages/index/index.js", 5, "wx.startLocationUpdateBackground({})")
CHOOSE = Evidence("pages/index/index.js", 7, "wx.chooseLocation({})")


def facts(calls, ok=True, **kw):
    return MiniProgramFacts(root=Path("."), calls=calls, app_json_ok=ok, **kw)


def check(name, f):
    (finding,) = evaluate([rule("MP-X", name)], None, f, None, {}, DATA_TYPES)
    return finding


CASES = {
    "mp_private_info_undeclared": (
        facts({"getLocation": [CALL], "chooseLocation": [CHOOSE]}, required_private_infos=["getLocation"]), (CHOOSE,),
        facts({"getLocation": [CALL]}, required_private_infos=["getLocation"])),
    "mp_location_conflict": (
        facts({}, required_private_infos=["getFuzzyLocation", "getLocation"], app_json="mp/app.json",
              app_json_lines={"requiredPrivateInfos": 4}),
        (Evidence("mp/app.json", 4, "requiredPrivateInfos 同时声明了 getFuzzyLocation 和 getLocation"),),
        facts({}, required_private_infos=["getLocation"])),
    "mp_background_location": (
        facts({"startLocationUpdateBackground": [BG]}, background_modes=["audio"]), (BG,),
        facts({"startLocationUpdateBackground": [BG]}, background_modes=["location"])),
    "mp_permission_desc": (
        facts({"getLocation": [CALL], "chooseLocation": [CHOOSE]}, permission={"scope.userLocation": {"desc": " "}}),
        (CALL,),
        facts({"getLocation": [CALL]}, permission={"scope.userLocation": {"desc": "用于推荐附近门店"}})),
}


@pytest.mark.parametrize("name", CASES)
def test_mp_check_hit_pass_manual(name):
    hit, evidence, ok = CASES[name]
    f = check(name, hit)
    assert f.status == "red" and f.evidence == evidence
    f = check(name, ok)
    assert f.status == "green" and f.evidence == ()
    f = check(name, facts(hit.calls, ok=False))
    assert f.status == "manual" and f.message == APPJSON_FAIL_NOTE


def test_no_location_calls_pass():
    f = facts({"getClipboardData": [CALL]})
    assert {check(n, f).status for n in CASES} == {"green"}


@pytest.mark.parametrize("permission", [{}, {"scope.userLocation": "x"}, {"scope.userLocation": {"desc": 1}}])
def test_permission_desc_missing_shapes(permission):
    assert check("mp_permission_desc", facts({"getLocation": [CALL]}, permission=permission)).status == "red"


@pytest.mark.parametrize("app", ['{"pages":[]}', '{"window":{}}', '{"pages":"p"}', '{"pages":[1]}'])
def test_missing_or_empty_pages_is_reported(tmp_path, app):
    f = mp(tmp_path, app=app)
    assert f.app_json_ok and [(e.file, e.line) for e in f.parse_errors] == [("app.json", 1)]
    assert f.parse_errors[0].text == PAGES_INVALID


def test_wx_call_across_lines(tmp_path):
    # 接口名和括号、wx 和点之间可以换行，证据指向调用开始的行（review F-d3c47083bc48）。
    f = mp(tmp_path, js="Page({ onLoad() { wx.getLocation\n({ type: 'gcj02' }) } })\nwx\n  .getClipboardData()\n")
    assert f.calls["getLocation"] == [Evidence("pages/index/index.js", 1, "Page({ onLoad() { wx.getLocation")]
    assert [ev.line for ev in f.calls["getClipboardData"]] == [3]
