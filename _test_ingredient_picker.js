"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const ingredients = JSON.parse(fs.readFileSync("ingredients_master.json", "utf8"));
const aliases = JSON.parse(fs.readFileSync("ingredient_aliases.json", "utf8"));
const recipes = JSON.parse(fs.readFileSync("recipes_index.json", "utf8"));
const source = fs.readFileSync("assets/ingredients.js", "utf8");

class Element {
  constructor(tag = "div") {
    this.tag = tag; this.children = []; this.handlers = {}; this.dataset = {};
    this.attributes = {}; this.textContent = ""; this.innerHTML = ""; this.value = "";
    this.hidden = false; this.checked = false; this.open = false;
  }
  appendChild(child) { this.children.push(child); }
  append(...children) { this.children.push(...children); }
  setAttribute(name, value) { this.attributes[name] = value; }
  getAttribute(name) { return this.attributes[name]; }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  querySelectorAll(selector) {
    const all = this.children.flatMap(child => [child, ...child.querySelectorAll(selector)]);
    if (selector === ".wdyh-group") return all.filter(e => e.className === "wdyh-group");
    if (selector === ".wdyh-option") return all.filter(e => e.className === "wdyh-option");
    if (selector === 'input[type="checkbox"]') return all.filter(e => e.tag === "input" && e.type === "checkbox");
    throw Error("Unexpected selector " + selector);
  }
}
async function main() {
  const ids = {};
  ["wdyh", "wdyh-head", "wdyh-input", "wdyh-groups", "wdyh-matches", "wdyh-count", "wdyh-clear", "wdyh-filter-status"]
    .forEach(id => ids[id] = new Element());
  ids.wdyh.setAttribute("data-open", "false");
  const context = {
    document: { getElementById: id => ids[id], createElement: tag => new Element(tag) },
    window: { RecipesApp: { compareTitles: (a, b) => a.localeCompare(b) },
      RecipesRatings: { refreshCards() {} } },
    fetch: async path => ({ ok: true, json: async () => path === "recipes_index.json" ? recipes :
      path === "ingredients_master.json" ? ingredients : aliases }),
    console, Set, Map
  };
  vm.runInNewContext(source, context);
  await new Promise(resolve => setImmediate(resolve));
  const sections = ids["wdyh-groups"].querySelectorAll(".wdyh-group");
  const options = ids["wdyh-groups"].querySelectorAll(".wdyh-option");
  assert.deepEqual(options.map(x => x.children[0].value).sort(), ingredients.map(x => x.name).sort());
  assert.ok(options.length < 1183, "Canonical picker must be smaller than the former raw-label list");
  for (const [name, group] of [["milk", "Dairy & eggs"], ["carrot", "Vegetables"],
    ["black pepper", "Herbs & spices"], ["garlic clove", "Vegetables"],
    ["vegetable oil", "Oils, sauces & condiments"], ["unknown specimen", "Other ingredients"]]) {
    assert.equal(context.window.RecipeIngredientGroups.groupFor(name), group);
  }
  assert.ok(sections.length > 5);
  ids["wdyh-head"].handlers.click();
  assert.equal(ids["wdyh-head"].getAttribute("aria-expanded"), "true");
  const salt = options.find(e => e.children[0].value === "salt").children[0];
  salt.checked = true; salt.handlers.change();
  assert.match(ids["wdyh-count"].textContent, /^1 ingredient selected$/);
  assert.match(ids["wdyh-matches"].innerHTML, /wdyh-match/);
  for (const option of options.slice(0, 15)) {
    const box = option.children[0]; box.checked = true; box.handlers.change();
  }
  assert.ok(parseInt(ids["wdyh-count"].textContent, 10) > 10);
  ids["wdyh-input"].value = "carrot";
  ids["wdyh-input"].handlers.input();
  assert.ok(options.find(e => e.children[0].value === "carrot").hidden === false);
  assert.ok(options.find(e => e.children[0].value === "salt").hidden);
  ids["wdyh-input"].value = "not-a-real-ingredient";
  ids["wdyh-input"].handlers.input();
  assert.match(ids["wdyh-filter-status"].textContent, /No ingredients match/);
  ids["wdyh-clear"].handlers.click();
  assert.equal(ids["wdyh-count"].textContent, "0 ingredients selected");
  assert.ok(options.every(e => !e.children[0].checked));
  assert.match(ids["wdyh-matches"].innerHTML, /Select ingredients/);
  for (const variant of ["egg", "egg white", "egg yolk", "egg yolk with tablespoon",
    "egg quantity unspecified", "egg wash", "egg well", "eggs well", "fried egg",
    "hard boiled egg", "hard-boiled egg", "l egg", "smallish egg"]) {
    if (aliases[variant]) assert.deepEqual(aliases[variant], { any: ["egg"] }, "Egg variant canonicalizes: " + variant);
  }
  const checker = context.window.RecipeIngredientGroups.isAvailable;
  assert.equal(checker("egg white", ["egg"]), true);
  assert.equal(checker("fried egg", ["egg"]), true);
  assert.equal(checker("eggplant", ["egg"]), false, "Egg must not match eggplant");
  Object.keys(aliases).filter(name => /\beggs?\b/i.test(name)).forEach(name => {
    assert.equal(checker(name, ["egg"]), true, "Selecting egg must match source label: " + name);
  });
  const eggRecipes = recipes.filter(recipe => (recipe.ingredients || []).some(name => checker(name, ["egg"])));
  assert.ok(eggRecipes.length > 100, "Basic egg should match all recipe-indexed egg forms");
  assert.equal(checker("garlic clove", ["garlic"]), true);
  assert.equal(checker("garlic powder", ["garlic"]), false);
  assert.equal(checker("chicken breast", ["chicken"]), true);
  assert.equal(checker("chicken broth", ["chicken"]), false, "Chicken is not chicken broth");
  assert.equal(checker("tomato sauce", ["tomato"]), false);
  assert.equal(checker("half and half or whole milk", ["whole milk"]), true);
  assert.equal(checker("pork or ground beef", ["pork"]), true);
  assert.equal(checker("pork or ground beef", ["beef"]), true);
  assert.equal(checker("salt and black pepper", ["salt"]), false, "A compound line needs every component");
  assert.equal(checker("salt and black pepper", ["salt", "black pepper"]), true);
  assert.equal(checker("mil", ["milk"]), true);
  assert.equal(checker("red", ["bell pepper"]), true);
  assert.equal(checker("red onion", ["bell pepper"]), false);
  assert.equal(checker("red pepper", ["red pepper flakes"]), true);
  assert.equal(checker("pam", ["cooking spray"]), true);
  assert.equal(checker("seasoning tablespoon each dried", ["italian seasoning"]), true);
  assert.equal(checker("clove", ["clove"]), true);
  assert.equal(checker("garlic clove", ["clove"]), false);
  assert.equal(checker("rosemary and sage", ["rosemary"]), false);
  assert.equal(checker("rosemary and sage", ["rosemary", "sage"]), true);
  assert.ok(!ingredients.some(item => ["a", "cup", "cut", "filling", "x"].includes(item.name)),
    "Units, descriptors, and the cinnamon-roll section heading are not pantry ingredients");
  console.log("Recipe-derived checkboxes, grouping, filtering, matching and clearing pass.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
