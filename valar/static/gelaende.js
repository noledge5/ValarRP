// The ground of Valar at any point (decision 384): the same reckoning as valar/ground.py, and the painting of the relief
// from it. Whoever changes one changes the other; tests/academy/test_atlas.py holds the two together. Runs in the page, in
// a worker of its own (so that moving the map stays smooth while hills are painted) and in Node for the test.
"use strict";
(() => {
  const WARP = [[16500, 3400], [6100, 1600], [2300, 580], [760, 160]];
  const HOME_WARP = [[660, 78], [240, 30], [90, 11]];
  const ROCK_WARP = [[44, 9], [17, 3.5], [7, 1.4]];
  const WAVES = [26000, 12500, 6100, 2950, 1430, 690, 335, 160, 78];
  const HOME_WAVES = [620, 270, 118, 52];
  const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
  const STILL = [900, 4300];
  const PIN = 5200;
  const D = 0.7071067811865476;
  const DX = [1, D, 0, -D, -1, -D, 0, D];
  const DY = [0, D, 1, D, 0, -D, -1, -D];
  const floor = Math.floor;

  function hash(ix, iy, seed) {
    let h = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041)) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return (h ^ (h >>> 16)) >>> 0;
  }
  function corner(ix, iy, seed, fx, fy) {
    const n = hash(ix, iy, seed) & 7;
    return DX[n] * fx + DY[n] * fy;
  }
  function noise(px, py, wave, seed) {
    const x = px / wave, y = py / wave, ix = floor(x), iy = floor(y), fx = x - ix, fy = y - iy;
    const u = fx * fx * fx * (fx * (fx * 6 - 15) + 10), v = fy * fy * fy * (fy * (fy * 6 - 15) + 10);
    const a = corner(ix, iy, seed, fx, fy), b = corner(ix + 1, iy, seed, fx - 1, fy);
    const c = corner(ix, iy + 1, seed, fx, fy - 1), d = corner(ix + 1, iy + 1, seed, fx - 1, fy - 1);
    const low = a + (b - a) * u;
    return (low + (c + (d - c) * u - low) * v) * 1.5;
  }
  function step(low, high, value) {
    const t = Math.min(1, Math.max(0, (value - low) / (high - low)));
    return t * t * (3 - 2 * t);
  }
  function inside(line, x, y) {
    let best = Infinity, odd = false, [ax, ay] = line[line.length - 1];
    for (const [bx, by] of line) {
      const ex = bx - ax, ey = by - ay, px = x - ax, py = y - ay;
      const t = Math.min(1, Math.max(0, (px * ex + py * ey) / (ex * ex + ey * ey)));
      const qx = px - ex * t, qy = py - ey * t;
      best = Math.min(best, qx * qx + qy * qy);
      if ((ay > y) !== (by > y) && x < ax + ((y - ay) * ex) / ey) odd = !odd;
      ax = bx;
      ay = by;
    }
    return odd ? Math.sqrt(best) : -Math.sqrt(best);
  }

  class Ground {
    constructor(sheet) {
      Object.assign(this, { size: sheet.size, west: sheet.west, south: sheet.south, cols: sheet.cols, rows: sheet.rows, home: sheet.home, names: sheet.names });
      const many = this.cols * this.rows;
      const spread = (rows) => rows.map((row) => row.replace(/(\d+)(\D)/g, (_, n, letter) => letter.repeat(+n))).join("");
      this.land = spread(sheet.land);
      this.region = spread(sheet.region);
      this.realm = spread(sheet.realm);
      this.high = new Float64Array(many);
      const high = spread(sheet.high);
      for (let i = 0; i < many; i++) this.high[i] = LETTERS.indexOf(high[i]);
      this.wet = new Uint8Array(many);
      for (let i = 0; i < many; i++) this.wet[i] = this.land[i] === "." || this.land[i] === "~" ? 1 : 0;
      const about = (points, far) => { // which points lie so near a cell
        const found = new Map();
        for (const point of points) {
          const [x, y] = point;
          for (let col = floor((x - far - this.west) / this.size); col <= floor((x + far - this.west) / this.size); col++) {
            for (let row = floor((y - far - this.south) / this.size); row <= floor((y + far - this.south) / this.size); row++) {
              const cell = row * this.cols + col;
              if (!found.has(cell)) found.set(cell, []);
              found.get(cell).push(point);
            }
          }
        }
        return found;
      };
      this.near = about(sheet.pins, PIN);
      this.calm = about(sheet.still, STILL[1]); // [x, y, metres cleared of trees]
      this.p = { x: 0, y: 0 };
      this.b = { x: 0, y: 0 };
      this.c = { i: [0, 0, 0, 0], w: [0, 0, 0, 0] };
    }
    cell(col, row) {
      return Math.min(this.rows - 1, Math.max(0, row)) * this.cols + Math.min(this.cols - 1, Math.max(0, col));
    }
    number(x, y) {
      return floor((y - this.south) / this.size) * this.cols + floor((x - this.west) / this.size);
    }
    warp(x, y, least = 0) {
      let wx = 0, wy = 0, loose = 1;
      for (const [sx, sy] of this.calm.get(this.number(x, y)) || []) loose = Math.min(loose, step(STILL[0], STILL[1], Math.sqrt((x - sx) ** 2 + (y - sy) ** 2)));
      if (loose > 0) for (let n = 0; n < WARP.length; n++) {
        if (WARP[n][0] < least) break;
        wx += noise(x, y, WARP[n][0], 11 + n) * WARP[n][1];
        wy += noise(x, y, WARP[n][0], 31 + n) * WARP[n][1];
      }
      this.p.x = x + wx * loose;
      this.p.y = y + wy * loose;
    }
    corners(x, y) {
      const u = (x - this.west) / this.size - 0.5, v = (y - this.south) / this.size - 0.5, col = floor(u), row = floor(v), fu = u - col, fv = v - row;
      const { i, w } = this.c;
      i[0] = this.cell(col, row); i[1] = this.cell(col + 1, row); i[2] = this.cell(col, row + 1); i[3] = this.cell(col + 1, row + 1);
      w[0] = (1 - fu) * (1 - fv); w[1] = fu * (1 - fv); w[2] = (1 - fu) * fv; w[3] = fu * fv;
    }
    share(x, y) { // after corners()
      const { i, w } = this.c;
      let dry = 0;
      for (let n = 0; n < 4; n++) if (!this.wet[i[n]]) dry += w[n];
      const pins = this.near.get(this.number(x, y));
      let more = 0;
      if (pins) {
        for (const [px, py, strength] of pins) {
          const near = 1 - ((x - px) ** 2 + (y - py) ** 2) / (PIN * PIN);
          if (near > 0) more = Math.max(more, strength * near * near);
        }
      }
      return dry + more;
    }
    height(x, y) {
      const uu = (x - this.west) / this.size - 0.5, vv = (y - this.south) / this.size - 0.5, col = floor(uu), row = floor(vv), u = uu - col, v = vv - row;
      const u2 = u * u, u3 = u2 * u, v2 = v * v, v3 = v2 * v;
      const a0 = (1 - u) ** 3 / 6, a1 = (3 * u3 - 6 * u2 + 4) / 6, a2 = (-3 * u3 + 3 * u2 + 3 * u + 1) / 6, a3 = u3 / 6;
      const b = [(1 - v) ** 3 / 6, (3 * v3 - 6 * v2 + 4) / 6, (-3 * v3 + 3 * v2 + 3 * v + 1) / 6, v3 / 6];
      let total = 0;
      for (let n = 0; n < 4; n++) {
        const r = row - 1 + n;
        total += b[n] * (a0 * this.high[this.cell(col - 1, r)] + a1 * this.high[this.cell(col, r)] + a2 * this.high[this.cell(col + 1, r)] + a3 * this.high[this.cell(col + 2, r)]);
      }
      return 100 * total;
    }
    atHome(x, y) {
      if (!this.home) return 0;
      const [cx, cy] = this.home.centre, [near, end] = this.home.reach, far = Math.sqrt((x - cx) ** 2 + (y - cy) ** 2);
      return far >= end ? 0 : 1 - step(near, end, far);
    }
    bent(x, y) { // where to look a point up among the written lines, so that they wind
      let loose = 1;
      for (const [sx, sy, wide] of this.home.still) loose = Math.min(loose, step(wide, wide + 240, Math.sqrt((x - sx) ** 2 + (y - sy) ** 2)));
      if (loose > 0) {
        for (let n = 0; n < HOME_WARP.length; n++) {
          const bx = noise(x, y, HOME_WARP[n][0], 111 + n), by = noise(x, y, HOME_WARP[n][0], 121 + n);
          x += bx * HOME_WARP[n][1] * loose;
          y += by * HOME_WARP[n][1] * loose;
        }
      }
      this.b.x = x;
      this.b.y = y;
    }
    homeHeight(x, y, shore, least = 0) {
      const { level, hills, rock } = this.home;
      if (shore <= 0) return level;
      let h = level + 1.5 + 64 * (1 - Math.exp(-shore / 900));
      for (const [hx, hy, high, wide] of hills) h += high * Math.exp(-((x - hx) ** 2 + (y - hy) ** 2) / (wide * wide)) * step(0, 160, shore);
      const rough = step(20, 420, shore);
      for (let n = 0; n < HOME_WAVES.length; n++) if (HOME_WAVES[n] >= least) h += noise(x, y, HOME_WAVES[n], 71 + n) * rough * HOME_WAVES[n] * 0.022;
      const [cx, cy] = rock.edge[0];
      if (Math.abs(x - cx) > 420 || Math.abs(y - cy) > 420) return h;
      let edge = inside(rock.edge, x, y);
      if (edge > -40 && edge < 14) for (let n = 0; n < ROCK_WARP.length; n++) edge += noise(x, y, ROCK_WARP[n][0], 131 + n) * ROCK_WARP[n][1];
      return h + (level + rock.top - h) * (step(-17, -7, edge) * 0.62 + step(-6, 2, edge) * 0.38);
    }
    hills(x, y, wide, least = 0) {
      const steep = step(600, 1500, wide), swing = 14 + wide * 0.17;
      let total = 0, share = 1;
      for (let n = 0; n < WAVES.length; n++) {
        if (WAVES[n] < least) break;
        const at = noise(x, y, WAVES[n], 51 + n);
        total += share * (at * (1 - steep) + (0.55 - Math.abs(at) * 1.7) * steep);
        share *= 0.52;
      }
      return total * swing * (1 + steep * 0.9);
    }
    // The land the college lies in: the last of the written lands that holds the point, else moor.
    homeLand() { // after bent()
      let letter = "h";
      for (const [name, line] of this.home.lands) if (inside(line, this.b.x, this.b.y) > 0) letter = name;
      return letter;
    }
    at(x, y) {
      if (!(this.west <= x && x < this.west + this.cols * this.size && this.south <= y && y < this.south + this.rows * this.size)) return null;
      this.warp(x, y);
      const qx = this.p.x, qy = this.p.y;
      this.corners(qx, qy);
      const { i, w } = this.c, order = [0, 1, 2, 3].sort((a, b) => w[b] - w[a] || a - b);
      const atHome = this.atHome(x, y);
      if (atHome > 0) this.bent(x, y);
      const shore = atHome > 0 ? -inside(this.home.lake, this.b.x, this.b.y) : Infinity;
      const saved = this.share(x, y);
      const wet = atHome > 0.5 ? shore < 0 : saved < 0.5;
      const cell = i[order.find((n) => this.wet[i[n]] === (wet ? 1 : 0)) ?? order[0]];
      const over = (name) => this.names[name][this[name][i[order.find((n) => this[name][i[n]] in this.names[name]) ?? 0]]] || "";
      const region = over("region"), realm = over("realm");
      if (wet) {
        const water = atHome > 0.5 ? "home" : this.land[cell] === "~" ? "lake" : "sea";
        return { water, height: water === "home" ? this.home.level : water === "sea" ? 0 : Math.round(this.height(qx, qy)), land: "", region, realm };
      }
      const wide = this.height(qx, qy);
      let height = atHome < 1 ? Math.max(1, (wide + this.hills(x, y, wide)) * step(0.5, 0.9, saved) + 2) : 0;
      let letter = this.land[cell];
      if (atHome > 0) {
        height += (this.homeHeight(x, y, shore) - height) * atHome;
        if (atHome > 0.5) letter = this.homeLand();
      }
      return { water: "", height: Math.round(height), land: this.names.land[letter] || "", region, realm };
    }
    dry(x, y) {
      const at = this.at(x, y);
      return at !== null && !at.water;
    }
  }

  // --- the relief ---

  const LIGHT = {
    m: [186, 178, 168], h: [189, 178, 164], c: [214, 216, 208], n: [136, 158, 132], b: [160, 163, 132], f: [146, 170, 124], F: [222, 212, 163],
    g: [206, 206, 150], t: [203, 187, 142], d: [236, 217, 174], G: [174, 194, 186], r: [104, 148, 108], e: [166, 191, 142], s: [217, 208, 178], l: [180, 197, 164],
    shallow: [176, 203, 213], deep: [116, 158, 183], shore: [58, 84, 104], ink: [70, 56, 44], snow: [250, 251, 252], crown: 0.8,
  };
  const DARK = {
    m: [84, 82, 82], h: [77, 71, 70], c: [98, 104, 108], n: [48, 66, 58], b: [64, 69, 56], f: [54, 74, 54], F: [92, 88, 64],
    g: [82, 86, 62], t: [84, 76, 58], d: [108, 96, 74], G: [66, 84, 82], r: [36, 66, 50], e: [62, 80, 60], s: [90, 86, 74], l: [68, 82, 70],
    shallow: [38, 60, 78], deep: [20, 34, 50], shore: [138, 164, 182], ink: [205, 196, 180], snow: [168, 176, 186], crown: 0.72,
  };

  // Paints a square of the map: `x`, `y` its north-west corner in metres, `mpp` metres to a pixel, `size` pixels a side;
  // `realms`: with the borders, each side in the colour of its realm (`hues`), as in old atlases.
  const RIM = 5;
  function paint(ground, { x: x0, y: y0, mpp, size, dark, realms, hues }) {
    const colours = dark ? DARK : LIGHT, wide = size + 2 * RIM, least = mpp * 2, bordered = realms && mpp > 45;
    const high = new Float32Array(wide * wide), out = new Uint8ClampedArray(size * size * 4);
    const share = new Float32Array(wide * wide), red = new Float32Array(wide * wide), green = new Float32Array(wide * wide), blue = new Float32Array(wide * wide);
    const wooded = new Uint8Array(wide * wide), rules = new Uint8Array(wide * wide);
    const homeNear = ground.home && Math.hypot(Math.max(x0 - ground.home.centre[0], ground.home.centre[0] - x0 - size * mpp, 0), Math.max(ground.home.centre[1] - y0, y0 - size * mpp - ground.home.centre[1], 0)) < ground.home.reach[1];
    const { i: ci, w: cw } = ground.c;
    for (let r = 0; r < wide; r++) {
      const y = y0 - (r - RIM + 0.5) * mpp;
      for (let c = 0; c < wide; c++) {
        const x = x0 + (c - RIM + 0.5) * mpp, n = r * wide + c;
        const home = homeNear ? ground.atHome(x, y) : 0;
        let h = 0, s = 1, letter = "";
        let cr = 0, cg = 0, cb = 0;
        if (home < 1 || bordered) {
          ground.warp(x, y, least);
          const qx = ground.p.x, qy = ground.p.y;
          ground.corners(qx, qy);
          s = ground.share(x, y);
          const wideHeight = ground.height(qx, qy);
          if (bordered) {
            let much = 0;
            for (let k = 0; k < 4; k++) if (cw[k] > much && ground.realm[ci[k]] !== ".") { much = cw[k]; rules[n] = ground.realm.charCodeAt(ci[k]); }
          }
          if (s >= 0.5) {
            h = Math.max(1, (wideHeight + ground.hills(x, y, wideHeight, least)) * step(0.5, 0.9, s) + 2);
            let sum = 0, best = 0;
            for (let k = 0; k < 4; k++) {
              if (ground.wet[ci[k]]) continue;
              const weight = cw[k] ** 4 + 1e-9, colour = colours[ground.land[ci[k]]];
              cr += colour[0] * weight; cg += colour[1] * weight; cb += colour[2] * weight;
              sum += weight;
              if (cw[k] > best) { best = cw[k]; letter = ground.land[ci[k]]; }
            }
            if (sum) { cr /= sum; cg /= sum; cb /= sum; } else { letter = "s"; [cr, cg, cb] = colours.s; }
          } else h = ground.land[ci[cw.indexOf(Math.max(...cw))]] === "~" ? wideHeight : 0;
        }
        if (home > 0) {
          ground.bent(x, y);
          const shore = -inside(ground.home.lake, ground.b.x, ground.b.y);
          h += (ground.homeHeight(x, y, shore, least) - h) * home;
          const own = ground.homeLand(), colour = colours[own], much = cr ? step(0.12, 0.88, home) : 1; // the land changes over some way
          cr += (colour[0] - cr) * much;
          cg += (colour[1] - cg) * much;
          cb += (colour[2] - cb) * much;
          if (home > 0.5) {
            s = shore < 0 ? 0.5 + shore / 900 : Math.min(1, 0.5 + shore / 300 + 1e-6);
            letter = own;
          }
        }
        if (mpp < 45 && (letter === "f" || letter === "n" || letter === "r" || letter === "b")) { // round a town the wood is cleared
          for (const [tx, ty, clear] of ground.calm.get(ground.number(x, y)) || []) {
            if (!clear || Math.hypot(x - tx, y - ty) > clear * (1 + noise(x, y, 210, 99) * 0.5)) continue;
            letter = "l";
            [cr, cg, cb] = colours.l;
            break;
          }
        }
        high[n] = h;
        share[n] = s;
        if (s < 0.5) {
          const deep = step(0, 0.42, 0.5 - s);
          cr = colours.shallow[0] + (colours.deep[0] - colours.shallow[0]) * deep;
          cg = colours.shallow[1] + (colours.deep[1] - colours.shallow[1]) * deep;
          cb = colours.shallow[2] + (colours.deep[2] - colours.shallow[2]) * deep;
        } else {
          wooded[n] = letter === "f" || letter === "n" || letter === "r" ? 1 : 0;
          if (letter === "F" && mpp < 45) { // fields
            const fx = x + noise(x, y, 1100, 91) * 260, fy = y + noise(x, y, 1100, 92) * 260, ix = floor(fx / 190), iy = floor((fy + (ix & 1) * 60) / 120);
            const f = ((hash(ix, iy, 93) & 255) / 255 - 0.5) * 0.17 * step(45, 18, mpp) + 1;
            cr *= f; cg *= f * 1.005; cb *= f * f;
          }
          const cold = 9 - (y / 1000) * (y > 0 ? 0.0142 : 0.0165) - h * 0.0055;
          const snow = step(-3.4, -6.6, cold + noise(x, y, 5000, 95) * 1.2);
          if (snow > 0) { cr += (colours.snow[0] - cr) * snow; cg += (colours.snow[1] - cg) * snow; cb += (colours.snow[2] - cb) * snow; }
        }
        red[n] = cr; green[n] = cg; blue[n] = cb;
      }
    }
    const lift = Math.min(15, Math.max(1.25, 1.15 * mpp ** 0.36)) / (2 * mpp);
    const lines = mpp < 2.5 ? 5 : mpp < 16 ? 10 : mpp < 40 ? 50 : 0;
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        const n = (r + RIM) * wide + c + RIM, o = (r * size + c) * 4;
        let cr = red[n], cg = green[n], cb = blue[n];
        const s = share[n];
        const sx = share[n + 1] - share[n - 1], sy = share[n - wide] - share[n + wide], steepShore = Math.hypot(sx, sy) / 2;
        const edge = steepShore > 1e-9 ? Math.abs(s - 0.5) / steepShore : 9;
        if (s >= 0.5) {
          const gx = high[n + 1] - high[n - 1], gy = high[n - wide] - high[n + wide], ex = gx * lift, ey = gy * lift;
          const shade = (0.62 * ex - 0.62 * ey + 0.95) / Math.sqrt(ex * ex + ey * ey + 1); // the light falls from the north-west
          const f = dark ? 0.52 + shade * 0.5 : 0.5 + Math.min(1.24, Math.max(0.1, shade)) * 0.53;
          cr *= f; cg *= f; cb *= f + (1 - f) * 0.12;
          const x = x0 + (c + 0.5) * mpp, y = y0 - (r + 0.5) * mpp;
          if (wooded[n]) {
            if (mpp < 4.5) { // every tree
              const gridSize = 12, ix = floor(x / gridSize), iy = floor(y / gridSize);
              let near = 9e9, tone = 0, side = 0;
              for (let a = -1; a < 2; a++) {
                for (let b = -1; b < 2; b++) {
                  const k = hash(ix + a, iy + b, 97), tx = (ix + a + 0.15 + (k & 255) / 364) * gridSize, ty = (iy + b + 0.15 + ((k >>> 8) & 255) / 364) * gridSize;
                  const far = Math.hypot(x - tx, y - ty) / (3.4 + ((k >>> 16) & 255) / 85);
                  if (far < near) { near = far; tone = ((k >>> 24) & 255) / 255; side = (x - tx - (y - ty)) / 9; }
                }
              }
              const crown = step(1.12, 0.9, near) * step(4.5, 3, mpp), t = colours.crown * (0.9 + tone * 0.2) * (1 - side * 0.22);
              cr *= 1 + (t - 1) * crown; cg *= 1 + (t * 1.03 - 1) * crown; cb *= 1 + (t - 1) * crown;
            } else if (mpp < 220) {
              const t = 1 + noise(x, y, Math.max(26, mpp * 3.2), 98) * 0.13;
              cr *= t; cg *= t; cb *= t;
            }
          }
          if (bordered) {
            const own = rules[n];
            const differs = (k) => (rules[n + k] !== own && share[n + k] >= 0.5) || (rules[n - k] !== own && share[n - k] >= 0.5) || (rules[n + k * wide] !== own && share[n + k * wide] >= 0.5) || (rules[n - k * wide] !== own && share[n - k * wide] >= 0.5);
            const hue = own ? hues[ground.names.realm[String.fromCharCode(own)]] : null;
            if (hue) {
              const k = differs(1) ? 0.85 : differs(3) ? 0.42 : differs(RIM) ? 0.26 : 0.07;
              const up = dark ? 90 : 0;
              cr += (hue[0] + up - cr) * k; cg += (hue[1] + up - cg) * k; cb += (hue[2] + up - cb) * k;
            }
          }
          if (lines) {
            const slope = Math.hypot(gx, gy) / 2;
            if (slope > 0.004 * lines) {
              const bold = lines * 5, away = Math.abs(high[n] - Math.round(high[n] / lines) * lines) / slope;
              const strong = Math.abs(high[n] - Math.round(high[n] / bold) * bold) < lines / 2;
              const k = step(1.1, 0.25, away) * (strong ? 0.4 : 0.17) * step(2.4 * lines, 0.8 * lines, slope);
              cr += (colours.ink[0] - cr) * k; cg += (colours.ink[1] - cg) * k; cb += (colours.ink[2] - cb) * k;
            }
          }
        } else if (edge < 12) { // the shallows, lighter in rings as on old charts
          const ring = step(12, 0, edge) * 0.22;
          cr += (colours.shallow[0] * (dark ? 1.35 : 1.12) - cr) * ring; cg += (colours.shallow[1] * (dark ? 1.35 : 1.1) - cg) * ring; cb += (colours.shallow[2] * (dark ? 1.3 : 1.08) - cb) * ring;
        }
        const k = step(1.25, 0.35, edge) * 0.85;
        if (k > 0) { cr += (colours.shore[0] - cr) * k; cg += (colours.shore[1] - cg) * k; cb += (colours.shore[2] - cb) * k; }
        out[o] = cr; out[o + 1] = cg; out[o + 2] = cb; out[o + 3] = 255;
      }
    }
    return out;
  }

  const api = { Ground, paint, noise, hash, step, inside };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else if (typeof importScripts === "function") {
    let ground = null;
    self.onmessage = ({ data }) => {
      if (data.sheet) ground = new Ground(data.sheet);
      else {
        const pixels = paint(ground, data);
        self.postMessage({ key: data.key, size: data.size, pixels }, [pixels.buffer]);
      }
    };
  } else window.Gelaende = api;
})();
