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


def read_password_argument(argv: list[str]) -> str:
    if len(argv) >= 2:
        return argv[1]
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise SystemExit("Passwords do not match")
    return first


def main(argv: list[str] | None = None) -> None:
    active_argv = list(argv or sys.argv)
    password = read_password_argument(active_argv)
    print(create_password_hash(password))


if __name__ == "__main__":
    main()
