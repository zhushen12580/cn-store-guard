from __future__ import annotations

import sys

# 守卫必须在 import cnguard 之前；本文件只用 3.7 也能解析的语法。
if sys.version_info < (3, 11):
    sys.stderr.write("需要 Python 3.11+\n")
    sys.exit(2)

import argparse
import os
import stat
from pathlib import Path

from cnguard import TOOL, VERSION, UsageError, android, miniprogram
from cnguard.checks import evaluate
from cnguard.policy import load_policy
from cnguard.project import detect
from cnguard.report import Report, build_inventory, render_json, render_rules, render_text, summarize, use_color
from cnguard.rules import load_catalog, load_data_types, load_rules


class _Formatter(argparse.RawDescriptionHelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        return super().add_usage(usage, actions, groups, prefix or "用法：")


EPILOG = """\
示例：
  python scan.py examples\\android-demo
  python scan.py D:\\你的工程 --policy 隐私政策.html --policy SDK清单.txt
  python scan.py D:\\你的工程 --format json -o report.json
  python scan.py --list-rules
退出码：0 无红色项；1 有红色项；2 用法、输入或规则文件错误"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scan.py", add_help=False, formatter_class=_Formatter, epilog=EPILOG,
                                     description=f"{TOOL}：国内应用市场与微信小程序上架前的隐私合规静态扫描")
    args = parser.add_argument_group("参数")
    args.add_argument("path", nargs="?", help="要扫描的工程目录")
    opts = parser.add_argument_group("选项")
    opts.add_argument("--policy", action="append", metavar="文件",
                      help="隐私政策文件（.txt/.md/.html），可重复传入多个后合并比对")
    opts.add_argument("--format", choices=("text", "json"), default="text", help="输出格式：text（默认）或 json")
    opts.add_argument("-o", dest="output", metavar="文件", help="把报告写入文件（UTF-8）")
    opts.add_argument("--rules", metavar="规则文件", help="用指定的规则文件整体替换默认规则")
    opts.add_argument("--no-color", action="store_true", help="不输出颜色（也可设置环境变量 NO_COLOR）")
    opts.add_argument("--list-rules", action="store_true", help="列出当前规则后退出")
    opts.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    opts.add_argument("--version", action="version", version=f"{TOOL} {VERSION}", help="显示版本号并退出")
    return parser


def scan(ns: argparse.Namespace) -> Report:
    project = detect(Path(ns.path))
    data_types, catalog = load_data_types(), load_catalog()
    doc = load_rules(ns.rules, data_types)
    policy = load_policy(ns.policy) if ns.policy else None
    facts = android.collect(project.root, catalog, data_types) if project.android else None
    mp = miniprogram.collect(project.root, project.mp_root, data_types) if project.mp_root else None
    findings = evaluate(doc["rules"], facts, mp, policy, catalog, data_types)
    return Report(ns.path, project.types, ns.policy or [], findings, doc["sources"],
                  build_inventory(facts, mp, catalog, data_types))


def write_output(path: str, text: str) -> None:
    try:
        Path(path).write_text(text + "\n", encoding="utf-8", errors="replace")
    except OSError:
        raise UsageError(f"无法写入输出文件：{path}") from None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.path is None and not ns.list_rules:
        parser.print_usage(sys.stderr)
        return 2
    try:
        if ns.list_rules:  # 忽略 path
            out, code = render_rules(load_rules(ns.rules)["rules"], ns.format), 0
        else:
            report = scan(ns)
            color = not ns.output and use_color(sys.stdout, ns.no_color, os.environ)
            out = render_json(report) if ns.format == "json" else render_text(report, color)
            code = 1 if summarize(report.findings)["red"] else 0
        if ns.output:
            write_output(ns.output, out)
            out = f"已写入 {ns.output}"
    except UsageError as e:
        sys.stderr.write(f"{e}\n")
        return 2
    print(out)
    return code


def configure_output(stream) -> None:
    encoding = None
    if (sys.platform == "win32" and not sys.flags.utf8_mode
            and not os.environ.get("PYTHONIOENCODING")
            and stat.S_ISFIFO(os.fstat(stream.fileno()).st_mode)):
        import ctypes

        # Windows PowerShell 解码管道时用控制台代码页，可能与系统默认编码不同。
        code_page = ctypes.windll.kernel32.GetConsoleOutputCP()
        if code_page:
            encoding = f"cp{code_page}"
    stream.reconfigure(encoding=encoding, errors="replace")


if __name__ == "__main__":
    configure_output(sys.stdout)
    configure_output(sys.stderr)
    sys.exit(main())
