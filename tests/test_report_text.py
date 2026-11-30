import io
from cnguard import report
from cnguard.checks import Finding
from cnguard.project import Evidence
from cnguard.report import MAX_EVIDENCE, Report, render_text, use_color

SOURCES = {"miit-164": {"title": "专项整治通知", "doc_no": "工信部信管函〔2020〕164号"}}


def rule(rid, platform="android"):
    return {"id": rid, "title": f"{rid} 标题", "platform": platform, "severity": "red",
            "fix": "照做", "references": [{"source": "miit-164"}]}


def make(findings, types=("android",), inventory=None):
    return Report("t", list(types), [], findings, SOURCES, inventory or {})


class Tty(io.StringIO):
    def isatty(self):
        return True


def test_color_only_when_requested():
    r = make([Finding(rule("AND-002"), "red", (Evidence("a.kt", 1, "x"),), "")])
    assert "\x1b[31m[红]\x1b[0m AND-002" in render_text(r, color=True)
    assert "\x1b[" not in render_text(r, color=False)


def test_use_color(monkeypatch):
    monkeypatch.setattr(report, "enable_vt", lambda: True)
    assert use_color(io.StringIO(), False, {}) is False
    assert use_color(Tty(), False, {"NO_COLOR": "1"}) is False
    assert use_color(Tty(), True, {}) is False
    assert use_color(Tty(), False, {}) is True
    monkeypatch.setattr(report, "enable_vt", lambda: False)
    assert use_color(Tty(), False, {}) is False


def test_enable_vt_never_raises(monkeypatch):
    import ctypes
    assert isinstance(report.enable_vt(), bool)
    monkeypatch.setattr(report.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a: 1 / 0, raising=False)
    assert report.enable_vt() is False


def test_evidence_capped():
    evs = tuple(Evidence("a.kt", i, f"call{i}()") for i in range(1, 16))
    lines = render_text(make([Finding(rule("AND-001"), "red", evs, "")])).splitlines()
    assert sum(l.startswith("  a.kt:") for l in lines) == MAX_EVIDENCE == 10
    assert "  … 另有 5 处（完整列表见 --format json）" in lines


def test_sections_only_for_mixed_projects():
    fs = [Finding(rule("AND-001"), "red", (), ""), Finding(rule("MP-001", "miniprogram"), "green", (), ""),
          Finding(rule("GEN-001", "common"), "manual", (), "")]
    out = render_text(make(fs, ("android", "miniprogram")))
    assert out.index("—— Android ——") < out.index("[红] AND-001") < out.index("—— 微信小程序 ——") \
        < out.index("[绿] 通过 1 项：MP-001") < out.index("—— 通用 ——") < out.index("[人工核查] GEN-001")
    assert "—— " not in render_text(make(fs))


def test_inventory_block():
    ev = {"file": "app/build.gradle", "line": 5, "text": "x", "note": ""}
    inv = {"android": {"sdks": [{"id": "umeng", "name": "友盟统计", "vendor": "友盟", "evidence": [ev, ev]}],
                       "permissions": [{"name": "android.permission.CAMERA", "evidence": [
                           {"file": "m.xml", "line": 7, "text": "x", "note": "合并清单"}]}]},
           "miniprogram": {"required_private_infos": [], "apis": [{"name": "getLocation", "evidence": [
               {"file": "libs/a.js", "line": 0, "text": "x", "note": ""}]}]}}
    lines = render_text(make([Finding(rule("AND-001"), "green", (), "")], inventory=inv)).splitlines()
    i = lines.index("检测到的第三方 SDK（1）：")
    assert lines[i:i + 7] == ["检测到的第三方 SDK（1）：", "  友盟统计  app/build.gradle:5",
                              "声明的权限（1）：", "  android.permission.CAMERA  m.xml:7（合并清单）",
                              "小程序声明的隐私接口（requiredPrivateInfos）：无",
                              "小程序调用的隐私接口（1）：", "  getLocation  libs/a.js"]
    assert lines.index("[绿] 通过 1 项：AND-001") < i and lines[-1] == report.DISCLAIMER
