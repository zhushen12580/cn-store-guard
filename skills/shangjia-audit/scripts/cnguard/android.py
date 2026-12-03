"""Android 事实收集：源码、Manifest 入口与 onCreate 片段、第三方 SDK。"""
from __future__ import annotations

import os
import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .project import SKIP_DIRS, Evidence, iter_files, read_text, rel, strip_comments

NS = "{http://schemas.android.com/apk/res/android}"
TOOLS_NS = "{http://schemas.android.com/tools}"
_PERM_TAG = re.compile(r"""<uses-permission(?:-sdk-23)?(?=[\s/>])(?:"[^"]*"|'[^']*'|[^>"'])*>""")
KEYWORDS = frozenset("return new else throw case if while for when switch catch class by record".split())
_STR_RE = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
# 方法名后的 `: 返回类型` 或 `throws …`，之后必须是 `{`（方法体）或 `=`（表达式体）。
_TAIL_RE = re.compile(r"\s*(?::[^{=;\n]*|throws\b[^{;]*)?\s*([{=])(?!=)")
_CALL_RE = re.compile(r"(?:\bthis\s*\.\s*|(\.\s*))?\b(\w+)\s*\(")  # 第 1 组非空表示 a.b() 形式；this.b() 算直接调用
_WS = re.compile(r"\s*")
_TEST_DIR = re.compile(r"(?:^|/)src/(?:test|androidTest)(?:[A-Z]\w*)?/")
_XML_DECL = re.compile(r"\A\s*<\?xml.*?\?>", re.DOTALL)
_GRADLE_DEP = re.compile(r"""\b(?:implementation|api|compileOnly|\w+Implementation)\b\s*\(?\s*["']([^"':\s]+:[^"':\s]+)""")
_IMPORT = re.compile(r"\s*import\s+(?:static\s+)?([\w.]+)")
_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.MULTILINE)
_SOURCE_SET = re.compile(r"(?:^|/)src/([^/]+)/AndroidManifest\.xml$")
_APP_PLUGIN = re.compile(r"(?i)\bcom\.android\.application\b|\bplugins\.android\.?application\b")
_APPLY_FALSE = re.compile(r"[^;\n}]*\bapply\s*\(?\s*false\b")
# project(":a:b")、project(path: ':a:b') 或类型安全访问器 projects.a.b；第 1 组是前面的依赖配置名（可能没有），
# 也认 add("testImplementation", project(":a")) 里带引号、后跟逗号的配置名
_PROJECT_REF = re.compile(r"""(?:\b(\w+)(?:["']\s*,|["']?\s*\(?)\s*)?"""
                          r"""(?:\bproject\s*\(\s*(?:path\s*[:=]\s*)?["']:([^"']+)["']|\bprojects\.([\w.]+))""")
# 不进发布包的依赖配置：测试、debug、只编译期、注解处理器和 lint。按 Gradle 的驼峰命名判断，
# 渠道名里带 test 的（如 latestImplementation）仍算打包。
_NOT_PACKAGED = re.compile(r"^(?:test|androidTest|debug)[A-Z]|Debug[A-Z]|[cC]ompileOnly"
                           r"|^(?:kapt|ksp|annotationProcessor|lintChecks|lintPublish)(?:[A-Z]|$)")
RELEASE_SETS = ("main", "release")  # 所有发布包都会合并的源码集；debug、渠道等源码集只进部分变体


@dataclass
class AndroidFacts:
    root: Path
    files: dict[str, list[str]] = field(default_factory=dict)
    permissions: dict[str, list[Evidence]] = field(default_factory=dict)
    sdks: dict[str, list[Evidence]] = field(default_factory=dict)
    api_calls: dict[str, list[Evidence]] = field(default_factory=dict)
    entry_snippets: list[list[Evidence]] = field(default_factory=list)
    parse_errors: list[Evidence] = field(default_factory=list)
    manifest_ok: bool = True


def _mask(text: str) -> str:
    """字符串字面量内容换成空格（长度不变），括号配对时不受 "{" 之类的干扰。"""
    return _STR_RE.sub(lambda m: m.group(0)[0] + " " * (len(m.group(0)) - 2) + m.group(0)[-1], text)


def _close(s: str, i: int, open_: str, close: str) -> int:
    """s[i] 是 open_，返回与之配对的 close 下标；不配对时返回 len(s)。"""
    depth = 0
    for j in range(i, len(s)):
        if s[j] == open_:
            depth += 1
        elif s[j] == close:
            depth -= 1
            if depth == 0:
                return j
    return len(s)


