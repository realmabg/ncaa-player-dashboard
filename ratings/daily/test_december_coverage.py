"""Regression checks for the December 2026 ratings feed repairs."""
from collections import Counter
from datetime import date
import unittest
from unittest.mock import patch

import daily_ratings as daily
from rapm_repairs import SWAPPED_SCORES, expected_score
from rebuild_espn_rapm import Play, replay, TEXAS_CUTOFF, repair_december_22_substitutions


class DecemberCoverage(unittest.TestCase):
    def test_partial_school_vote_replay_confirms_only_supported_minutes(self):
        def row(minutes, points=3):
            r = [0] * 53
            r[8], r[47], r[48], r[51] = minutes, "UMES", "Isaiah Griffin", "ncaa:12195723"
            r[daily.BOX_COLUMNS["points"]] = points
            return r
        disputes = [["UMES", "ncaa:12195723"], ["UMES", "other"]]
        def check(rows):
            return daily.corroborated_minutes([row(8.667)], rows, disputes)
        self.assertEqual(check([row(8 + 38/60)]), {tuple(disputes[0]): "Isaiah Griffin"})
        for rows in ([], [row(14)], [row(8.667, 4)], [row(8.667), row(14)]):
            self.assertEqual(check(rows), {})

    def test_reversed_scores_require_exact_teams_and_original_score(self):
        for contest in ("6631139", "6639104", "6639465", "6630272", "6639116", "6654134",
                        "6643130", "6643388"):
            home, away, raw, final = SWAPPED_SCORES[contest]
            with self.subTest(contest=contest):
                row = dict(home=home, away=away, home_score=str(raw[0]), away_score=str(raw[1]))
                self.assertEqual(expected_score(contest, row), final)
                self.assertEqual(expected_score(contest, dict(row, away="Other")), raw)
                row.update(home_score=str(final[0]), away_score=str(final[1]))
                self.assertEqual(expected_score(contest, row), final)

    def test_radford_keeps_original_swap_and_scoring_play(self):
        shot = Play(1, 1011, "shot", "2515", "5313522", 2)
        def swap(clock):
            return [Play(1, clock, "out", "2515", "5241428"), Play(1, clock, "in", "2515", "5313522")]
        plays = swap(1038) + [shot] + swap(1011)
        repair_december_22_substitutions("401921147", plays, {})
        self.assertEqual(plays, swap(1038) + [shot])
        updated = [shot] + swap(1011)
        repair_december_22_substitutions("401921147", updated, {})
        self.assertEqual(updated, [shot] + swap(1011))

    def test_fairfield_requires_dnp_and_matching_return(self):
        departure = Play(1, 721, "out", "2217", "5241487")
        entry = Play(1, 361, "in", "2217", "5311733")
        plays = [departure, entry]
        repair_december_22_substitutions("401923314", plays, {("2217", "5241487"): True})
        self.assertEqual(plays, [departure, entry])
        repair_december_22_substitutions("401923314", plays, {})
        self.assertEqual(plays, [Play(1, 721, "out", "2217", "5311733"), entry])
        revised = [departure]
        repair_december_22_substitutions("401923314", revised, {})
        self.assertEqual(revised, [departure])

    def test_overnight_listing_reuses_stored_espn_game(self):
        canonical = "espn:401917570"
        feeds = dict(team_ids=[dict(id="627585", team="Santa Clara"), dict(id="627451", team="Murray St.")],
                     player_box=[], schedule=[dict(contest_id="6654134", game_date="12/13/2026",
                     home="Santa Clara", away="Murray St.", home_score="83", away_score="65")])
        previous = {canonical: dict(game_date="2026-12-12", home_team_id="627451", away_team_id="627585"),
                    "ncaa:6654134": dict(game_date="2026-12-13", home_team_id="627585", away_team_id="627451")}
        day = date(2026, 12, 12)
        with patch.object(daily, "feed_rows", side_effect=lambda _, name, season: feeds[name]), \
             patch.object(daily, "espn_scoreboards", return_value=[]):
            games = daily.catalog(None, None, 2027, day, {day}, previous)[2]
        self.assertEqual(list(games), [canonical])
        game = games[canonical]
        self.assertEqual((game["game_date"], game["home_team_id"], game["home_score"], game["away_score"]),
                         ("2026-12-12", "627451", 83, 65))

    def test_checkpoint_does_not_change_replay(self):
        players = {(team, str(i)): ("Player", str(i), True, 40, 2 if i == 0 else 0)
                   for team in ("home", "away") for i in range(5)}
        plays = [Play(1, 1190, "shot", "home", "0", 2), Play(1, 0, "end"),
                 Play(2, 1190, "shot", "away", "0", 2), Play(2, 0, "end")]
        scores = {"home": 2, "away": 2}
        prefix = Counter()
        result = replay(plays, players, scores, minute_checkpoint=(2, TEXAS_CUTOFF, prefix))
        self.assertEqual(result, replay(plays, players, scores))
        self.assertEqual(len(prefix), 10)
        for minutes in prefix.values():
            self.assertAlmostEqual(minutes, 40 - TEXAS_CUTOFF / 60)

    def test_native_roster_supersedes_temporary_player(self):
        row = dict(team_id="627577", player_id="123", name="Maurice Odum",
                   clean_name="Maurice Odum", player="MAURICE.ODUM")
        self.assertEqual(daily.native_roster_ids([row]), {("627577", "espn:5105457"): "123"})


if __name__ == "__main__":
    unittest.main()
