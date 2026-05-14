from __future__ import annotations

import argparse
from pathlib import Path


def iter_paths(root: Path, max_depth: int | None) -> list[Path]:
    root = root.resolve()
    result: list[Path] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if max_depth is not None and len(rel.parts) > max_depth:
            continue
        if any(part in {".git", "__pycache__", ".pytest_cache", ".venv"} for part in rel.parts):
            continue
        result.append(rel)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Print a compact repository tree.")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--max-depth", type=int, default=3)
    args = parser.parse_args()

    root = Path(args.root)
    for rel in iter_paths(root, args.max_depth):
        prefix = "[D]" if (root / rel).is_dir() else "[F]"
        print(f"{prefix} {rel.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
