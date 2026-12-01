import unittest

from app.routers.garage import STARTER_CARS


class GarageCatalogTests(unittest.TestCase):
    def test_catalog_has_expanded_unique_car_list(self):
        slugs = [row[0] for row in STARTER_CARS]
        self.assertGreaterEqual(len(STARTER_CARS), 40)
        self.assertEqual(len(slugs), len(set(slugs)))

    def test_catalog_entries_have_valid_fields_and_rarity(self):
        allowed = {"common", "uncommon", "rare", "epic", "legendary", "mythic"}
        for slug, make, model, year, category, rarity in STARTER_CARS:
            self.assertTrue(slug and make and model and category)
            self.assertGreaterEqual(year, 1950)
            self.assertLessEqual(year, 2030)
            self.assertIn(rarity, allowed)


if __name__ == "__main__":
    unittest.main()
