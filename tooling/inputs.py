"""Discover input workspaces; never mutate source files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[A-Z]+\Z")


class InputError(ValueError):
    pass


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def discover(root: Path) -> list[dict]:
    base = root / "inputs"
    if not base.is_dir() or base.is_symlink():
        raise InputError("inputs/ must be a real directory")
    result = []
    for folder in sorted(base.iterdir()):
        if folder.is_symlink():
            raise InputError(f"Symlink not permitted: {folder}")
        if not folder.is_dir():
            continue
        if not NAME.fullmatch(folder.name):
            raise InputError(f"Invalid input workspace: {folder.name}; use A-Z only")
        entry = {"input": folder.name, "inputs": [], "outputs": []}
        output = folder / "output"
        if output.exists() and not output.is_dir():
            raise InputError(f"Expected directory: {output}")
        for path in sorted(folder.rglob("*")):
            if path.is_symlink():
                raise InputError(f"Symlink not permitted: {path}")
            if path.is_dir():
                continue
            if not path.is_file():
                raise InputError(f"Not a regular file: {path}")
            rel = path.relative_to(folder)
            if any(part.startswith(".") for part in rel.parts):
                continue
            record = {"path": rel.as_posix(), "size_bytes": path.stat().st_size,
                      "sha256": file_hash(path)}
            entry["outputs" if rel.parts[0] == "output" else "inputs"].append(record)
        result.append(entry)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("list", "inventory", "validate"))
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        inputs = discover(args.root)
    except (OSError, InputError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.command == "inventory":
        print(json.dumps({"schema_version": 1, "inputs": inputs}, indent=2))
    elif args.command == "list":
        for item in inputs:
            print(item["input"])
    else:
        print(f"Validated {len(inputs)} input workspaces; no mandatory manifests or outputs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
