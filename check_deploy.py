#!/usr/bin/env python
"""Verify that the DEPLOYED BayHunter (site-packages) matches this checkout's src/.

WHY. The fork is pip-installed non-editable, i.e. as a COPY (see deploy.sh). `import BayHunter`
therefore resolves to site-packages, not to src/. An edit to src/ that was never deployed is
SILENTLY INERT -- the inversion runs, produces plausible numbers, and uses the old code, with no
error. Conversely a hand-edit made directly in site-packages corresponds to no commit at all.
Either way the run's recorded `bayhunter_git_sha` describes code that did not execute.

This script is the pre-flight check. Call it at the top of every validation run and before any
production rerun. It resolves BayHunter by IMPORTING it, so it checks what Python would actually
load rather than a hardcoded path.

Exit codes:
    0  src/ and the deployed copy agree (and, unless --allow-dirty, the tree is clean)
    1  drift, or a dirty tree
    2  could not resolve one side (env not found, import failed)

Usage:
    python check_deploy.py [--allow-dirty] [-q]
"""
import argparse
import hashlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def git(*args):
    return subprocess.run(["git", "-C", HERE, *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--allow-dirty", action="store_true",
                    help="do not fail on a dirty working tree (still reports it)")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    # Resolve the deployed package the way Python does, not by a hardcoded path: if the env this
    # is run from is not the bayhunter env, that is itself the bug worth catching.
    try:
        import BayHunter
        deployed = os.path.dirname(os.path.abspath(BayHunter.__file__))
    except Exception as e:                                        # noqa: BLE001
        print(f"FAIL: cannot import BayHunter ({e}).\n"
              f"      Run this with the bayhunter env's interpreter, e.g.\n"
              f"      /opt/anaconda3/envs/bayhunter/bin/python {sys.argv[0]}", file=sys.stderr)
        return 2

    if os.path.abspath(deployed) == os.path.abspath(SRC):
        print(f"OK: BayHunter imports directly from src/ ({SRC}) -- editable install, no copy step.")
        return 0

    tracked = [os.path.basename(p) for p in git("ls-files", "src/*.py").splitlines()]
    if not tracked:
        print(f"FAIL: no tracked src/*.py found under {HERE}", file=sys.stderr)
        return 2

    drift, missing = [], []
    for f in tracked:
        s, d = os.path.join(SRC, f), os.path.join(deployed, f)
        if not os.path.exists(d):
            missing.append(f)
        elif sha256(s) != sha256(d):
            drift.append(f)

    dirty = git("status", "--porcelain", "--", "src", "setup.py")
    head = git("rev-parse", "HEAD")

    if not args.quiet:
        print(f"src/      : {SRC}")
        print(f"deployed  : {deployed}")
        print(f"git HEAD  : {head}{'  (DIRTY)' if dirty else ''}")
        print(f"checked   : {len(tracked)} module(s)")

    rc = 0
    if missing:
        print(f"FAIL: not deployed at all: {', '.join(missing)}", file=sys.stderr)
        rc = 1
    if drift:
        print(f"FAIL: DEPLOYED COPY IS STALE -- src/ has been edited but not deployed:\n"
              f"      {', '.join(drift)}\n"
              f"      Any run right now would silently use the OLD code. Run ./deploy.sh",
              file=sys.stderr)
        rc = 1
    if dirty and not args.allow_dirty:
        print(f"FAIL: working tree dirty, so the deployed code matches no commit and a result's\n"
              f"      bayhunter_git_sha ({head[:8]}) would misdescribe it. Commit, or pass\n"
              f"      --allow-dirty if you are deliberately testing:\n{dirty}", file=sys.stderr)
        rc = 1
    elif dirty:
        print(f"WARNING: tree dirty (allowed); bayhunter_git_sha will be recorded as dirty:\n{dirty}")

    if rc == 0 and not args.quiet:
        print("OK: deployed copy matches src/ and the tree is clean.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
