from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_SRC = PROJECT_ROOT / "product_proxy" / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "product_proxy" / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from product_proxy_gateway.identity import create_password_hash


def escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def read_inputs(argv: list[str]) -> tuple[str, str]:
    if len(argv) >= 3:
        return argv[1], argv[2]
    if len(argv) >= 2:
        username = argv[1]
    else:
        username = input("Username: ").strip()
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise SystemExit("Passwords do not match")
    return username, first


def main(argv: list[str] | None = None) -> None:
    active_argv = list(argv or sys.argv)
    username, password = read_inputs(active_argv)
    password_hash = create_password_hash(password)
    print(
        "update proxy_gateway.users "
        f"set password_hash = '{escape_sql_literal(password_hash)}', "
        "auth_provider = 'postgres_local', "
        "updated_at = now(), "
        "session_version = session_version + 1 "
        f"where lower(username) = lower('{escape_sql_literal(username)}');"
    )


if __name__ == "__main__":
    main()
