import json
import subprocess
import unittest
from pathlib import Path


class RatingsTests(unittest.TestCase):
    def test_recipe_pages_and_cards_have_rating_controls(self):
        recipes = json.loads(Path("recipes_index.json").read_text(encoding="utf-8"))
        index = Path("index.html").read_text(encoding="utf-8")
        new_page = Path("new.html").read_text(encoding="utf-8")
        self.assertEqual(index.count('data-rating-card data-rating-url='), len(recipes))
        self.assertEqual(new_page.count('data-rating-card data-rating-url='),
                         sum(bool(recipe.get("new")) for recipe in recipes))
        self.assertIn('data-rating-export', index)
        self.assertIn('data-rating-import', index)
        self.assertIn('Clearing browser data can remove', index)
        for recipe in recipes:
            page = Path(recipe["url"]).read_text(encoding="utf-8")
            with self.subTest(url=recipe["url"]):
                self.assertIn('data-rating-editor', page)
                self.assertEqual(page.count('name="recipe-rating"'), 5)
                self.assertIn('data-rating-clear', page)
                self.assertIn('assets/ratings.js', page)
                self.assertIn('Saved in this browser on this device', page)

    def test_rating_javascript(self):
        subprocess.run(["node", "_test_ratings.js"], check=True)


if __name__ == "__main__":
    unittest.main()
