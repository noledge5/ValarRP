// ValarRP in the browser (decisions 184 and 186). Display only: the server checks the rules, and every page works as a
// form without this script. Turns go as the same form to /spiel/ID/zug; the server sends back the finished, escaped
// parts of the page. The CSP forbids inline scripts and event attributes.
"use strict";

// Fills the placeholders in braces, as on the server.
function t(text, values = {}) {
  return text.replace(/\{(\w+)\}/g, (all, name) => (name in values ? String(values[name]) : all));
}

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const Leben = window.Leben; // what moves (decision 408)

// --- errors in the browser to the server (decision 208) ---
// Script errors and dropped connections go into the log. What does not arrive waits (at most 10, also across a
// reload) and goes along once the server answers again. At most 20 reports per page, against loops.

const PROBLEM_STORE = "valar-fehler";
const MAX_WAITING = 10;
let problemsLeft = 20;
let flushing = false;

function newRequestId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return "web-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function waiting() {
  try {
    const list = JSON.parse(localStorage.getItem(PROBLEM_STORE) || "[]");
    return Array.isArray(list) ? list.slice(-MAX_WAITING) : [];
  } catch {
    return [];
  }
}

function keep(list) {
  try {
    if (list.length) localStorage.setItem(PROBLEM_STORE, JSON.stringify(list.slice(-MAX_WAITING)));
    else localStorage.removeItem(PROBLEM_STORE);
  } catch {
    // without storage, waiting reports are lost on a reload
  }
}

function reportProblem(kind, message, details = {}) {
  if (problemsLeft <= 0) return;
  problemsLeft -= 1;
  const entry = {
    request_id: newRequestId(),
    art: kind,
    meldung: String(message || "").slice(0, 500),
    seite: location.pathname,
    quelle: String(details.source || "").slice(0, 300),
    zeile: details.line || "",
    spalte: details.col || "",
    stapel: String(details.stack || "").slice(0, 2000),
  };
  keep(waiting().concat([entry]));
  flushProblems();
}

async function flushProblems() {
  if (flushing) return;
  flushing = true;
  try {
    for (const entry of waiting()) {
      const response = await fetch("/fehler", {
        method: "POST",
        body: new URLSearchParams(entry),
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        keepalive: true,
      });
      if (response.status >= 500) break; // again later
      keep(waiting().filter((other) => other.request_id !== entry.request_id)); // accepted or invalid
    }
  } catch {
    // no connection: the reports wait
  } finally {
    flushing = false;
  }
}

window.addEventListener("error", (event) => {
  reportProblem("skript", event.message, {
    source: event.filename, line: event.lineno, col: event.colno, stack: event.error?.stack,
  });
});
window.addEventListener("unhandledrejection", (event) => {
  const reason = event.reason;
  reportProblem("skript", reason?.message || String(reason), { stack: reason?.stack });
});
window.addEventListener("online", flushProblems);
flushProblems();

// --- playing: chat without reloading ---

