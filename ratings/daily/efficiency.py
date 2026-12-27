"""Definitions for the season-to-date efficiency columns in the ratings feed."""

PERCENT_STATS = {"three", "two", "ft", "ast", "orb", "drb", "personal_tov", "share", "usage"}
STAT_KEYS = (
    "three", "two", "ft", "ast", "orb", "drb", "tov", "stl", "blk", "foul",
    "personal_tov", "fga", "fta", "share", "usage", "three_freq", "two_freq", "ftr",
)
STAT_SPECS = tuple(
    {"key": key, "unit": "percent" if key in PERCENT_STATS else "ratio" if key == "ftr" else "per100"}
    for key in STAT_KEYS
)


EFFICIENCY_METHOD = "efficiency-box-v7"
GAME_AVERAGE_KEYS = ("ppg", "rpg", "apg")
PROFILE_KEYS = ("spg", "bpg", "topg", "pfpg", "fg", "efg", "ts", "orpg", "drpg", "stops_per_40")
COLLEGE_FT_WEIGHT = 0.475
REBOUND_ADJUSTMENT = 1.07


def box_possessions(team):
    """Estimate game possessions from one side of an official team box."""
    return team["fga"] + COLLEGE_FT_WEIGHT * team["fta"] - team["orb"] + team["turnovers"]


