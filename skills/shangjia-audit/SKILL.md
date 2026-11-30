---
name: shangjia-audit
description: 国内应用市场上架前的隐私合规静态扫描。扫描 Android 源码工程或原生微信小程序工程，并与隐私政策文本比对，找出华为、小米、OPPO、vivo、应用宝和微信小程序审核中最常见的驳回原因，例如同意前采集个人信息、同意前初始化第三方 SDK、SDK 和权限没有写进隐私政策、小程序没有声明 requiredPrivateInfos，输出带文件和行号、依据和修复建议的红黄绿报告。在提交审核前自查时使用，也在收到驳回、下架或通报后用来定位问题和整改。
---

# 上架隐私合规自查（shangjia-audit）

## 用途

在提交华为、小米、OPPO、vivo、应用宝或微信小程序审核之前，静态扫描 Android 源码工程或原生微信小程序工程，并和隐私政策文本比对，找出同意前采集、SDK 未披露、权限与政策不一致等常见驳回原因。收到驳回邮件或整改通知后，也可以用它定位问题、复扫确认。

扫描脚本只依赖 Python 3.11+ 标准库，不需要安装依赖，不联网，不读 stdin，只读取工程文件。

## 运行命令

`<技能目录>` 指本 SKILL.md 所在的目录（例如 `~/.claude/skills/shangjia-audit` 或 `~/.agents/skills/shangjia-audit`）。`<临时目录>` 用系统临时目录（Windows 为 `$env:TEMP`，macOS/Linux 为 `/tmp`），不要把报告写进用户的工程。

Windows（PowerShell）：

```
python <技能目录>\scripts\scan.py <工程路径> [--policy <政策文件>]... --format json -o <临时目录>\shangjia-report.json
```

macOS/Linux：

```
python3 <技能目录>/scripts/scan.py <工程路径> [--policy <政策文件>]... --format json -o <临时目录>/shangjia-report.json
```

- `--policy` 可以重复（例如隐私政策加 SDK 清单），内容会合并比对。支持 `.txt`、`.md`、`.html`、`.htm`；`.docx` 或 `.pdf` 需要请用户先另存为这几种格式。
- 不给 `--policy` 也能扫描，政策比对类规则会进入人工核查。
- 用 `-o` 时 stdout 只打印「已写入 <路径>」，结果从 JSON 文件里读。
- 给用户直接看报告时，可以去掉 `--format json -o …`，使用默认的 text 格式（顶部是红黄绿计数，每项带「依据：」和「修复：」）。
- `--list-rules` 列出全部规则，`-h` 查看全部参数和示例。

## 工作流

1. **确认工程路径和政策文件**：问清要扫描的工程根目录（Android 工程含 `AndroidManifest.xml`，小程序含 `app.json` 或 `project.config.json`），以及隐私政策、SDK 清单等文件的位置。用户没有政策文件时说明影响，再继续。
2. **运行**上面的命令，读取 JSON 报告。退出码为 2 时，把 stderr 里的中文错误原样告诉用户，协助改正输入后重新执行。
3. **先按红、再按黄解释问题（带文件:行号）**：每项写出规则 ID 和标题、证据位置 `文件:行号`、依据文件，以及为什么会被驳回。证据的 `note`（例如「经 initPush() 调用」）说明了调用链，要一起讲清楚。
4. **提出修改方案，用户确认后才改文件**：给出具体改法，例如把 SDK 初始化移到用户同意之后、在隐私政策里补上 SDK 名称和收集的信息。用户明确同意后再修改，改完重新运行扫描，确认对应的红黄项已经消失。
5. **把人工核查项逐条交给用户确认**：`status` 为 `manual` 的规则是静态扫描判断不了的（例如 ICP 备案、账号注销途径、撤回同意的途径）。逐条列出标题、`message` 和 `fix`，请用户回答已满足、未满足或不适用。
6. **输出整改清单表格**：按下面的模板汇总所有红、黄项和未满足的人工核查项。

## 退出码

- `0`：没有红色项。仍可能有黄色项和人工核查项，需要继续处理。
- `1`：至少有一个红色项，提审很可能被驳回。
- `2`：用法或输入错误，没有生成报告。例如路径不存在、未识别到 Android 工程或微信小程序、隐私政策文件不存在或格式不支持、规则文件非法、输出文件无法写入。

## JSON 关键字段

- `summary`：`red`、`yellow`、`green`、`manual` 四个计数。
- `project_types`：识别到的工程类型，`android` 和/或 `miniprogram`。
- `findings[]`：每条规则一项。
  - `id`、`title`、`platform`、`stores`：规则 ID、标题、平台和适用市场。
  - `status`：`red`（红）、`yellow`（黄）、`green`（绿，静态检查未命中）、`manual`（人工核查）。
  - `evidence[]`：`file`（相对工程目录，用 `/` 分隔）、`line`（`0` 表示行号未知，例如 aar/jar）、`text`（该行代码）、`note`（补充说明）。
  - `message`：补充说明，例如「检测到同意判断，请人工确认同意前不会执行」「使用 --policy 提供隐私政策文本以自动比对」。
  - `references[]`：依据文件的 `title` 和 `doc_no`（文号，可能为空）。只引用这里的内容，不要自行补充法规条款。
  - `fix`：修复建议。
- `inventory`：清单，用来核对隐私政策和 SDK 清单。
  - `android.sdks[]`：检测到的第三方 SDK（`name`、`vendor`、`evidence`）。
  - `android.permissions[]`：声明的权限（`name`、`evidence`）。
  - `miniprogram.required_private_infos`：app.json 声明的隐私接口。
  - `miniprogram.apis[]`：代码里实际调用的隐私接口（`name`、`evidence`）。

## 整改清单表格模板

| 级别 | 规则 | 位置 | 问题 | 修改建议 | 状态 |
|------|------|------|------|----------|------|
| 红 | AND-002 | app/src/main/java/com/example/demo/DemoApp.kt:25 | 同意隐私政策前初始化极光推送（经 `initPush()` 调用） | 把 `JPushInterface.init` 移到用户点击同意之后 | 待修改 |
| 黄 | AND-004 | app/src/main/java/com/example/demo/DemoApp.kt:19 | 读取 Android ID | … | 已修改，复扫通过 |
| 人工核查 | GEN-001 | — | 已完成 App/小程序 ICP 备案 | … | 待用户确认 |

「状态」取值：待修改、已修改，复扫通过、待用户确认、不适用。一条规则有多处证据时，可以在「位置」里列出多个 `文件:行号`，或者拆成多行。

## 约束

- 未经用户确认不修改文件。扫描本身是只读的，报告只写到临时目录。
- 不把扫描结论说成法律意见（本工具不构成法律意见）。用「可能被驳回」「建议」这类措辞，最终以应用市场审核结果和专业法律意见为准。
- 绿色只表示该规则的静态检查没有命中，不等于合规，不要据此承诺一定能过审。
- 不编造报告里没有的规则 ID、行号或依据文号。
