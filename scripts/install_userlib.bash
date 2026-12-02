#!/bin/bash
# Install the Python packages that the LSST stack lacks into LSST_PYTHON_USERLIB.
#
# Packages the stack already provides are pinned to the stack's versions while
# resolving, then removed from the userlib. The userlib then never shadows the
# stack's compiled packages (numpy, scipy, ...) with copies built for another
# Python version.
#
# Usage: bash scripts/install_userlib.bash [TARGET_DIR]
#   TARGET_DIR defaults to LSST_PYTHON_USERLIB in .env. The new userlib is built
#   and import-checked in TARGET_DIR.new, then swapped in; an existing
#   TARGET_DIR is kept as TARGET_DIR.bak-YYYYmmddHHMMSS. If the build or the
#   check fails, TARGET_DIR is left untouched.
set -eo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -f "$REPO_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source <(grep -v '^#' "$REPO_DIR/.env" | grep -v '^[[:space:]]*$')
  set +a
fi

TARGET="${1:-$LSST_PYTHON_USERLIB}"
if [[ -z "$TARGET" ]]; then
  echo "Error: pass TARGET_DIR or set LSST_PYTHON_USERLIB in .env" >&2
  exit 1
fi
TARGET="$(realpath -m "$TARGET")"

source /work/stack/loadLSST.bash
setup -v pfs_pipe2d

# Drop the userlib from PYTHONPATH, however it is spelled, so the stack is seen on its own.
# Otherwise its packages would count as stack-provided and be pruned from the new build.
STACK_PYTHONPATH=()
IFS=: read -ra ENTRIES <<< "${PYTHONPATH:-}"
for entry in "${ENTRIES[@]}"; do
  if [[ -n "$entry" && "$(realpath -m "$entry")" != "$TARGET" ]]; then
    STACK_PYTHONPATH+=("$entry")
  fi
done
PYTHONPATH="$(IFS=:; echo "${STACK_PYTHONPATH[*]}")"
export PYTHONPATH

echo "Python: $(which python) ($(python -V))"
echo "Target: $TARGET"

STAGE="$TARGET.new"
CONSTRAINTS="$(mktemp)"
trap 'rm -f "$CONSTRAINTS"' EXIT

python "$REPO_DIR/scripts/stack_dists.py" constraints > "$CONSTRAINTS"
rm -rf "$STAGE"
python -m pip install --target "$STAGE" -r "$REPO_DIR/requirements.txt" -c "$CONSTRAINTS"
python "$REPO_DIR/scripts/stack_dists.py" prune "$STAGE"

PYTHONPATH="$STAGE:$PYTHONPATH" python - "$STAGE" <<'PY'
import sys
from pathlib import Path

import bokeh, datashader, holoviews, numpy, panel

stage = Path(sys.argv[1])
assert not Path(numpy.__file__).is_relative_to(stage), "numpy must come from the stack"
for mod in (numpy, panel, bokeh, holoviews, datashader):
    print(f"{mod.__name__:<11} {mod.__version__:<8} {Path(mod.__file__).parent}")
PY

if [[ -e "$TARGET" ]]; then
  BACKUP="$TARGET.bak-$(date +%Y%m%d%H%M%S)"
  mv "$TARGET" "$BACKUP"
  echo "Previous userlib kept as $BACKUP"
fi
mv "$STAGE" "$TARGET"
echo "Done: $TARGET"
