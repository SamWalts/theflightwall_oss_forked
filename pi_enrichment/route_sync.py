#!/usr/bin/env python3
"""Refresh a pinned VRS generation when its revision or scope changes."""
import argparse
import os
from pathlib import Path
import re
import subprocess

from route_pipeline import import_generation
from route_reference import read_pointer, read_small_json


def sync(root, revision, scope):
    root = Path(root)
    if revision == "latest":
        # Query the public Git ref without a hosted API or access token.
        result = subprocess.run(
            ["git", "ls-remote", "--exit-code", "--refs",
             "https://github.com/vradarserver/standing-data.git", "refs/heads/main"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45, check=True,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        fields = result.stdout.decode("ascii").strip().split()
        if len(fields) != 2 or fields[1] != "refs/heads/main":
            raise ValueError("Unexpected VRS Git ref")
        revision = fields[0]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("ROUTE_REVISION must be a full lowercase commit hash")
    codes = None if scope == "all" else sorted(set(scope.split(",")))
    if (root / "active.json").exists():
        pointer = read_pointer(root)
        manifest = read_small_json(root / "generations" / pointer["active"] / "manifest.json")
        if manifest.get("revision") == revision and manifest.get("selected_airlines") == (codes if codes is not None else "all"):
            return "Already active"
    import_generation(root, revision, codes)
    return "Published VRS generation"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", required=True, type=Path)
    p.add_argument("--revision", required=True, help="Full commit hash or explicit opt-in 'latest'")
    p.add_argument("--scope", required=True, help="all or comma-separated canonical airline codes")
    args = p.parse_args()
    try:
        print(sync(args.data_dir, args.revision, args.scope))
    except Exception as error:
        p.exit(1, f"Route maintenance failed: {error}\n")


if __name__ == "__main__":
    main()
