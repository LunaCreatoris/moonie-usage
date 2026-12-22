---
description: Read the plan's current usage, the weekly window and the five-hour one when the plan has one.
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/status.py" --markdown)
  - Bash(py -3 "${CLAUDE_PLUGIN_ROOT}/status.py" --markdown)
---

Run this command, once, and nothing else. A reading older than a minute is renewed first, which takes a few seconds:

```
python3 "${CLAUDE_PLUGIN_ROOT}/status.py" --markdown
```

On Windows, run `py -3 "${CLAUDE_PLUGIN_ROOT}/status.py" --markdown` instead.

Repeat its output verbatim, as markdown outside any code block, with no comment.
