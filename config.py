"""The plugin's options, kept in its state folder: `config.py --lang=fr` sets the language of the usage view.

Usage: /moonie-usage:config --lang=fr       (with no argument, it prints the current options)

It always exits 0, and says what it did. This file must stay importable by an older Python, like the status it serves.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reader  # noqa: E402
from status_text import TEXT  # noqa: E402

DEFAULT_LANGUAGE = "en_GB"
# A short name is the locale it starts, and these name which one where several do.
SHORT_NAMES = {"en": "en_GB", "nl": "nl_NL", "zh": "zh_CN"}


def config_file(env):
    return reader.state_dir(env) / "config.json"


def locale(name):
    """The locale a name means, exact or short, or None."""
    if name in TEXT:
        return name
    found = [known for known in TEXT if known.split("_")[0] == name]
    return SHORT_NAMES.get(name) or (found[0] if len(found) == 1 else None)


def language(env):
    """The chosen language: anything unreadable or unknown is the default, as a view must never fail on its option."""
    try:
        found = json.loads(config_file(env).read_text(encoding="utf-8")).get("lang")
    except (OSError, ValueError, AttributeError):
        return DEFAULT_LANGUAGE
    return found if isinstance(found, str) and found in TEXT else DEFAULT_LANGUAGE


def set_language(env, lang):
    path = config_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"lang": lang}, stream)
        os.replace(temporary, str(path))
    except BaseException:
        os.unlink(temporary)
        raise


def main(argv=None, env=None, stdout=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ) if env is None else env
    stdout = sys.stdout if stdout is None else stdout
    choices = ", ".join(sorted(TEXT))
    chosen = locale(argv[0][7:]) if len(argv) == 1 and argv[0].startswith("--lang=") else None
    if not argv:
        line = f"lang={language(env)}"
    elif chosen:
        try:
            set_language(env, chosen)
            line = f"lang={chosen}: saved"
        except OSError as error:
            line = f"not saved: {error}".replace("\n", " ")
    else:
        line = f"not saved: use --lang= with one of {choices}"
    stdout.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