def extract_body(text: str, name: str) -> tuple[int, int] | None:
    """找到方法 name 的第一个声明，返回方法体（不含大括号）或表达式体的 (start, end)。"""
    # ponytail: 正则加括号配对，不是 AST；类型和方法名须在同一行，以免把 Kotlin 无分号的上一行当成返回类型。
    masked = _mask(text)
    # 前缀：返回类型或 fun（第 1 组）、泛型的 >、数组的 ]、Kotlin 扩展函数的 `fun 类型.`
    decl = re.compile(rf"(?:\b(\w+)|(?<!-)[>\]]|\bfun[ \t][^(\n=]*\.)[ \t]*\b{re.escape(name)}\s*\(")
    for m in decl.finditer(masked):
        if m.group(1) in KEYWORDS:
            continue
        tail = _TAIL_RE.match(masked, _close(masked, m.end() - 1, "(", ")") + 1)
        if not tail:
            continue
        start = tail.end(1)
        if tail.group(1) == "{":
            return start, _close(masked, start - 1, "{", "}")
        # 表达式体取到行尾；该行有 `{`（如 `= run {`）时取到配对的 `}`。
        start = _WS.match(masked, start).end()
        end = masked.find("\n", start)
        end = len(masked) if end < 0 else end
        brace = masked.find("{", start, end)
        return start, end if brace < 0 else min(len(masked), _close(masked, brace, "{", "}") + 1)
    return None


def _lines(text: str, span: tuple[int, int], file: str, note: str) -> list[Evidence]:
    s, e = span
    first = text.count("\n", 0, s) + 1
    return [Evidence(file, first + i, part.strip(), note)
            for i, part in enumerate(text[s:e].split("\n")) if part.strip()]


def _calls(text: str, span: tuple[int, int]) -> list[str]:
    """片段里直接调用的方法名（含 this.b()，不含其他 a.b() 形式），按首次出现排序、去重。"""
    body = _mask(text)[span[0]:span[1]]
    names = [m.group(2) for m in _CALL_RE.finditer(body) if not m.group(1) and m.group(2) not in KEYWORDS]
    return list(dict.fromkeys(names))


def entry_snippet(text: str, rel_path: str, method: str = "onCreate") -> list[Evidence]:
    """method 的方法体各行，加上它直接调用的同文件方法（只展开一层）。"""
    span = extract_body(text, method)
    if span is None:
        return []
    out = _lines(text, span, rel_path, "")
    # ponytail: 每个被调方法都全文找一次声明，耗时约为 调用数×文件大小；真慢了再一次性建「方法名→声明」索引。
    for name in _calls(text, span):
        sub = extract_body(text, name) if name != method else None
        if sub:
            out += _lines(text, sub, rel_path, f"经 {name}() 调用")
    return out


def _entry_names(manifest: ET.Element) -> list[str]:
    """application 的类名，以及带 MAIN/LAUNCHER 的 activity（含 activity-alias 的目标）的类名。
    以 . 开头或不含 . 的按 Manifest 的 package 补成全限定名；没有 package 时只剩简单类名可用。"""
    app = manifest.find("application")
    names = [app.get(NS + "name")] if app is not None else []
    for el in manifest.iter():
        if el.tag not in ("activity", "activity-alias"):
            continue
        for f in el.iter("intent-filter"):
            actions = {a.get(NS + "name") for a in f.iter("action")}
            cats = {c.get(NS + "name") for c in f.iter("category")}
            if "android.intent.action.MAIN" in actions and "android.intent.category.LAUNCHER" in cats:
                names.append(el.get(NS + "targetActivity") or el.get(NS + "name"))
    pkg = manifest.get("package") or ""
    full = (pkg + n if n.startswith(".") else f"{pkg}.{n}" if pkg and "." not in n else n for n in names if n)
    return [n for n in full if n.rsplit(".", 1)[-1]]


def _find_class(files: dict[str, list[str]], name: str, module: str) -> str | None:
    """文件名或 class 声明与 name 的简单类名相同的源码里，依次优先 package 与 name 一致、
    在 Manifest 所在模块 module 下、文件名就是类名的那个。"""
    # ponytail: 每个入口都把全部源码拼接、搜一遍，耗时约为 入口数×源码大小；真慢了再按类名建一次索引。
    pkg, _, simple = name.rpartition(".")
    pat = re.compile(rf"\bclass\s+{re.escape(simple)}\b")
    texts = {r: "\n".join(ls) for r, ls in files.items() if r.endswith((".java", ".kt"))}
    hits = [r for r, t in texts.items() if Path(r).stem == simple or pat.search(t)]

    def rank(r: str) -> tuple[bool, bool, bool]:
        m = _PACKAGE.search(texts[r])
        return (bool(pkg) and (m.group(1) if m else "") != pkg,
                bool(module) and not r.startswith(module + "/"), Path(r).stem != simple)
    return min(hits, key=rank, default=None)


