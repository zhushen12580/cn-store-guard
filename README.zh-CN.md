# cn-store-guard

**提审前跑一条命令，先把国内应用市场最常见的隐私合规驳回原因找出来。**

[English](README.md) | 简体中文

![cn-store-guard 扫描自带的 Android 示例工程：红色问题带文件和行号、依据文件和修复建议](docs/images/android-scan.png)

cn-store-guard 是一个给 Claude Code 和 Codex 用的「国内上架过审」技能（`shangjia-audit`），附带一个只依赖 Python 3.11 标准库的扫描脚本。它扫描原生 Android 工程或微信小程序工程，再和你的隐私政策比对，输出红黄绿报告，每个问题都标出文件和行号。Android 部分面向华为、小米、OPPO、vivo、应用宝，小程序部分面向微信。

同类工具里，app-store-compliance 覆盖的是 Apple App Store；PrivacySentry、camille 在运行时检测 App 行为，需要编译和真机。cn-store-guard 只读源码，不用编译，也不用连手机。

## 功能

- **同意前采集**：检查 `Application` 类和启动 Activity 的 `onCreate`，找出同意隐私政策前读取 Android ID、应用列表、剪贴板等信息，以及初始化第三方 SDK 的代码；同一文件里直接调用的方法会展开一层，例如经 `initPush()` 调用的 `JPushInterface.init`。代码里有同意判断时降为黄色，提示人工确认。
- **隐私政策比对**：把检测到的 SDK、危险权限和个人信息类型，与一个或多个政策文件（`.txt`、`.md`、`.html`，UTF-8 或 GBK 编码）做关键词比对。隐私政策和《第三方 SDK 清单》分成两个文件时，重复传 `--policy` 即可合并比对。
- **微信小程序检查**：`requiredPrivateInfos` 声明、`getFuzzyLocation` 与 `getLocation` 同时声明、后台定位、`scope.userLocation` 用途说明、隐私授权处理、隐私保护指引覆盖、读取剪贴板，以及已调整的 `getUserProfile`、`getUserInfo`。
- **问题能直接定位**：每个红、黄项都列出 `文件:行号` 形式的证据、依据文件（例如工信部信管函〔2020〕164号）和修复建议。
- **SDK 与权限清单**：从 Gradle 坐标、版本目录、`libs/` 下的 aar/jar 和 import 语句识别 22 个常见国内 SDK；列出声明的权限，包括 `build/` 下已有的合并清单里的权限。这份清单可以直接拿去补隐私政策里的第三方 SDK 部分。
- **人工核查清单**：ICP 备案、账号注销、撤回同意这类静态扫描判断不了的项目，单独列为人工核查，不会算作通过。
- **开放的 JSON 规则库**：共 41 条规则（自动 28 条，人工 13 条），都是纯 JSON。加一条正则规则不用改 Python。
- **适合接入 CI**：JSON 输出带 `schema_version`，退出码固定。不联网，不等待输入，也不需要任何 API key。

## 快速开始

需要 Git 和 Python 3.11 及以上版本。不用安装任何依赖，扫描脚本只用标准库，离线可用。

```powershell
git clone https://github.com/zhushen12580/cn-store-guard.git
cd cn-store-guard
python skills\shangjia-audit\scripts\scan.py examples\android-demo --policy examples\android-demo\privacy-policy.html
```

示例工程是故意写错的。报告顶部应显示 `结果：红 4 · 黄 5 · 绿 11 · 人工核查 12`，接着是上图中的问题，末尾附 SDK 和权限清单，退出码为 1。

## 用法

以下命令在仓库根目录的 PowerShell 中执行。在 Bash 中把路径分隔符换成 `/`，解释器换成 `python3`。

```powershell
python skills\shangjia-audit\scripts\scan.py examples\android-demo --policy examples\android-demo\privacy-policy.html
python skills\shangjia-audit\scripts\scan.py examples\miniprogram-demo --policy examples\miniprogram-demo\privacy-guide.txt
```

两个示例都会报出红色项。报告里有证据文件和行号、修复建议，以及需要人工核查的项目。

![cn-store-guard 扫描自带的微信小程序示例工程](docs/images/miniprogram-scan.png)

扫描自己的工程时，把下面的路径换成你的工程目录和本地政策文件。`--policy` 可以重复，多个文件合并比对。隐私政策只有网页版时，用浏览器的「另存为」保存成 HTML 再传入。

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --policy .\privacy.html --policy .\sdk-disclosures.txt
python skills\shangjia-audit\scripts\scan.py .\my-project --format json -o report.json
python skills\shangjia-audit\scripts\scan.py --list-rules
```

CI 可以直接看退出码（PowerShell 用 `$LASTEXITCODE`，Bash 用 `$?`）。

| 退出码 | 含义 |
| --- | --- |
| 0 | 没有红色项。黄色项和人工核查项仍需另行处理。 |
| 1 | 至少有一个红色项。让 CI 失败，并查看报告。 |
| 2 | 用法、输入或规则文件有误。改正后重新运行。 |

单次扫描加 `--no-color` 关闭颜色，或者在当前终端会话里设置 `NO_COLOR`。

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --no-color
$env:NO_COLOR = '1'
python skills\shangjia-audit\scripts\scan.py .\my-project
Remove-Item Env:NO_COLOR
```

