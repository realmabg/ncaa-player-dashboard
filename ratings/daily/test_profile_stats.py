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

class ThreePointFrequency(unittest.TestCase):
    def test_season_possessions_and_minute_rounding(self):
        from ratings.daily.efficiency import rates
        team = dict(game_minutes=400, fga=600, field_goals=250, fta=180, free_throws=120,
                    points=700, assists=150, turnovers=125, orb=110, orb_opportunities=400,
                    drb_opportunities=390, game_possessions=715, opponent_two_attempts=350)
        player = dict(minutes=123.25, possessions=210, fga=50, two_attempts=31, three_attempts=19,
                      two_made=13, threes=8, fta=10, free_throws=8, points=58, orb=9, drb=20,
                      assists=15, turnovers=6, steals=3, blocks=2, fouls=10)
        result = rates(player, team)
        possessions = 600 + .475 * 180 + 125 - 1.07 * (110 / 400) * 350
        self.assertAlmostEqual(result["three_freq"], 19 / (.308 * possessions))
        self.assertAlmostEqual(result["two_freq"], 31 / 210)
        self.assertAlmostEqual(result["orb"], 9 / 123.25)
        self.assertEqual(rates(dict(player, three_attempts=0), team)["three_freq"], 0)
        self.assertNotIn("three_freq", rates(dict(player, minutes=.1), team))


class DefensiveStops(unittest.TestCase):
    def test_individual_and_shared_credit(self):
        from ratings.daily.efficiency import stops_per_40
        team = dict(game_minutes=45, opp_fga=60, opp_fgm=30, opp_orb=10, drb_opportunities=40,
                    blocks=5, steals=6, opp_turnovers=14, fouls=20, opp_fta=20, opp_ftm=15)
        player = dict(minutes=30, steals=2, blocks=1, drb=4, fouls=3)
        # FG weight = .75. Overtime contributes 225 team player-minutes.
        weight = .75 * (1 - 1.07 * .25)
        expected = 2 + weight + 4 * .25 + (25 * weight + 8) * 30 / 225 + .15 * .4 * 20 * .25**2
        self.assertAlmostEqual(stops_per_40(player, team), expected * 40 / 30)
        self.assertIsNone(stops_per_40(dict(player, minutes=0), team))
        no_fouls = dict(team, opp_fta=0, opp_ftm=0, fouls=0)
        self.assertAlmostEqual(stops_per_40(dict(player, fouls=0), no_fouls), (expected - .075) * 40 / 30)
