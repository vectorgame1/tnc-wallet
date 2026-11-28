import unittest
from unittest.mock import patch

from app.routers.social_games import play_social_game


class SocialGamesTests(unittest.TestCase):
    @patch("app.routers.social_games.grant_xp")
    @patch("app.routers.social_games.secrets.randbelow", return_value=0)
    def test_roulette_zero_is_green_and_free(self, _random, grant):
        grant.return_value = {"awarded": True, "xp": 5, "level": 1}
        result = play_social_game("roulette", user_id=123)
        self.assertEqual(result["result"], {"number": 0, "color": "green"})
        self.assertEqual(result["xp_awarded"], 5)
        self.assertIn("No stakes", result["notice"])

    @patch("app.routers.social_games.grant_xp")
    @patch("app.routers.social_games.secrets.randbelow", return_value=5)
    def test_dice_is_server_generated(self, _random, grant):
        grant.return_value = {"awarded": False, "xp": 5, "level": 1}
        result = play_social_game("dice", user_id=123)
        self.assertEqual(result["result"]["value"], 6)
        self.assertEqual(result["xp_awarded"], 0)

    @patch("app.routers.social_games.grant_xp")
    @patch("app.routers.social_games.secrets.randbelow", return_value=0)
    def test_coin_heads(self, _random, grant):
        grant.return_value = {"awarded": False, "xp": 5, "level": 1}
        result = play_social_game("coin", user_id=123)
        self.assertEqual(result["result"]["side"], "heads")

    def test_unknown_game_is_rejected(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            play_social_game("unknown", user_id=123)


if __name__ == "__main__":
    unittest.main()
