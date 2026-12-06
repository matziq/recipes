(function () {
  "use strict";
  var KEY = "familyRecipesRatings";
  var FORMAT = "family-recipes-ratings";
  var MAX_BYTES = 1024 * 1024;
  var editor = document.querySelector("[data-rating-editor]");
  var status = document.querySelector("[data-rating-status]");
  var backupStatus = document.querySelector("[data-rating-backup-status]");

  function message(node, text) {
    if (node) node.textContent = text;
  }
  function validUrl(url) {
    return typeof url === "string" && url.length <= 2048 &&
      /^recipes\/[^\\?#<>]+\.html$/.test(url) &&
      !url.split("/").some(function (part) { return part === "." || part === ".." || !part; });
  }
  function validateRatings(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid ratings data.");
    var keys = Object.keys(value);
    if (keys.length > 5000) throw new Error("Too many ratings.");
    var result = Object.create(null);
    keys.forEach(function (url) {
      if (!validUrl(url) || !Number.isInteger(value[url]) || value[url] < 1 || value[url] > 5) {
        throw new Error("Invalid recipe URL or star rating.");
      }
      result[url] = value[url];
    });
    return result;
  }
  function readRatings() {
    var raw = window.localStorage.getItem(KEY);
    if (raw === null) return Object.create(null);
    return validateRatings(JSON.parse(raw));
  }
  function writeRatings(ratings) {
    window.localStorage.setItem(KEY, JSON.stringify(ratings));
  }
  function ratingText(value) {
    return value ? "★".repeat(value) + "☆".repeat(5 - value) + " (" + value + "/5)" : "Not rated";
  }
  function refreshCards() {
    var ratings;
    try { ratings = readRatings(); }
    catch (error) {
      document.querySelectorAll("[data-rating-card]").forEach(function (card) {
        card.textContent = "Ratings unavailable";
        card.setAttribute("aria-label", "Ratings unavailable");
      });
      message(backupStatus, "Ratings could not be read on this device. Browser storage may be unavailable or damaged.");
      return;
    }
    document.querySelectorAll("[data-rating-card]").forEach(function (card) {
      var value = ratings[card.getAttribute("data-rating-url")];
      card.textContent = ratingText(value);
      card.setAttribute("aria-label", value ? "Your rating: " + value + " out of 5 stars" : "Not rated");
    });
  }
  function refreshEditor() {
    if (!editor) return;
    try {
      var value = readRatings()[editor.getAttribute("data-rating-url")] || 0;
      editor.querySelectorAll('input[name="recipe-rating"]').forEach(function (input) {
        var number = Number(input.value);
        input.disabled = false;
        input.checked = value === number;
        input.parentElement.classList.toggle("is-selected", number <= value);
        input.parentElement.querySelector(".star").textContent = number <= value ? "★" : "☆";
      });
    } catch (error) {
      editor.querySelectorAll('input[name="recipe-rating"]').forEach(function (input) {
        input.checked = false;
        input.disabled = true;
        input.parentElement.classList.toggle("is-selected", false);
        input.parentElement.querySelector(".star").textContent = "☆";
      });
      message(status, "Ratings could not be read on this device. Browser storage may be unavailable or damaged.");
    }
  }
  function changeRating(value) {
    try {
      var ratings = readRatings();
      var url = editor.getAttribute("data-rating-url");
      if (!validUrl(url)) throw new Error("Invalid recipe URL.");
      if (value) ratings[url] = value; else delete ratings[url];
      writeRatings(ratings);
      refreshEditor();
      refreshCards();
      message(status, value ? "Saved " + value + " out of 5 stars on this device." : "Rating cleared on this device.");
    } catch (error) {
      refreshEditor();
      message(status, "Rating was not saved. Check browser storage and try again.");
    }
  }
  if (editor) {
    editor.querySelectorAll('input[name="recipe-rating"]').forEach(function (input) {
      input.addEventListener("change", function () { changeRating(Number(input.value)); });
    });
    editor.querySelector("[data-rating-clear]").addEventListener("click", function () { changeRating(0); });
  }
  var exportButton = document.querySelector("[data-rating-export]");
  var importInput = document.querySelector("[data-rating-import]");
  if (exportButton) exportButton.addEventListener("click", function () {
    try {
      var payload = { format: FORMAT, version: 1, ratings: readRatings() };
      var blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      var url = URL.createObjectURL(blob);
      var link = document.createElement("a");
      link.href = url;
      link.download = "recipe-ratings.json";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      message(backupStatus, "Ratings backup download started.");
    } catch (error) {
      message(backupStatus, "Ratings could not be exported. Check browser storage and try again.");
    }
  });
  if (importInput) importInput.addEventListener("change", async function () {
    var file = importInput.files[0];
    if (!file) return;
    try {
      if (file.size > MAX_BYTES) throw new Error("Backup exceeds 1 MB.");
      var data = JSON.parse(await file.text());
      if (!data || data.format !== FORMAT || data.version !== 1) throw new Error("Unrecognized backup format.");
      var incoming = validateRatings(data.ratings);
      var merged = readRatings();
      Object.keys(incoming).forEach(function (url) { merged[url] = incoming[url]; });
      writeRatings(merged);
      refreshCards();
      refreshEditor();
      message(backupStatus, "Imported " + Object.keys(incoming).length + " ratings on this device.");
    } catch (error) {
      message(backupStatus, "Ratings were not imported. Use a valid ratings backup and check browser storage.");
    } finally {
      importInput.value = "";
    }
  });
  window.addEventListener("storage", function (event) {
    if (event.key === KEY || event.key === null) { refreshCards(); refreshEditor(); }
  });
  if (window.location.hash === "#rating-backup") {
    var backup = document.getElementById("rating-backup");
    if (backup) backup.open = true;
  }
  window.RecipesRatings = { refreshCards: refreshCards };
  refreshCards();
  refreshEditor();
})();
