"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("assets/ratings.js", "utf8");
const KEY = "familyRecipesRatings";
const recipe = "recipes/appetizers/algerian-stuffed-dates.html";
const other = "recipes/breads/example.html";

function setup(store, failures = {}) {
  const nodes = {}, events = {}, writes = [], urls = [];
  function node() {
    return {
      handlers: {}, attributes: {}, textContent: "", children: [], value: "",
      classList: { toggle() {} },
      setAttribute(k, v) { this.attributes[k] = v; },
      getAttribute(k) { return this.attributes[k] ?? null; },
      addEventListener(k, fn) { this.handlers[k] = fn; },
      appendChild(child) { this.children.push(child); },
      remove() {},
      click() { this.clicked = true; }
    };
  }
  const editor = node(), clear = node(), status = node(), backupStatus = node();
  const exportButton = node(), importInput = node(), card = node(), backup = node();
  editor.attributes["data-rating-url"] = recipe;
  card.attributes["data-rating-url"] = recipe;
  const radios = [1, 2, 3, 4, 5].map(number => {
    const input = node(), parent = node(), star = node();
    input.value = String(number);
    input.parentElement = parent;
    parent.querySelector = selector => selector === ".star" ? star : null;
    return input;
  });
  editor.querySelectorAll = () => radios;
  editor.querySelector = selector => selector === "[data-rating-clear]" ? clear : null;
  const body = node();
  const document = {
    body,
    querySelector(selector) {
      return ({
        "[data-rating-editor]": editor, "[data-rating-status]": status,
        "[data-rating-backup-status]": backupStatus, "[data-rating-export]": exportButton,
        "[data-rating-import]": importInput
      })[selector] || null;
    },
    querySelectorAll: selector => selector === "[data-rating-card]" ? [card] : [],
    getElementById: id => id === "rating-backup" ? backup : null,
    createElement: node
  };
  const window = {
    localStorage: {
      getItem(key) { if (failures.read) throw Error("blocked"); return store[key] ?? null; },
      setItem(key, value) { if (failures.write) throw Error("quota"); store[key] = value; writes.push(key); }
    },
    addEventListener: (type, fn) => { events[type] = fn; },
    location: { hash: "#rating-backup" },
    setTimeout: fn => fn()
  };
  const URL = { createObjectURL(blob) { urls.push(blob); return "blob:test"; }, revokeObjectURL() {} };
  vm.runInNewContext(source, { window, document, URL, Blob, console, Number, Object, JSON, Array });
  return { radios, clear, status, backupStatus, exportButton, importInput, card, backup, writes, urls, events };
}
function file(text, size = Buffer.byteLength(text)) {
  return { size, text: async () => text };
}

async function main() {
  const store = { "familyRecipesProgress:recipes/example.html": "[true,false]" };
  const app = setup(store);
  assert.equal(app.backup.open, true);
  assert.equal(app.card.textContent, "Not rated");
  app.radios[3].handlers.change();
  assert.equal(JSON.parse(store[KEY])[recipe], 4);
  assert.equal(app.card.textContent, "★★★★☆ (4/5)");
  assert.equal(app.card.attributes["aria-label"], "Your rating: 4 out of 5 stars");
  assert.match(app.status.textContent, /Saved 4/);
  assert.equal(store["familyRecipesProgress:recipes/example.html"], "[true,false]");
  assert.equal(setup(store).radios[3].checked, true, "Rating persists on reload");
  app.exportButton.handlers.click();
  const exported = JSON.parse(await app.urls[0].text());
  assert.equal(exported.format, "family-recipes-ratings");
  assert.equal(exported.version, 1);
  assert.equal(exported.ratings[recipe], 4);
  app.clear.handlers.click();
  assert.deepEqual(JSON.parse(store[KEY]), {});
  assert.match(app.status.textContent, /cleared/);
  app.importInput.files = [file(JSON.stringify({ format: exported.format, version: 1,
    ratings: { [recipe]: 5, [other]: 2 } }))];
  await app.importInput.handlers.change();
  assert.deepEqual(JSON.parse(store[KEY]), { [recipe]: 5, [other]: 2 });
  assert.match(app.backupStatus.textContent, /Imported 2/);
  app.importInput.files = [file(JSON.stringify({ format: exported.format, version: 1,
    ratings: { [recipe]: 1 } }))];
  await app.importInput.handlers.change();
  assert.deepEqual(JSON.parse(store[KEY]), { [recipe]: 1, [other]: 2 }, "Import merges and overwrites matching keys");
  const previous = store[KEY];
  for (const bad of [
    { format: exported.format, version: 1, ratings: { [recipe]: 6 } },
    { format: exported.format, version: 1, ratings: { "../other.html": 3 } },
    { format: exported.format, version: 2, ratings: {} }
  ]) {
    app.importInput.files = [file(JSON.stringify(bad))];
    await app.importInput.handlers.change();
    assert.equal(store[KEY], previous, "Invalid import cannot overwrite saved ratings");
    assert.match(app.backupStatus.textContent, /not imported/);
  }
  app.importInput.files = [file("{}", 1024 * 1024 + 1)];
  await app.importInput.handlers.change();
  assert.equal(store[KEY], previous);
  const failed = setup({ [KEY]: JSON.stringify({ [recipe]: 2 }) }, { write: true });
  failed.radios[4].checked = true;
  failed.radios[4].handlers.change();
  assert.equal(failed.radios[1].checked, true, "A failed save restores the saved selection");
  assert.equal(failed.radios[4].checked, false);
  assert.match(failed.status.textContent, /not saved/);
  const broken = setup({ [KEY]: "not json" });
  assert.ok(broken.radios.every(input => input.disabled));
  assert.match(broken.status.textContent, /could not be read/);
  assert.equal(broken.card.textContent, "Ratings unavailable");
  console.log("Ratings persistence, stars, storage failures, backups, merge and validation pass.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
