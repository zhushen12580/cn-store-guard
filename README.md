# cn-store-guard

**Find the privacy problems that get apps rejected by Chinese app stores, before you submit.**

English | [简体中文](README.zh-CN.md)

![cn-store-guard scanning the bundled Android demo: red findings with file and line evidence, cited regulations and fixes](docs/images/android-scan.png)

cn-store-guard is an agent skill for Claude Code and Codex (`shangjia-audit`) with a scanner that needs nothing but Python 3.11. One command scans a native Android project or a WeChat Mini Program, compares it with your privacy policy, and prints a red/yellow/green report with the file and line behind each likely rejection. It targets Huawei, Xiaomi, OPPO, vivo and Tencent MyApp (应用宝) for Android, and WeChat for Mini Programs. Reports and rule texts are in Chinese, the language of the store reviews.

It complements app-store-compliance, which covers Apple's App Store, and PrivacySentry and camille, which observe app behavior at runtime. cn-store-guard reads source code, so there is nothing to build and no device to connect.

## Features

- **Collection before consent.** Finds sensitive reads (Android ID, installed apps, clipboard and more) and third-party SDK initialization in the `onCreate` of the `Application` class and the launcher Activity, including same-file calls one level deep, such as `JPushInterface.init` reached through `initPush()`. If a consent check is present, the finding drops to yellow for you to confirm.
- **Privacy policy comparison.** Checks detected SDKs, dangerous permissions and personal information types against one or more policy files (`.txt`, `.md` or `.html`, in UTF-8 or GBK). Repeat `--policy` to combine a policy with a separate SDK list.
- **WeChat Mini Program checks.** `requiredPrivateInfos` declarations, conflicting `getFuzzyLocation` and `getLocation`, background location, the `scope.userLocation` description, privacy authorization handling, privacy guide coverage, clipboard reads, and the restricted `getUserProfile` and `getUserInfo`.
- **Evidence you can act on.** Each red or yellow finding lists its evidence as `file:line`, the documents it rests on (for example 工信部信管函〔2020〕164号) and a suggested fix.
- **SDK and permission inventory.** Recognizes 22 common Chinese SDKs from Gradle coordinates, version catalogs, `libs/` aar and jar files, and imports. Lists declared permissions, including those in merged manifests already under `build/`. Use the list to complete the third-party SDK section of your policy.
- **Manual checklist.** Checks that a static scan cannot settle, such as ICP filing, account deletion and withdrawing consent, appear as manual items instead of passing silently.
- **Open JSON rules.** 41 rules (28 automatic, 13 manual) in plain JSON. Add your own regex rule without touching Python.
- **Ready for CI.** JSON output with a `schema_version` and fixed exit codes. No network access, no prompts, no API keys.

## Quick start

You need Git and Python 3.11 or later. There is nothing to install: the scanner uses only the Python standard library and works offline.

```powershell
git clone https://github.com/zhushen12580/cn-store-guard.git
cd cn-store-guard
python skills\shangjia-audit\scripts\scan.py examples\android-demo --policy examples\android-demo\privacy-policy.html
```

The demo project is broken on purpose. Expect `结果：红 4 · 黄 5 · 绿 11 · 人工核查 12` at the top, the findings in the screenshot above, an SDK and permission inventory at the end, and exit code 1.

## Usage

Run these commands from the repository root in PowerShell. In Bash, use `/` for path separators and `python3` for the interpreter.

```powershell
python skills\shangjia-audit\scripts\scan.py examples\android-demo --policy examples\android-demo\privacy-policy.html
python skills\shangjia-audit\scripts\scan.py examples\miniprogram-demo --policy examples\miniprogram-demo\privacy-guide.txt
```

Both demos intentionally report red findings. The Chinese text report includes evidence paths and line numbers, remediation suggestions, and items for manual review.

![cn-store-guard scanning the bundled WeChat Mini Program demo](docs/images/miniprogram-scan.png)

