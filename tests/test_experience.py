import unittest
import uuid

from sqlalchemy import text

from app.database.connection import engine
from app.services.experience import get_progress, grant_xp, init_experience_tables, level_for_xp


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        init_experience_tables()
        self.user_id = 6_000_000_000 + (uuid.uuid4().int % 1_000_000_000)

    def tearDown(self):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM tokens_xp_events WHERE user_id=:uid"), {"uid": self.user_id})
            conn.execute(text("DELETE FROM tokens_xp_profiles WHERE user_id=:uid"), {"uid": self.user_id})

    def test_level_progression(self):
        self.assertEqual(level_for_xp(0), 1)
        self.assertEqual(level_for_xp(99), 1)
        self.assertEqual(level_for_xp(100), 2)
        self.assertEqual(level_for_xp(300), 3)

    def test_grant_is_idempotent(self):
        reference = "test:" + uuid.uuid4().hex
        first = grant_xp(self.user_id, 25, "test_reward", reference)
        second = grant_xp(self.user_id, 25, "test_reward", reference)
        self.assertTrue(first["awarded"])
        self.assertFalse(second["awarded"])
        self.assertEqual(first["xp"], 25)
        self.assertEqual(second["xp"], 25)

    def test_progress_starts_at_level_one(self):
        result = get_progress(self.user_id)
        self.assertEqual(result["xp"], 0)
        self.assertEqual(result["level"], 1)


if __name__ == "__main__":
    unittest.main()