function initPlay() {
  if (!document.body.classList.contains("seite-spiel")) return;
  const parts = {};
  for (const el of $$("[data-teil]")) parts[el.dataset.teil] = el;
  const side = parts.seite;
  let tab = ($(".seite-spiel nav [data-reiter].aktiv") || {}).dataset?.reiter || "status";
  let busy = false;
  let reveal = null;
  const narrow = window.matchMedia("(max-width: 860px)");
  narrow.addEventListener("change", () => markTabs());

  const fresh = new Set(); // tabs with something new, until opened
  const order = $$("nav [data-reiter]").map((link) => link.dataset.reiter); // as they stand on the page: story, character, day …

  // Decision 381: the pages of the panel stand in two navs. On a phone the panel covers the story, so "Story" is a
  // page there too, and nothing in the panel counts as seen while it is closed.
  function panelShown() {
    return narrow.matches ? side.classList.contains("offen") : !document.documentElement.classList.contains("allein");
  }

  // Decision 408: on a computer the open page's icon folds the panel away, and the story stands alone; kept in this browser.
  function fold(away) {
    document.documentElement.classList.toggle("allein", away);
    try {
      localStorage.setItem("valar-allein", away ? "1" : "");
    } catch {
      // without storage it holds for the page
    }
    markTabs();
  }

  function markTabs() {
    const now = panelShown() ? tab : "story";
    if (panelShown()) fresh.delete(tab);
    for (const link of $$("nav [data-reiter]")) {
      const on = link.dataset.reiter === now;
      link.classList.toggle("aktiv", on);
      if (on) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
      link.classList.toggle("hat-neues", fresh.has(link.dataset.reiter));
    }
    for (const nav of $$(".haupt, .fuss")) Leben.mark(nav);
  }

  function showTab(name) {
    const from = order.indexOf(tab), to = order.indexOf(name), open = panelShown();
    tab = name;
    markTabs();
    for (const panel of $$("[data-tafel]", side)) panel.hidden = panel.dataset.tafel !== name;
    if (open && from !== to) { // the new page comes from the side it lies on
      const way = Math.sign(to - from) * (narrow.matches ? 36 : 14);
      Leben.move($(`[data-tafel=${name}]`, side), [{ opacity: 0, transform: narrow.matches ? `translateX(${way}px)` : `translateY(${way}px)` }, { opacity: 1, transform: "none" }], { duration: 220 });
    }
    if (name === "karte") window.Karte?.mount(); // decision 384: the map is drawn once it is looked at
  }

  function openSide(open) {
    side.classList.toggle("offen", open);
    document.documentElement.classList.toggle("tafel-offen", open);
    document.documentElement.classList.remove("liest");
    if (open) {
      side.scrollTop = 0;
      side.focus({ preventScroll: true });
    }
    markTabs();
  }

  function input() {
    return $("textarea[name=eingabe]", parts.unten);
  }

  // Decision 296: an open check comes up as a dialog for the analog d20. Escape or "Read the story first" leaves it
  // in place under the story instead of closing it; the roll still waits.
  // Decision 299: a sheet at the bottom with twenty numbers to tap; no native modal, no keyboard (Safari on the
  // iPhone: the number pad has no return key and hid the dialog). "Read the story first" or Escape leaves it under the
  // story for this roll.
  let rollLater = null;

  function rollKey(sheet) {
    return $("[name=request_id]", sheet)?.value || "";
  }

  function openRoll() {
    const sheet = $("[data-wurf]", parts.unten);
    const floating = !!sheet && rollKey(sheet) !== rollLater;
    document.documentElement.classList.toggle("wurf-offen", floating);
    if (!sheet) return;
    sheet.classList.toggle("schwebt", floating);
    const later = $("[data-wurf-spaeter]", sheet);
    if (later && !later.dataset.bereit) {
      later.dataset.bereit = "1";
      later.addEventListener("click", () => {
        rollLater = rollKey(sheet);
        openRoll();
        toBottom(true);
      });
      $("[data-wurf-jetzt]", sheet)?.addEventListener("click", () => {
        rollLater = null;
        openRoll();
      });
    }
  }

  // Action or speech: the choice stays across turns; the placeholder says what is meant.
  let mode = "handlung";

  function setMode(next) {
    mode = next;
    const choice = $(`.art input[value=${next}]`, parts.unten);
    if (!choice) return;
    choice.checked = true;
    input().form.dataset.modus = next;
    $("[data-art-wechsel]", parts.unten)?.setAttribute("aria-label", t("Kind of input: {kind}", { kind: choice.parentElement.textContent.trim() }));
    input().placeholder = choice.dataset.platzhalter;
  }

  function grow(area) {
    area.style.height = "auto";
    area.style.height = Math.min(area.scrollHeight + 2, window.innerHeight * 0.4) + "px";
  }


  // On a phone the whole page scrolls, on a computer only the story.
  function toBottom(instant = false) {
    const behavior = instant || Leben.still() ? "auto" : "smooth";
    if (narrow.matches) {
      window.scrollTo({ top: document.documentElement.scrollHeight, behavior });
      return;
    }
    const last = parts.verlauf.lastElementChild;
    if (last) last.scrollIntoView({ block: "end", behavior });
  }

  // Decision 380: a turn longer than the screen is shown from its beginning, where reading starts, not from its end.
  function toNewest() {
    const last = $$(".wechsel", parts.verlauf).pop();
    const head = narrow.matches ? $(".oben").offsetHeight : 0;
    const room = narrow.matches ? window.innerHeight - head - $(".sohle").offsetHeight : $("#verlauf").clientHeight;
    const height = last ? parts.verlauf.lastElementChild.getBoundingClientRect().bottom - last.getBoundingClientRect().top : 0;
    if (!last || height < room - 16) return toBottom();
    last.style.scrollMarginTop = `${head + 12}px`;
    last.scrollIntoView({ block: "start", behavior: Leben.still() ? "auto" : "smooth" });
  }

  // Decision 408: whoever reads on a phone gets the whole height. Head tabs and foot give way while the page runs down and are
  // back at its end, on the way up, and whenever a page or the field is opened.
  let place = window.scrollY, ran = 0;
  window.addEventListener("scroll", () => {
    if (!narrow.matches) return;
    const now = Math.max(0, window.scrollY), step = now - place;
    place = now;
    ran = Math.sign(step) === Math.sign(ran) ? ran + step : step;
    const end = document.documentElement.scrollHeight - window.innerHeight - now < 48 + $(".fuss").offsetHeight; // the rest lies under the foot anyway
    const html = document.documentElement;
    if (end || ran < -24 || now < 24 || side.classList.contains("offen")) html.classList.remove("liest");
    else if (ran > 60) html.classList.add("liest");
  }, { passive: true });

  function setBusy(on) {
    busy = on;
    parts.unten.classList.toggle("wartend", on);
    for (const el of $$("button, textarea, input", parts.unten)) {
      if (el.tagName === "BUTTON") el.disabled = on;
      else el.readOnly = on;
    }
  }

  function notice(text) {
    $$(".hinweis", parts.unten).forEach((el) => el.remove());
    const p = document.createElement("p");
    p.className = "hinweis";
    p.setAttribute("role", "status");
    p.textContent = text;
    parts.unten.prepend(p);
  }

  function pending(said, retry, rolled) {
    const article = document.createElement("article");
    article.className = "wechsel wartet";
    const area = input(), field = area?.getBoundingClientRect();
    if (said && !retry) {
      const du = document.createElement("p");
      du.className = mode === "rede" && !rolled ? "du rede" : "du";
      du.textContent = said;
      article.append(du);
    }
    const thinking = document.createElement("p");
    thinking.className = "denkt";
    thinking.textContent = retry ? t("Fetching the narration") : t("The game master is thinking");
    article.append(thinking);
    for (const el of $$(".leer, .ideen, .zurueck", parts.verlauf)) el.remove();
    parts.verlauf.append(article);
    toBottom(true);
    const words = $(".du", article);
    if (words && field && !rolled) Leben.move(words, [{ opacity: 0.4, transform: `translate(${field.left - words.getBoundingClientRect().left}px, ${field.top - words.getBoundingClientRect().top}px)` }, { opacity: 1, transform: "none" }], { duration: 380 });
    Leben.move(thinking, [{ opacity: 0 }, { opacity: 1 }], { duration: 300, delay: 260, fill: "backwards" });
    return article;
  }

  // The turn as an event stream (decision 270): "text" shows the narration while the model writes; "done" brings the
  // same parts as /zug, which replace what was shown so far.
  class TurnError extends Error {}
  let streamed = false;

  function showLive(article, text, html) {
    let live = $(".erzaehlung.live", article);
    if (!live) {
      $(".denkt", article)?.remove();
      live = document.createElement("div");
      live.className = "erzaehlung live";
      article.append(live);
    }
    if (html) { // set like the finished turn already (408)
      Leben.flow(live, html);
      follow();
      return;
    }
    const paragraphs = text.split(/\n\s*\n/).filter((p) => p.trim());
    live.replaceChildren(...paragraphs.map((p) => {
      const element = document.createElement("p");
      element.textContent = p.trim();
      return element;
    }));
    follow();
  }

  // The page goes along with what is being written until the turn's beginning has reached the top; then it stands, and one reads.
  let stood = false;
  function follow() {
    const last = $$(".wechsel", parts.verlauf).pop();
    const top = narrow.matches ? $(".lage").getBoundingClientRect().bottom : $("#verlauf").getBoundingClientRect().top;
    if (stood || !last) return;
    if (last.getBoundingClientRect().top <= top + 24) stood = true;
    else toBottom(true);
  }

  async function readTurn(response, article, die) {
    let newest = null, shown = !die;
    die?.over.then(() => {
      shown = true;
      if (newest) showLive(article, newest.text, newest.html);
    });
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) throw new Error("The answer broke off.");
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const event = (block.match(/^event: (.*)$/m) || [])[1];
        const data = block.split("\n").filter((line) => line.startsWith("data: ")).map((line) => line.slice(6)).join("\n");
        if (event === "check") {
          die?.result(JSON.parse(data));
        } else if (event === "text") {
          newest = JSON.parse(data);
          if (shown) { // nobody reads under the die
            showLive(article, newest.text, newest.html);
            streamed = true;
          }
        } else if (event === "done") {
          return JSON.parse(data);
        } else if (event === "error") {
          throw new TurnError(JSON.parse(data).fehler || t("Error."));
        }
      }
    }
  }

  // A story that came in one piece appears block by block, each spoken part with its face (decision 273); a click or a key shows all.
  function revealNewest() {
    const story = $(".wechsel.neu .erzaehlung", parts.verlauf);
    if (streamed) {  // already read as it came (decision 270)
      streamed = false;
      return;
    }
    if (!story || Leben.still()) return;
    let delay = 0;
    const coming = [...story.children].map((block) => {
      const run = Leben.move(block, [{ opacity: 0, transform: "translateY(.5rem)" }, { opacity: 1, transform: "none" }], { duration: 420, delay, fill: "backwards" });
      delay += Math.min(900, 180 + 5 * block.textContent.length); // a long paragraph takes longer to read
      return run;
    });
    reveal = () => {
      for (const run of coming) run?.finish();
      reveal = null;
    };
    const mine = reveal;
    coming.at(-1)?.finished.then(() => {
      if (reveal === mine) reveal = null;
    }, () => {});
  }

  function keyed() {
    return $$("[data-k]", parts.lage).concat($$("[data-k]", side));
  }

  // What changed? Compare elements with data-k, before and after.
  function snapshot() {
    const seen = new Map();
    for (const el of keyed()) seen.set(el.dataset.k, el.textContent);
    return seen;
  }

  function markChanges(before) {
    for (const el of keyed()) {
      if (before.get(el.dataset.k) === el.textContent) continue;
      el.classList.add("geaendert");
      const panel = el.closest("[data-tafel]");
      if (panel && (panel.hidden || !panelShown())) fresh.add(panel.dataset.tafel);
    }
  }

  function apply(answer) {
    reveal?.();
    const before = snapshot(), head = Leben.head(parts.lage);
    const wasAt = $("[data-himmel]", parts.kulisse)?.dataset.ort, told = $$(".ort-karte", parts.verlauf).length;
    document.title = answer.titel + " · ValarRP";
    // Built and escaped by the server, as on loading the page; the CSP lets nothing in it run.
    for (const [name, html] of Object.entries(answer.teile)) {
      if (!parts[name] || (name === "kulisse" && parts[name].dataset.war === html)) continue; // the same scene stays as it is
      if (name === "kulisse") {
        Leben.backdrop(parts[name], html);
        parts[name].dataset.war = html;
      } else parts[name].innerHTML = html;
    }
    document.dispatchEvent(new Event("teile"));
    stood = false;
    markChanges(before);
    Leben.headChanged(parts.lage, head);
    underSky();
    const card = $$(".ort-karte", parts.verlauf).pop();
    if (card && told && wasAt !== $("[data-himmel]", parts.kulisse)?.dataset.ort) Leben.arrive(card);
    startFilms();
    watchScenes();
    setMode(mode);
    showTab(tab);
    revealNewest();
    toNewest();
    openRoll();
    if ($("[data-wurf]", parts.unten)) {
      // the sheet floats over the story; nothing to focus
    } else if (input() && window.matchMedia("(hover: hover)").matches) input().focus({ preventScroll: true });
  }

  // Decision 408: the weather of the hour lies on the picture of the place where the character is, and beside the text where there is room.
  const roomy = window.matchMedia("(min-width: 1400px)");
  function underSky() {
    const about = $("[data-himmel]", parts.kulisse);
    if (!about || !window.Himmel) return;
    const cards = $$(".ort-karte", parts.verlauf);
    const here = cards.filter((card) => card.dataset.ort === about.dataset.ort).pop();
    if (here && here === cards.at(-1)) window.Himmel.over($("a.gross", here), about);
    if (roomy.matches && !$(".himmel", parts.kulisse)) window.Himmel.over(parts.kulisse, about);
    else if (roomy.matches && parts.kulisse.dataset.himmelWar !== about.outerHTML) window.Himmel.over(parts.kulisse, about);
    parts.kulisse.dataset.himmelWar = about.outerHTML;
  }
  document.addEventListener("bewegung", () => {
    window.Himmel?.stop();
    delete parts.kulisse.dataset.himmelWar;
    underSky();
  });

  // Older turns go on top; the place being read stays put.
  async function loadOlder(link) {
    const holder = link.closest(".aelter");
    link.textContent = t("Loading …");
    try {
      const response = await fetch(`${link.pathname}/verlauf?vor=${link.dataset.aelter}`, { credentials: "same-origin" });
      const answer = await response.json();
      if (!response.ok) throw new Error(answer.fehler);
      holder.insertAdjacentHTML("afterend", answer.verlauf);
      holder.remove();
    } catch (error) {
      if (error instanceof TypeError) reportProblem("verbindung", "No connection while loading older turns", { source: link.pathname + "/verlauf" });
      link.textContent = t("Older turns (try again)");
    }
  }

  // decision 274: a dropped connection (the phone locked, the network changed) asks again with the same request_id;
  // the server runs a turn only once and answers a repeat with the stored result.
  class Dropped extends Error {}
  const RESEND_WAITS = [2000, 5000, 10000];

  function whenVisible() {
    if (document.visibilityState === "visible") return Promise.resolve();
    return new Promise((resolve) => {
      const wait = () => {
        if (document.visibilityState !== "visible") return;
        document.removeEventListener("visibilitychange", wait);
        resolve();
      };
      document.addEventListener("visibilitychange", wait);
    });
  }

  function thinking(article, text) {
    $(".erzaehlung.live", article)?.remove();
    let line = $(".denkt", article);
    if (!line) {
      line = document.createElement("p");
      line.className = "denkt";
      article.append(line);
    }
    line.textContent = text;
  }

  async function fetchTurn(form, data, pendingTurn, die) {
    const streaming = "ReadableStream" in window && "TextDecoder" in window;  // decision 270
    const response = await fetch(form.getAttribute("action") + "/zug", {
      method: "POST",
      body: data,
      headers: { Accept: streaming ? "text/event-stream" : "application/json" },
      credentials: "same-origin",
    });
    let answer;
    try {
      const type = response.headers.get("Content-Type") || "";
      answer = streaming && response.ok && type.startsWith("text/event-stream")
        ? await readTurn(response, pendingTurn, die)
        : await response.json();
    } catch (error) {
      if (error instanceof TurnError) throw error;
      if (error instanceof TypeError || error.message === "The answer broke off.") throw new Dropped(error.message);
      reportProblem("verbindung", `Answer not readable (${response.status})`, { source: form.getAttribute("action") + "/zug" });
      throw new Error(t("Answer not readable ({status}).", { status: response.status }));
    }
    if (!response.ok) throw new Error(answer.fehler || t("Error {status}.", { status: response.status }));
    return answer;
  }

  async function send(form, submitter) {
    if (busy) return;
    const data = new URLSearchParams(new FormData(form));
    if (submitter && submitter.name) data.set(submitter.name, submitter.value);  // the tapped die number
    const roll = (data.get("wurf") || "").trim();
    const said = roll ? t("Rolled: {roll}", { roll }) : (data.get("eingabe") || "").trim();
    if (!said) return;
    const area = input(), written = area?.value;
    // the tapped number becomes the die (408); the sheet makes room for it
    const tapped = roll && submitter ? submitter.getBoundingClientRect() : null, sheet = $("[data-wurf]", parts.unten);
    const die = roll ? Leben.die(Number(roll), tapped && { x: tapped.left + tapped.width / 2, y: tapped.top + tapped.height / 2 }) : null;
    if (sheet && roll) {
      sheet.hidden = true;
      document.documentElement.classList.remove("wurf-offen");
    }
    setBusy(true);
    if (form.classList.contains("nochmal")) form.closest("article")?.classList.add("verworfen");  // sent back: it is told anew (decision 400)
    const pendingTurn = pending(said, form.classList.contains("nachholen"), Boolean(roll));
    if (area && !roll) {
      area.value = "";
      grow(area);
    }
    try {
      let answer;
      for (let attempt = 0; ; attempt += 1) {
        try {
          answer = await fetchTurn(form, data, pendingTurn, die);
          break;
        } catch (error) {
          const dropped = error instanceof TypeError || error instanceof Dropped;
          if (!dropped || attempt >= RESEND_WAITS.length) throw error;
          thinking(pendingTurn, t("Connection lost. Asking again"));
          await new Promise((resolve) => setTimeout(resolve, RESEND_WAITS[attempt]));
          await whenVisible();
          thinking(pendingTurn, t("Fetching the narration"));
        }
      }
      if (die) {
        die.result(null); // whatever comes now comes with the turn itself
        await die.over;
      }
      setBusy(false);
      apply(answer);
      flushProblems();
    } catch (error) {
      pendingTurn.remove();
      die?.result(null);
      setBusy(false);
      if (area?.isConnected && !roll) {
        area.value = written; // nothing written is lost
        grow(area);
      }
      if (sheet && roll) {
        sheet.hidden = false;
        openRoll();
      }
      const offline = error instanceof TypeError || error instanceof Dropped;
      if (offline) reportProblem("verbindung", "No connection to the server", { source: form.getAttribute("action") + "/zug" });
      notice(offline ? t("No connection to the server. Sending again takes effect only once.")
        : t("{message} Sending again takes effect only once.", { message: error.message }));
    }
  }

  // Reporting without reloading: the server sends back the button, marked, with a new request_id.
  async function sendReport(form) {
    const button = $("button", form);
    $(".melde-fehler", form)?.remove();
    button.disabled = true;
    try {
      const response = await fetch(form.getAttribute("action"), {
        method: "POST",
        body: new URLSearchParams(new FormData(form)),
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const answer = await response.json();
      if (!response.ok) throw new Error(answer.fehler || t("Error {status}.", { status: response.status }));
      const box = form.closest("details");
      box.insertAdjacentHTML("afterend", answer.melden); // built and escaped by the server
      box.remove();
      flushProblems();
    } catch (error) {
      button.disabled = false;
      const offline = error instanceof TypeError;
      if (offline) reportProblem("verbindung", "No connection while reporting", { source: form.getAttribute("action") });
      const p = document.createElement("p");
      p.className = "melde-fehler";
      p.setAttribute("role", "alert");
      p.textContent = offline ? t("No connection to the server. Sending again takes effect only once.") : error.message;
      form.append(p);
    }
  }

  // Decision 346: the scene is painted beside play; the box under the turn asks until the picture is there.
  async function paintScene(form, submitter) {
    const button = submitter || $("button", form), data = new FormData(form), label = button.textContent;
    if (submitter?.name) data.set(submitter.name, submitter.value); // the person or creature tapped (387)
    button.disabled = true;
    if (button.dataset.dabei) button.textContent = button.dataset.dabei; // the model reads the last turns first (415)
    try {
      const response = await fetch(form.getAttribute("action"), {
        method: "POST", body: new URLSearchParams(data),
        headers: { Accept: "application/json" }, credentials: "same-origin",
      });
      const answer = await response.json();
      if (!response.ok) throw new Error(answer.fehler || t("Error {status}.", { status: response.status }));
      swapScene(form.closest(".szene"), answer);
    } catch (error) {
      button.disabled = false;
      button.textContent = label;
      notice(error instanceof TypeError ? t("No connection to the server. Sending again takes effect only once.") : error.message);
    }
  }

  function swapScene(box, answer) {
    if (!box?.isConnected) return;
    box.insertAdjacentHTML("afterend", answer.szene); // built and escaped by the server
    const next = box.nextElementSibling, had = $$("img", box).map((img) => img.getAttribute("src"));
    box.remove();
    for (const img of $$(".kapitel-bild, .gemalt img", next)) { // the paint dries: it comes out of the blur
      if (!had.includes(img.getAttribute("src"))) img.decode?.().catch(() => {}).then(() => Leben.move(img, [{ filter: "blur(28px) saturate(1.5)", opacity: 0.2 }, { filter: "none", opacity: 1 }], { duration: 1600, easing: "ease-out" }));
    }
    if (answer.wartet) watchScene(next);
    $(".vor-dem-malen", next)?.focus({ preventScroll: true }); // the prompt to look over (403), not its field: no keyboard on a phone
  }

  function watchScene(box) {
    box.dataset.gefragt = "";
    setTimeout(async () => {
      if (!box.isConnected) return;
      try {
        await whenVisible();
        const response = await fetch(box.dataset.szene, { credentials: "same-origin" });
        if (response.ok) swapScene(box, await response.json());
      } catch {
        watchScene(box);
      }
    }, 3000);
  }

  function watchScenes() {
    for (const box of $$(".szene[data-wartet]:not([data-gefragt])")) watchScene(box);
  }

  document.addEventListener("submit", (event) => {
    const paint = event.target.closest("form[data-szene-malen]");
    if (paint) {
      event.preventDefault();
      paintScene(paint, event.submitter);
      return;
    }
    const report = event.target.closest("form[data-melden]");
    if (report) {
      event.preventDefault();
      sendReport(report);
      return;
    }
    const form = event.target.closest("form[data-zug]");
    if (!form) return;
    event.preventDefault();
    if (narrow.matches && !window.matchMedia("(hover: hover)").matches) document.activeElement?.blur?.(); // the keyboard makes room for the answer
    send(form, event.submitter);
  });

  // While one writes on a phone, head and foot are smaller. A tap on a button must not take the focus from the field: they
  // would grow back under the finger, and the tap would hit something else.
  document.addEventListener("mousedown", (event) => {
    if (document.activeElement === input() && event.target.closest("button, a, summary, label, [data-eingabe]")) event.preventDefault();
  });

  document.addEventListener("keydown", (event) => {
    const area = event.target;
    if (event.key === "Escape" && document.querySelector("dialog.bild-gross[open], dialog.zuschnitt[open]")) return; // it closes only that
    if (area.matches?.("textarea[name=eingabe]") && event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      const form = area.form;
      if (form.requestSubmit) form.requestSubmit();
      else form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));  // Safari before 16
    } else if (event.key === "Escape" && document.querySelector("details[data-glocke][open], details.zurueck[open]")) {
      closePopups(null);
    } else if (event.key === "Escape" && $(".wurf-dialog.schwebt", parts.unten)) {
      rollLater = rollKey($(".wurf-dialog.schwebt", parts.unten));
      openRoll();
    } else if (event.key === "Escape" && side.classList.contains("offen")) {
      openSide(false);
    } else if (reveal && !event.target.matches?.("textarea, input")) {
      reveal();
    }
  });

  // Places on the map are not buttons in the HTML sense; Enter and Space work all the same.
  document.addEventListener("keydown", (event) => {
    const target = event.target;
    if ((event.key === "Enter" || event.key === " ") && target.matches?.("g[data-eingabe]")) {
      event.preventDefault();
      target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  });

  document.addEventListener("input", (event) => {
    if (event.target.matches("textarea[name=eingabe]")) grow(event.target);
  });

  document.addEventListener("change", (event) => {
    if (event.target.matches(".art input")) {
      setMode(event.target.value);
      input().focus();
    }
  });

  // decision 300: the bell and Take back close on a tap elsewhere
  function closePopups(keep) {
    for (const open of document.querySelectorAll("details[data-glocke][open], details.zurueck[open]")) {
      if (!keep || !open.contains(keep)) open.open = false;
    }
  }

  // iOS Safari sends no click for a tap on plain text, so a touch anywhere closes them
  document.addEventListener("pointerdown", (event) => closePopups(event.target));

  document.addEventListener("click", (event) => {
    const target = event.target;
    const link = target.closest("[data-reiter]");
    if (link) {
      event.preventDefault();
      if (link.dataset.reiter === "story") {
        openSide(false);
        return;
      }
      if (!narrow.matches) {
        const same = link.dataset.reiter === tab && panelShown() && link.closest("nav");
        fold(Boolean(same));
        if (same) return;
      }
      go(link.dataset.reiter);
      return;
    }
    if (target.closest("[data-art-wechsel]")) {
      const kinds = $$(".art input", parts.unten).map((choice) => choice.value);
      setMode(kinds[(kinds.indexOf(mode) + 1) % kinds.length]);
      input().focus();
      return;
    }
    const older = target.closest("[data-aelter]");
    if (older) {
      event.preventDefault();
      loadOlder(older);
      return;
    }
    const fill = target.closest("[data-eingabe]");
    if (fill) {
      fill.closest("dialog")?.close();
      setMode(fill.dataset.art || "handlung"); // the map and ways are actions, suggestions may be speech
      const area = input();
      area.value = fill.dataset.eingabe;
      grow(area);
      openSide(false);
      area.focus();
      area.setSelectionRange(area.value.length, area.value.length);
      return;
    }
    if (reveal && parts.verlauf.contains(target)) reveal();
  });

  function go(name) {
    if (name === "story") {
      openSide(false);
      return;
    }
    const open = side.classList.contains("offen");
    showTab(name);
    side.scrollTop = 0;
    if (narrow.matches && !open) openSide(true);
  }

  // Decision 408: on a phone the pages lie side by side, and a finger drawn across goes to the next. The map keeps its own fingers.
  let touch = null;
  document.addEventListener("touchstart", (event) => {
    const at = event.target;
    touch = null;
    if (!narrow.matches || event.touches.length !== 1 || at.closest("canvas, input, textarea, .karte, .haupt, .fuss, .wurf-dialog, dialog, [data-karte], .kartenblatt")) return;
    for (let el = at; el && el !== document.body; el = el.parentElement) if (el.scrollWidth > el.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(el).overflowX)) return;
    touch = { x: event.touches[0].clientX, y: event.touches[0].clientY, time: event.timeStamp };
  }, { passive: true });
  document.addEventListener("touchend", (event) => {
    if (!touch || event.touches.length) return;
    const x = event.changedTouches[0].clientX - touch.x, y = event.changedTouches[0].clientY - touch.y;
    const quick = event.timeStamp - touch.time < 600;
    touch = null;
    if (!quick || Math.abs(x) < 64 || Math.abs(x) < 2.2 * Math.abs(y) || String(window.getSelection?.() || "")) return;
    const now = side.classList.contains("offen") ? tab : "story";
    const next = order[order.indexOf(now) + (x < 0 ? 1 : -1)];
    if (next) go(next);
  }, { passive: true });

  document.addEventListener("keydown", (event) => { // "/" goes to the field, as on many pages
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || event.target.closest?.("input, textarea, select, [contenteditable]")) return;
    event.preventDefault();
    input()?.focus();
  });

  try {
    if (localStorage.getItem("valar-allein") && !location.search.includes("zeige=")) document.documentElement.classList.add("allein");
  } catch {
    // see fold()
  }
  watchScenes();
  showTab(tab);
  openRoll();
  underSky();
  if (location.hash === "#seite" && narrow.matches) openSide(true);
  else if (narrow.matches) toBottom(true);
}