## 作为 Agent 技能使用

把整个目录复制过去，技能才能带上扫描脚本和规则数据。

```powershell
# Claude Code
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse skills\shangjia-audit $HOME\.claude\skills\shangjia-audit

# Codex
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse skills\shangjia-audit $HOME\.agents\skills\shangjia-audit
```

在 Claude Code 中输入 `/shangjia-audit`，在 Codex 中输入 `$shangjia-audit`，然后告诉 Agent 工程路径和本地政策文件。技能会让 Agent 先讲红色项、再讲黄色项，提出修改方案并在你确认后才改文件，再把人工核查项逐条交给你确认，最后输出一张整改清单表格。

## 工作原理

1. **识别工程**：目录里有 `AndroidManifest.xml` 就按 Android 工程扫描；有 `app.json`（或 `project.config.json` 指定的 `miniprogramRoot`）就按微信小程序扫描。两种都有时一起扫。
2. **收集事实**：用 `xml.etree` 解析 Manifest，用正则读 Gradle 文件，用 `tomllib` 读 `libs.versions.toml`。Java/Kotlin 源码去掉注释后，按 `data-types.json` 里的 API 正则逐行匹配。入口类的 `onCreate` 方法体用括号配对截取。小程序部分读取 `app.json`，以及 `.js`、`.ts`、`.wxml` 里的 `wx.*` 调用。
3. **读取政策**：去掉 HTML 标签，先按 UTF-8 解码，失败再回退 GB18030，规范化后用于关键词比对。
4. **按规则求值**：`rejection-patterns.json` 里每条规则指定一种检查类型，对应 `checks.py` 注册表里的函数。检查函数只读收集好的事实，不读磁盘。
5. **输出报告**：中文文本（输出到终端时带颜色）或 JSON。

扫描器用正则加括号配对，没有用 Java/Kotlin 解析器，所以技能目录复制到哪里都能直接运行，不需要装依赖。这样做的局限见[局限](#局限)。

## 规则库

规则数据在 [skills/shangjia-audit/data](skills/shangjia-audit/data)。

- `rejection-patterns.json`：自动检查、人工核查、修复建议和依据文件。
- `sdk-catalog.json`：根据依赖声明、import 和库文件名识别 SDK，并提供初始化特征和政策中的名称。
- `data-types.json`：把权限、敏感 API 和政策关键词对应到个人信息类型。

把下面的内容存成 `my-rules.json`，就能加一条 `source_pattern` 检查，不用改 Python。这个例子以一份示例的团队发布检查表为依据，检查 Java 或 Kotlin 里开启 WebView 调试的调用。

```json
{
  "schema_version": 1,
  "sources": {
    "team-release": {"title": "Example team release checklist"}
  },
  "rules": [
    {
      "id": "CUSTOM-001",
      "title": "WebView debugging enabled",
      "platform": "android",
      "stores": ["huawei", "xiaomi", "oppo", "vivo", "yingyongbao"],
      "category": "security",
      "severity": "yellow",
      "check": "source_pattern",
      "params": {
        "patterns": ["setWebContentsDebuggingEnabled\\(\\s*true\\s*\\)"],
        "extensions": [".java", ".kt"]
      },
      "detection": "Find calls that enable WebView debugging.",
      "fix": "Disable WebView debugging in release builds.",
      "references": [{"source": "team-release"}]
    }
  ]
}
```

每个正则先逐行匹配，`^`、`$`、`\A`、`\Z` 都以这一行为界；再对整个文件匹配，补上跨行写的调用。整文件匹配时 `^` 和 `$` 仍按行生效，证据指向匹配中第一个非空白字符所在的行。空文件跳过。

`--rules` 会整体替换默认规则库。想保留默认检查，就复制一份 `rejection-patterns.json`，把新的依据和规则加进去。SDK 和信息类型目录始终使用自带的数据。

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --rules my-rules.json
```

## 运行测试

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

同时检查扫描器包的行覆盖率：

```powershell
python -m pytest --cov=cnguard --cov-report=term-missing --cov-fail-under=80
```

## 局限

- 政策比对只看关键词。「提到了」不等于「披露合规」，披露的上下文和完整性需要人工检查。
- Android 同意前检查只看 `onCreate`，并且只展开一层同文件调用。更复杂的执行路径需要人工核查。
- 只扫描原生 Android 和微信小程序源码工程，可以读取已有的 Android 合并清单。APK、iOS 和鸿蒙不在范围内。
- 报告仅供自查，不构成法律意见。

## 许可证

本项目采用 MIT 许可证，详见 [LICENSE](LICENSE)。

Built with Claude Code & Codex
