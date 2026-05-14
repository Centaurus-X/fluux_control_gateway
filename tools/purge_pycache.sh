#!/usr/bin/env bash
set -euo pipefail
ROOT="${1:-.}"
find "${ROOT}" -type d \( -name '__pycache__' -o -name '.pytest_cache' -o -name '.mypy_cache' -o -name '.ruff_cache' \) -prune -exec rm -rf {} +
find "${ROOT}" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete
