// Decision 408: what moves on the page, and only where something changed: words as they are written, a value that rose, the die,
// an arrival. Every movement ends by itself, a tap skips what takes longer, and "Movement and weather" or the system's wish for
// less motion switches all of it off; then the page shows the same things at once.
"use strict";
window.Leben = (() => {
  const root = document.documentElement;
  const wish = window.matchMedia("(prefers-reduced-motion: reduce)");
  const still = () => wish.matches || root.dataset.bewegung === "aus";
  const wait = (time) => new Promise((done) => setTimeout(done, time));
  const SOFT = "cubic-bezier(.2,.75,.25,1)";

  function move(el, frames, options = {}) {
    if (!el?.animate || still()) return null;
    return el.animate(frames, { duration: 260, easing: SOFT, ...options });
  }

  // From where it was to where it is.
  function fly(el, from, options) {
    const to = el.getBoundingClientRect();
    if (!to.width || !from.width) return null;
    return move(el, [
      { transformOrigin: "0 0", transform: `translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width}, ${from.height / to.height})` },
      { transformOrigin: "0 0", transform: "none" },
    ], options);
  }

  // --- the marker under the open page: one for each nav, sliding from the one that was open to the one that is ---
  const marked = new Map();
  function mark(nav) {
    let line = marked.get(nav);
    if (!line) {
      line = document.createElement("i");
      line.className = "laeufer";
      line.setAttribute("aria-hidden", "true");
      nav.prepend(line);
      nav.classList.add("mit-laeufer");
      marked.set(nav, line);
      if (window.ResizeObserver) new ResizeObserver(() => mark(nav)).observe(nav);
    }
    const on = nav.querySelector("a.aktiv");
    line.classList.toggle("fort", !on);
    if (!on || !on.offsetWidth) return;
    line.classList.toggle("springt", line.dataset.da !== "1"); // the first time it is simply there
    line.style.transform = `translate(${on.offsetLeft}px, ${on.offsetTop}px)`;
    line.style.width = `${on.offsetWidth}px`;
    line.style.height = `${on.offsetHeight}px`;
    if (line.dataset.da !== "1") requestAnimationFrame(() => (line.dataset.da = "1"));
    const over = nav.scrollWidth > nav.clientWidth + 1; // large text: the tabs can be pushed sideways, the open one stays in sight
    if (over) nav.scrollTo({ left: on.offsetLeft - (nav.clientWidth - on.offsetWidth) / 2, behavior: still() ? "auto" : "smooth" });
  }

  // --- the story while it is written: what is new fades in, what stands there stays ---
  const lastText = (el) => {
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let found = null;
    while (walk.nextNode()) found = walk.currentNode;
    return found;
  };
  function grow(old, now) {
    let was = old.textContent;
    const is = now.textContent;
    if (was === is) return true;
    if (!is.startsWith(was) && /[”"]$/.test(was)) { // the quotation was closed for the moment only
      const end = lastText(old);
      end.data = end.data.slice(0, -1);
      was = old.textContent;
    }
    if (!is.startsWith(was)) return false;
    const more = document.createElement("span");
    more.className = "frisch";
    more.textContent = is.slice(was.length);
    old.append(more);
    return true;
  }
  function flow(holder, html) {
    const next = document.createElement("template");
    next.innerHTML = html; // built and escaped by the server
    const blocks = [...next.content.children];
    blocks.forEach((block, n) => {
      const old = holder.children[n];
      const words = (el) => (el.matches(".rede") ? el.querySelector(".spricht") : el);
      if (old && old.className.replace(" kommt", "") === block.className && old.querySelector(".wer")?.textContent === block.querySelector(".wer")?.textContent
        && grow(words(old), words(block))) return;
      if (old) old.replaceWith(block);
      else {
        block.classList.add("kommt");
        holder.append(block);
      }
    });
    while (holder.children.length > blocks.length) holder.lastElementChild.remove();
  }

  // --- the values in the head: a bar runs to its new length, a sum counts, the clock turns forward ---
  const clock = (text) => {
    const [h, m] = (text || "").split(":").map(Number);
    return 60 * h + m;
  };
  function head(lage) {
    const seen = { bars: new Map(), money: Number(lage.querySelector("[data-wert]")?.dataset.wert), time: lage.querySelector("[data-uhr]")?.textContent, charge: null };
    for (const li of lage.querySelectorAll(".werte li")) {
      seen.bars.set(li.className, Number(li.querySelector(".stand")?.getAttribute("width") || 0));
      if (li.classList.contains("w-ladung")) seen.charge = parseInt(li.textContent.replace(/\D*(\d+).*/s, "$1"), 10);
    }
    return seen;
  }
  function counted(ms, tell) {
    const begun = performance.now();
    const step = (now) => {
      const t = Math.min(1, Math.max(0, (now - begun) / ms));
      tell(1 - (1 - t) ** 3);
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  function token(li, words, good) {
    const chip = document.createElement("b");
    chip.className = `hinzu ${good ? "gut" : "weniger"}`;
    chip.textContent = words;
    chip.setAttribute("aria-hidden", "true");
    const at = li.getBoundingClientRect();
    chip.style.left = `${Math.min(at.left + at.width / 2, window.innerWidth - 48)}px`;
    chip.style.top = `${at.bottom + 4}px`;
    document.body.append(chip);
    setTimeout(() => chip.remove(), 2200);
  }
  function coins(pennies, about) {
    const parts = [];
    let left = Math.abs(pennies);
    for (const [name, value] of about.split(",").map((one) => one.split(":"))) {
      const count = Math.floor(left / value);
      left -= count * value;
      if (count && parts.length < 2) parts.push(`${count} ${name}`);
    }
    return parts.join(" ");
  }
  function headChanged(lage, before) {
    if (still()) return;
    const now = head(lage);
    for (const li of lage.querySelectorAll(".werte li")) {
      const bar = li.querySelector(".stand"), was = before.bars.get(li.className), is = now.bars.get(li.className);
      if (!bar || was === undefined || was === is) continue;
      move(bar, [{ transform: `scaleX(${was / Math.max(is, 0.5)})` }, { transform: "none" }], { duration: 900 });
      li.classList.add("bewegt-sich");
    }
    const purse = lage.querySelector("[data-wert]");
    const won = now.money - before.money;
    if (purse && won) token(purse, `${won > 0 ? "+" : "−"}${coins(won, purse.dataset.muenzen)}`, won > 0);
    const crystal = lage.querySelector(".w-ladung");
    if (crystal && before.charge !== null && now.charge !== before.charge) {
      token(crystal, `${now.charge > before.charge ? "+" : "−"}${Math.abs(now.charge - before.charge)}`, now.charge > before.charge);
    }
    const dial = lage.querySelector("[data-uhr]");
    const passed = (clock(now.time) - clock(before.time) + 1440) % 1440;
    if (dial && passed) {
      const shown = (minutes) => `${String(Math.floor(minutes / 60) % 24).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
      counted(Math.min(1500, 400 + passed * 6), (t) => (dial.textContent = shown(Math.round(clock(before.time) + passed * t))));
    }
  }

  // --- the die (wuerfel.js): lands on the tapped number, then says how it came out ---
  function die(number, from) {
    if (still() || !window.Wuerfel || !(number >= 1 && number <= 20)) return { result() {}, over: Promise.resolve() };
    const stage = document.createElement("div");
    stage.className = "wurf-schau";
    stage.setAttribute("role", "status");
    const canvas = document.createElement("canvas"), sum = document.createElement("p"), how = document.createElement("strong");
    canvas.setAttribute("aria-hidden", "true");
    sum.className = "summe";
    stage.append(canvas, how, sum);
    document.body.append(stage);
    let tell, skip;
    const told = new Promise((done) => (tell = done)), skipped = new Promise((done) => (skip = done));
    stage.addEventListener("pointerdown", () => skip());
    const over = (async () => {
      const landed = window.Wuerfel.roll(canvas, number, from);
      await Promise.race([landed, skipped]);
      stage.classList.add("liegt");
      if (number === 20) window.Himmel?.strike(1.6);
      navigator.vibrate?.(number === 20 ? [30, 60, 90] : 25);
      const result = await Promise.race([told, skipped, wait(6000)]);
      if (result?.how) {
        how.textContent = result.how;
        sum.textContent = `${result.die} ${result.bonus < 0 ? "−" : "+"} ${Math.abs(result.bonus)} = ${result.total}, needed ${result.dc}`;
        stage.classList.add("gesagt", result.won ? "gut" : "schlecht");
        await Promise.race([skipped, wait(1700)]);
      }
      await move(stage, [{ opacity: 1 }, { opacity: 0 }], { duration: 220, easing: "ease-in" })?.finished.catch(() => {});
      stage.remove();
    })();
    return { result: (data) => tell(data), over };
  }

  // --- arriving: the two leaves of a door open on the place ---
  function arrive(card) {
    const picture = card?.querySelector("a.gross");
    if (!picture) return;
    move(picture, [{ clipPath: "inset(0 50% 0 50%)" }, { clipPath: "inset(0 0 0 0)" }], { duration: 1100, easing: "cubic-bezier(.65,0,.2,1)" });
    move(picture.querySelector("img"), [{ transform: "scale(1.18)" }, { transform: "none" }], { duration: 1900 });
    move(card.querySelector(".kapitel"), [{ opacity: 0, transform: "translateY(.7rem)" }, { opacity: 1, transform: "none" }], { duration: 500, delay: 700, fill: "backwards" });
  }

  // --- the picture behind the story: the old one goes under the new one ---
  function backdrop(part, html) {
    const next = document.createElement("template");
    next.innerHTML = html;
    const picture = next.content.querySelector("img"), about = next.content.querySelector("[data-himmel]");
    const old = part.querySelector("img:not(.geht)");
    part.querySelector("[data-himmel]")?.remove();
    if (about) part.append(about);
    if (picture && old && picture.getAttribute("src") === old.getAttribute("src")) return;
    if (!picture) {
      old?.remove();
      return;
    }
    old ? old.after(picture) : part.prepend(picture);
    if (!old) return;
    old.classList.add("geht");
    const turned = move(picture, [{ opacity: 0 }, { opacity: 1 }], { duration: 1200, easing: "ease-in-out" });
    if (turned) turned.finished.then(() => old.remove(), () => old.remove());
    else old.remove();
  }

  // --- a picture grows out of its place and goes back there ---
  function enlarge(box, picture, thumb) {
    box.showModal();
    const from = thumb.getBoundingClientRect(), round = getComputedStyle(thumb).borderRadius;
    const open = () => {
      const to = picture.getBoundingClientRect();
      if (!to.width || still()) return;
      fly(picture, from, { duration: 340 });
      move(picture, [{ borderRadius: round.includes("%") ? "50%" : round }, {}], { duration: 340 });
    };
    if (picture.complete) open();
    else picture.addEventListener("load", open, { once: true });
  }

  return { still, move, fly, mark, flow, head, headChanged, die, arrive, backdrop, enlarge, wait };
})();
