import json

import pytest

from cnguard import UsageError
from cnguard.project import detect, iter_files, read_text, rel, strip_comments


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, "utf-8")
    return path


@pytest.mark.parametrize("enc", ["utf-8", "utf-8-sig", "utf-16", "gbk"])
def test_read_text_encodings(tmp_path, enc):
    p = tmp_path / "a.txt"
    p.write_bytes("隐私政策".encode(enc))
    assert read_text(p) == "隐私政策"


def test_read_text_invalid_bytes_do_not_raise(tmp_path):
    p = write(tmp_path / "a.bin", b"abc\x80\xff")
    assert "abc" in read_text(p)


def test_read_text_normalizes_newlines(tmp_path):
    p = write(tmp_path / "a.txt", b"a\r\nb\rc")
    assert read_text(p) == "a\nb\nc"


def test_strip_comments_c_keeps_lines():
    src = 'val a = 1 // 同意\n/* 隐私\n政策 */ val b = "http://x"\nval c = \'//\''
    out = strip_comments(src, "c")
    lines = out.split("\n")
    assert len(lines) == len(src.split("\n")) == 4
    assert "同意" not in out and "隐私" not in out
    assert '"http://x"' in out and "'//'" in out
    assert "val b" in lines[2]  # 与输入同一行，行号不变


def test_strip_comments_c_template_string():
    out = strip_comments("const u = `a//b`; // 同意", "c")
    assert "`a//b`" in out and "同意" not in out


def test_strip_comments_xml():
    out = strip_comments("<a>\n<!-- 同意\n-->\n<b/>", "xml")
    lines = out.split("\n")
    assert "同意" not in out and len(lines) == 4 and lines[3] == "<b/>"


def test_iter_files_skips_dirs(tmp_path):
    for d in ["build", ".gradle", ".git", "node_modules", "miniprogram_npm", ".idea"]:
        write(tmp_path / d / "X.kt", "x")
    write(tmp_path / "app" / "src" / "A.kt", "a")
    write(tmp_path / "app" / "B.java", "b")
    write(tmp_path / "c.txt", "c")
    got = [rel(p, tmp_path) for p in iter_files(tmp_path, (".kt", ".java"))]
    assert got == ["app/B.java", "app/src/A.kt"]


def test_iter_files_suffix_case_and_all(tmp_path):
    write(tmp_path / "A.KT", "a")
    write(tmp_path / "c.txt", "c")
    assert [p.name for p in iter_files(tmp_path, (".kt",))] == ["A.KT"]
    assert len(iter_files(tmp_path)) == 2


def test_iter_files_root_named_build(tmp_path):
    root = tmp_path / "build" / "proj"
    write(root / "A.kt", "a")
    assert [rel(p, root) for p in iter_files(root, (".kt",))] == ["A.kt"]


def test_rel_posix(tmp_path):
    assert rel(tmp_path / "a" / "b.kt", tmp_path) == "a/b.kt"


def test_detect_nested_android(tmp_path):
    write(tmp_path / "android" / "app" / "src" / "main" / "AndroidManifest.xml", "<manifest/>")
    p = detect(tmp_path)
    assert p.android is True and p.mp_root is None and p.types == ["android"]


def test_detect_manifest_only_in_build_is_ignored(tmp_path):
    write(tmp_path / "app" / "build" / "AndroidManifest.xml", "<manifest/>")
    with pytest.raises(UsageError):
        detect(tmp_path)


def test_detect_mp_with_pages(tmp_path):
    write(tmp_path / "app.json", '{"pages":["pages/index/index"]}')
    p = detect(tmp_path)
    assert p.mp_root == tmp_path and p.android is False and p.types == ["miniprogram"]


def test_detect_mp_broken_app_json_with_project_config(tmp_path):
    write(tmp_path / "app.json", '{"pages":["pages/index/index"]')
    write(tmp_path / "project.config.json", "{}")
    assert detect(tmp_path).mp_root == tmp_path


