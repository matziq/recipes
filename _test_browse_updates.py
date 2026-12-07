import json
import re
import unittest
from pathlib import Path


class BrowseUpdatesTest(unittest.TestCase):
    def test_browse_text_contrast_for_all_theme_colors(self):
        css = Path("assets/site.css").read_text(encoding="utf-8")
        colors = re.findall(r"\.browse-color-\d \{ --browse-color: (#[0-9a-f]{6});", css)
        surfaces = re.findall(
            r'html\[data-(?:theme="dark"\]\[data-)?palette="[^"]+"\] '
            r'\{[^}]*--cp-surface: (#[0-9a-f]{6});', css
        )
        self.assertEqual(len(colors), 8)
        self.assertEqual(len(surfaces), 18)

        def rgb(value):
            return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]

        def luminance(channels):
            linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
                      for c in channels]
            return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))

        for index, surface in enumerate(surfaces):
            text = rgb("#242424" if index < 9 else "#dedede")
            for color in colors:
                bg = [c * .14 + s * .86 for c, s in zip(rgb(color), rgb(surface))]
                light, dark = sorted((luminance(text), luminance(bg)), reverse=True)
                self.assertGreaterEqual((light + .05) / (dark + .05), 4.5,
                                        f"low contrast: {surface}, {color}")

    def test_category_and_subcategory_colors_and_hero(self):
        page = Path("index.html").read_text(encoding="utf-8")
        recipes = json.loads(Path("recipes_index.json").read_text(encoding="utf-8"))
        cards = re.findall(r'<a class="cat browse-color-(\d)" href="#cat-', page)
        sections = re.findall(r'<details class="cat-section browse-color-(\d)" id="cat-', page)
        subs = re.findall(r'<h3 class="subcategory-title browse-color-(\d)">', page)
        self.assertEqual(len(cards), len({r["category"] for r in recipes}))
        self.assertEqual(cards, sections)
        self.assertGreater(len(set(cards)), 1)
        self.assertEqual(len(subs), len({(r["category"], r["sub"]) for r in recipes if r["sub"]}))
        self.assertNotIn("What sounds good today?", page)
        self.assertNotIn("Search by recipe, browse a category, or find something", page)
        self.assertIn('src="assets/ingredients.js"', page)
        self.assertIn('<label for="wdyh-input">Filter ingredients</label>', page)
        self.assertIn('id="wdyh-groups"', page)

    def test_ingredient_master_is_exactly_recipe_derived(self):
        recipes = json.loads(Path("recipes_index.json").read_text(encoding="utf-8"))
        master = json.loads(Path("ingredients_master.json").read_text(encoding="utf-8"))
        aliases = json.loads(Path("ingredient_aliases.json").read_text(encoding="utf-8"))
        raw_names = {name for recipe in recipes for name in recipe["ingredients"]}
        self.assertEqual(set(aliases), raw_names)
        canonical_names = {
            name for rule in aliases.values() for names in rule.values() for name in names
        }
        self.assertEqual({i["name"] for i in master}, canonical_names)


if __name__ == "__main__":
    unittest.main()