def _parse_manifest(text: str) -> ET.Element:
    return ET.fromstring(_XML_DECL.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text))


def _add_permissions(perms: dict[str, list[Evidence]], manifest: ET.Element, text: str, file: str, note: str) -> set[str]:
    """text 是去注释后的 Manifest；返回带 tools:node="remove" 的权限名。"""
    # ponytail: ET 元素与正则找到的标签按文档顺序一一对应来取行号；CDATA 或处理指令里出现 <uses-permission 会让后面的行号错位。
    lines, removed = text.split("\n"), set()
    els = [el for el in manifest.iter() if el.tag in ("uses-permission", "uses-permission-sdk-23")]
    for el, m in zip(els, _PERM_TAG.finditer(text)):
        name = el.get(NS + "name")
        if not name or el.get(TOOLS_NS + "node") == "remove":
            removed.add(name)
            continue
        pos = text.find(name, m.start(), m.end())
        line = text.count("\n", 0, pos if pos >= 0 else m.start()) + 1
        perms.setdefault(name, []).append(Evidence(file, line, lines[line - 1].strip(), note))
    return removed


def _module(manifest: str) -> tuple[str, str]:
    """Manifest 的（模块目录, 源码集）；不在 src/<源码集>/ 下时，模块是所在目录、源码集按 main。"""
    m = _SOURCE_SET.search(manifest)
    return (manifest[:m.start()], m.group(1)) if m else (manifest.rpartition("/")[0], "main")


def _rank(source_set: str) -> int:
    """清单合并优先级 main < 渠道 < release < 渠道Release，remove 只作用于优先级不高于它的声明。
    debug 类源码集不进发布包，记 -1，同模块发布源码集里的 remove 都能去掉它。"""
    # ponytail: 只看源码集名字，staging 这类自定义构建类型也按渠道处理；要更准得解析 buildTypes。
    if source_set == "debug" or source_set.endswith("Debug"):
        return -1
    return {"main": 0, "release": 2}.get(source_set, 3 if source_set.endswith("Release") else 1)


def _app_plugin_aliases(root: Path, module: str) -> list[str]:
    """离模块最近的 gradle/libs.versions.toml 中 id 为 com.android.application 的插件别名，写成 Gradle 访问器形式（- _ 换成 .）。"""
    # ponytail: 只认 libs.versions.toml，settings 里另起名字的版本目录不解析。
    parts = Path(module).parts
    tomls = (root.joinpath(*parts[:i], "gradle", "libs.versions.toml") for i in range(len(parts), -1, -1))
    toml = next((t for t in tomls if t.is_file()), None)
    try:
        plugins = tomllib.loads(read_text(toml)).get("plugins") if toml else None
    except tomllib.TOMLDecodeError:
        return []  # _sdks 已把它报成 SCAN-001
    ids = {a: v.split(":")[0] if isinstance(v, str) else v.get("id") if isinstance(v, dict) else None
           for a, v in (plugins.items() if isinstance(plugins, dict) else ())}
    return [re.sub(r"[-_]", ".", a) for a, i in ids.items() if i == "com.android.application"]


def _is_app_module(root: Path, module: str, text: str) -> bool:
    aliases = _app_plugin_aliases(root, module)
    # 别名后不能再接 .xxx，否则 mobile-lib 的 libs.plugins.mobile.lib 会被当成 mobile。
    alias = re.compile(rf"\bplugins\.(?:{'|'.join(map(re.escape, aliases))})\b(?!\.\w)") if aliases else None
    hits = [*_APP_PLUGIN.finditer(text), *(alias.finditer(text) if alias else ())]
    # 同一语句里跟着 apply false 的只是声明插件版本，并没有应用。
    return any(not _APPLY_FALSE.match(text, m.end()) for m in hits)


def _key(path: str, sep: str) -> str:
    """项目路径的类型安全访问器形式：各段用 . 连接，my-lib、my_lib 写成 myLib。"""
    return ".".join(re.sub(r"[-_]+(\w)", lambda m: m.group(1).upper(), s) for s in path.split(sep) if s)