def test_detect_mp_empty_app_json_with_wxml(tmp_path):
    write(tmp_path / "app.json", "{}")
    write(tmp_path / "pages" / "a.wxml", "<view/>")
    assert detect(tmp_path).mp_root == tmp_path


def test_detect_deeply_nested_app_json_does_not_raise(tmp_path):
    write(tmp_path / "app.json", "[" * 100000 + "]" * 100000)
    with pytest.raises(UsageError):
        detect(tmp_path)


def test_detect_empty_app_json_only_is_rejected(tmp_path):
    write(tmp_path / "app.json", "{}")
    with pytest.raises(UsageError):
        detect(tmp_path)


def test_detect_miniprogram_root(tmp_path):
    write(tmp_path / "project.config.json", '{"miniprogramRoot":"miniprogram/"}')
    write(tmp_path / "miniprogram" / "app.json", '{"pages":["pages/index/index"]}')
    assert detect(tmp_path).mp_root == tmp_path / "miniprogram"


@pytest.mark.parametrize("sub", ["ABS", "/miniprogram"])
def test_detect_ignores_anchored_miniprogram_root(tmp_path, sub):
    # 微信要求 miniprogramRoot 是相对路径；带盘符或根的值会让证据路径无法相对目标目录，忽略它。
    write(tmp_path / "project.config.json", json.dumps({"miniprogramRoot": str(tmp_path / "miniprogram") if sub == "ABS" else sub}))
    write(tmp_path / "miniprogram" / "app.json", '{"pages":["p"]}')
    write(tmp_path / "app.json", '{"pages":["p"]}')
    assert detect(tmp_path).mp_root == tmp_path


def test_detect_bom_project_config(tmp_path):
    write(tmp_path / "project.config.json", '﻿{"miniprogramRoot":"mp"}')
    write(tmp_path / "mp" / "app.json", '{"pages":["p"]}')
    assert detect(tmp_path).mp_root == tmp_path / "mp"


def test_detect_both(tmp_path):
    write(tmp_path / "app" / "src" / "main" / "AndroidManifest.xml", "<manifest/>")
    write(tmp_path / "app.json", '{"pages":["pages/index/index"]}')
    assert detect(tmp_path).types == ["android", "miniprogram"]


def test_detect_missing_path(tmp_path):
    with pytest.raises(UsageError) as e:
        detect(tmp_path / "nope")
    assert str(e.value).startswith("路径不存在：")


def test_detect_file_path(tmp_path):
    with pytest.raises(UsageError) as e:
        detect(write(tmp_path / "a.txt", "x"))
    assert str(e.value).startswith("路径不是目录：")


def test_detect_empty_dir(tmp_path):
    with pytest.raises(UsageError) as e:
        detect(tmp_path)
    assert str(e.value) == "未识别到 Android 工程或微信小程序"


@pytest.mark.parametrize("app", ['{"pages":[]}', '{"pages":['], ids=["empty", "broken"])
def test_detect_mp_by_pages_key_only(tmp_path, app):
    write(tmp_path / "app.json", app)
    assert detect(tmp_path).mp_root == tmp_path


@pytest.mark.parametrize("sub", ["../sibling", "mp/../../sibling"])
def test_detect_rejects_miniprogram_root_outside_target(tmp_path, sub):
    # miniprogramRoot 解析后跑到扫描目录外面时按输入错误处理（review F-57aafce1b327）。
    write(tmp_path / "target" / "project.config.json", json.dumps({"miniprogramRoot": sub}))
    write(tmp_path / "target" / "app.json", '{"pages":["p"]}')
    write(tmp_path / "sibling" / "app.json", '{"pages":["p"]}')
    with pytest.raises(UsageError) as e:
        detect(tmp_path / "target")
    assert str(e.value) == f"project.config.json 的 miniprogramRoot 指向扫描目录之外：{sub}"
