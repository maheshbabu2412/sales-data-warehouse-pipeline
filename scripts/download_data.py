#!/usr/bin/env python3
"""Download the Kaggle dataset with YOUR OWN Kaggle credentials.

Dataset: "E-Commerce Data" by carrie1 (UCI Online Retail)
  https://www.kaggle.com/datasets/carrie1/ecommerce-data

Setup (once): create a Kaggle API token on your account page and place the
downloaded kaggle.json at ~/.kaggle/kaggle.json (chmod 600). Never commit
that file or the dataset — data/ is gitignored in this repo.

Usage:
    python3 scripts/download_data.py            # uses kaggle CLI if present
    python3 scripts/download_data.py --check    # only report what's missing

Equivalent manual command:
    kaggle datasets download -d carrie1/ecommerce-data -p data/raw --unzip
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "raw"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="report credential/tooling status without downloading")
    args = parser.parse_args(argv)

    creds = Path.home() / ".kaggle" / "kaggle.json"
    kaggle_cli = shutil.which("kaggle")
    try:
        import kagglehub  # noqa: F401
        has_kagglehub = True
    except ImportError:
        has_kagglehub = False

    print(f"kaggle.json present: {creds.exists()} ({creds})")
    print(f"kaggle CLI on PATH:  {bool(kaggle_cli)}")
    print(f"kagglehub installed: {has_kagglehub}")
    if args.check:
        return 0
    if not creds.exists():
        print("\nNo Kaggle credentials found. Create an API token in your "
              "Kaggle account settings, save kaggle.json to ~/.kaggle/, "
              "then rerun. No download was attempted.", file=sys.stderr)
        return 2

    DEST.mkdir(parents=True, exist_ok=True)
    if kaggle_cli:
        cmd = [kaggle_cli, "datasets", "download", "-d", "carrie1/ecommerce-data",
               "-p", str(DEST), "--unzip"]
        print("Running:", " ".join(cmd))
        return subprocess.run(cmd, check=False).returncode
    if has_kagglehub:
        import kagglehub
        path = kagglehub.dataset_download("carrie1/ecommerce-data")
        print(f"Downloaded via kagglehub to {path}; copy data.csv into {DEST}")
        return 0
    print("Install one of:  pip install kaggle   OR   pip install kagglehub",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
