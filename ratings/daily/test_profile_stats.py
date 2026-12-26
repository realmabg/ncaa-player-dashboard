import unittest
from ratings.daily.efficiency import game_averages, PROFILE_KEYS


class ProfileStats(unittest.TestCase):
    def test_player_games_and_minutes(self):
        totals = dict(games=2, minutes=50, points=24, orb=1, drb=8, assists=4,
                      turnovers=5, fouls=3, steals=2, blocks=1)
        values = game_averages(totals)
        self.assertEqual([values[k] for k in PROFILE_KEYS], [2.5, 1.5, 1, .5, 2.4])
        self.assertEqual(values["rpg"], 4.5)
