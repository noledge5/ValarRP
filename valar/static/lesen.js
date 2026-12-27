// Decision 380: the reader's text size, set before the page is drawn so that nothing jumps. Five steps, 2 is the usual.
"use strict";
(() => {
  const root = document.documentElement;
  const read = () => {
    try {
      const step = Number(localStorage.getItem("valar-schrift"));
      return step >= 1 && step <= 5 ? step : 2;
    } catch {
      return 2;
    }
  };
  root.dataset.schrift = read();
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-schriftgrad]");
    if (!button) return;
    const step = Math.min(5, Math.max(1, Number(root.dataset.schrift) + Number(button.dataset.schriftgrad)));
    root.dataset.schrift = step;
    try {
      localStorage.setItem("valar-schrift", step);
    } catch {
      // without storage it holds for this page
    }
  });
})();