def _packaged(root: Path) -> dict[str, set[str]]:
    """应用模块 → 它经 project 依赖直接或间接打包的模块。模块是 build.gradle(.kts) 所在目录。"""
    # ponytail: 项目路径按默认目录（:a:b → a/b，或以它结尾的目录）对应，settings 里改过 projectDir 的不解析。
    scripts = {}
    for p in iter_files(root, (".gradle", ".kts")):
        if p.name in ("build.gradle", "build.gradle.kts"):
            m = rel(p, root).rpartition("/")[0]
            scripts[m] = scripts.get(m, "") + "\n" + strip_comments(read_text(p), "c")
    keys = {m: _key(m, "/") for m in scripts}
    deps = {}
    for m, t in scripts.items():
        refs = [_key(a, ":") if a else _key(b, ".") for conf, a, b in _PROJECT_REF.findall(t)
                if not _NOT_PACKAGED.search(conf)]
        deps[m] = {d for d, dk in keys.items() for k in refs if dk == k or dk.endswith("." + k)}
    packs = {}
    for app in (m for m, t in scripts.items() if _is_app_module(root, m, t)):
        seen, todo = set(), [app]
        while todo:
            new = deps[todo.pop()] - seen
            seen |= new
            todo += new
        packs[app] = seen
    return packs


def _drop_removed(root: Path, perms: dict[str, list[Evidence]],
                  removals: dict[tuple[str, str], int]) -> dict[str, list[Evidence]]:
    """removals 是发布源码集里 tools:node="remove" 的（模块, 权限）→ 最高的源码集优先级。和清单合并一样，
    remove 作用于本模块优先级不高于它的声明；库模块（没有应用 com.android.application 插件的模块）的声明
    在打包它的每个应用都 remove 时才去掉，找不到打包它的应用时按所有应用处理。"""
    if not removals:
        return perms
    packs = _packaged(root)

    def removed(name: str, ev: Evidence) -> bool:
        mod, source_set = _module(ev.file)
        rank = removals.get((mod, name))
        if rank is not None and rank >= _rank(source_set):
            return True
        if mod in packs:  # 应用模块只受自己的 remove 影响
            return False
        users = [a for a, mods in packs.items() if mod in mods] or list(packs)
        return bool(users) and all((a, name) in removals for a in users)

    kept = {name: [ev for ev in evs if not removed(name, ev)] for name, evs in perms.items()}
    return {name: evs for name, evs in kept.items() if evs}


def _merged_manifests(root: Path) -> list[Path]:
    """**/build/intermediates/merged_manifest*/**/AndroidManifest.xml，遍历时唯一进入 build 的例外。"""
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        if "build" in dirnames:
            found += Path(dirpath, "build", "intermediates").glob("merged_manifest*/**/AndroidManifest.xml")
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    return sorted((p for p in found if p.is_file()), key=lambda p: rel(p, root))


def _toml_coord(lib) -> str | None:
    """[libraries] 的三种写法："g:a:v"、module = "g:a"、group + name。"""
    if isinstance(lib, str):
        return ":".join(lib.split(":")[:2])
    if isinstance(lib, dict) and isinstance(lib.get("module"), str):
        return lib["module"]
    if isinstance(lib, dict) and isinstance(lib.get("group"), str) and isinstance(lib.get("name"), str):
        return f"{lib['group']}:{lib['name']}"
    return None


def _alias_line(lines: list[str], alias: str) -> int:
    """别名在 [libraries] 段里所在的行；[versions] 里常有同名的键，所以从 [libraries 开始找。"""
    start = next((i for i, line in enumerate(lines) if re.match(r"\s*\[\s*libraries\b", line)), 0)
    key = re.compile(rf"""\s*(?:\[\s*libraries\s*\.\s*)?["']?{re.escape(alias)}["']?\s*[=.\]]""")
    return next((i + 1 for i in range(start, len(lines)) if key.match(lines[i])), 0)


