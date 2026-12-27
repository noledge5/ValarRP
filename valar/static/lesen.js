// Decisions 380 and 381: the reader's text size (five steps, 2 is the usual) and light or dark, set before the page is drawn
// so that nothing jumps. Both are kept in this browser; without storage they hold for the page.
"use strict";
(() => {
  const root = document.documentElement;
  const read = (key) => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  };
  const keep = (key, value) => {
    try {
      localStorage.setItem(key, value);
    } catch {
      // see above
    }
  };
  const step = Number(read("valar-schrift"));
  root.dataset.schrift = step >= 1 && step <= 5 ? step : 2;
  const light = (dark) => {
    root.dataset.licht = dark ? "dunkel" : "hell";
    document.querySelector("meta[name=theme-color]").content = dark ? "#12161c" : "#fcfcf9";
  };
  light(read("valar-licht") === "dunkel");
  root.dataset.kulisse = read("valar-kulisse") === "aus" ? "aus" : "an"; // decision 387: the picture behind the story
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-schriftgrad], button[data-licht], button[data-kulisse]");
    if (!button) return;
    if (button.dataset.schriftgrad) {
      root.dataset.schrift = Math.min(5, Math.max(1, Number(root.dataset.schrift) + Number(button.dataset.schriftgrad)));
      keep("valar-schrift", root.dataset.schrift);
    } else if ("kulisse" in button.dataset) {
      root.dataset.kulisse = root.dataset.kulisse === "aus" ? "an" : "aus";
      keep("valar-kulisse", root.dataset.kulisse);
    } else {
      light(root.dataset.licht !== "dunkel");
      keep("valar-licht", root.dataset.licht);
    }
  });
})();
