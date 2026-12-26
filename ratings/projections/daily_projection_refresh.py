"""Run the fitted forecast against a verified daily Ratings cutoff."""

import argparse
import csv
from datetime import date, timedelta
import gzip
import json
import sys
from pathlib import Path

from .export_player_projections import (
    SEASON, SNAPSHOT_PATH, main as export,
)


def snapshot_cutoff(path):
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    return int(snapshot["season"]), date.fromisoformat(snapshot["updated_through"])


def ratings_coverage(path):
    with path.open(newline="", encoding="utf-8-sig") as source:
        row = next(csv.DictReader(source))
    cutoff = date.fromisoformat(row["efficiency_through_date"])
    expected = int(row["expected_games"])
    included = int(row["bpm_games_included"])
    if (date.fromisoformat(row["through_date"]) < cutoff
            or cutoff != date.fromisoformat(row["bpm_through_date"])
            or not 0 < included <= expected):
        raise ValueError("Invalid Ratings cutoff or game totals")
    # The forecast reads Torvik game rows, never BPM box scores. Require
    # the full scheduled count in verify_archive even when BPM is incomplete.
    if included < expected:
        print(f"Ratings missing {expected - included} boxes. Requiring all {expected} "
              "games in the forecast archive.", file=sys.stderr)
    return int(row["season"]), cutoff, expected


def verify_archive(path, season, cutoff, expected_games):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        rows = json.load(source)
    cutoff_key = cutoff.strftime("%Y%m%d")
    games = {}
    for row in rows:
        if row[52] != season:
            raise ValueError("Torvik archive season differs from the published ratings")
        day = str(row[0])
        if day <= cutoff_key:
            teams = tuple(sorted((row[47].strip(), row[5].strip())))
            games.setdefault((day, teams), set()).add(row[47].strip())
    complete = [day for (day, _), sides in games.items() if len(sides) == 2]
    if not complete or max(complete) != cutoff_key or len(complete) != expected_games or len(games) != len(complete):
        raise ValueError(
            f"Torvik has {len(complete)} complete games through the requested cutoff. "
            f"Ratings expects {expected_games} games through {cutoff}."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ratings", type=Path)
    parser.add_argument("--current", type=Path, default=SNAPSHOT_PATH)
    parser.add_argument("--target", action="store_true", help="Print the season and cutoff when a refresh is due")
    parser.add_argument("--verify-workspace", action="store_true",
                        help="Allow a test build at the current cutoff")
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--rosters", type=Path)
    parser.add_argument("--teams", type=Path)
    parser.add_argument("--games", type=Path)
    parser.add_argument("--audit-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    season, cutoff, expected = ratings_coverage(args.ratings)
    if season != SEASON:
        raise ValueError(f"The fitted projection exporter supports season {SEASON}, not {season}")
    current = snapshot_cutoff(args.current)
    if current > (season, cutoff) or (current == (season, cutoff) and not args.verify_workspace):
        return
    if args.target:
        print(season, cutoff.isoformat())
        return
    options = ("workspace", "rosters", "teams", "games", "audit_dir", "output_dir")
    if any(getattr(args, name) is None for name in options):
        parser.error("A forecast refresh requires the workspace, source files, audit directory and output directory")
    verify_archive(args.games, season, cutoff, expected)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    export([
        "--workspace", str(args.workspace), "--rosters", str(args.rosters),
        "--teams", str(args.teams), "--games", str(args.games),
        "--date", (cutoff + timedelta(days=1)).isoformat(),
        "--audit-dir", str(args.audit_dir),
        "--output", str(args.output_dir / SNAPSHOT_PATH.name),
    ])
    if snapshot_cutoff(args.output_dir / SNAPSHOT_PATH.name) != (season, cutoff):
        raise ValueError("Unexpected player forecast date")


if __name__ == "__main__":
    main()
