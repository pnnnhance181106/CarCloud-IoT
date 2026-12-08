"""Shared MQTT configuration loader for CarCloud local Python services."""

from __future__ import annotations

from getpass import getpass
import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().with_name(".env")


def load_dotenv(path: Path = ENV_PATH) -> None:
    """Populate os.environ from a local .env file without overriding existing vars."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def load_mqtt_config(*, interactive: bool = True, prompt_user: bool = False) -> tuple[str, int, str, str | None]:
    """Return (host, port, username, password) from env/.env, optionally prompting."""
    load_dotenv()
    host = os.getenv("CARCLOUD_MQTT_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.getenv("CARCLOUD_MQTT_PORT", "1883"))

    env_user = os.getenv("CARCLOUD_MQTT_USER")
    if env_user is not None:
        username = env_user.strip()
    elif interactive and prompt_user:
        username = input("MQTT username (Enter nếu broker không yêu cầu): ").strip()
    else:
        username = "carcloud"

    password = os.getenv("CARCLOUD_MQTT_PASSWORD")
    if username and not password and interactive:
        password = getpass(f"Mật khẩu MQTT cho {username}: ")

    return host, port, username, password
