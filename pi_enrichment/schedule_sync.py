#!/usr/bin/env python3
"""Download an operator-configured licensed schedule CSV during maintenance."""
import argparse
import fcntl
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from dataset_worker import download, sync_directory
from schedule_routes import import_csv


def sync(url, database, source, license_name):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("schedule URL must be public HTTPS without credentials, query or fragment")
    database = Path(database)
    database.parent.mkdir(parents=True, exist_ok=True)
    with database.with_suffix(database.suffix + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix=".schedule-sync-", dir=database.parent) as directory:
            stage = Path(directory)
            sha = download(url, stage / "schedule.csv")
            # The content hash provides an exact revision for a changing feed.
            count = import_csv(stage / "schedule.csv", stage / "schedule.sqlite3", source, sha, license_name)
            previous = database.with_suffix(database.suffix + ".previous")
            if database.exists():
                temp_link = stage / "previous"
                os.link(database, temp_link)
                os.replace(temp_link, previous)
            os.replace(stage / "schedule.sqlite3", database)
            sync_directory(database.parent)
            return count, sha


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("url", "database", "source", "license"):
        p.add_argument("--" + name, required=True)
    args = p.parse_args()
    try:
        count, sha = sync(args.url, args.database, args.source, args.license)
        print(f"Published {count} schedule rows; SHA-256 {sha}")
    except Exception as error:
        p.exit(1, f"Schedule maintenance failed: {error}\n")


if __name__ == "__main__":
    main()
