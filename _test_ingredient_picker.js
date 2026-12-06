"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const ingredients = JSON.parse(fs.readFileSync("ingredients_master.json", "utf8"));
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
    fetch: async path => ({ ok: true, json: async () => path === "recipes_index.json" ? recipes : ingredients }),
    console, Set, Map
  };
  vm.runInNewContext(source, context);
  await new Promise(resolve => setImmediate(resolve));
  const sections = ids["wdyh-groups"].querySelectorAll(".wdyh-group");
  const options = ids["wdyh-groups"].querySelectorAll(".wdyh-option");
  assert.deepEqual(options.map(x => x.children[0].value).sort(), ingredients.map(x => x.name).sort());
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
  console.log("Recipe-derived checkboxes, grouping, filtering, matching and clearing pass.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