For your own project, replace the paths below with your project directory and local policy files. Repeat `--policy` to combine disclosures. For an online privacy policy, use your browser's **Save As** option to save it as HTML and pass the saved file.

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --policy .\privacy.html --policy .\sdk-disclosures.txt
python skills\shangjia-audit\scripts\scan.py .\my-project --format json -o report.json
python skills\shangjia-audit\scripts\scan.py --list-rules
```

CI can use the process exit code (`$LASTEXITCODE` in PowerShell or `$?` in Bash).

| Code | Meaning |
| --- | --- |
| 0 | No red findings. Review yellow findings and manual checks separately. |
| 1 | One or more red findings. Fail the CI check and review the report. |
| 2 | Usage, input, or rules error. Fix the invocation or configuration and rerun. |

Use `--no-color` for one scan or set `NO_COLOR` for the shell session.

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --no-color
$env:NO_COLOR = '1'
python skills\shangjia-audit\scripts\scan.py .\my-project
Remove-Item Env:NO_COLOR
```

## Use as an agent skill

Copy the whole directory so the skill has its scanner and rule data.

```powershell
# Claude Code
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse skills\shangjia-audit $HOME\.claude\skills\shangjia-audit

# Codex
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse skills\shangjia-audit $HOME\.agents\skills\shangjia-audit
```

In Claude Code, enter `/shangjia-audit`. In Codex, enter `$shangjia-audit`. Give the agent the project path and any local policy files to scan. The skill tells the agent to explain red findings before yellow ones, propose changes and edit files only after you confirm, walk you through the manual checks, and finish with a remediation table.

## How it works

1. **Detect the project.** A directory with `AndroidManifest.xml` is scanned as Android. A directory with `app.json` (or the `miniprogramRoot` named in `project.config.json`) is scanned as a WeChat Mini Program. A repository with both gets both.
2. **Collect facts.** Manifests are parsed with `xml.etree`, Gradle files with regular expressions and `libs.versions.toml` with `tomllib`. Java and Kotlin sources are stripped of comments and matched line by line against the API patterns in `data-types.json`. The `onCreate` bodies of the entry classes are cut out by bracket matching. For Mini Programs, `app.json` and the `wx.*` calls in `.js`, `.ts` and `.wxml` files are collected.
3. **Read the policy.** HTML tags are stripped, text is decoded as UTF-8 with a GB18030 fallback, and the result is normalized for keyword matching.
4. **Evaluate the rules.** Each rule in `rejection-patterns.json` names a check type from a registry in `checks.py`. Checks read only the collected facts, never the disk.
5. **Report.** Chinese text (colored when the output is a terminal) or JSON.

The scanner uses regular expressions and bracket matching instead of a Java or Kotlin parser, so the skill directory can be copied anywhere and run without dependencies. The limits of that choice are listed under [Limitations](#limitations).

## Rule library

The bundled data is in [skills/shangjia-audit/data](skills/shangjia-audit/data).

- `rejection-patterns.json` defines automatic checks, manual checks, remediation suggestions, and source references.
- `sdk-catalog.json` identifies SDKs from dependency declarations, imports, and library filenames, and provides initialization patterns and policy names.
- `data-types.json` maps permissions, sensitive APIs, and policy keywords to categories of personal information.

Save the following as `my-rules.json` to add a `source_pattern` check without changing Python. This example flags WebView debugging enabled in Java or Kotlin using an example team release checklist as its source.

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

Each pattern is first matched against every line on its own, so `^`, `$`, `\A` and `\Z` anchor to that line. It is then matched against the whole file to catch calls split across lines; there `^` and `$` still mark line boundaries, and the evidence points to the line that holds the first non-blank character of the match. Empty files are skipped.

`--rules` replaces the default rule library for the scan. To keep the default checks, start with a copy of `rejection-patterns.json` and add the source and rule to it. The SDK and data type catalogs still come from the bundled data.

```powershell
python skills\shangjia-audit\scripts\scan.py .\my-project --rules my-rules.json
```

## Run the tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

To check line coverage of the scanner package as well:

```powershell
python -m pytest --cov=cnguard --cov-report=term-missing --cov-fail-under=80
```

## Limitations

- Policy comparison uses keywords. Review the context and completeness of disclosures manually.
- Android consent checks inspect `onCreate` and follow one level of same-file calls. More complex execution paths need manual review.
- The scanner reads native Android and WeChat Mini Program source projects and can use existing merged Android manifests. APKs, iOS, and HarmonyOS are outside its scope.
- The report is for self-review and is not legal advice.

## License

Released under the MIT License. See [LICENSE](LICENSE).

Built with Claude Code & Codex
