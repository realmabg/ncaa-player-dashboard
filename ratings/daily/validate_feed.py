"""Keep an empty or partial calculation from overwriting the dashboard feed."""
import csv
from datetime import date
from pathlib import Path
import sys

def validate(path):
    with Path(path).open(newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) < 1000 or len({r["team"] for r in rows}) < 300:
        raise ValueError("Insufficient player or team coverage")
    first = rows[0]
    date.fromisoformat(first["through_date"])
    if any(row["through_date"] != first["through_date"] or row["season"] != first["season"] for row in rows):
        raise ValueError("Mixed seasons or dates")
    for key in ("bpm", "rapm", "epm", "ppg", "apg", "rpg", "actual_three", "spg", "bpg", "topg", "pfpg", "fg", "efg", "ts", "orpg", "drpg", "stops_per_40"):
        if not any(r[key] for r in rows):
            raise ValueError("Missing metric: " + key)
    expected = int(first["expected_games"])
    for key in ("bpm_games_included", "rapm_games_included"):
        if not 0 < expected or not expected * .98 <= int(first[key]) <= expected:
            raise ValueError("Incomplete coverage: " + key)
    print(len(rows), "players through", first["through_date"], "of", expected, "games")
    return first

if __name__ == "__main__":
    validate(sys.argv[1])


def can_replace(previous, candidate):
    """Do not lose games when retrying a cutoff or move a feed backward."""
    before = date.fromisoformat(previous["through_date"])
    after = date.fromisoformat(candidate["through_date"])
    if after < before or candidate["efficiency_through_date"] < previous["efficiency_through_date"]:
        return False
    if after == before:
        return all(int(candidate[k]) >= int(previous[k])
                   for k in ("bpm_games_included", "rapm_games_included"))
    return True
