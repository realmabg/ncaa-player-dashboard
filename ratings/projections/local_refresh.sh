#!/usr/bin/env bash
# Run from the repository root with a local, fitted workspace and game archive.
# Only a validated newer public JSON file is written to the repository.
set -euo pipefail
workspace="${1:?Supply the fitted workspace directory}"
games="${2:?Supply the 2027 Torvik advanced game .json.gz file}"
python="$workspace/.venv-pymc/bin/python"
export PYTHONDONTWRITEBYTECODE=1
tmp=$(mktemp -d)
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
git fetch --no-tags origin refs/heads/ratings-data
git show FETCH_HEAD:player-ratings.csv > "$tmp/ratings.csv"
curl -fsSL --retry 3 --max-time 90 https://github.com/sportsdataverse/sportsdataverse-data/releases/download/ncaa_mbb_team_rosters/ncaa_mbb_team_rosters_2027.csv.gz -o "$tmp/rosters.csv.gz"
"$python" -m ratings.projections.daily_projection_refresh "$tmp/ratings.csv" --verify-workspace \
  --workspace "$workspace" --games "$games" --teams ratings/projections/teams-2027.csv \
  --rosters "$tmp/rosters.csv.gz" --audit-dir "$tmp/audit" --output-dir "$tmp/out"
"$python" - "$tmp/out/player_projections.json" <<'PY'
import json, sys
from pathlib import Path
from ratings.projections.daily_projection_refresh import SNAPSHOT_PATH, snapshot_cutoff
from ratings.projections.validate import validate

draft = Path(sys.argv[1])
if not draft.exists():
    sys.exit("The published ratings cutoff is older than the saved projection.")
cutoff = validate(json.loads(draft.read_text()))
if cutoff > snapshot_cutoff(SNAPSHOT_PATH)[1]:
    temp = SNAPSHOT_PATH.with_suffix(".tmp")
    temp.write_bytes(draft.read_bytes())
    temp.replace(SNAPSHOT_PATH)
    print("Updated local projection through", cutoff)
else:
    print("Verified forecast through", cutoff, "without replacing the existing file.")
PY
