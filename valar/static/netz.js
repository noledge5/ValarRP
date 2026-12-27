// Decision 387: the web of the world. Two views on one canvas: the whole web, laid out by its ties, and one entry with everything
// it is tied to around it. A tap on an entry goes there; the card beside it says what the ties are.
"use strict";
(() => {
  const root = document.querySelector("[data-netz]");
  if (!root) return;
  const $ = (selector) => root.querySelector(selector);
  const canvas = $("canvas"), ctx = canvas.getContext("2d"), card = $(".netz-karte"), room = $(".netz-raum");
  const field = $("input[type=search]"), hits = $(".netz-suche ul"), whole = $("[data-ganz]"), onlyNew = $("[data-neu]");
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const beside = window.matchMedia("(min-width: 900px)");  // the card stands beside the drawing, else beneath it
  const ROW = 25, MOVE = 380;
  let web, nodes = [], ties = [], hidden = new Set(), freshOnly = false, here = null, over = null, raf = 0, moveFrom = 0;
  const view = { x: 0, y: 0, k: 1, tall: 1 };  // tall: how far the web is stretched to the shape of the screen
  let wide = 0, tall = 0, colours = {};

  const make = (tag, props = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) key in node ? (node[key] = value) : node.setAttribute(key, value);
    node.append(...inside.filter((one) => one !== null && one !== ""));
    return node;
  };

  // --- what is shown ---

  const shown = (node) => !hidden.has(node.kind) && (!freshOnly || node.new);

  function colour() {
    const css = getComputedStyle(root);
    for (const [key, name] of Object.entries({ world: "--netz-welt", life: "--netz-leben", lore: "--netz-sage", ink: "--schrift", soft: "--leise", line: "--kante", paper: "--grund", ring: "--netz-ring" })) {
      colours[key] = css.getPropertyValue(name).trim();
    }
  }

  // --- the whole web: ties pull, everything else pushes ---

  function layOut() {
    let seed = 7;
    const chance = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    nodes.forEach((node, i) => {
      const turn = i * 2.39996, far = 26 * Math.sqrt(i);
      node.x = Math.cos(turn) * far + chance();
      node.y = Math.sin(turn) * far + chance();
      node.vx = node.vy = 0;
    });
    for (let tick = 0; tick < 280; tick++) {
      const heat = 1 - tick / 280;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j], dx = b.x - a.x, dy = b.y - a.y, near = dx * dx + dy * dy + 1;
          if (near > 160000) continue;
          const push = (1500 * heat) / near, apart = Math.sqrt(near);
          a.vx -= (dx / apart) * push; a.vy -= (dy / apart) * push;
          b.vx += (dx / apart) * push; b.vy += (dy / apart) * push;
        }
      }
      for (const [a, b] of ties) {
        const dx = b.x - a.x, dy = b.y - a.y, apart = Math.hypot(dx, dy) || 1;
        const pull = ((apart - 70) / apart) * 0.12 * heat / Math.sqrt(Math.min(a.many, b.many));
        a.vx += dx * pull; a.vy += dy * pull; b.vx -= dx * pull; b.vy -= dy * pull;
      }
      for (const node of nodes) {
        node.vx -= node.x * 0.012 * heat; node.vy -= node.y * 0.012 * heat;
        node.x += Math.max(-24, Math.min(24, node.vx)); node.y += Math.max(-24, Math.min(24, node.vy));
        node.vx *= 0.62; node.vy *= 0.62;
      }
    }
  }

  const at = (node) => [node.x * view.k + view.x, node.y * view.k * view.tall + view.y];

  function fit() {
    const seen = nodes.filter(shown);
    if (!seen.length) return;
    const xs = seen.map((node) => node.x), ys = seen.map((node) => node.y);
    const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
    const across = (wide - 60) / (right - left + 1), down_ = (tall - 60) / (bottom - top + 1);
    view.tall = Math.max(0.7, Math.min(1.5, down_ / across));
    view.k = Math.min(2, across, down_ / view.tall);
    view.x = wide / 2 - ((left + right) / 2) * view.k;
    view.y = tall / 2 - ((top + bottom) / 2) * view.k * view.tall;
  }

  // --- one entry and what it is tied to: two columns bent around it, so every name can be read ---

  function around(node) {
    const order = Object.keys(web.kinds);
    return [...new Set(node.ties.map((tie) => tie.other))].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || a.name.localeCompare(b.name));
  }

  function star(node) {
    const near = around(node), rows = Math.ceil(near.length / 2);
    const step = Math.min(38, (tall - 40) / Math.max(rows, 1)), reach = Math.min(wide * 0.2, 190);
    const place = new Map([[node, { x: wide / 2, y: tall / 2, side: 0 }]]);
    near.forEach((one, i) => {
      const side = i < rows ? 1 : -1, many = side > 0 ? rows : near.length - rows, row = side > 0 ? i : i - rows;
      const y = (row - (many - 1) / 2) * step, bend = Math.sqrt(Math.max(0.12, 1 - (y / (tall * 0.52)) ** 2));
      place.set(one, { x: wide / 2 + side * reach * bend, y: tall / 2 + y, side });
    });
    return place;
  }

  // --- drawing ---

  const radius = (node) => 3.5 + 1.7 * Math.sqrt(node.many);

  function shape(kind, x, y, r) {
    const corners = { realm: [4, Math.PI / 4, 1.25], order: [4, 0, 1.25], land: [6, 0, 1.1], beast: [3, -Math.PI / 2, 1.35], plant: [3, Math.PI / 2, 1.35], thing: [4, Math.PI / 4, 1.25], lore: [4, 0, 1.25], story: [5, -Math.PI / 2, 1.2] }[kind];
    ctx.beginPath();
    if (!corners) ctx.arc(x, y, r, 0, Math.PI * 2);
    else {
      const [many, turn, more] = corners;
      for (let i = 0; i < many; i++) ctx.lineTo(x + Math.cos(turn + (i * 2 * Math.PI) / many) * r * more, y + Math.sin(turn + (i * 2 * Math.PI) / many) * r * more);
      ctx.closePath();
    }
  }

  function dot(node, x, y, r) {
    shape(node.kind, x, y, r);
    ctx.fillStyle = colours[web.kinds[node.kind].group];
    ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = colours.paper; ctx.stroke();
    if (node.new) {
      ctx.beginPath(); ctx.arc(x, y, r + 4, 0, Math.PI * 2);
      ctx.lineWidth = 2; ctx.strokeStyle = colours.ring; ctx.stroke();
    }
  }

  function words(text, x, y, align, room_, bold, soft) {
    ctx.font = `${bold ? 600 : 400} ${bold ? 16 : 14.5}px ${getComputedStyle(document.body).fontFamily}`;
    ctx.textAlign = align; ctx.textBaseline = "middle";
    let cut = text, keep = text.length;
    while (keep > 3 && ctx.measureText(cut).width > room_) cut = `${text.slice(0, keep -= 1).trimEnd()}…`;
    ctx.lineWidth = 4; ctx.lineJoin = "round"; ctx.strokeStyle = colours.paper; ctx.strokeText(cut, x, y);
    ctx.fillStyle = soft ? colours.soft : colours.ink; ctx.fillText(cut, x, y);
    return ctx.measureText(cut).width;
  }

  function drawWhole() {
    ctx.lineWidth = 1;
    for (const [a, b] of ties) {
      if (!shown(a) || !shown(b)) continue;
      const lit = over && (a === over || b === over);
      ctx.strokeStyle = lit ? colours.soft : colours.line;
      ctx.beginPath(); ctx.moveTo(...at(a)); ctx.lineTo(...at(b)); ctx.stroke();
    }
    const grow = Math.max(0.55, Math.min(1.7, view.k ** 0.6));
    const seen = nodes.filter((node) => shown(node)).map((node) => ({ node, x: at(node)[0], y: at(node)[1], r: radius(node) * grow }))
      .filter(({ x, y }) => x > -40 && y > -40 && x < wide + 40 && y < tall + 40);
    for (const { node, x, y, r } of seen) dot(node, x, y, r);
    const taken = [];
    seen.sort((a, b) => (b.node === over) - (a.node === over) || b.node.many - a.node.many);
    for (const { node, x, y, r } of seen) {
      if (node !== over && r < 4.4 && !node.new && !freshOnly) continue;
      ctx.font = `400 14.5px ${getComputedStyle(document.body).fontFamily}`;
      const width = Math.min(170, ctx.measureText(node.name).width), box = [x - width / 2 - 3, y + r + 2, x + width / 2 + 3, y + r + 20];
      if (node !== over && (box[0] < 2 || box[2] > wide - 2 || taken.some((one) => box[0] < one[2] && box[2] > one[0] && box[1] < one[3] && box[3] > one[1]))) continue;
      taken.push(box);
      words(node.name, x, y + r + 12, "center", 170, false);
    }
  }

  function drawStar(share) {
    const place = star(here), ease = 1 - (1 - share) ** 3;
    const from = (node) => node.from || { x: wide / 2, y: tall / 2 };
    const on = (node) => { const to = place.get(node), was = from(node); return [was.x + (to.x - was.x) * ease, was.y + (to.y - was.y) * ease]; };
    const [cx, cy] = on(here);
    ctx.lineWidth = 1.5;
    for (const node of place.keys()) {
      if (node === here) continue;
      const [x, y] = on(node);
      ctx.strokeStyle = node === over ? colours.soft : colours.line;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.quadraticCurveTo(cx + (x - cx) * 0.55, y, x, y); ctx.stroke();
    }
    for (const [node, to] of place) {
      const [x, y] = on(node);
      node.now = { x, y };
      if (node === here) continue;
      dot(node, x, y, 7);
      words(node.name, x + to.side * (node.new ? 18 : 15), y, to.side > 0 ? "left" : "right", wide / 2 - Math.abs(to.x - wide / 2) - 22, node === over);
    }
    dot(here, cx, cy, 15);
    words(here.name, cx, cy + 32, "center", Math.min(wide * 0.36, 260), true);
  }

  function draw() {
    raf = 0;
    const scale = Math.min(3, window.devicePixelRatio || 1);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.fillStyle = colours.paper; ctx.fillRect(0, 0, wide, tall);
    if (!here) return drawWhole();
    const share = calm.matches ? 1 : Math.min(1, (performance.now() - moveFrom) / MOVE);
    drawStar(share);
    if (share < 1) again();
  }
  const again = () => { raf ||= requestAnimationFrame(draw); };

  function measure() {
    const scale = Math.min(3, window.devicePixelRatio || 1);
    canvas.style.height = "";
    const needed = here ? Math.ceil(around(here).length / 2) * ROW + 60 : 0;
    if (here && (beside.matches ? needed > canvas.clientHeight : true)) canvas.style.height = `${Math.max(340, needed)}px`;
    wide = canvas.clientWidth; tall = canvas.clientHeight;
    canvas.width = Math.round(wide * scale); canvas.height = Math.round(tall * scale);
    again();
  }

  // --- going from one to the next ---

  function go(node, { keep = false } = {}) {
    const was = new Map();
    for (const one of nodes) if (one.now) was.set(one, one.now);
    for (const one of nodes) {
      one.from = here ? was.get(one) || null : { x: at(one)[0], y: at(one)[1] };
      one.now = null;
    }
    here = node; over = null; moveFrom = performance.now();
    whole.hidden = !here;
    root.classList.toggle("bei-einem", Boolean(here));
    fill();
    measure();
    if (!here) fit();
    if (!keep) history.replaceState(null, "", here ? `#${encodeURIComponent(here.id)}` : location.pathname + location.search);
  }

  function fill() {
    card.hidden = !here;
    if (!here) return card.replaceChildren();
    const kind = web.kinds[here.kind], groups = new Map();
    for (const { other, what, out } of here.ties) {
      const said = web.words[what][out ? 0 : 1];
      groups.set(said, [...(groups.get(said) || []), other]);
    }
    const lists = [...groups].map(([said, others]) => make("div", { className: "netz-band" }, make("h3", { textContent: said }),
      make("p", {}, ...others.sort((a, b) => a.name.localeCompare(b.name)).map((one) => make("button", { type: "button", textContent: one.name, onclick: () => go(one) })))));
    const picture = here.picture ? make("img", { src: here.picture, alt: "" }) : null;
    const brush = here.paint ? make("button", { type: "button", className: "leise", textContent: here.picture ? web.say.again : web.say.paint, onclick: () => paint(here, brush) }) : null;
    card.replaceChildren(...[picture, make("h2", { textContent: here.name }),
      make("p", { className: "klein" }, make("i", { className: `netz-zeichen ${kind.group} ${here.kind}` }), kind.one + (here.new ? `. ${web.say.new}` : "")),
      here.text ? make("p", { textContent: here.text }) : null,
      here.notes.length ? make("div", { className: "netz-band" }, make("h3", { textContent: web.say.added }), make("ul", {}, ...here.notes.map((note) => make("li", { textContent: note })))) : null,
      ...(lists.length ? lists : [make("p", { className: "klein", textContent: web.say.none })]),
      here.asleep ? make("p", { className: "klein", textContent: here.asleep }) : null, brush ? make("p", {}, brush) : null].filter(Boolean));
    card.scrollTop = 0;
  }

  // The author's ComfyUI paints an entry when asked to; the card asks until the picture is there.
  async function paint(node, button, method = "POST") {
    const asked = new URLSearchParams({ figur: root.dataset.figur, was: node.id });
    button.disabled = true; button.textContent = web.say.painting;
    let answer = {};
    try {
      const sent = await fetch(`/werkstatt/welt/bild${method === "GET" ? `?${asked}` : ""}`, { method, body: method === "GET" ? undefined : asked, headers: { Accept: "application/json" }, credentials: "same-origin" });
      answer = await sent.json();
    } catch { /* the button comes back below */ }
    if (answer.wartet) return void setTimeout(() => paint(node, button, "GET"), 3000);
    node.picture = answer.picture ?? node.picture;
    if (here !== node) return;
    fill();
    if (answer.fehler) card.append(make("p", { className: "klein", role: "alert", textContent: answer.fehler }));
  }

  // --- fingers, mouse and keys ---

  function under(x, y) {
    let best = null, near = 22;
    if (here) {
      for (const [node, to] of star(here)) {
        const off = Math.abs(to.y - y), along = to.side ? (x - to.x) * to.side : Math.abs(x - to.x);
        if (off < Math.min(near, 19) && along > -20 && along < (to.side ? wide : 40)) { best = node; near = off; }
      }
      return best;
    }
    for (const node of nodes) {
      if (!shown(node)) continue;
      const far = Math.hypot(at(node)[0] - x, at(node)[1] - y);
      if (far < near) { best = node; near = far; }
    }
    return best;
  }

  const down = new Map();
  let moved = 0;
  const spot = (event) => { const box = canvas.getBoundingClientRect(); return { x: event.clientX - box.left, y: event.clientY - box.top }; };
  const zoom = (by, x, y) => {
    const k = Math.max(0.15, Math.min(5, view.k * by)), real = k / view.k;
    view.x = x - (x - view.x) * real; view.y = y - (y - view.y) * real; view.k = k; again();
  };
  canvas.addEventListener("pointerdown", (event) => { canvas.setPointerCapture(event.pointerId); down.set(event.pointerId, spot(event)); if (down.size === 1) moved = 0; });
  canvas.addEventListener("pointermove", (event) => {
    const now = spot(event), was = down.get(event.pointerId);
    if (!was) {
      const found = event.pointerType === "mouse" ? under(now.x, now.y) : null;
      if (found !== over) { over = found; canvas.classList.toggle("trifft", Boolean(over)); again(); }
      return;
    }
    moved += Math.hypot(now.x - was.x, now.y - was.y);
    down.set(event.pointerId, now);
    if (here) return;
    const others = [...down].filter(([id]) => id !== event.pointerId);
    if (others.length) {
      const other = others[0][1], before = Math.hypot(was.x - other.x, was.y - other.y), after = Math.hypot(now.x - other.x, now.y - other.y);
      if (before > 8) zoom(after / before, (now.x + other.x) / 2, (now.y + other.y) / 2);
    } else { view.x += now.x - was.x; view.y += now.y - was.y; again(); }
  });
  const up = (event) => {
    if (!down.delete(event.pointerId) || event.type === "pointercancel" || moved > 9 || down.size) return;
    const where = spot(event), found = under(where.x, where.y);
    if (found && found !== here) go(found);
  };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  canvas.addEventListener("wheel", (event) => { if (here) return; event.preventDefault(); const where = spot(event); zoom(Math.exp(-event.deltaY * 0.0016), where.x, where.y); }, { passive: false });
  whole.addEventListener("click", () => go(null));

  root.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-art], [data-neu]");
    if (!chip) return;
    const on = chip.getAttribute("aria-pressed") !== "true";
    chip.setAttribute("aria-pressed", on);
    if (chip === onlyNew) freshOnly = on;
    else on ? hidden.delete(chip.dataset.art) : hidden.add(chip.dataset.art);
    if (here) go(null);
    fit(); again();
  });

  const plain = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  function search() {
    const asked = plain(field.value.trim());
    const found = asked ? nodes.filter((node) => plain(node.name).includes(asked))
      .sort((a, b) => plain(a.name).indexOf(asked) - plain(b.name).indexOf(asked) || b.many - a.many).slice(0, 8) : [];
    hits.hidden = !asked;
    hits.replaceChildren(...(found.length ? found.map((node) => make("li", {}, make("button", { type: "button", onclick: () => pick(node) },
      make("i", { className: `netz-zeichen ${web.kinds[node.kind].group} ${node.kind}` }), node.name))) : [make("li", { className: "klein", textContent: web.say.nothing })]));
    return found;
  }
  function pick(node) { field.value = ""; hits.hidden = true; go(node); }
  field.addEventListener("input", search);
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { const found = search(); if (found.length) pick(found[0]); }
    if (event.key === "Escape") hits.hidden = true;
  });

  function fromAddress() {
    const wanted = decodeURIComponent(location.hash.slice(1)), node = nodes.find((one) => one.id === wanted);
    if (node && node !== here) { go(node, { keep: true }); root.scrollIntoView({ block: "start" }); }
  }

  fetch(root.dataset.netz).then((answer) => (answer.ok ? answer.json() : Promise.reject(answer.status))).then((data) => {
    web = data;
    nodes = data.entries.map((entry) => ({ ...entry, ties: [], many: 0 }));
    ties = data.ties.map(([a, b, what]) => {
      nodes[a].ties.push({ other: nodes[b], what, out: true }); nodes[b].ties.push({ other: nodes[a], what, out: false });
      nodes[a].many++; nodes[b].many++;
      return [nodes[a], nodes[b]];
    });
    colour(); layOut(); measure(); fit(); again();
    new ResizeObserver(() => { if (canvas.clientWidth !== wide) { measure(); if (!here) fit(); } }).observe(room);
    new MutationObserver(() => { colour(); again(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-licht"] });
    window.addEventListener("hashchange", fromAddress);
    fromAddress();
  }).catch(() => root.remove());  // the lists below stay
})();
