import unittest
from unittest.mock import patch
from recover_history import accepted_rows, recover


class HistoryTests(unittest.TestCase):
    def test_only_missing_metric_with_matching_teams_and_date(self):
        g = dict(game_key="espn:1", game_date="2026-12-01", home_team_id="1", away_team_id="2")
        gaps = {("espn:1", "bpm"): g}
        row = dict(g, revision="v1", metric="bpm", rows=[[1]])
        self.assertEqual(accepted_rows(gaps, [row, dict(row, metric="rapm")]), [row])
        for changes in (dict(home_team_id="9"), dict(game_date="2026-12-02"), dict(rows=[])):
            with self.assertRaises(ValueError):
                accepted_rows(gaps, [dict(row, **changes)])
        with self.assertRaises(ValueError):
            accepted_rows(gaps, [row, row])

    @patch.dict("os.environ", RATINGS_DATABASE_URL="postgresql://postgres@localhost/postgres")
    @patch("recover_history.fetch_history")
    @patch("recover_history.store.query", return_value="")
    def test_complete_season_skips_network(self, query, fetch):
        recover(2027, "2026-12-24")
        fetch.assert_not_called()