// --- creation: steps and counters ---

function initCreate() {
  const form = $("#bogen");
  if (!form) return;
  const rule = (name) => Number(form.dataset[name]);
  const start = rule("start");
  const points = rule("punkte");
  const max = rule("max");
  const limits = { haupt: rule("haupt"), neben: rule("neben") };
  const values = { haupt: rule("hauptWert"), neben: rule("nebenWert") };
  const counter = (name) => $(`[data-zaehler=${name}]`);
  const attrs = $$(".attr", form);
  const mod = (value) => Math.floor((value - 10) / 2);
  const signed = (n) => (n >= 0 ? "+" : "−") + Math.abs(n);

  function attributeValues() {
    const result = {};
    for (const row of attrs) {
      const value = parseInt($("input", row).value, 10);
      result[row.dataset.attr] = Number.isNaN(value) ? start : value;
    }
    return result;
  }

  function mark(el, good, wrong = false) { // unfinished is no mistake: red stands only for too much
    el.classList.toggle("gut", good);
    el.classList.toggle("schlecht", wrong);
  }

  // The crystal of the attributes (408) follows the numbers: the same corners as in valar/sheet.py.
  const crystal = $("[data-kristall]", form);
  let sizes = null, cutting = 0;
  function cutCrystal(current) {
    if (!crystal) return;
    const least = Number(crystal.dataset.von), most = Number(crystal.dataset.bis);
    const goal = Object.values(current).map((v) => Math.min(1, Math.max(0.12, (v - least) / (most - least))));
    const from = sizes || goal, begun = performance.now(), run = (cutting += 1);
    const step = (now) => {
      if (run !== cutting) return;
      const t = Leben.still() ? 1 : Math.min(1, Math.max(0, (now - begun) / 300)), soft = 1 - (1 - t) ** 3;
      sizes = goal.map((v, n) => from[n] + (v - from[n]) * soft);
      const points = sizes.map((size, n) => {
        const angle = (2 * Math.PI * n) / sizes.length;
        return [100 + 70 * size * Math.sin(angle), 100 - 70 * size * Math.cos(angle)].map((v) => v.toFixed(1));
      });
      $(".schliff", crystal).setAttribute("points", points.map((p) => p.join(",")).join(" "));
      $$(".kanten path", crystal).forEach((path, n) => path.setAttribute("d", `M100 100 ${points[n].join(" ")}`));
      if (t < 1) requestAnimationFrame(step);
    };
    step(begun);
  }

  function update() {
    const current = attributeValues();
    const spent = Object.values(current).reduce((sum, v) => sum + v - start, 0);
    const left = points - spent;
    counter("punkte").textContent = left;
    cutCrystal(current);
    mark(counter("punkte"), left === 0, left < 0);
    for (const row of attrs) {
      const field = $("input", row);
      const value = current[row.dataset.attr];
      const wrong = value < start || value > max || field.value.trim() === "";
      field.setAttribute("aria-invalid", wrong);
      $(".mod", row).textContent = wrong ? "" : signed(mod(value));
      $("[data-delta='-1']", row).disabled = value <= start;
      $("[data-delta='1']", row).disabled = value >= max || left <= 0;
    }

    const chosen = { haupt: [], neben: [] };
    for (const box of $$(".wahl input:checked", form)) chosen[box.name].push(box.value);
    for (const kind of ["haupt", "neben"]) {
      const full = chosen[kind].length >= limits[kind];
      for (const box of $$(`.wahl input[name=${kind}]`, form)) box.disabled = full && !box.checked;
      counter(kind).textContent = `${chosen[kind].length} / ${limits[kind]}`;
      mark(counter(kind), chosen[kind].length === limits[kind]);
    }
    for (const row of $$(".skill", form)) {
      const kind = $(".wahl input:checked", row)?.name;
      row.classList.toggle("gewaehlt", Boolean(kind));
      const best = Math.max(...row.dataset.attrs.split(" ").map((a) => mod(current[a] ?? start)));
      $(".bonus", row).textContent = kind ? signed(Math.floor(values[kind] / 10) + best) : "";
      $(".bonus", row).title = kind ? t("Bonus on checks with this skill") : "";
    }

    const kit = $(".kit input:checked", form);
    counter("ausruestung").textContent = kit ? $(".kit-kopf b", kit.closest(".kit")).textContent : "–";
    $(".zusammen-name").textContent = form.elements.name.value.trim() || t("New character");

    const missing = [];
    if (left > 0) missing.push(t(left === 1 ? "spend {n} point" : "spend {n} points", { n: left }));
    if (left < 0) missing.push(t(left === -1 ? "{n} point too many" : "{n} points too many", { n: -left }));
    for (const [kind, title] of [["haupt", "main skill"], ["neben", "side skill"]]) {
      const open = limits[kind] - chosen[kind].length;
      if (open > 0) missing.push(t(`choose {n} ${title}${open === 1 ? "" : "s"}`, { n: open }));
    }
    if (!kit) missing.push(t("choose a starting kit"));
    counter("offen").textContent = missing.length ? t("Still to do: {list}.", { list: missing.join(", ") }) : t("All set.");
  }

  form.addEventListener("click", (event) => {
    const button = event.target.closest("[data-delta]");
    if (!button) return;
    const field = $("input", button.closest(".attr"));
    const value = parseInt(field.value, 10);
    field.value = Math.min(max, Math.max(start, (Number.isNaN(value) ? start : value) + Number(button.dataset.delta)));
    update();
  });
  form.addEventListener("change", (event) => {
    const box = event.target;
    if (box.matches(".wahl input") && box.checked) {
      // A skill is a main or a side skill, not both.
      for (const other of $$(".wahl input", box.closest(".skill"))) if (other !== box) other.checked = false;
    }
    update();
  });
  form.addEventListener("input", update);

  // Steps: one section after another; the check still comes only on creating.
  const sections = $$(".schritt", form);
  const links = $$(".schritte a", form);
  let index = Math.max(0, sections.findIndex((s) => s.dataset.schrittName === form.dataset.startSchritt));
  form.classList.add("schrittweise");
  form.noValidate = true;

  function show(next, scroll = true) {
    const was = index;
    index = Math.max(0, Math.min(sections.length - 1, next));
    sections.forEach((section, i) => section.classList.toggle("aktiv", i === index));
    links.forEach((link, i) => {
      link.classList.toggle("aktiv", i === index);
      link.classList.toggle("erledigt", i < index);
      if (i === index) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
    form.parentElement.toggleAttribute("data-zaehlt", Boolean($(".attr, .wahl", sections[index])));
    form.classList.toggle("erster", index === 0);
    form.classList.toggle("letzter", index === sections.length - 1);
    if (scroll) {
      form.scrollIntoView({ block: "start", behavior: Leben.still() ? "auto" : "smooth" });
      Leben.move(sections[index], [{ opacity: 0, transform: `translateX(${next >= was ? 28 : -28}px)` }, { opacity: 1, transform: "none" }], { duration: 280 });
    }
    const first = $("input:not([type=hidden]), textarea", sections[index]);
    if (first && scroll && window.matchMedia("(hover: hover)").matches) first.focus({ preventScroll: true });
  }

  form.addEventListener("click", (event) => {
    if (event.target.closest("[data-weiter]")) show(index + 1);
    else if (event.target.closest("[data-zurueck]")) show(index - 1);
    const link = event.target.closest("[data-zu]");
    if (link) {
      event.preventDefault();
      show(sections.findIndex((s) => s.dataset.schrittName === link.dataset.zu));
    }
  });
  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target.matches("input") && index < sections.length - 1) {
      event.preventDefault();
      show(index + 1);
    }
  });
  form.addEventListener("submit", (event) => {
    const wrong = $$("input, textarea", form).find((field) => !field.checkValidity());
    if (!wrong) return;
    event.preventDefault();
    show(sections.findIndex((section) => section.contains(wrong)), false);
    wrong.reportValidity();
  });

  show(index, false);
  update();
}

