#!/usr/bin/env bash
set -euo pipefail

# The data branch contains only the current CSV. It never changes main or Pages.
ref=refs/heads/ratings-data
previous=$(git ls-remote --refs origin "$ref" | cut -f1)
commit_args=(-m 'Refresh daily player ratings CSV')
if [[ -n "$previous" ]]; then
    git fetch --no-tags origin "$ref"
    commit_args+=(-p "$previous")
    old=$(mktemp)
    git show "$previous:player-ratings.csv" > "$old"
    decision=$(python3 - "$old" "$1" <<'PY'
import csv, sys
from ratings.daily.validate_feed import can_replace
def metadata(path):
    with open(path, newline="") as source:
        return next(csv.DictReader(source))
print("publish" if can_replace(metadata(sys.argv[1]), metadata(sys.argv[2])) else "keep")
PY
)
    if [[ "$decision" == keep ]]; then
        echo "::warning::Keeping the published feed because the new export would lose coverage."
        exit 0
    fi
fi

blob=$(git hash-object -w "$1")
tree=$(printf '100644 blob %s\tplayer-ratings.csv\n' "$blob" | git mktree)
if [[ -n "$previous" && "$tree" == "$(git rev-parse "$previous^{tree}")" ]]; then
    exit 0
fi
commit=$(git -c user.name='github-actions[bot]' \
             -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
             commit-tree "$tree" "${commit_args[@]}")
git push origin "$commit:$ref"
