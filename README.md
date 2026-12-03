# cn-store-guard

cn-store-guard is a privacy review skill for Claude Code and Codex with a zero-dependency scanner for native Android apps submitted to mainland Chinese app stores (Huawei, Xiaomi, OPPO, vivo, and Tencent MyApp) and for WeChat Mini Programs. It checks for sensitive API calls, SDK initialization before consent, permissions and privacy disclosures, and Mini Program privacy configuration. It complements app-store-compliance, which covers Apple's App Store, and PrivacySentry and camille, which observe app behavior at runtime.

## Requirements

- Git and Python 3.11 or later.
- For development, install pytest and pytest-cov from `requirements-dev.txt`.

## Install

```powershell
git clone https://github.com/zhushen12580/cn-store-guard.git
cd cn-store-guard
```

The scanner runs directly from the checkout with the Python standard library. It works offline.

## Usage

Run these commands from the repository root in PowerShell. In Bash, use `/` for path separators and `python3` for the interpreter.

```powershell
python skills\shangjia-audit\scripts\scan.py examples\android-demo --policy examples\android-demo\privacy-policy.html
python skills\shangjia-audit\scripts\scan.py examples\miniprogram-demo --policy examples\miniprogram-demo\privacy-guide.txt
```

Both demos intentionally report red findings. The Chinese text report includes evidence paths and line numbers, remediation suggestions, and items for manual review.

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

In Claude Code, enter `/shangjia-audit`. In Codex, enter `$shangjia-audit`. Give the agent the project path and any local policy files to scan.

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

## Limitations

- Policy comparison uses keywords. Review the context and completeness of disclosures manually.
- Android consent checks inspect `onCreate` and follow one level of same-file calls. More complex execution paths need manual review.
- The scanner reads native Android and WeChat Mini Program source projects and can use existing merged Android manifests. APKs, iOS, and HarmonyOS are outside its scope.
- The report is for self-review and is not legal advice.

## License

[MIT](LICENSE)

Built with Claude Code & Codex