// Decision 309: a click on a portrait or a place shows the picture large; a click or Escape closes it.
// Without JavaScript the link opens the picture on its own.
function initPictures() {
  document.addEventListener("click", (event) => {
    const link = event.target.closest && event.target.closest("a.gross");
    if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    let box = document.querySelector("dialog.bild-gross");
    if (!box) {
      box = document.createElement("dialog");
      box.className = "bild-gross";
      box.append(document.createElement("img"));
      box.addEventListener("click", () => box.close());
      document.body.append(box);
    }
    const picture = box.querySelector("img");
    picture.src = link.href;
    picture.alt = link.getAttribute("aria-label") || "";
    Leben.enlarge(box, picture, link.querySelector("img") || link);
  });
}

// Decision 401: the author's own picture for the character. The browser reads the file, the author cuts out a square, and what is
// sent is drawn anew: small, and without the place and time a camera writes into it.
function initOwnPicture() {
  const SIDE = 768;
  let image = null, near = 1, at = { x: 0, y: 0 };  // near: 1 fills the square; at: the middle of the cut, in pixels of the file
  const fingers = new Map();
  const box = () => document.querySelector("dialog.zuschnitt");

  function cut() {
    const side = Math.min(image.width, image.height) / near;
    at.x = Math.min(Math.max(at.x, side / 2), image.width - side / 2);
    at.y = Math.min(Math.max(at.y, side / 2), image.height - side / 2);
    return side;
  }
  function draw() {
    const side = cut(), pen = box().querySelector("canvas").getContext("2d");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, SIDE, SIDE);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(image, at.x - side / 2, at.y - side / 2, side, side, 0, 0, SIDE, SIDE);
  }
  function zoom(value) {
    near = Math.min(Math.max(value, 1), 4);
    box().querySelector("[data-naeher]").value = near * 100;
    draw();
  }
  function complain(text) {
    const line = box().querySelector(".fehler");
    line.textContent = text;
    line.hidden = !text;
  }
  function show(answer) {  // built and escaped by the server
    document.querySelector(".figurbild").innerHTML = answer.gross;
    const head = document.querySelector(".lage .ich");
    if (head) head.innerHTML = answer.klein;
    document.querySelector("[data-bild-weg]").hidden = !answer.eigen;
  }
  async function send(address, body) {
    const answer = await fetch(location.pathname + address, { method: "POST", body, headers: {
      Accept: "application/json", "Content-Type": body instanceof Blob ? "image/jpeg" : "application/x-www-form-urlencoded" } });
    const said = await answer.json();
    if (!answer.ok) throw new Error(said.fehler);
    show(said);
  }

  document.addEventListener("change", async (event) => {
    if (!event.target.matches?.("[data-bildwahl]") || !event.target.files.length) return;
    const file = event.target.files[0];
    event.target.value = "";  // the same file can be chosen again
    complain("");
    box().showModal();
    try {
      image = await createImageBitmap(file, { imageOrientation: "from-image" });
      at = { x: image.width / 2, y: image.height / 2 };
      zoom(1);
    } catch {
      image = null;
      complain(t("This file is no picture the browser can read. Try a JPG or a PNG."));
    }
    box().querySelector("[data-bild-nehmen]").disabled = !image;
  });
  document.addEventListener("input", (event) => {
    if (image && event.target.matches?.("[data-naeher]")) zoom(event.target.value / 100);
  });
  document.addEventListener("pointerdown", (event) => {
    if (!image || !event.target.matches?.(".zuschnitt canvas")) return;
    event.target.setPointerCapture(event.pointerId);
    fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  });
  document.addEventListener("pointermove", (event) => {
    const before = fingers.get(event.pointerId);
    if (!before || !image) return;
    const now = { x: event.clientX, y: event.clientY };
    const other = [...fingers].find(([id]) => id !== event.pointerId)?.[1];
    if (other) {  // two fingers: closer or farther
      const away = (a) => Math.hypot(a.x - other.x, a.y - other.y) || 1;
      fingers.set(event.pointerId, now);
      zoom(near * away(now) / away(before));
      return;
    }
    const scale = cut() / event.target.clientWidth;
    at.x -= (now.x - before.x) * scale;
    at.y -= (now.y - before.y) * scale;
    fingers.set(event.pointerId, now);
    draw();
  });
  for (const over of ["pointerup", "pointercancel"]) document.addEventListener(over, (event) => fingers.delete(event.pointerId));
  document.addEventListener("keydown", (event) => {
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!way || !image || !event.target.matches?.(".zuschnitt canvas")) return;
    event.preventDefault();
    const step = cut() / 20;
    at.x += way[0] * step;
    at.y += way[1] * step;
    draw();
  });
  document.addEventListener("click", async (event) => {
    const button = event.target.closest?.("[data-bild-nehmen], [data-bild-lassen], [data-bild-weg]");
    if (!button) return;
    if (button.matches("[data-bild-lassen]")) {
      box().close();
      return;
    }
    button.disabled = true;
    try {
      if (button.matches("[data-bild-weg]")) await send("/bild/weg", new URLSearchParams());
      else {
        const picture = await new Promise((done) => box().querySelector("canvas").toBlob(done, "image/jpeg", 0.88));
        await send("/bild", picture);
        box().close();
      }
    } catch (error) {
      if (!box().open) box().showModal();
      complain(t("The picture could not be saved. Try again."));
      reportProblem("skript", `own picture: ${error?.message || error}`);
    }
    button.disabled = false;
  });
}

