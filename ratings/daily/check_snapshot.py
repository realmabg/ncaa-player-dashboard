"""Check whether the scheduled Ratings job still needs to publish."""
import csv
import io
import os
import sys
from datetime import date, datetime, timedelta
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from efficiency import EFFICIENCY_METHOD, GAME_AVERAGE_KEYS, PROFILE_KEYS, STAT_KEYS

CSV_URL = "https://raw.githubusercontent.com/realmabg/ncaa-player-dashboard/ratings-data/player-ratings.csv"
PACIFIC = ZoneInfo("America/Los_Angeles")


def published_cutoff():
    # Use a separate cache key on each scheduled run and retry.
    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    request = Request(f"{CSV_URL}?run={run_id}-{attempt}", headers={"Cache-Control": "no-cache"})
    with urlopen(request, timeout=15) as response:
        row = next(csv.DictReader(io.TextIOWrapper(response, encoding="utf-8")), {})
    # A current feed must contain both the player ratings and the efficiency snapshot.
    required = set(GAME_AVERAGE_KEYS + PROFILE_KEYS) | {f"actual_{key}" for key in STAT_KEYS}
    if (not row.get("calculated_at") or not required.issubset(row)
            or not row.get("model_version", "").endswith(f"+{EFFICIENCY_METHOD}")):
        return None
    datetime.fromisoformat(row["calculated_at"])
    efficiency = date.fromisoformat(row["efficiency_through_date"])
    if efficiency != date.fromisoformat(row["bpm_through_date"]):
        return None
    expected_games = int(row["expected_games"])
    if any(int(row[f"{metric}_games_included"]) != expected_games for metric in ("bpm", "rapm")):
        return None
    return date.fromisoformat(row["through_date"])


def main():
    expected = datetime.now(PACIFIC).date() - timedelta(days=1)
    try:
        actual = published_cutoff()
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as error:
        print(f"Unable to verify the public Ratings cutoff: {error}", file=sys.stderr)
        actual = None
    print(f"Published Ratings cutoff: {actual or 'unavailable'}. Expected: {expected}.", file=sys.stderr)
    print("true" if actual is not None and actual >= expected else "false")


if __name__ == "__main__":
    main()
