import unittest
from ratings.daily.efficiency import game_averages, PROFILE_KEYS


class ProfileStats(unittest.TestCase):
    def test_player_games_and_minutes(self):
        totals = dict(games=2, minutes=50, fga=18, two_made=6, threes=3, fta=4, points=24, orb=1, drb=8, assists=4,
                      turnovers=5, fouls=3, steals=2, blocks=1)
        values = game_averages(totals)
        self.assertEqual([values[k] for k in PROFILE_KEYS[:4]], [1, .5, 2.5, 1.5])
        self.assertEqual(values["fg"], .5)
        self.assertAlmostEqual(values["efg"], 10.5 / 18)
        self.assertAlmostEqual(values["ts"], 24 / (2 * (18 + .475 * 4)))
        self.assertNotIn("fg", game_averages(dict(totals, fga=0)))
        self.assertEqual(values["rpg"], 4.5)
        self.assertEqual((values["orpg"], values["drpg"]), (.5, 4))
