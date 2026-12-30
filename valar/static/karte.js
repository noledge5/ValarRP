// The one map of Valar (decisions 375 and 384): drawn from the coordinates the game reckons with, zoomed without a break
// from the whole continent to the rooms of the college in metres. A tap says what lies at a point; the answer comes from
// the server (atlas.py), which asks the same reckoning as the rules and the storyteller. The relief is painted square by
// square in workers (gelaende.js), everything else is drawn fresh with every movement.
"use strict";
(() => {
  const COARSE = 8; // so many squares a side lie under a coarse one
  const TILE = 192;
  const FINEST = 0.03, HOME_WIDE = 260, LAKE_WIDE = 4600, ABOUT_WIDE = 130000;
  const CASTLE = [0, 412];
  const ROUND = 1300;
  const PLAN_FROM = 0.95; // metres to a pixel: closer than this the storeys are drawn
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const TOWNS = { city: [2400, 4.6], town: [900, 3.4], harbour: [900, 3.4], castle: [480, 3.6], abbey: [420, 3.6], pass: [700, 3.4], oasis: [330, 3], village: [260, 2.4],
    mine: [260, 3], ruin: [260, 3], tower: [230, 3], place: [260, 3], inn: [140, 2.8], camp: [140, 2.8] };
  const HOUSES = { city: 1300, town: 420, harbour: 420, village: 70, castle: 60, abbey: 26, mine: 34, oasis: 60, inn: 4, camp: 9, pass: 8 };

  let root, canvas, ctx, sheet, ground, stand = null, slot = null;
  let view = null, storey = 0, picked = null, dirty = false, flight = null, glide = null, wide = 0, tall = 0, scale = 1;
  const KEPT = "valar-landschaft";
  const PATIENCE = 6000; // ms without a painted square until the workers count as asleep
  let realms = true, land = kept() !== "aus", setting = false, hover = null, asked = 0;
  const parts = {};
  const tiles = new Map(), waiting = new Set(), workers = [];
  const towns = new Map();
  let hues = {};

  const make = (tag, set = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(set)) {
      if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (value === true) node.setAttribute(key, "");
      else if (value !== false && value != null) node.setAttribute(key, value);
    }
    node.append(...inside.filter((part) => part != null));
    return node;
  };
  const drawn = (path) => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "bildchen");
    svg.setAttribute("aria-hidden", "true");
    const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
    line.setAttribute("d", path);
    svg.append(line);
    return svg;
  };
  function kept(value) { // the choice stays in this browser, where it may keep something
    try {
      if (value !== undefined) localStorage.setItem(KEPT, value);
      return localStorage.getItem(KEPT);
    } catch {
      return null;
    }
  }
  const dark = () => document.documentElement.dataset.licht === "dunkel";
  const colours = () => dark()
    ? { ink: "#eceef2", halo: "rgba(18,22,28,.82)", soft: "#a7afbc", water: "#8fc0e0", river: "#4f7e9e", road: "#d8b98e", path: "#b79d7c", me: "#ff8f82", been: "#aebcff", paper: "#1a202a",
        grid: "rgba(236,238,242,.13)", house: "#8d7f74", houseLine: "#2b2622", wall: "#e3ddd2", floor: "#2c313b", hall: "#252a33", open: "#3a3d40", faint: "rgba(227,221,210,.2)", shade: "#3d3937", mine: "#f0c383", roof: "#6c6670" }
    : { ink: "#1d2330", halo: "rgba(253,253,250,.86)", soft: "#59616f", water: "#24597f", river: "#5b91b3", road: "#7a4a26", path: "#8a6a48", me: "#b3261e", been: "#2f3e8f", paper: "#ffffff",
        grid: "rgba(29,35,48,.13)", house: "#8f6f5b", houseLine: "#4a372b", wall: "#33302f", floor: "#fbf8f1", hall: "#eee8db", open: "#dcd6c8", faint: "rgba(51,48,47,.16)", shade: "#b1a697", mine: "#8a5410", roof: "#5c5a63" };

  // on the painted landscape rivers, roads and the names of the waters stand out more
  const shades = () => ({ ...colours(), ...(land ? (dark() ? { river: "#6ba3c9", water: "#d3e6f3", road: "#e2c49a", soft: "#ccd3dd" }
    : { river: "#2b6a92", water: "#0f3c5c", road: "#663410", path: "#5f4024", soft: "#39404c", lake: "#eef6fa" }) : {}) });

  // --- where things are on the screen ---

  const sx = (x) => (x - view.x) / view.mpp + wide / 2;
  const sy = (y) => (view.y - y) / view.mpp + tall / 2;
  const wx = (px) => view.x + (px - wide / 2) * view.mpp;
  const wy = (py) => view.y - (py - tall / 2) * view.mpp;
  const coarsest = () => Math.max((sheet.cols * sheet.size) / Math.max(280, wide), (sheet.rows * sheet.size) / Math.max(280, tall)) * 1.02;
  const hold = () => {
    view.mpp = Math.min(coarsest(), Math.max(FINEST, view.mpp));
    view.x = Math.min(sheet.west + sheet.cols * sheet.size, Math.max(sheet.west, view.x));
    view.y = Math.min(sheet.south + sheet.rows * sheet.size, Math.max(sheet.south, view.y));
  };
  const redraw = () => {
    if (dirty || !view) return;
    dirty = true;
    requestAnimationFrame(frame);
  };
  function zoomAt(px, py, factor) {
    const x = wx(px), y = wy(py);
    view.mpp *= factor;
    hold();
    view.x = x - (px - wide / 2) * view.mpp;
    view.y = y + (py - tall / 2) * view.mpp;
    hold();
    redraw();
  }
  function fly(x, y, mpp, storeyThere = null) {
    glide = null;
    const target = { x, y, mpp: Math.min(coarsest(), Math.max(FINEST, mpp)) };
    if (storeyThere !== null) setStorey(storeyThere);
    if (calm.matches || !wide) {
      view = target;
      hold();
      redraw();
      return;
    }
    const far = Math.hypot(x - view.x, y - view.y) / Math.max(view.mpp, target.mpp) / Math.max(wide, tall);
    flight = { from: { ...view }, to: target, start: performance.now(), time: 420 + Math.min(700, far * 260 + Math.abs(Math.log(view.mpp / target.mpp)) * 90), hop: Math.min(2.2, Math.max(0, far - 0.6) * 0.8) };
    redraw();
  }
  function flown(now) {
    const { from, to, start, time, hop } = flight;
    const t = Math.min(1, (now - start) / time), e = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
    const mpp = Math.exp(Math.log(from.mpp) + (Math.log(to.mpp) - Math.log(from.mpp)) * e) * (1 + hop * Math.sin(Math.PI * e));
    // the ground moves with the scale, so that a dive goes straight down on its goal
    const share = Math.abs(from.mpp - to.mpp) < 1e-9 ? e : from.mpp > to.mpp ? (from.mpp - mpp / (1 + hop * Math.sin(Math.PI * e))) / (from.mpp - to.mpp) : e;
    view = { x: from.x + (to.x - from.x) * share, y: from.y + (to.y - from.y) * share, mpp };
    if (t >= 1) {
      view = { ...to };
      flight = null;
    }
    hold();
  }

  // --- the relief, in squares ---

  function tileSet(of = view) {
    const fine = Math.min(1.6, scale), level = Math.max(-3, Math.round(Math.log2(of.mpp / fine)));
    return { level, mpp: 2 ** level };
  }
  function startWorkers() {
    const many = (navigator.hardwareConcurrency || 2) > 4 ? 3 : 2;
    try {
      for (let n = 0; n < many; n++) {
        const worker = new Worker("/gelaende.js");
        worker.busy = 0;
        worker.postMessage({ sheet });
        worker.onmessage = ({ data }) => {
          worker.busy--;
          painted(data.key, data.pixels);
        };
        worker.onerror = dismiss; // the page paints itself
        workers.push(worker);
      }
    } catch {
      workers.length = 0;
    }
  }
  function dismiss() {
    for (const worker of workers) worker.terminate();
    workers.length = 0;
    waiting.clear();
    redraw();
  }
  // A worker that never started or that a phone put to sleep says nothing: once new ones are tried, then the page paints itself.
  let watch = 0, renewed = false;
  function guard() {
    clearTimeout(watch);
    watch = waiting.size && workers.length ? setTimeout(() => {
      watch = 0;
      dismiss();
      if (!renewed) startWorkers();
      renewed = true;
    }, PATIENCE) : 0;
  }
  function painted(key, pixels) {
    waiting.delete(key);
    guard();
    const face = document.createElement("canvas");
    face.width = face.height = TILE;
    face.getContext("2d").putImageData(new ImageData(pixels, TILE, TILE), 0, 0);
    tiles.set(key, face);
    redraw();
  }
  // The coarse squares under a view: where nothing is painted yet they come first, and in a flight those of its goal before all.
  function coarseUnder(there, mood, into) {
    const { level, mpp } = tileSet(there), side = TILE * mpp * COARSE, across = (wide / 2) * there.mpp, down = (tall / 2) * there.mpp;
    for (let j = Math.floor((there.y - down) / side) + 1; j <= Math.ceil((there.y + down) / side); j++) {
      for (let i = Math.floor((there.x - across) / side); i <= Math.floor((there.x + across) / side); i++) {
        const key = `${mood}/${level + Math.log2(COARSE)}/${i}/${j}`;
        if (!tiles.has(key)) into.set(key, { x: i * side, y: j * side, mpp: mpp * COARSE });
      }
    }
  }
  let shown = "", former = ""; // the look before the last switch stands until the new one is painted
  function drawRelief() {
    const { level, mpp } = tileSet(), side = TILE * mpp, mood = `${dark() ? "d" : "h"}${realms ? "r" : ""}${land ? "l" : ""}`;
    const first = Math.floor(wx(0) / side), last = Math.floor(wx(wide) / side), top = Math.ceil(wy(0) / side), bottom = Math.ceil(wy(tall) / side);
    const missing = [], coarse = new Map();
    let bare = false;
    ctx.fillStyle = dark() ? "#232b36" : "#e6e7e0";
    if (mood !== shown) [former, shown] = [shown, mood];
    ctx.imageSmoothingEnabled = true;
    for (let j = bottom; j <= top; j++) {
      for (let i = first; i <= last; i++) {
        const key = `${mood}/${level}/${i}/${j}`, face = tiles.get(key);
        const x = sx(i * side), y = sy(j * side), size = side / view.mpp;
        if (face) {
          tiles.delete(key); // the last used one goes last
          tiles.set(key, face);
          ctx.drawImage(face, x, y, size + 0.6, size + 0.6);
          continue;
        }
        const old = tiles.get(`${former}/${level}/${i}/${j}`);
        let found = Boolean(old);
        if (old) ctx.drawImage(old, x, y, size + 0.6, size + 0.6);
        for (let up = 1; up < 16 && !old; up++) {
          const k = 2 ** up, pi = Math.floor(i / k), pj = Math.ceil(j / k), other = tiles.get(`${mood}/${level + up}/${pi}/${pj}`);
          if (!other) continue;
          const cut = TILE / k, ox = (i - pi * k) * cut, oy = (pj * k - j) * cut;
          ctx.drawImage(other, ox, oy, cut, cut, x, y, size + 0.6, size + 0.6);
          found = true;
          break;
        }
        if (!found) { // nothing there yet: paper, not water
          ctx.fillRect(x, y, size + 0.6, size + 0.6);
          bare = true;
        }
        missing.push({ key, far: Math.hypot(x + size / 2 - wide / 2, y + size / 2 - tall / 2), x: i * side, y: j * side });
      }
    }
    missing.sort((a, b) => a.far - b.far);
    if (flight) coarseUnder(flight.to, mood, coarse);
    if (bare) coarseUnder(view, mood, coarse);
    missing.unshift(...Array.from(coarse, ([key, square]) => ({ key, ...square })));
    for (const { key, x, y, mpp: coarser } of missing) {
      if (waiting.has(key)) continue;
      const order = { key, x, y, mpp: coarser ?? mpp, size: TILE, dark: dark(), realms, hues, land };
      if (workers.length) {
        const free = workers.find((worker) => worker.busy < 2);
        if (!free) break;
        free.busy++;
        waiting.add(key);
        if (!watch) guard();
        free.postMessage(order);
      } else {
        waiting.add(key);
        setTimeout(() => painted(key, window.Gelaende.paint(ground, order)), 0);
        break;
      }
    }
    const most = Math.max(wide * tall > 700000 ? 260 : 170, (last - first + 1) * (top - bottom + 1) + 40); // fewer than are in sight would be painted for ever
    for (const key of tiles.keys()) {
      if (tiles.size <= most) break;
      tiles.delete(key);
    }
  }

  // --- lines ---

  // Corners cut twice: rivers and roads run, they do not break. `most`: metres cut off at most, so that two roads on the
  // same line stay one.
  function smooth(line, most = Infinity) {
    let points = [];
    for (let n = 0; n < line.length; n += 2) points.push([line[n], line[n + 1]]);
    for (let round = 0; round < 2 && points.length > 2; round++) {
      const next = [points[0]];
      for (let n = 0; n < points.length - 1; n++) {
        const [ax, ay] = points[n], [bx, by] = points[n + 1], k = Math.min(0.25, most / (1 + round * 2) / (Math.hypot(bx - ax, by - ay) || 1));
        next.push([ax + (bx - ax) * k, ay + (by - ay) * k], [bx + (ax - bx) * k, by + (ay - by) * k]);
      }
      next.push(points[points.length - 1]);
      points = next;
    }
    let west = Infinity, east = -Infinity, south = Infinity, north = -Infinity;
    for (const [x, y] of points) {
      west = Math.min(west, x); east = Math.max(east, x); south = Math.min(south, y); north = Math.max(north, y);
    }
    return { points, west, east, south, north };
  }
  function strokeAll(lines, width, colour, dash = []) {
    const west = wx(-20), east = wx(wide + 20), north = wy(-20), south = wy(tall + 20);
    ctx.beginPath();
    for (const line of lines) {
      if (line.east < west || line.west > east || line.north < south || line.south > north) continue;
      line.points.forEach(([x, y], n) => (n ? ctx.lineTo(sx(x), sy(y)) : ctx.moveTo(sx(x), sy(y))));
    }
    ctx.lineWidth = width;
    ctx.strokeStyle = colour;
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  function drawLines(c) {
    ctx.lineJoin = ctx.lineCap = "round";
    const m = view.mpp;
    for (let size = 1; size < 9; size++) {
      if (m > 500 && size < 3) continue;
      const lines = sheet.rivers.filter((river) => river.size === size);
      if (lines.length) strokeAll(lines, Math.min(9, Math.max(0.7, size * 0.42 * (m < 400 ? 1.4 : 1)) + (m < 60 ? 2 : 0) + (m < 15 ? 3 : 0)), c.river);
    }
    const near = (kind) => [...(sheet.byKind[kind] || []), ...(stand?.byKind[kind] || [])];
    if (m < 1300) {
      const strong = m < 25 ? 3.4 : m < 160 ? 2.2 : m < 500 ? 1.4 : 0.9;
      if (m < 160) strokeAll(near("road"), strong + 2, c.halo);
      if (m < 330) strokeAll(near("path"), strong * 0.7, c.path, m < 60 ? [7, 5] : []);
      if (m < 330) strokeAll(near("rough"), strong * 0.7, c.path, [1.5, 5]);
      strokeAll(near("road"), strong, c.road);
      if (m < 700) strokeAll(near("water"), Math.max(1, strong * 0.6), c.water, [2, 6]);
    }
  }

  // --- names ---

  let boxes = [];
  const free = (box) => box[0] > 2 && box[2] < wide - 2 && box[1] > 2 && box[3] < tall - 2 && !boxes.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]);
  function write(text, x, y, size, { weight = 600, colour, italic = false, spacing = 0, align = "left", alpha = 1, halo } = {}) {
    ctx.font = `${italic ? "italic " : ""}${weight} ${size}px "Source Sans",system-ui,sans-serif`;
    if ("letterSpacing" in ctx) ctx.letterSpacing = `${spacing}px`;
    ctx.textAlign = align;
    ctx.textBaseline = "alphabetic";
    ctx.globalAlpha = alpha;
    ctx.lineWidth = Math.max(2.5, size * 0.24);
    ctx.lineJoin = "round";
    ctx.strokeStyle = halo;
    ctx.strokeText(text, x, y);
    ctx.fillStyle = colour;
    ctx.fillText(text, x, y);
    ctx.globalAlpha = 1;
    if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
  }
  function widthOf(text, size, weight = 600, spacing = 0, italic = false) {
    ctx.font = `${italic ? "italic " : ""}${weight} ${size}px "Source Sans",system-ui,sans-serif`;
    return ctx.measureText(text).width + spacing * text.length;
  }
  function nameBeside(text, x, y, off, size, style) {
    const w = widthOf(text, size, style.weight), h = size;
    for (const [tx, ty] of [[x + off + 3, y + h * 0.34], [x - off - 3 - w, y + h * 0.34], [x - w / 2, y - off - 4], [x - w / 2, y + off + h],
      [x - w - 2, y + off + h], [x + 2, y + off + h], [x - w - 2, y - off - 4], [x + 2, y - off - 4]]) {
      const box = [tx - 2, ty - h * 0.85, tx + w + 2, ty + h * 0.28];
      if (!free(box)) continue;
      boxes.push(box);
      write(text, tx, ty, size, style);
      return true;
    }
    return false;
  }
  function nameOver(text, x, y, size, style) {
    const w = widthOf(text, size, style.weight, style.spacing || 0, style.italic), box = [x - w / 2 - 4, y - size, x + w / 2 + 4, y + size * 0.4];
    if (!free(box)) return false;
    boxes.push(box);
    write(text, x - w / 2, y + size * 0.32, size, style);
    return true;
  }

  // --- towns ---

  function sign(kind, x, y, r, line, fill) {
    ctx.beginPath();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = line;
    ctx.fillStyle = fill;
    if (kind === "castle") ctx.rect(x - r, y - r, 2 * r, 2 * r);
    else if (kind === "tower" || kind === "camp") { ctx.moveTo(x - r, y + r); ctx.lineTo(x, y - r * 1.2); ctx.lineTo(x + r, y + r); ctx.closePath(); }
    else if (kind === "inn" || kind === "pass") { ctx.moveTo(x, y - r * 1.2); ctx.lineTo(x + r * 1.2, y); ctx.lineTo(x, y + r * 1.2); ctx.lineTo(x - r * 1.2, y); ctx.closePath(); }
    else if (kind === "abbey") { ctx.moveTo(x, y - r * 1.5); ctx.lineTo(x, y + r * 1.4); ctx.moveTo(x - r, y - r * 0.5); ctx.lineTo(x + r, y - r * 0.5); ctx.lineWidth = 2.2; }
    else if (kind === "mine") { ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r); ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r); ctx.lineWidth = 2; }
    else if (kind === "ruin") { ctx.setLineDash([2, 2]); ctx.rect(x - r, y - r, 2 * r, 2 * r); }
    else ctx.arc(x, y, r, 0, 7);
    if (kind !== "abbey" && kind !== "mine") ctx.fill();
    ctx.stroke();
    ctx.setLineDash([]);
    if (kind === "city") {
      ctx.beginPath();
      ctx.arc(x, y, r * 0.42, 0, 7);
      ctx.fillStyle = line;
      ctx.fill();
    }
  }
  // Houses round a town's middle: how they stand is made up, always the same way; that they stand there is not.
  function housesOf(town) {
    if (towns.has(town.id)) return towns.get(town.id);
    const chance = (a, b) => (window.Gelaende.hash(Math.round(town.x) + a, Math.round(town.y) + b, 7) >>> 8 & 0xffff) / 0xffff;
    const many = Math.min(HOUSES[town.kind] ?? 0, town.pop ? 30 + town.pop / 5 : HOUSES[town.kind] ?? 0), turn = chance(1, 2) * Math.PI, out = [];
    const reach = Math.sqrt(many) * 15, steps = Math.ceil(reach / 19), cos = Math.cos(turn), sin = Math.sin(turn);
    for (let a = -steps; a <= steps && many; a++) {
      for (let b = -steps; b <= steps; b++) {
        if (a % 3 === 0 || b % 5 === 0) continue; // the streets
        const u = a * 19 + (chance(a * 31, b) - 0.5) * 6, v = b * 17 + (chance(a, b * 37) - 0.5) * 6, far = Math.hypot(u, v) / reach;
        if (chance(a * 7, b * 11) > 1.15 - far * far) continue;
        const x = town.x + u * cos - v * sin, y = town.y + u * sin + v * cos;
        if (Math.hypot(x - town.x, y - town.y) < 14 || !ground.dry(x, y)) continue;
        out.push([x, y, 7 + chance(a + 5, b) * 7, 6 + chance(a, b + 5) * 4, turn + (chance(a + 9, b + 9) - 0.5) * 0.3]);
      }
    }
    towns.set(town.id, out);
    return out;
  }
  function drawHouses(c, list) {
    if (view.mpp > 11) return;
    ctx.fillStyle = c.house;
    ctx.strokeStyle = c.houseLine;
    ctx.lineWidth = 0.8;
    for (const town of list) {
      const x = sx(town.x), y = sy(town.y), reach = 900 / view.mpp;
      if (x < -reach || x > wide + reach || y < -reach || y > tall + reach) continue;
      ctx.beginPath();
      for (const [hx, hy, w, h, turn] of housesOf(town)) {
        const px = sx(hx), py = sy(hy), a = w / 2 / view.mpp, b = h / 2 / view.mpp;
        if (px < -20 || px > wide + 20 || py < -20 || py > tall + 20) continue;
        const cos = Math.cos(turn), sin = -Math.sin(turn);
        ctx.moveTo(px - a * cos + b * sin, py - a * sin - b * cos);
        ctx.lineTo(px + a * cos + b * sin, py + a * sin - b * cos);
        ctx.lineTo(px + a * cos - b * sin, py + a * sin + b * cos);
        ctx.lineTo(px - a * cos - b * sin, py - a * sin + b * cos);
        ctx.closePath();
      }
      ctx.fill();
      if (view.mpp < 3) ctx.stroke();
    }
  }

  // --- the college ---

  const shape = (room) => {
    ctx.beginPath();
    if (room.round) ctx.arc(sx(room.round[0]), sy(room.round[1]), room.round[2] / view.mpp, 0, 7);
    else ctx.rect(sx(room.box[0]), sy(room.box[3]), (room.box[2] - room.box[0]) / view.mpp, (room.box[3] - room.box[1]) / view.mpp);
  };
  const middle = (room) => (room.round ? [room.round[0], room.round[1]] : [(room.box[0] + room.box[2]) / 2, (room.box[1] + room.box[3]) / 2]);
  const inPlan = (room, x, y) => (room.round ? Math.hypot(x - room.round[0], y - room.round[1]) <= room.round[2] : room.box[0] <= x && x <= room.box[2] && room.box[1] <= y && y <= room.box[3]);
  const shownRooms = () => sheet.plan.rooms.filter((room) => !room.id || stand.rooms.has(room.id));
  const castleNear = () => sheet.plan && Math.abs(view.x - CASTLE[0]) < 260 && Math.abs(view.y - CASTLE[1]) < 220;
  function drawCastle(c) {
    if (!sheet.plan || view.mpp > 9) return;
    const x = sx(CASTLE[0]), y = sy(CASTLE[1]), reach = 260 / view.mpp;
    if (x < -reach || x > wide + reach || y < -reach || y > tall + reach) return;
    const rooms = shownRooms();
    const close = view.mpp < PLAN_FROM;
    const wall = Math.max(1.4, 1.1 / view.mpp);
    ctx.lineJoin = "miter";
    for (const room of rooms) { // the whole house from above
      if (!room.at.some((at) => at >= 0) || (close && storey !== 0 && room.open)) continue;
      shape(room);
      ctx.fillStyle = close ? c.shade : room.open ? c.open : c.roof;
      ctx.fill();
      if (close && storey !== 0) {
        ctx.lineWidth = 1;
        ctx.strokeStyle = c.faint;
        ctx.stroke();
      }
    }
    if (!close) return;
    const here = rooms.filter((room) => room.at.includes(storey));
    for (const room of [...here.filter((r) => r.hall), ...here.filter((r) => !r.hall)]) {
      shape(room);
      ctx.fillStyle = room.open ? c.open : room.hall ? c.hall : c.floor;
      ctx.fill();
      ctx.lineWidth = wall;
      ctx.strokeStyle = c.wall;
      ctx.stroke();
    }
    ctx.lineCap = "butt";
    for (const room of here) {
      ctx.strokeStyle = room.hall ? c.hall : room.open ? c.open : c.floor;
      ctx.lineWidth = wall + 1.5;
      ctx.beginPath();
      for (const [dx, dy] of room.doors || []) {
        let ax = 0, ay = 1.7;
        if (room.round) {
          const far = Math.hypot(dx - room.round[0], dy - room.round[1]) || 1;
          [ax, ay] = [(-(dy - room.round[1]) / far) * 1.7, ((dx - room.round[0]) / far) * 1.7];
          const k = room.round[2] / far, ex = room.round[0] + (dx - room.round[0]) * k, ey = room.round[1] + (dy - room.round[1]) * k;
          ctx.moveTo(sx(ex - ax), sy(ey - ay));
          ctx.lineTo(sx(ex + ax), sy(ey + ay));
          continue;
        }
        if (Math.min(Math.abs(dy - room.box[1]), Math.abs(dy - room.box[3])) < 0.6) [ax, ay] = [1.7, 0];
        ctx.moveTo(sx(dx - ax), sy(dy - ay));
        ctx.lineTo(sx(dx + ax), sy(dy + ay));
      }
      ctx.stroke();
      if (view.mpp < 0.55) {
        ctx.strokeStyle = c.soft;
        ctx.lineWidth = Math.max(0.8, 0.18 / view.mpp);
        ctx.beginPath();
        for (const line of room.lines || []) line.forEach(([lx, ly], n) => (n ? ctx.lineTo(sx(lx), sy(ly)) : ctx.moveTo(sx(lx), sy(ly))));
        ctx.stroke();
      }
    }
    for (const room of here) {
      const place = room.id && stand.rooms.get(room.id);
      if (!place) continue;
      const [mx, my] = middle(room), w = (room.round ? room.round[2] * 2 : room.box[2] - room.box[0]) / view.mpp;
      const words = place.name.split(" "), size = Math.min(17, Math.max(11.5, w / 6.5));
      let lines = [place.name];
      if (widthOf(place.name, size) > w * 0.94 && words.length > 1) {
        const cut = words.length > 2 && words[0].length + words[1].length < 11 ? 2 : 1;
        lines = [words.slice(0, cut).join(" "), words.slice(cut).join(" ")];
      }
      const broad = Math.max(...lines.map((line) => widthOf(line, size)));
      if (broad > w * 1.9 && view.mpp > 0.3) continue;
      const mine = place.id === stand.here.id, y0 = sy(my) + (mine ? 13 + size * lines.length * 0.55 : 0); // under the mark of the character
      const box = [sx(mx) - broad / 2, y0 - size * lines.length * 0.6, sx(mx) + broad / 2, y0 + size * lines.length * 0.6];
      if (boxes.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) continue;
      boxes.push(box);
      const colour = mine ? c.me : place.been ? c.been : c.ink;
      lines.forEach((line, n) => write(line, sx(mx), y0 + (n - (lines.length - 1) / 2) * size * 1.1 + size * 0.34, size, { colour, align: "center", halo: room.open ? c.open : c.floor }));
    }
  }

  // --- places and names of the land ---

  function drawPlaces(c) {
    const m = view.mpp, close = sheet.plan && m < PLAN_FROM;
    const me = stand.here;
    if (m < 1e9) { // the character's own mark keeps its room
      const x = sx(me.x), y = sy(me.y);
      boxes.push([x - 9, y - 9, x + 9, y + 9]);
    }
    const marks = [];
    for (const place of stand.places) {
      if (place.room && close) continue; // the plan names it
      if (place.storey !== null && place.id !== "sturmfels" && (!close || (place.storey !== storey))) continue;
      const least = !place.top ? (place.storey !== null ? 0.4 : 1.6) : place.home ? (place.id === "sturmfels" ? 1e9 : 16) : place.far ? TOWNS[place.kind]?.[0] ?? 260 : Math.max(700, TOWNS[place.kind]?.[0] ?? 0);
      if (m > least) continue;
      marks.push({ ...place, name: place.id === "sturmfels" ? sheet.plan?.name || place.name : place.name, rank: place.id === "sturmfels" ? 0 : place.top ? (place.home ? 1 : place.kind === "city" ? 1.4 : 2) : 7, known: true });
    }
    const west = wx(-10), east = wx(wide + 10), north = wy(-10), south = wy(tall + 10);
    for (const site of sheet.sites) {
      if (site.x < west || site.x > east || site.y < south || site.y > north || stand.awake.has(site.id)) continue;
      const least = TOWNS[site.kind]?.[0] ?? 260;
      if (m > (site.seat ? Math.max(least, 1500) : least)) continue;
      marks.push(site);
    }
    marks.sort((a, b) => a.rank - b.rank || b.pop - a.pop);
    const shown = marks.filter((mark) => mark.x >= west && mark.x <= east && mark.y >= south && mark.y <= north).slice(0, 420);
    parts.marks = [];
    for (const mark of shown) {
      const x = sx(mark.x), y = sy(mark.y), r = (TOWNS[mark.kind]?.[1] ?? 3) * (m < 120 ? 1.2 : 1), line = mark.own ? c.mine : mark.been ? c.been : c.ink;
      if (boxes.some((b) => x > b[0] - 1 && x < b[2] + 1 && y > b[1] - 1 && y < b[3] + 1) && mark.id !== me.id && mark.rank > 2) continue;
      if (mark.id !== me.id) {
        sign(mark.kind, x, y, r, line, mark.been ? c.been : c.paper);
        boxes.push([x - r - 1, y - r - 1, x + r + 1, y + r + 1]);
      }
      parts.marks.push({ id: mark.id, x, y, r: r + 9 });
      const size = mark.id === "sturmfels" ? 15 : mark.kind === "city" ? (m > 1100 ? 13 : 14.5) : mark.rank <= 2 ? 13.5 : mark.kind === "town" || mark.kind === "harbour" || mark.seat ? 13 : 12;
      mark.text = { x, y, r: mark.id === me.id ? 8 : r, size, style: { colour: mark.id === me.id ? c.me : line, weight: mark.kind === "city" || mark.known ? 700 : 500, halo: c.halo } };
    }
    const big = m > 1500 ? shown.filter((mark) => mark.seat || mark.known) : shown; // far out the seats alone bear a name first
    if (realms && m > 260 && m < 6000) drawRealmNames(c);
    for (const mark of [...big, ...shown.filter((other) => !big.includes(other))]) if (mark.text) nameBeside(mark.name, mark.text.x, mark.text.y, mark.text.r, mark.text.size, mark.text.style);
    if (m > 90 && m < 2600) {
      for (const { title, x, y, room } of sheet.regionNames) {
        const size = Math.min(17, Math.max(12, (room / m) * 0.2));
        if (room / m > 26) nameOver(title, sx(x), sy(y) + 14, size, { colour: c.soft, italic: true, weight: 500, spacing: 0.6, halo: c.halo });
      }
    }
    if (sheet.home && m > 1.1 && m < 60) {
      const [cx, cy] = sheet.home.centre;
      nameOver(sheet.home.water, sx(cx + 1200), sy(cy - 200), Math.min(24, Math.max(13, 260 / m)), { colour: c.lake || c.water, italic: true, weight: 500, spacing: 1.5, halo: "rgba(255,255,255,0)" });
    }
    // where the character is
    if (!close || me.storey === null || me.storey === storey) {
      const x = sx(me.x), y = sy(me.y);
      ctx.beginPath();
      ctx.arc(x, y, 8.5, 0, 7);
      ctx.fillStyle = c.paper;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(x, y, 5.6, 0, 7);
      ctx.fillStyle = c.me;
      ctx.fill();
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = c.me;
      ctx.beginPath();
      ctx.arc(x, y, 8.5, 0, 7);
      ctx.stroke();
    }
  }
  function drawRealmNames(c) {
    for (const { title, x, y, room, key } of sheet.realmNames) {
      const across = (room * 2) / view.mpp;
      if (across < 46) continue;
      const size = Math.min(24, Math.max(12.5, across / 9)), lines = title.length > 16 && title.includes(" of ") ? [title.slice(0, title.indexOf(" of ") + 3), title.slice(title.indexOf(" of ") + 4)] : [title];
      const colour = hues[key] ? `rgb(${hues[key].map((n) => Math.round(dark() ? 150 + n * 0.41 : n * 0.62)).join(",")})` : c.ink;
      const many = lines.length, sizes = lines.map((_, n) => (many > 1 ? (n ? size * 1.12 : size * 0.82) : size)), broad = Math.max(...lines.map((line, n) => widthOf(line, sizes[n], 700, size * 0.06)));
      const high = size * 1.15 * many;
      for (const shift of [0, 1, -1, 2, -2]) { // the whole name or none of it, a little aside if a town stands there
        const middle_ = sy(y) + shift * size * 0.9, box = [sx(x) - broad / 2 - 3, middle_ - high / 2 - 2, sx(x) + broad / 2 + 3, middle_ + high / 2 + 2];
        if (!free(box)) continue;
        boxes.push(box);
        lines.forEach((line, n) => write(line, sx(x) - widthOf(line, sizes[n], 700, size * 0.06) / 2, middle_ + (n - (many - 1) / 2) * size * 1.15 + size * 0.34, sizes[n], { colour, weight: 700, spacing: size * 0.06, halo: c.halo }));
        break;
      }
    }
  }

  // --- grid, scale ---

  // What the buttons at the lower edge cover: nothing is written there.
  const footing = () => {
    const below = [parts.jumps, parts.storeys].filter((part) => !part.hidden && part.offsetTop > tall / 2);
    const top = Math.min(tall, ...below.map((part) => part.offsetTop));
    return below.some((part) => part.offsetLeft < 230) ? { foot: tall - top + 4, side: wide } : { foot: 0, side: parts.jumps.offsetLeft };
  };
  const far = (metres) => (Math.abs(metres) < 1000 ? `${metres} m` : `${(metres / 1000).toLocaleString("en")} km`);
  const nice = (least) => {
    const ten = 10 ** Math.floor(Math.log10(least));
    return [1, 2, 5, 10].map((n) => n * ten).find((n) => n >= least);
  };
  function edgeText(text, x, y, c) {
    boxes.push([x - 2, y - 11, x + widthOf(text, 11, 500) + 2, y + 4]);
    write(text, x, y, 11, { colour: c.soft, weight: 500, halo: c.halo });
  }
  function drawGrid(c) {
    const grid = nice(view.mpp * 96), { foot, side } = footing();
    ctx.lineWidth = 1;
    ctx.strokeStyle = c.grid;
    ctx.beginPath();
    const xs = [], ys = [];
    for (let x = Math.ceil(wx(0) / grid) * grid; x < wx(wide); x += grid) {
      ctx.moveTo(Math.round(sx(x)) + 0.5, 0);
      ctx.lineTo(Math.round(sx(x)) + 0.5, tall);
      xs.push(x);
    }
    for (let y = Math.ceil(wy(tall) / grid) * grid; y < wy(0); y += grid) {
      ctx.moveTo(0, Math.round(sy(y)) + 0.5);
      ctx.lineTo(wide, Math.round(sy(y)) + 0.5);
      ys.push(y);
    }
    ctx.stroke();
    for (const y of ys) {
      const py = sy(y);
      if (py > 70 && py < tall - 74 - foot) edgeText(y ? `${far(Math.abs(Math.round(y)))} ${y > 0 ? "N" : "S"}` : "0", 5, py - 4, c);
    }
    for (const x of xs) {
      const px = sx(x);
      if (px > 60 && px < Math.min(wide, side) - 70) edgeText(x ? `${far(Math.abs(Math.round(x)))} ${x > 0 ? "E" : "W"}` : "0", px + 4, tall - 48 - foot, c);
    }
    const length = nice(view.mpp * 62), px = length / view.mpp, x0 = 14, y0 = tall - 20 - foot;
    ctx.fillStyle = c.halo;
    ctx.fillRect(x0 - 7, y0 - 19, px + 14 + widthOf(far(length), 12.5) * 0.5, 30);
    for (let n = 0; n < 4; n++) {
      ctx.fillStyle = n % 2 ? c.paper : c.ink;
      ctx.fillRect(x0 + (px / 4) * n, y0, px / 4, 5);
    }
    ctx.strokeStyle = c.ink;
    ctx.strokeRect(x0 + 0.5, y0 + 0.5, px - 1, 5);
    boxes.push([0, y0 - 24, x0 + px + 40, y0 + 14]);
    write("0", x0, y0 - 5, 12, { colour: c.ink, weight: 600, halo: c.halo });
    write(far(length), x0 + px, y0 - 5, 12, { colour: c.ink, weight: 600, align: "center", halo: c.halo });
    if (!parts.storeys.hidden) write(sheet.plan.storeys.find(([number]) => number === storey)[1], x0 + px + 34, y0 + 4, 14, { colour: c.ink, weight: 700, halo: c.halo });
  }

  function frame(now) {
    dirty = false;
    if (!view || !wide || !sheet || !stand) return;
    if (flight) flown(now);
    else if (glide) {
      view.x += glide.x * view.mpp;
      view.y += glide.y * view.mpp;
      glide.x *= 0.92;
      glide.y *= 0.92;
      hold();
      if (Math.hypot(glide.x, glide.y) < 0.4) glide = null;
    }
    const c = shades();
    parts.storeys.hidden = !(sheet.plan && view.mpp < PLAN_FROM && castleNear());
    boxes = [parts.finder, parts.tools, parts.storeys, parts.jumps].filter((part) => !part.hidden).map((part) => [part.offsetLeft - 4, part.offsetTop - 4, part.offsetLeft + part.offsetWidth + 4, part.offsetTop + part.offsetHeight + 4]);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.fillStyle = dark() ? "#1a2a38" : "#8fb2c4";
    ctx.fillRect(0, 0, wide, tall);
    drawRelief();
    drawLines(c);
    drawHouses(c, sheet.built);
    drawCastle(c);
    drawGrid(c);
    drawPlaces(c);
    if (picked) {
      const x = sx(picked.x), y = sy(picked.y);
      ctx.beginPath();
      ctx.arc(x, y, 13, 0, 7);
      ctx.lineWidth = 4.5;
      ctx.strokeStyle = c.halo;
      ctx.stroke();
      ctx.lineWidth = 2;
      ctx.strokeStyle = c.ink;
      ctx.stroke();
    }
    markJumps();
    if (flight || glide) redraw();
  }

  // --- hands ---

  function hands() {
    const down = new Map();
    let moved = 0, pinch = null, last = null, tapped = 0;
    const at = (event) => {
      const box = canvas.getBoundingClientRect();
      return { x: event.clientX - box.left, y: event.clientY - box.top, t: event.timeStamp };
    };
    const held = () => { // how far two fingers are apart, and the point between them
      const [a, b] = [...down.values()];
      return { far: Math.max(8, Math.hypot(a.x - b.x, a.y - b.y)), mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } };
    };
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      down.set(event.pointerId, at(event));
      if (down.size === 1) moved = 0;
      flight = glide = null;
      last = null;
      pinch = down.size === 2 ? held() : null;
    });
    canvas.addEventListener("pointermove", (event) => {
      const now = at(event), before = down.get(event.pointerId);
      if (!before) {
        hover = now;
        showSpot(wx(now.x), wy(now.y));
        return;
      }
      down.set(event.pointerId, now);
      moved += Math.hypot(now.x - before.x, now.y - before.y);
      if (down.size === 1) {
        if (moved < 6) return;
        view.x -= (now.x - before.x) * view.mpp;
        view.y += (now.y - before.y) * view.mpp;
        last = { x: -(now.x - before.x), y: now.y - before.y, t: now.t };
      } else {
        const next = held();
        if (pinch) {
          view.x -= (next.mid.x - pinch.mid.x) * view.mpp;
          view.y += (next.mid.y - pinch.mid.y) * view.mpp;
          zoomAt(next.mid.x, next.mid.y, pinch.far / next.far);
        }
        pinch = next;
      }
      hold();
      showSpot(view.x, view.y);
      redraw();
    });
    const up = (event) => {
      const now = at(event), many = down.size;
      if (!down.delete(event.pointerId)) return;
      pinch = null;
      if (event.type === "pointercancel" || many > 1) {
        moved = 99;
        return;
      }
      if (moved < 6) {
        if (now.t - tapped < 320) {
          tapped = 0;
          clearTimeout(up.wait);
          const x = wx(now.x), y = wy(now.y);
          fly(x + (view.x - x) / 3, y + (view.y - y) / 3, view.mpp / 3);
        } else {
          tapped = now.t;
          clearTimeout(up.wait);
          up.wait = setTimeout(() => tap(now.x, now.y), 330);
        }
      } else if (last && now.t - last.t < 40 && !calm.matches && Math.hypot(last.x, last.y) > 2) {
        glide = { x: last.x, y: last.y };
        redraw();
      }
    };
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      flight = glide = null;
      const { x, y } = at(event);
      zoomAt(x, y, Math.exp(Math.max(-90, Math.min(90, event.deltaY * (event.deltaMode ? 18 : 1))) * (event.ctrlKey ? 0.009 : 0.0032)));
    }, { passive: false });
    canvas.addEventListener("keydown", (event) => {
      const move = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[event.key];
      if (move) fly(view.x + (move[0] * wide * view.mpp) / 4, view.y + (move[1] * tall * view.mpp) / 4, view.mpp);
      else if (event.key === "+" || event.key === "=") fly(view.x, view.y, view.mpp / 2);
      else if (event.key === "-") fly(view.x, view.y, view.mpp * 2);
      else if (event.key === "Enter" || event.key === " ") tap(wide / 2, tall / 2);
      else return;
      event.preventDefault();
    });
  }
  function showSpot(x, y) {
    const small = Math.max(Math.abs(x), Math.abs(y)) < 10000;
    const part = (n, plus, minus) => `${small ? `${Math.abs(Math.round(n))} m` : `${(Math.abs(n) / 1000).toFixed(1)} km`} ${n >= 0 ? plus : minus}`;
    parts.spot.textContent = `${part(x, "E", "W")}, ${part(y, "N", "S")}`;
  }

  // --- the card ---

  function tap(px, py) {
    const mark = (parts.marks || []).filter((m) => Math.hypot(m.x - px, m.y - py) < m.r + 4).sort((a, b) => Math.hypot(a.x - px, a.y - py) - Math.hypot(b.x - px, b.y - py))[0];
    const x = Math.round(wx(px)), y = Math.round(wy(py));
    let id = mark?.id;
    const inside = sheet.plan && view.mpp < PLAN_FROM;
    if (!id && inside) id = shownRooms().find((room) => room.id && room.at.includes(storey) && inPlan(room, x, y))?.id;
    if (!id && Math.hypot(sx(stand.here.x) - px, sy(stand.here.y) - py) < 16) id = stand.here.id;
    ask({ x, y, id });
  }
  async function ask({ x, y, id = null }) {
    const mine = ++asked;
    setting = false;
    picked = { x, y, id };
    redraw();
    try {
      const query = new URLSearchParams({ x, y, ...(id ? { ort: id } : {}), ...(view.mpp < PLAN_FROM && castleNear() ? { ebene: storey } : {}) });
      const response = await fetch(`${slot.dataset.punkt}?${query}`, { credentials: "same-origin", headers: { Accept: "application/json" } });
      const answer = await response.json().catch(() => ({}));
      if (mine !== asked) return;
      if (!response.ok || !answer.title) throw new Error(answer.fehler || "That did not work. Try again.");
      picked = { x: answer.x, y: answer.y, id: answer.id };
      card(answer);
    } catch (error) {
      if (mine !== asked) return;
      picked = null;
      parts.card.replaceChildren(closer(), make("p", {}, error.message || "The map gives no answer. Try again."));
      parts.card.hidden = false;
    }
    redraw();
  }
  const closer = () => make("button", { type: "button", class: "atlas-zu", "aria-label": "Close", onclick: () => {
    parts.card.hidden = true;
    picked = null;
    asked++;
    redraw();
    canvas.focus({ preventScroll: true });
  } }, drawn("M6 6l12 12M18 6L6 18"));
  function card(answer) {
    const rows = make("dl", {}, ...answer.lines.flatMap(([name, value]) => [make("dt", {}, name), make("dd", {}, value)]));
    const near = answer.near?.length ? make("ul", { class: "atlas-nah" }, ...answer.near.map((place) => make("li", {}, `${place.text} of `,
      make("button", { type: "button", class: "atlas-name", onclick: () => goTo(place.id) }, place.name)))) : null;
    const words = answer.go || answer.words;
    const buttons = make("p", { class: "atlas-tun" },
      words && !answer.here ? make("button", { type: "button", "data-eingabe": words, onclick: () => full(false) }, answer.id ? "Go there" : "Set out for it") : null,
      !answer.id && !answer.water && !answer.inside ? make("button", { type: "button", class: "leise", onclick: () => settle(answer) }, "Set a place here") : null,
      answer.own ? make("button", { type: "button", class: "gefahr", onclick: (event) => remove(answer, event.currentTarget) }, "Take it off the map") : null);
    parts.card.replaceChildren(closer(), make("h3", {}, answer.title), ...(answer.here ? [make("p", { class: "atlas-hier" }, "You are here.")] : []),
      ...(answer.about ? [make("p", {}, answer.about)] : []),
      ...(answer.ways?.length ? [make("p", { class: "atlas-weg" }, `${answer.from}: `, ...answer.ways.flatMap(([how, long], n) => [n ? ", " : "", `${how} `, make("b", {}, long)]), answer.crow ? ` (${answer.crow} as the crow flies).` : ".")]
        : answer.crow ? [make("p", { class: "atlas-weg" }, `${answer.crow} from where you are, as the crow flies.`)] : []),
      buttons, rows, ...(near ? [near] : []));
    parts.card.hidden = false;
    parts.card.scrollTop = 0;
    const box = parts.card, x = sx(answer.x), y = sy(answer.y); // the point asked about stays in sight beside its card
    if (!flight && x > box.offsetLeft - 16 && x < box.offsetLeft + box.offsetWidth + 16 && y > box.offsetTop - 20) {
      if (box.offsetWidth > wide * 0.7) fly(view.x, view.y - (y - Math.max(90, box.offsetTop * 0.62)) * view.mpp, view.mpp);
      else fly(view.x - (box.offsetLeft + box.offsetWidth + 70 - x) * view.mpp, view.y, view.mpp);
    }
  }
  function settle(answer) {
    const kinds = Object.entries(JSON.parse(slot.dataset.arten));
    const note = make("p", { class: "atlas-fehler", role: "alert" });
    const form = make("form", { class: "atlas-setzen", onsubmit: async (event) => {
      event.preventDefault();
      const body = new URLSearchParams(new FormData(form));
      body.set("x", answer.x);
      body.set("y", answer.y);
      try {
        const reply = await send("", body);
        parts.card.hidden = true;
        ask({ x: answer.x, y: answer.y, id: reply.id });
      } catch (error) {
        note.textContent = error.message;
      }
    } },
      make("label", {}, "Name", make("input", { name: "name", maxlength: 40, required: true, autocomplete: "off" })),
      make("label", {}, "Kind", make("select", { name: "art" }, ...kinds.map(([key, title]) => make("option", { value: key }, title)))),
      make("label", {}, "What is it like? (may stay empty)", make("textarea", { name: "text", rows: 3, maxlength: 300 })), note,
      make("p", { class: "atlas-tun" }, make("button", {}, "Set the place"), make("button", { type: "button", class: "leise", onclick: () => card(answer) }, "Cancel")));
    parts.card.replaceChildren(closer(), make("h3", {}, "A place of your own"), make("p", {}, `At ${answer.lines[0][1]}. It is there in every game, and the story learns of it once somebody names it or comes near.`), form);
    form.querySelector("input").focus({ preventScroll: true });
  }
  async function remove(answer, button) {
    if (!button.dataset.sicher) {
      button.dataset.sicher = "1";
      button.textContent = "Really take it off";
      return;
    }
    try {
      await send("/weg", new URLSearchParams({ ort: answer.id }));
      parts.card.hidden = true;
      picked = null;
      redraw();
    } catch (error) {
      button.insertAdjacentText("afterend", ` ${error.message}`);
    }
  }
  async function send(end, body) {
    const response = await fetch(`${slot.dataset.ort}${end}`, { method: "POST", body, credentials: "same-origin", headers: { Accept: "application/json" } });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(answer.fehler || "That did not work. Try again.");
    take(answer.stand);
    return answer;
  }
  function goTo(id) {
    const place = stand.places.find((p) => p.id === id) || sheet.sites.find((s) => s.id === id);
    if (!place) return;
    const home = place.storey !== null && place.storey !== undefined;
    fly(place.x, place.y, home ? 0.4 : place.home ? 4 : place.kind === "city" || place.kind === "town" ? 60 : 30, home ? place.storey : null);
    ask({ x: place.x, y: place.y, id });
  }

  // --- the frame around it ---

  function setStorey(number) {
    storey = number;
    for (const button of parts.storeys.children) button.setAttribute("aria-pressed", String(Number(button.dataset.ebene) === number));
    redraw();
  }
  function markJumps() {
    const across = Math.min(wide, tall * 1.2) * view.mpp;
    const now = across < 900 && castleNear() ? "castle" : across < 16000 && Math.hypot(view.x, view.y) < 9000 ? "lake" : across < 600000 ? "about" : "all";
    if (parts.jumps.dataset.jetzt === now) return;
    parts.jumps.dataset.jetzt = now;
    for (const button of parts.jumps.children) button.setAttribute("aria-pressed", String(button.dataset.sprung === now));
  }
  function jump(where) {
    const across = Math.min(wide, tall * 1.2);
    if (where === "castle") fly(CASTLE[0] - 2, CASTLE[1] - 2, HOME_WIDE / across, stand.here.storey ?? 0);
    else if (where === "lake") fly(700, 100, LAKE_WIDE / across);
    else if (where === "about") fly(stand.here.x, stand.here.y, ABOUT_WIDE / across);
    else fly(sheet.west + (sheet.cols * sheet.size) / 2, sheet.south + (sheet.rows * sheet.size) / 2, 1e9);
  }
  function findMe() {
    const across = Math.min(wide, tall * 1.2), { x, y, storey: up } = stand.here;
    fly(x, y, up !== null ? HOME_WIDE / across : Math.hypot(x, y) < 6000 ? 2600 / across : ABOUT_WIDE / 2 / across, up);
  }
  function full(on) {
    if (on === root.classList.contains("atlas-voll")) return;
    root.classList.toggle("atlas-voll", on);
    document.documentElement.classList.toggle("atlas-offen", on);
    if (on) document.body.append(root);
    else slot.append(root);
    parts.full.setAttribute("aria-pressed", String(on));
    parts.full.setAttribute("aria-label", on ? "Smaller" : "Fill the screen");
    measure();
  }
  function search() {
    const text = parts.find.value.trim().toLocaleLowerCase("en"), found = [];
    if (text.length > 1) {
      const all = [...stand.places.filter((p) => p.name), ...sheet.sites.filter((s) => !stand.awake.has(s.id))];
      for (const place of all) {
        const n = place.name.toLocaleLowerCase("en").indexOf(text);
        if (n >= 0) found.push([n === 0 ? 0 : place.name.toLocaleLowerCase("en")[n - 1] === " " ? 1 : 2, place.rank ?? 1, place]);
      }
      found.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    }
    parts.found.replaceChildren(...found.slice(0, 7).map(([, , place]) => make("li", {}, make("button", { type: "button", onclick: () => {
      parts.find.value = "";
      parts.found.replaceChildren();
      goTo(place.id);
    } }, place.name, make("small", {}, place.kind || "")))));
    if (text.length > 1 && !found.length) parts.found.replaceChildren(make("li", { class: "atlas-nichts" }, "No place of that name on the map."));
  }
  function build() {
    canvas = make("canvas", { tabindex: 0, role: "application", "aria-label": "Map of Valar. Arrow keys move it, plus and minus zoom, Enter says what lies in the middle." });
    ctx = canvas.getContext("2d", { alpha: false });
    parts.find = make("input", { type: "search", placeholder: "Find a place", "aria-label": "Find a place", autocomplete: "off", oninput: search });
    parts.found = make("ul", { class: "atlas-treffer" });
    const finder = parts.finder = make("form", { class: "atlas-suche", role: "search", onsubmit: (event) => {
      event.preventDefault();
      parts.found.querySelector("button")?.click();
    } }, parts.find, parts.found);
    const button = (title, icon, does) => make("button", { type: "button", "aria-label": title, title, onclick: does }, icon);
    parts.full = button("Fill the screen", drawn("M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"), () => full(!root.classList.contains("atlas-voll")));
    parts.realms = button("Realms and borders", drawn("M5 21V4M5 5c5-3 8 3 14 0v9c-6 3-9-3-14 0"), () => {
      realms = !realms;
      parts.realms.setAttribute("aria-pressed", String(realms));
      redraw();
    });
    parts.realms.setAttribute("aria-pressed", "true");
    parts.land = button("Painted landscape", drawn("M2.500 19L9 7l4.500 8M11 19l5-7.500L21.500 19zM17.500 4.500a1.800 1.800 0 100 3.600 1.800 1.800 0 000-3.600z"), () => {
      land = !land;
      kept(land ? "an" : "aus");
      parts.land.setAttribute("aria-pressed", String(land));
      redraw();
    });
    parts.land.setAttribute("aria-pressed", String(land));
    const tools = parts.tools = make("div", { class: "atlas-knoepfe" }, button("Closer", drawn("M12 5v14M5 12h14"), () => fly(view.x, view.y, view.mpp / 2.2)), button("Farther", drawn("M5 12h14"), () => fly(view.x, view.y, view.mpp * 2.2)),
      button("Where I am", drawn("M12 2.500v4M12 17.500v4M2.500 12h4M17.500 12h4M12 7a5 5 0 100 10 5 5 0 000-10z"), findMe), parts.land, parts.realms, parts.full);
    parts.storeys = make("div", { class: "atlas-ebenen", role: "group", "aria-label": "Storey", hidden: true });
    parts.jumps = make("div", { class: "atlas-sprung", role: "group", "aria-label": "How much of Valar" },
      ...[["all", "Valar"], ["about", "Round about"], ["lake", "Storm Lake"], ["castle", "College"]].map(([key, title]) => make("button", { type: "button", "data-sprung": key, onclick: () => jump(key) }, title)));
    parts.spot = make("output", { class: "atlas-ort", "aria-live": "off" });
    parts.card = make("section", { class: "atlas-zettel", hidden: true, "aria-label": "What lies here" });
    root = make("div", { class: "atlas-kern" }, canvas, finder, tools, parts.storeys, parts.spot, parts.jumps, parts.card);
    root.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && root.classList.contains("atlas-voll")) {
        event.stopPropagation();
        full(false);
      }
    });
    new ResizeObserver(measure).observe(root);
    new MutationObserver(redraw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-licht"] });
    hands();
  }
  function measure() {
    const box = root.getBoundingClientRect(), before = wide;
    if (!box.width || !box.height) return;
    scale = Math.min(2, window.devicePixelRatio || 1); // more is not seen, but slows a phone
    if (box.width === wide && box.height === tall && canvas.width === Math.round(box.width * scale)) return;
    wide = box.width;
    tall = box.height;
    canvas.width = Math.round(wide * scale);
    canvas.height = Math.round(tall * scale);
    if (!before && sheet && stand) {
      view = null;
      open();
    }
    if (view) {
      hold();
      dirty = false;
      frame(performance.now());
    }
  }
  function open() { // first sight: where the character is, near enough to know the place
    const { x, y, storey: up } = stand.here, across = Math.min(wide, tall * 1.2);
    view = { x: up !== null ? CASTLE[0] - 2 : x, y: up !== null ? CASTLE[1] - 2 : y, mpp: (up !== null ? HOME_WIDE : Math.hypot(x, y) < 6000 ? LAKE_WIDE * 0.7 : ABOUT_WIDE) / across };
    setStorey(up ?? 0);
    showSpot(view.x, view.y);
    hold();
  }
  function take(next) {
    const moved = stand && stand.here.id !== next.here.id;
    stand = next;
    stand.awake = new Set(stand.places.map((place) => place.id));
    stand.rooms = new Map(stand.places.filter((place) => place.room).map((place) => [place.id, place]));
    stand.byKind = {};
    for (const [kind, line] of stand.ways) (stand.byKind[kind] ||= []).push(smooth(line, ROUND));
    if (sheet) sheet.built = [...sheet.sites.filter((site) => HOUSES[site.kind]), ...stand.places.filter((place) => place.top && !place.id.startsWith("site-") && HOUSES[place.kind])];
    if (moved && wide && view) findMe();
    redraw();
  }
  async function load() {
    const response = await fetch(slot.dataset.welt, { credentials: "same-origin" });
    if (!response.ok) throw new Error("The map could not be fetched. Reload the page.");
    const data = await response.json();
    const RANK = { city: 3, town: 4, harbour: 4, pass: 4, castle: 5, abbey: 5, oasis: 5, village: 6, mine: 6, ruin: 6, tower: 6, inn: 7, camp: 7 };
    ground = new window.Gelaende.Ground(data);
    data.sites = data.sites.map(([id, name, kind, x, y, pop, seat]) => ({ id, name, kind, x, y, pop, seat, rank: seat ? Math.min(3, RANK[kind]) : RANK[kind] ?? 6 }));
    data.byKind = {};
    for (const [kind, line] of data.ways) (data.byKind[kind] ||= []).push(smooth(line, ROUND));
    data.rivers = data.rivers.map(([size, line]) => ({ size: Math.min(8, size), ...smooth(line) }));
    const named = (rows) => rows.map(([key, x, y, room]) => ({ key, title: data.titles[key] || key, x, y, room })).sort((a, b) => b.room - a.room);
    data.realmNames = named(data.labels.realm);
    data.regionNames = named(data.labels.region);
    hues = {};
    data.labels.realm.forEach(([key], n) => { // far apart on the wheel, so that neighbours differ
      const h = ((n * 0.618 + 0.02) % 1) * 6, s = 0.62, l = 0.44, k = (1 - Math.abs(2 * l - 1)) * s, q = k * (1 - Math.abs((h % 2) - 1)), m = l - k / 2;
      const rgb = [[k, q, 0], [q, k, 0], [0, k, q], [0, q, k], [q, 0, k], [k, 0, q]][Math.floor(h)];
      hues[key] = rgb.map((v) => Math.round((v + m) * 255));
    });
    sheet = data;
    if (data.plan) {
      const used = new Set(data.plan.rooms.flatMap((room) => (room.id ? [room.at[0]] : [])));
      parts.storeys.replaceChildren(...data.plan.storeys.filter(([number]) => used.has(number)).reverse().map(([number, title]) => make("button", { type: "button", "data-ebene": number, "aria-label": title, title,
        onclick: () => setStorey(number) }, number > 0 ? `+${number}` : number < 0 ? `−${-number}` : "0")));
    }
    startWorkers();
    document.fonts?.load('600 14px "Source Sans"').then(redraw);
  }
  // Called after every turn: the panel is new, the map moves into it as it was.
  async function mount() {
    const place = document.querySelector("[data-atlas]");
    if (!place || (place === slot && root)) return;
    slot = place;
    if (!root) build();
    if (!root.classList.contains("atlas-voll")) slot.append(root);
    take(JSON.parse(slot.dataset.stand));
    if (!sheet) {
      try {
        await load();
        take(stand);
      } catch (error) {
        slot.replaceChildren(make("p", { class: "klein" }, error.message));
        root = null;
        return;
      }
    }
    if (!view && wide) open();
    measure();
    redraw();
  }
  window.Karte = { mount, full, get view() { return view; }, get quiet() { return !flight && !waiting.size && !dirty; }, fly, setStorey, goTo };
})();
