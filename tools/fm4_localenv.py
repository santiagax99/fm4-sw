"""Read FM4_* settings: the process environment first, then tools/local.env (KEY=VALUE lines).

Usage: import fm4_localenv; fm4_localenv.get("FM4_CONSOLE") or fm4_localenv.require("FM4_SERVER")."""
import os
import sys

_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local.env")


def get(name, default=None):
    if name in os.environ:
        return os.environ[name]
    try:
        with open(_FILE) as f:
            for line in f:
                line = line.strip()
                key, sep, value = line.partition("=")
                if sep and not line.startswith("#") and key.strip() == name:
                    return value.strip().strip("'\"")
    except OSError:
        pass
    return default


def require(name):
    value = get(name)
    if not value:
        sys.exit(f"{name} is not set: export it or add it to tools/local.env (see tools/local.env.example)")
    return value
