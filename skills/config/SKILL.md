---
description: Set the plugin's options. --lang=<locale> sets the language of /moonie-usage:usage, such as --lang=fr or --lang=zh_TW.
disable-model-invocation: true
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/config.py" *)
  - Bash(py -3 "${CLAUDE_PLUGIN_ROOT}/config.py" *)
---

Run this command, once, and nothing else:

```
python3 "${CLAUDE_PLUGIN_ROOT}/config.py" $ARGUMENTS
```

On Windows, run `py -3 "${CLAUDE_PLUGIN_ROOT}/config.py" $ARGUMENTS` instead.

Repeat its output verbatim, with no comment.
