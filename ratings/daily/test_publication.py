import unittest
from ratings.daily.validate_feed import can_replace


class PublicationTests(unittest.TestCase):
    def test_coverage(self):
        base = dict(through_date="2026-12-24", efficiency_through_date="2026-12-23",
                    bpm_games_included="2231", rapm_games_included="2228")
        self.assertTrue(can_replace(base, base))
        for key in ("bpm_games_included", "rapm_games_included"):
            self.assertFalse(can_replace(base, dict(base, **{key: "2224"})))
        self.assertFalse(can_replace(base, dict(base, through_date="2026-12-23")))
        self.assertTrue(can_replace(base, dict(base, through_date="2026-12-25")))