def ratio(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def offensive_rebound_rate(team):
    return ratio(team["orb"], team["orb_opportunities"])


def team_offensive_possessions(team, rebound_rate):
    missed_field_goals = team["fga"] - team["field_goals"]
    return (team["fga"] + COLLEGE_FT_WEIGHT * team["fta"] + team["turnovers"]
            - REBOUND_ADJUSTMENT * rebound_rate * missed_field_goals)


def player_possessions(player, team, minute_share, rebound_rate):
    """Attribute offensive possessions using the Dean Oliver box-score model."""
    field_goals = player["two_made"] + player["threes"]
    teammate_field_goals = minute_share * team["field_goals"] - field_goals
    estimated_assists = minute_share * team["assists"] - player["assists"]
    assisted_share = (
        1.14 * minute_share * ratio(team["assists"] - player["assists"], team["field_goals"])
        + (1 - minute_share) * ratio(estimated_assists, teammate_field_goals)
    )
    assisted_share = min(max(assisted_share, 0.0), 1.0)

    field_goal_part = field_goals * (
        1 - 0.5 * ratio(player["points"] - player["free_throws"], 2 * player["fga"]) * assisted_share
    )
    assist_part = 0.5 * player["assists"] * ratio(
        team["points"] - team["free_throws"] - player["points"] + player["free_throws"],
        2 * (team["fga"] - player["fga"]),
    )
    missed_ft_rate = 1 - ratio(player["free_throws"], player["fta"])
    missed_team_ft_rate = 1 - ratio(team["free_throws"], team["fta"])
    free_throw_part = (1 - missed_ft_rate**2) * COLLEGE_FT_WEIGHT * player["fta"]
    team_scoring = (team["field_goals"] + (1 - missed_team_ft_rate**2) * COLLEGE_FT_WEIGHT * team["fta"])
    team_play_rate = ratio(
        team_scoring, team["fga"] + COLLEGE_FT_WEIGHT * team["fta"] + team["turnovers"]
    )
    rebound_weight = ratio(
        (1 - rebound_rate) * team_play_rate,
        (1 - rebound_rate) * team_play_rate + rebound_rate * (1 - team_play_rate),
    )
    rebound_credit = rebound_weight * team_play_rate
    scoring = (
        (field_goal_part + assist_part + free_throw_part)
        * (1 - ratio(team["orb"], team_scoring) * rebound_credit)
        + player["orb"] * rebound_credit
    )

    missed_field_goals = (player["fga"] - field_goals) * (1 - REBOUND_ADJUSTMENT * rebound_rate)
    missed_free_throws = missed_ft_rate**2 * COLLEGE_FT_WEIGHT * player["fta"]
    return scoring + missed_field_goals + missed_free_throws + player["turnovers"]


def stops_per_40(player, team):
    """Dean Oliver defensive stops, using the same accepted games for both sides.

    https://www.basketball-reference.com/about/ratings.html
    The missed free-throw term uses 0.4, not the offensive possession weight.
    """
    minutes = player["minutes"]
    if minutes <= 0 or team["game_minutes"] <= 0:
        return None
    offensive_rebound_share = ratio(team["opp_orb"], team["drb_opportunities"])
    fg = ratio(team["opp_fgm"], team["opp_fga"])
    fg_weight = ratio(fg * (1 - offensive_rebound_share),
                      fg * (1 - offensive_rebound_share) + (1 - fg) * offensive_rebound_share)
    miss_weight = fg_weight * (1 - REBOUND_ADJUSTMENT * offensive_rebound_share)
    individual = (player["steals"] + player["blocks"] * miss_weight
                  + player["drb"] * (1 - fg_weight))
    unblocked_misses = team["opp_fga"] - team["opp_fgm"] - team["blocks"]
    other_turnovers = team["opp_turnovers"] - team["steals"]
    shared = (unblocked_misses * miss_weight + other_turnovers) * minutes / (5 * team["game_minutes"])
    missed_ft = 1 - ratio(team["opp_ftm"], team["opp_fta"])
    foul_credit = ratio(player["fouls"], team["fouls"]) * 0.4 * team["opp_fta"] * missed_ft ** 2
    return float(40 * (individual + shared + foul_credit) / minutes)


def game_averages(totals):
    result = {
        "ppg": float(totals["points"] / totals["games"]),
        "orpg": float(totals["orb"] / totals["games"]),
        "drpg": float(totals["drb"] / totals["games"]),
        "rpg": float((totals["orb"] + totals["drb"]) / totals["games"]),
        "apg": float(totals["assists"] / totals["games"]),
        "spg": float(totals["steals"] / totals["games"]),
        "bpg": float(totals["blocks"] / totals["games"]),
        "topg": float(totals["turnovers"] / totals["games"]),
        "pfpg": float(totals["fouls"] / totals["games"]),
    }
    makes = totals["two_made"] + totals["threes"]
    if totals["fga"] > 0:
        result["fg"] = float(makes / totals["fga"])
        result["efg"] = float((makes + 0.5 * totals["threes"]) / totals["fga"])
    shooting_attempts = totals["fga"] + COLLEGE_FT_WEIGHT * totals["fta"]
    if shooting_attempts > 0:
        result["ts"] = float(totals["points"] / (2 * shooting_attempts))
    return result


def rates(totals, team):
    """Return ratios of season totals, leaving zero-opportunity rates undefined."""
    pairs = {
        "three": ("threes", "three_attempts"),
        "two": ("two_made", "two_attempts"),
        "ft": ("free_throws", "fta"),
        "tov": ("turnovers", "possessions"),
        "foul": ("fouls", "possessions"),
        "fga": ("fga", "possessions"),
        "fta": ("fta", "possessions"),
        "share": ("three_attempts", "fga"),
        "two_freq": ("two_attempts", "possessions"),
        "ftr": ("fta", "fga"),
    }
    result = {key: float(totals[num] / totals[den]) for key, (num, den) in pairs.items()
              if totals[den] > 0}
    minute_share = totals["minutes"] / team["game_minutes"]
    rebound_rate = offensive_rebound_rate(team)
    personal_possessions = player_possessions(totals, team, minute_share, rebound_rate)
    offensive_possessions = team_offensive_possessions(team, rebound_rate)
    # Torvik 3PA/100 uses the season share of minutes rounded to 0.1
    # percentage point. Keep the unrounded share for the other rates.
    three_share = round(minute_share * 100, 1) / 100
    pooled = {
        "three_freq": (totals["three_attempts"], three_share * offensive_possessions),
        "orb": (totals["orb"], minute_share * team["orb_opportunities"]),
        "drb": (totals["drb"], minute_share * team["drb_opportunities"]),
        "ast": (totals["assists"], minute_share * team["field_goals"]
                - totals["two_made"] - totals["threes"]),
        "stl": (totals["steals"], minute_share * team["game_possessions"]),
        "blk": (totals["blocks"], minute_share * team["opponent_two_attempts"]),
        "usage": (personal_possessions, minute_share * offensive_possessions),
        "personal_tov": (totals["turnovers"], personal_possessions),
    }
    result.update({key: float(count / exposure) for key, (count, exposure) in pooled.items()
                   if exposure > 0 and count >= 0})
    return result
