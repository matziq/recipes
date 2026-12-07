(function () {
  "use strict";

  var groups = [
    ["Dairy & eggs", /\b(?:milk|cream|butter|cheese|yogurt|yoghurt|egg|ghee|whey|buttermilk|custard)\b/i],
    ["Oils, sauces & condiments", /\b(?:oil|vinegar|sauce|mayonnaise|mustard|ketchup|dressing|broth|stock|paste|salsa|sriracha|worcestershire|soy|spray)\b/i],
    ["Herbs & spices", /\b(?:salt|spice|seasoning|black pepper|white pepper|peppercorn|chili powder|garlic powder|onion powder|paprika|cumin|oregano|basil|parsley|cilantro|cinnamon|thyme|rosemary|sage|nutmeg|ginger|ground clove|whole clove|cloves|curry|turmeric|cayenne|dill|mint|chive|bay leaf|allspice|cardamom|saffron)\b/i],
    ["Vegetables", /\b(?:onion|garlic|tomato|carrot|potato|lettuce|spinach|celery|mushroom|broccoli|cabbage|cauliflower|zucchini|cucumber|asparagus|pepper|jalapeno|jalapeño|chili|chile|chilli|corn|squash|beet|radish|artichoke|leek|shallot|scallion|eggplant|okra|pea|vegetable|poblano|habanero)\b/i],
    ["Fruit", /\b(?:apple|banana|lemon|lime|orange|berry|berries|strawberry|blueberry|raspberry|peach|pineapple|mango|avocado|grape|raisin|date|cherry|coconut|fruit|fig|cranberry|apricot|plum)\b/i],
    ["Meat, seafood & alternatives", /\b(?:beef|chicken|turkey|pork|bacon|sausage|ham|lamb|steak|fish|salmon|shrimp|crab|tuna|meat|tofu|tempeh|chorizo|anchovy|prawn)\b/i],
    ["Beans, grains & pasta", /\b(?:bean|beans|lentil|chickpea|rice|pasta|noodle|oat|quinoa|barley|couscous|tortilla|bread|pita|macaroni|spaghetti|fettuccine|ravioli|polenta|grits)\b/i],
    ["Baking & sweets", /\b(?:flour|sugar|yeast|baking|chocolate|cocoa|vanilla|honey|syrup|molasses|gelatin|candy|marshmallow|frosting|extract|sweetener|starch)\b/i],
    ["Nuts & seeds", /\b(?:almond|walnut|pecan|peanut|cashew|pistachio|hazelnut|nut|nuts|seed|seeds|sesame|tahini)\b/i],
    ["Drinks & liquids", /\b(?:water|juice|wine|coffee|tea|beer|soda|liquid)\b/i]
  ];

  function groupFor(name) {
    for (var i = 0; i < groups.length; i++) {
      if (groups[i][1].test(name)) return groups[i][0];
    }
    return "Other ingredients";
  }
  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  var panel = document.getElementById("wdyh");
  if (!panel) return;
  var head = document.getElementById("wdyh-head");
  var filter = document.getElementById("wdyh-input");
  var list = document.getElementById("wdyh-groups");
  var filterStatus = document.getElementById("wdyh-filter-status");
  var matches = document.getElementById("wdyh-matches");
  var count = document.getElementById("wdyh-count");
  var selected = new Set();
  var recipes = [];
  var aliasRules = Object.create(null);

  head.addEventListener("click", function () {
    var open = panel.getAttribute("data-open") !== "true";
    panel.setAttribute("data-open", String(open));
    head.setAttribute("aria-expanded", String(open));
  });
  function renderMatches() {
    count.textContent = selected.size + (selected.size === 1 ? " ingredient selected" : " ingredients selected");
    if (!selected.size) {
      matches.innerHTML = '<div class="wdyh-empty-state">Select ingredients above to see matching recipes.</div>';
      return;
    }
    function isAvailable(sourceName) {
      var rule = aliasRules[sourceName];
      if (!rule) return selected.has(sourceName);
      if (rule.all) return rule.all.every(function (name) { return selected.has(name); });
      if (rule.any) return rule.any.some(function (name) { return selected.has(name); });
      return false;
    }
    var scored = recipes.map(function (recipe) {
      var ingredients = recipe.ingredients || [];
      var missing = ingredients.filter(function (name) { return !isAvailable(name); });
      return { recipe: recipe, missing: missing, total: ingredients.length,
        have: ingredients.length - missing.length };
    }).filter(function (row) { return row.have > 0; });
    scored.sort(function (a, b) {
      return b.have / b.total - a.have / a.total ||
        a.missing.length - b.missing.length ||
        window.RecipesApp.compareTitles(a.recipe.title, b.recipe.title);
    });
    var full = scored.filter(function (row) { return !row.missing.length; });
    var partial = scored.filter(function (row) { return row.missing.length; }).slice(0, 20);
    function card(row) {
      var recipe = row.recipe;
      var need = row.missing.length
        ? "Need: " + row.missing.slice(0, 5).map(escapeHtml).join(", ") +
          (row.missing.length > 5 ? " (+" + (row.missing.length - 5) + " more)" : "")
        : "All " + row.total + " indexed ingredients selected";
      return '<a class="wdyh-match" href="' + escapeHtml(recipe.url) + '">' +
        '<span class="wdyh-match-top"><span class="wdyh-match-title">' + escapeHtml(recipe.title) +
        '</span><span class="wdyh-match-cat">' + escapeHtml(recipe.category) +
        '</span><span class="wdyh-match-score' + (row.missing.length ? ' partial' : '') + '">' +
        Math.round(row.have / row.total * 100) + '%</span></span>' +
        '<span class="rating-card" data-rating-card data-rating-url="' + escapeHtml(recipe.url) + '">Not rated</span>' +
        '<span class="wdyh-match-need">' + need + '</span></a>';
    }
    var html = full.length ? "<h3>All indexed ingredients selected (" + full.length + ")</h3>" + full.map(card).join("") : "";
    if (partial.length) html += "<h3>Close — missing ingredients</h3>" + partial.map(card).join("");
    matches.innerHTML = html || '<div class="wdyh-empty-state">No recipes match those ingredients yet.</div>';
    window.RecipesRatings.refreshCards();
  }
  function renderGroups(data) {
    var categorized = new Map(groups.map(function (group) { return [group[0], []]; }));
    categorized.set("Other ingredients", []);
    data.forEach(function (item) { categorized.get(groupFor(item.name)).push(item); });
    categorized.forEach(function (items, name) {
      if (!items.length) return;
      items.sort(function (a, b) { return window.RecipesApp.compareTitles(a.name, b.name); });
      var section = document.createElement("details");
      section.className = "wdyh-group";
      var summary = document.createElement("summary");
      summary.textContent = name + " (" + items.length + ")";
      section.appendChild(summary);
      var options = document.createElement("div");
      options.className = "wdyh-options";
      items.forEach(function (item) {
        var label = document.createElement("label");
        label.className = "wdyh-option";
        label.dataset.name = item.name.toLowerCase();
        var box = document.createElement("input");
        box.type = "checkbox";
        box.value = item.name;
        var text = document.createElement("span");
        text.textContent = item.name;
        box.addEventListener("change", function () {
          if (box.checked) selected.add(item.name); else selected.delete(item.name);
          renderMatches();
        });
        label.append(box, text);
        options.appendChild(label);
      });
      section.appendChild(options);
      list.appendChild(section);
    });
  }
  filter.addEventListener("input", function () {
    var query = filter.value.trim().toLowerCase();
    var totalVisible = 0;
    list.querySelectorAll(".wdyh-group").forEach(function (section) {
      var visible = 0;
      section.querySelectorAll(".wdyh-option").forEach(function (label) {
        label.hidden = !label.dataset.name.includes(query);
        if (!label.hidden) visible++;
      });
      section.hidden = !visible;
      totalVisible += visible;
      if (query && visible) section.open = true;
    });
    filterStatus.textContent = query && !totalVisible ? "No ingredients match that filter." : "";
  });
  document.getElementById("wdyh-clear").addEventListener("click", function () {
    selected.clear();
    list.querySelectorAll('input[type="checkbox"]').forEach(function (box) { box.checked = false; });
    renderMatches();
  });
  Promise.all(["recipes_index.json", "ingredients_master.json", "ingredient_aliases.json"].map(function (path) {
    return fetch(path).then(function (response) {
      if (!response.ok) throw new Error("Could not load ingredient data");
      return response.json();
    });
  })).then(function (data) {
    recipes = data[0];
    aliasRules = data[2];
    renderGroups(data[1]);
    filter.disabled = false;
    filter.placeholder = "Filter ingredients";
    renderMatches();
  }).catch(function () {
    list.textContent = "Could not load recipe ingredients. Reload to try again.";
    list.setAttribute("role", "alert");
  });
  window.RecipeIngredientGroups = {
    groupFor: groupFor,
    isAvailable: function (sourceName, selectedNames) {
      var rule = aliasRules[sourceName];
      var selectedSet = selectedNames instanceof Set ? selectedNames : new Set(selectedNames || []);
      if (!rule) return selectedSet.has(sourceName);
      if (rule.all) return rule.all.every(function (name) { return selectedSet.has(name); });
      if (rule.any) return rule.any.some(function (name) { return selectedSet.has(name); });
      return false;
    }
  };
})();