// Decision 401: to a part of a long page, without a step in the browser's history.
document.addEventListener("click", (event) => {
  const link = event.target.closest?.(".sprung a");
  const part = link && document.querySelector(link.getAttribute("href"));
  if (!part) return;
  event.preventDefault();
  part.scrollIntoView({ behavior: Leben.still() ? "auto" : "smooth" });
});

// Decision 345: a few places move when the character arrives. The photograph stays under the silent loop, so a browser
// that cannot play it, a reader who asked for less motion and a phone saving data see the still picture.
let filmsSeen;
function startFilms() {
  if (Leben.still() || navigator.connection?.saveData) return;
  filmsSeen ||= new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) target.play().catch(() => {});
      else target.pause();
    }
  });
  for (const link of document.querySelectorAll("a.bewegt[data-film]:not(.laeuft)")) {
    link.classList.add("laeuft");
    const film = document.createElement("video");
    film.muted = true;
    film.loop = true;
    film.playsInline = true;
    film.setAttribute("aria-hidden", "true");
    film.addEventListener("playing", () => film.classList.add("da"), { once: true });
    film.addEventListener("error", () => film.remove(), { once: true });
    film.src = link.dataset.film;
    link.append(film);
    filmsSeen.observe(film);
  }
}

// Decision 386: the number beside a slider of the realms follows it.
document.addEventListener("input", (event) => {
  if (event.target.matches(".regler input")) event.target.previousElementSibling.value = event.target.value;
});

