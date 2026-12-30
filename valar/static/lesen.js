// Decisions 380 and 381: the reader's text size (five steps, 2 is the usual) and light or dark, set before the page is drawn
// so that nothing jumps. Both are kept in this browser; without storage they hold for the page.
"use strict";
(() => {
  const root = document.documentElement;
  root.classList.add("js"); // before the page is drawn: what only the script needs takes its room from the start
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
  const show = () => { // decision 408: the switches say how they stand
    for (const button of document.querySelectorAll(".schalter")) {
      const on = "licht" in button.dataset ? root.dataset.licht === "dunkel" : root.dataset["kulisse" in button.dataset ? "kulisse" : "bewegung"] !== "aus";
      button.setAttribute("aria-checked", on);
    }
  };
  document.addEventListener("DOMContentLoaded", show);
  document.addEventListener("teile", show); // the page's parts came anew
  const light = (dark) => {
    root.dataset.licht = dark ? "dunkel" : "hell";
    show();
    document.querySelector("meta[name=theme-color]").content = dark ? "#12161c" : "#fcfcf9";
  };
  light(read("valar-licht") === "dunkel");
  root.dataset.kulisse = read("valar-kulisse") === "aus" ? "aus" : "an"; // decision 387: the picture behind the story
  root.dataset.bewegung = read("valar-bewegung") === "aus" ? "aus" : "an"; // decision 408: movement and weather
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-schriftgrad], button[data-licht], button[data-kulisse], button[data-bewegung]");
    if (!button) return;
    if (button.dataset.schriftgrad) {
      root.dataset.schrift = Math.min(5, Math.max(1, Number(root.dataset.schrift) + Number(button.dataset.schriftgrad)));
      keep("valar-schrift", root.dataset.schrift);
    } else if ("kulisse" in button.dataset) {
      root.dataset.kulisse = root.dataset.kulisse === "aus" ? "an" : "aus";
      keep("valar-kulisse", root.dataset.kulisse);
    } else if ("bewegung" in button.dataset) {
      root.dataset.bewegung = root.dataset.bewegung === "aus" ? "an" : "aus";
      keep("valar-bewegung", root.dataset.bewegung);
      document.dispatchEvent(new Event("bewegung"));
    } else {
      light(root.dataset.licht !== "dunkel");
      keep("valar-licht", root.dataset.licht);
    }
    show();
  });
})();
