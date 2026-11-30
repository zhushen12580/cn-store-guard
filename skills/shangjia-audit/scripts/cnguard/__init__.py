TOOL = "cn-store-guard"
VERSION = "0.1.0"


class UsageError(Exception):
    """用法或输入错误：CLI 把 str(e) 打印到 stderr，退出码 2。"""
