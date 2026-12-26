"""Verify the 18-stat snapshot before replacing the last usable forecast."""
from datetime import date
import math
from .player_projections import STAT_HEADERS

def validate(snapshot):
    if snapshot["season"] != 2027 or snapshot["actual_through"] != snapshot["updated_through"]:
        raise ValueError("Wrong season or inconsistent forecast dates")
    cutoff = date.fromisoformat(snapshot["updated_through"])
    if [x["key"] for x in snapshot["stats"]] != list(STAT_HEADERS):
        raise ValueError("Stat columns changed")
    players = snapshot["players"]
    if len(players) < 4000 or len(snapshot["names"]) < 300:
        raise ValueError("Incomplete forecast")
    for names in snapshot["names"].values():
        for pid in names.values():
            if str(pid) not in players:
                raise ValueError("Unknown player ID")
    for player in players.values():
        for mode in ('actual', 'updated', 'preseason', 'fallback'):
            if mode == 'fallback' and mode not in player:
                continue
            values = player[mode]
            if len(values) != len(STAT_HEADERS) or any(v is not None and not math.isfinite(v) for v in values):
                raise ValueError("Invalid projection vector")
    return cutoff
