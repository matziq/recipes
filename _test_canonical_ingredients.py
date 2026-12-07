import json
import unittest
from pathlib import Path

from build import (
    canonical_ingredient_names,
    extract_ingredients_from_html,
    normalize_ingredient_line,
)


class CanonicalIngredientTests(unittest.TestCase):
    def test_every_indexed_egg_form_maps_to_one_basic_option(self):
        labels = [
            "egg", "egg white", "egg yolk", "egg yolk with tablespoon",
            "egg quantity unspecified", "egg wash", "egg well", "eggs well",
            "fried egg", "hard boiled egg", "hard-boiled egg", "l egg",
            "smallish egg",
        ]
        aliases = json.loads(Path("ingredient_aliases.json").read_text(encoding="utf-8"))
        for label in labels:
            with self.subTest(label=label):
                self.assertEqual(canonical_ingredient_names(label), ["egg"])
                if label in aliases:
                    self.assertEqual(aliases[label], {"any": ["egg"]})
        self.assertEqual(canonical_ingredient_names("eggplant"), ["eggplant"])
        self.assertEqual(aliases["fried egg"], {"any": ["egg"]})

    def test_source_prep_and_alternatives_collapse_without_losing_recipe_line(self):
        self.assertEqual(canonical_ingredient_names("thin sliced chicken breast"), ["chicken"])
        self.assertEqual(canonical_ingredient_names("seasoned chicken broth"), ["seasoned chicken broth"])
        self.assertEqual(canonical_ingredient_names("garlic clove"), ["garlic"])
        self.assertEqual(canonical_ingredient_names("garlic powder"), ["garlic powder"])
        self.assertEqual(canonical_ingredient_names("cherry tomato"), ["tomato"])
        self.assertEqual(canonical_ingredient_names("tomato sauce"), ["tomato sauce"])
        self.assertEqual(normalize_ingredient_line("3 pieces ginger root or 1/8 t ground ginger"),
                         ["ginger root or t"])
        self.assertEqual(normalize_ingredient_line("1/2 to 1 tsp Dried Crushed Red Pepper"),
                         ["red pepper"])
        self.assertEqual(normalize_ingredient_line("1 1/2 t ground cloves"), ["clove"])
        self.assertEqual(
            normalize_ingredient_line(
                "1/4 cup firmly packed, finely chopped mixed fresh rosemary and sage"
            ),
            ["rosemary and sage"],
        )
        self.assertEqual(
            normalize_ingredient_line("thin slices of fresh lime (if placing shrimp on skewers)"),
            ["lime"],
        )
        self.assertEqual(canonical_ingredient_names("ginger root"), ["ginger"])
        self.assertEqual(canonical_ingredient_names("t ginger"), ["ginger"])
        self.assertEqual(canonical_ingredient_names("ginger root or t"), ["ginger"])
        self.assertEqual(canonical_ingredient_names("ground clove"), ["clove"])
        self.assertEqual(canonical_ingredient_names("red pepper"), ["red pepper flakes"])
        self.assertEqual(canonical_ingredient_names("rosemary and sage"), ["rosemary", "sage"])
        self.assertEqual(canonical_ingredient_names("olive oil or vegetable oil"),
                         ["olive oil", "vegetable oil"])
        self.assertEqual(canonical_ingredient_names("salt and black pepper"),
                         ["salt", "black pepper"])
        self.assertEqual(canonical_ingredient_names("half and half or whole milk"),
                         ["half-and-half", "whole milk"])
        self.assertEqual(canonical_ingredient_names("juice and zest of lime"), ["lime"])
        self.assertEqual(canonical_ingredient_names("light unsweetened coconut milk"),
                         ["coconut milk"])

    def test_source_backed_clippings_and_non_ingredients(self):
        aliases = json.loads(Path("ingredient_aliases.json").read_text(encoding="utf-8"))
        self.assertEqual(canonical_ingredient_names("mil"), ["milk"])
        self.assertEqual(canonical_ingredient_names("red"), ["bell pepper"])
        self.assertEqual(canonical_ingredient_names("pam"), ["cooking spray"])
        self.assertEqual(canonical_ingredient_names("seasoning tablespoon each dried"),
                         ["italian seasoning"])
        self.assertEqual(canonical_ingredient_names("bacon drippings or cup"),
                         ["bacon drippings"])
        for label in ["a", "cup", "x", "cut"]:
            with self.subTest(label=label):
                self.assertEqual(canonical_ingredient_names(label), [])
        self.assertEqual(canonical_ingredient_names("filling"), [])
        self.assertEqual(aliases["mil"], {"any": ["milk"]})
        self.assertEqual(aliases["red"], {"any": ["bell pepper"]})
        self.assertEqual(aliases["pam"], {"any": ["cooking spray"]})
        self.assertEqual(
            extract_ingredients_from_html(
                '<h2>Ingredients</h2><ul><li class="recipe-ingredient">Filling</li>'
                '<li class="recipe-ingredient">2 cups flour</li></ul>'
            ),
            ["flour"],
        )

    def test_reviewed_master_and_aliases_cover_every_source_label(self):
        recipes = json.loads(Path("recipes_index.json").read_text(encoding="utf-8"))
        aliases = json.loads(Path("ingredient_aliases.json").read_text(encoding="utf-8"))
        master = json.loads(Path("ingredients_master.json").read_text(encoding="utf-8"))
        raw = {name for recipe in recipes for name in recipe["ingredients"]}
        self.assertEqual(set(aliases), raw)
        canonical = {name for rule in aliases.values() for names in rule.values() for name in names}
        self.assertEqual({entry["name"] for entry in master}, canonical)
        self.assertLess(len(master), len(raw))


if __name__ == "__main__":
    unittest.main()
