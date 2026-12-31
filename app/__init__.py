"""Gravitas. When run without Docker, settings are read from a .env file in the current folder."""

import os


def _load_dotenv(path=".env"):
    """KEY=value lines; values already in the environment win. Quotes around values are removed."""
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(os.environ.get("GRAVITAS_ENV_FILE", ".env"))