def _sdks(root: Path, files: dict[str, list[str]], catalog: dict[str, dict]) -> tuple[dict[str, list[Evidence]], list[Evidence]]:
    """按 build.gradle(.kts)、libs.versions.toml、libs 下的 aar/jar、源码 import 的顺序追加证据；返回 (sdks, 解析错误)。"""
    sdks, errors = {}, []

    def add(field: str, value: str, ev: Evidence) -> None:
        # files 按（小写）文件名包含匹配，gradle/imports 按前缀匹配。
        hit = (lambda p: p.lower() in value) if field == "files" else value.startswith
        for sid, sdk in catalog.items():
            if any(map(hit, sdk.get(field, []))):
                sdks.setdefault(sid, []).append(ev)

    paths = [(p, rel(p, root)) for p in iter_files(root, (".gradle", ".kts", ".toml", ".aar", ".jar"))]
    for p, r in paths:
        if p.name in ("build.gradle", "build.gradle.kts"):
            text = strip_comments(read_text(p), "c")
            lines = text.split("\n")
            for m in _GRADLE_DEP.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                add("gradle", m.group(1), Evidence(r, line, lines[line - 1].strip()))
    for p, r in paths:
        if p.name != "libs.versions.toml" or p.parent.name != "gradle":
            continue
        text = read_text(p)
        try:
            libs = tomllib.loads(text).get("libraries")
        except tomllib.TOMLDecodeError as e:
            m = re.search(r"line (\d+)", str(e))
            errors.append(Evidence(r, int(m.group(1)) if m else 0, f"libs.versions.toml 无法解析：{e}"))
            continue
        lines = text.split("\n")
        for alias, lib in (libs.items() if isinstance(libs, dict) else ()):
            coord, line = _toml_coord(lib), _alias_line(lines, alias)
            if coord:
                add("gradle", coord, Evidence(r, line, lines[line - 1].strip() if line else alias))
    for p, r in paths:
        if p.suffix.lower() in (".aar", ".jar") and "libs" in r.split("/")[:-1]:
            add("files", p.name.lower(), Evidence(r, 0, p.name))
    for r, lines in files.items():
        if r.endswith((".java", ".kt")):
            for i, line in enumerate(lines, 1):
                m = _IMPORT.match(line)
                if m:
                    add("imports", m.group(1), Evidence(r, i, line.strip()))
    return sdks, errors


def _api_calls(files: dict[str, list[str]], data_types: dict[str, dict]) -> dict[str, list[Evidence]]:
    """.java/.kt 中按每种信息类型的 android_apis 逐行匹配；import 行不算调用。"""
    pats = {tid: [re.compile(p) for p in t.get("android_apis", [])] for tid, t in data_types.items()}
    calls = {}
    for r, lines in files.items():
        if not r.endswith((".java", ".kt")):
            continue
        for i, line in enumerate(lines, 1):
            if _IMPORT.match(line):
                continue
            for tid, ps in pats.items():
                if any(p.search(line) for p in ps):
                    calls.setdefault(tid, []).append(Evidence(r, i, line.strip()))
    return calls


def collect(root: Path, catalog: dict[str, dict], data_types: dict[str, dict]) -> AndroidFacts:
    root = Path(root)
    files = {}
    for p in iter_files(root, (".java", ".kt", ".xml")):
        r = rel(p, root)
        if not _TEST_DIR.search(r):
            files[r] = strip_comments(read_text(p), "xml" if r.lower().endswith(".xml") else "c").split("\n")

    names, errors, perms, removed = [], [], {}, {}
    for r, lines in files.items():
        if r.rsplit("/", 1)[-1] != "AndroidManifest.xml":
            continue
        text = "\n".join(lines)
        try:
            manifest = _parse_manifest(text)
        except ET.ParseError as e:
            errors.append(Evidence(r, e.position[0], f"AndroidManifest.xml 无法解析：{e}"))
            continue
        module, source_set = _module(r)
        names += [(name, module) for name in _entry_names(manifest)]
        gone = _add_permissions(perms, manifest, text, r, "")
        if source_set in RELEASE_SETS:
            removed |= {(module, name): max(removed.get((module, name), -1), _rank(source_set)) for name in gone}
    perms = _drop_removed(root, perms, removed)
    for p in _merged_manifests(root):
        try:
            text = strip_comments(read_text(p), "xml")
            _add_permissions(perms, _parse_manifest(text), text, rel(p, root), "合并清单")
        except (OSError, ET.ParseError):
            pass  # 构建产物可能过期、写到一半或被 clean 掉，不影响源码 Manifest 的结论，也不算 SCAN-001。

    snippets, seen = [], set()
    for name, module in names:
        r = _find_class(files, name, module)
        if r and r not in seen:
            seen.add(r)
            snippet = entry_snippet("\n".join(files[r]), r)
            if snippet:
                snippets.append(snippet)
    sdks, toml_errors = _sdks(root, files, catalog)
    return AndroidFacts(root, files=files, permissions=perms, sdks=sdks, api_calls=_api_calls(files, data_types),
                        entry_snippets=snippets, parse_errors=errors + toml_errors, manifest_ok=not errors)
