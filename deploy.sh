#!/usr/bin/env bash
# Deploy src/*.py into the bayhunter env's site-packages.
#
# WHY THIS EXISTS. This fork is pip-installed NON-EDITABLE, i.e. as a COPY:
#     BayHunter-2.1.dist-info/direct_url.json -> {"dir_info": {}, ...}   (no "editable": true)
# so `import BayHunter` resolves to site-packages, NOT to src/. Editing src/*.py alone is
# SILENTLY INERT: the inversion runs, produces plausible numbers, and uses the OLD code, with no
# error anywhere. That is the single most dangerous failure mode in this repo, which is why the
# deploy step is a script and not a remembered `cp`.
#
# We deliberately do NOT `pip install .`: that re-runs the f2py/gfortran build of
# BayHunter.surfdisp96_ext (and historically rfmini), which is fragile on this machine and is why
# the rfmini extension is commented out of setup.py. The Python modules are pure Python, so a copy
# is exact and the compiled extension in site-packages is left untouched.
#
# Usage:  ./deploy.sh [--force]
#         --force    deploy even with a dirty working tree (records the tree as dirty)
#
# Verify afterwards with:  python check_deploy.py

set -euo pipefail

BH="${BAYHUNTER_SITE_PACKAGES:-/opt/anaconda3/envs/bayhunter/lib/python3.10/site-packages/BayHunter}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/src"

[ -d "$BH" ]  || { echo "ERROR: site-packages BayHunter not found: $BH" >&2; exit 1; }
[ -d "$SRC" ] || { echo "ERROR: src/ not found: $SRC" >&2; exit 1; }

force=0
[ "${1:-}" = "--force" ] && force=1

dirty=$(git -C "$(dirname "$SRC")" status --porcelain -- src setup.py)
if [ -n "$dirty" ] && [ "$force" -eq 0 ]; then
    echo "ERROR: working tree is dirty -- deploying now would put code into site-packages that" >&2
    echo "       corresponds to NO commit, so a result's bayhunter_git_sha would be a lie." >&2
    echo "       Commit first, or re-run with --force if you are deliberately testing." >&2
    echo "$dirty" >&2
    exit 1
fi

sha=$(git -C "$(dirname "$SRC")" rev-parse HEAD)
echo "deploying $SRC -> $BH"
echo "  git HEAD : $sha$([ -n "$dirty" ] && echo '  (DIRTY -- forced)')"

# Only the tracked Python modules. Not .bak files, not __pycache__, not the extensions
# (surfdisp96_ext is a compiled .so already installed; copying .f source would do nothing).
n=0
for f in $(git -C "$(dirname "$SRC")" ls-files 'src/*.py' | xargs -n1 basename); do
    cp "$SRC/$f" "$BH/$f"
    printf '  %s  %s\n' "$(shasum -a 256 "$BH/$f" | cut -c1-16)" "$f"
    n=$((n + 1))
done

# A stale .pyc would shadow the copy only if mtime+size collided; cp updates mtime so this is
# belt-and-braces, and it costs nothing.
rm -rf "$BH/__pycache__"

# Stamp the commit INTO site-packages. Without this the deployed tree has no provenance at all:
# it lives outside the repo, so a run importing it cannot discover which commit it came from
# (site-packages is not a git checkout, and `git -C site-packages rev-parse HEAD` fails). The
# runner reads this file into the result npz, which is what lets you answer "what code produced
# this figure?" from the npz alone, months later.
cat > "$BH/.deploy_info.json" <<JSON
{
  "git_sha": "$sha",
  "dirty": $([ -n "$dirty" ] && echo true || echo false),
  "source": "$(dirname "$SRC")",
  "deployed_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
JSON

echo "deployed $n module(s); __pycache__ cleared; .deploy_info.json stamped"
echo "run 'python check_deploy.py' to confirm"
