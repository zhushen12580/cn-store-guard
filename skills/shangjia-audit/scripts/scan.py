from __future__ import annotations

import sys

# 守卫必须在 import cnguard 之前；本文件只用 3.7 也能解析的语法。
if sys.version_info < (3, 11):
    sys.stderr.write("需要 Python 3.11+\n")
    sys.exit(2)

import argparse

from cnguard import TOOL, VERSION


class _Formatter(argparse.RawDescriptionHelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        return super().add_usage(usage, actions, groups, prefix or "用法：")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="scan.py", add_help=False, formatter_class=_Formatter)
    args = parser.add_argument_group("参数")
    args.add_argument("path", nargs="?", help="要扫描的工程目录")
    opts = parser.add_argument_group("选项")
    opts.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    opts.add_argument("--version", action="version", version=f"{TOOL} {VERSION}", help="显示版本号并退出")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.path is None:
        parser.print_usage(sys.stderr)
        return 2
    sys.stderr.write("扫描功能尚未实现\n")  # 任务 4 替换
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
    sys.exit(main())
