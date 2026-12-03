import unittest

from app.routers.economy import CASES, GEM_REWARD, QUESTIONS
from app.routers.garage import STARTER_CARS


class AutoriaEconomyTests(unittest.TestCase):
    def test_cases_have_fixed_catalog_rewards(self):
        catalog_slugs = {row[0] for row in STARTER_CARS}
        self.assertEqual({"street", "classic", "hyper"}, set(CASES))
        for case in CASES.values():
            self.assertIn(case["car_slug"], catalog_slugs)
            self.assertGreater(case["cost"], 0)
            self.assertTrue(case["title"])

    def test_quiz_is_skill_based_and_has_bounded_daily_rewards(self):
        self.assertEqual(4, len(QUESTIONS))
        self.assertEqual(5, GEM_REWARD)
        self.assertEqual(20, len(QUESTIONS) * GEM_REWARD)
        for question in QUESTIONS.values():
            self.assertGreaterEqual(question["answer"], 0)
            self.assertLess(question["answer"], len(question["options"]))
            self.assertEqual(4, len(question["options"]))

    def test_case_contents_are_not_randomized(self):
        rewards = [case["car_slug"] for case in CASES.values()]
        self.assertEqual(len(rewards), len(set(rewards)))


if __name__ == "__main__":
    unittest.main()
