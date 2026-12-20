#!/usr/bin/env python3
"""Verify retained System revisions or open one as a detached Git worktree."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / "profiles"
REVIEWS = json.loads((PROFILES / "source-reviews.json").read_text())


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", ROOT, *args], text=True).strip()


def verify(review):
    commit = review["commit"]
    if git("rev-parse", f"{commit}^{{tree}}") != review["tree"]:
        raise ValueError(f"Unexpected source tree for {commit}")
    if "overlay" in review:
        profile = PROFILES / review["overlay"]
        if not profile.is_dir() or profile.resolve().parent != PROFILES.resolve():
            raise ValueError(f"Invalid profile directory {profile}")
        for source in profile.rglob("*"):
            if source.is_symlink():
                raise ValueError(f"Profile contains symlink {source}")


def open_profile(review, dest, exact):
    verify(review)
    git("worktree", "add", "--detach", str(dest.resolve()), review["commit"])
    if not exact and "overlay" in review:
        # Only tracked files in this profile replace the original ABI cohort.
        # Ignore local build products, bytecode and editor scratch files.
        directory = PROFILES / review["overlay"]
        for name in git("ls-files", "-z", "--", str(directory)).split("\0"):
            if not name:
                continue
            path = ROOT / name
            target = dest / path.relative_to(directory)
            if not target.resolve().is_relative_to(dest.resolve()):
                raise ValueError(f"Profile target is outside the checkout: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    print(dest.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", nargs="?", choices=REVIEWS)
    parser.add_argument("destination", nargs="?", type=Path)
    parser.add_argument("--exact", action="store_true", help="Open the original revision without profile edits")
    parser.add_argument("--check", action="store_true", help="Verify every original source tree is reachable")
    args = parser.parse_args()
    if args.check:
        ancestors = set(git("rev-list", "HEAD").splitlines())
        for key, item in REVIEWS.items():
            verify(item)
            if item["commit"] not in ancestors:
                raise ValueError(f"Missing ancestry for review {key} (a full clone is required)")
        print(f"Verified {len(REVIEWS)} retained reviews")
    elif args.review and args.destination and not args.destination.exists():
        open_profile(REVIEWS[args.review], args.destination, args.exact)
    else:
        parser.error("Specify --check or a review number and a new destination")


if __name__ == "__main__":
    main()
