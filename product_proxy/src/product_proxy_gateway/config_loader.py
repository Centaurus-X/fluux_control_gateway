from __future__ import annotations

import os
import re
from functools import partial
from pathlib import Path
from typing import Any

ENV_PATTERN = re.compile(r"\$\{([^}:]+)(?::-(.*?))?\}")


def read_text_file(path: str | Path) -> str:
    resolved_path = Path(path).expanduser().resolve()
    return resolved_path.read_text(encoding="utf-8")


def load_yaml_file(path: str | Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is required to load YAML configuration files") from exc

    content = read_text_file(path)
    loaded = yaml.safe_load(content)
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ValueError(f"YAML root must be an object: {path}")
    return loaded


def deep_merge_dicts(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = dict(base)
    for key, value in overlay.items():
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = deep_merge_dicts(current, value)
        else:
            result[key] = value
    return result


def replace_env_match(match: Any, env: dict[str, str]) -> str:
    name = str(match.group(1))
    fallback = match.group(2)
    if name in env:
        return str(env[name])
    if fallback is not None:
        return str(fallback)
    return ""


def expand_env_string(value: str, env: dict[str, str]) -> str:
    return ENV_PATTERN.sub(partial(replace_env_match, env=env), value)


def expand_env_value(value: Any, env: dict[str, str]) -> Any:
    if isinstance(value, str):
        return expand_env_string(value, env)
    if isinstance(value, list):
        return [expand_env_value(item, env) for item in value]
    if isinstance(value, dict):
        return {key: expand_env_value(item, env) for key, item in value.items()}
    return value


def load_config(config_path: str | Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    config = load_yaml_file(config_path)
    active_env = dict(os.environ)
    if env:
        active_env.update(env)
    return expand_env_value(config, active_env)


def get_config_value(config: dict[str, Any], dotted_path: str, default: Any = None) -> Any:
    current: Any = config
    for part in dotted_path.split("."):
        if not isinstance(current, dict):
            return default
        if part not in current:
            return default
        current = current[part]
    return current


def require_config_value(config: dict[str, Any], dotted_path: str) -> Any:
    value = get_config_value(config, dotted_path)
    if value is None:
        raise ValueError(f"Required configuration value missing: {dotted_path}")
    return value