startFilms();
// Decision 411: long lists in the engine room, narrowed by what is written into the field over them.
function initSearch() {
  const field = $("[data-suche]");
  if (!field) return;
  const rows = $$("[data-treffer]").map((row) => [row, row.textContent.toLowerCase()]);
  const folded = $$("[data-gruppe] details:has([data-treffer])");
  let before = null; // which folds stood open before the search
  function narrow() {
    const words = field.value.toLowerCase().split(/\s+/).filter(Boolean);
    const on = words.length > 0;
    let found = 0;
    for (const [row, said] of rows) {
      row.hidden = !words.every((word) => said.includes(word));
      if (!row.hidden) found += 1;
    }
    const begins = on && !before;
    if (begins) before = folded.map((fold) => fold.open);
    if (before) folded.forEach((fold, n) => { fold.open = on || before[n]; });
    if (!on) before = null;
    for (const list of $$("[data-nur-suche]")) list.hidden = !on;
    for (const group of $$("[data-gruppe]")) group.hidden = on && !$("[data-treffer]:not([hidden])", group);
    $("[data-nichts]").hidden = !on || found > 0;
    const jumps = $(".werk-sprung");
    if (jumps) jumps.hidden = on;
    const box = field.closest(".werk-suche"); // on a phone what is found would lie under the edge of the screen
    if (begins && box.getBoundingClientRect().top > innerHeight / 3) box.scrollIntoView({ block: "start" });
  }
  field.addEventListener("input", narrow);
  narrow(); // the browser keeps what was written when one comes back
}

// What cannot be taken back is asked once more.
document.addEventListener("submit", (event) => {
  const ask = event.submitter?.dataset.sicher;
  if (ask && !window.confirm(ask)) event.preventDefault();
});

initPlay();
initCreate();
initSearch();
initPictures();
initOwnPicture();
