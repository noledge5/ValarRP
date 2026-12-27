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

  // The landscape itself, painted: every land has its own colours and its own grain (crowns of trees, dunes, fields, pools).
  // The grain hangs on fixed waves in metres, so that it stays where it is when the map comes nearer.
  const GRAIN = [3, 8, 22, 60, 160, 430, 1160, 3100, 8400, 23000, 62000, 170000];
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  const WOODS = { f: [[70, 94, 56], [118, 138, 78], [160, 164, 104]], n: [[58, 80, 68], [92, 112, 86], [134, 136, 110]], r: [[36, 76, 48], [76, 120, 64], [104, 140, 76]] };
  const FIELDS = [[204, 188, 118], [176, 178, 100], [146, 160, 86], [216, 202, 146], [168, 142, 100], [190, 184, 108], [132, 148, 80], [200, 180, 124]];
  const [HEDGE, ROCK, CLIFF, SCREE, ALP, FIR] = [[96, 112, 66], [150, 139, 127], [104, 96, 92], [178, 168, 154], [142, 150, 98], [84, 102, 72]];

  function painter(ground, mpp) {
    let first = 0;
    while (first < GRAIN.length - 3 && GRAIN[first] < mpp * 2.6) first++;
    const [w1, w2, w3, w4] = [0, 1, 2, 3].map((k) => GRAIN[Math.min(GRAIN.length - 1, first + k)]);
    const dune = [90, 640, 4200, 26000].find((wave) => wave > mpp * 7) || 26000;
    return (letter, x, y, h, tilt) => {
      const a = noise(x, y, w1, 71), b = noise(x, y, w2, 72), c = noise(x, y, w3, 73);
      if (WOODS[letter]) {
        const [dark, light, open] = WOODS[letter];
        const far = noise(x, y, w4, 74), out = mix(dark, light, step(-0.9, 1, a * 0.5 + b * 0.5 + c * 0.4 + far * 0.35));
        return mix(out, open, step(0.46, 0.78, c * 0.8 + b * 0.3 + a * 0.15 + far * 0.35) * (letter === "r" ? 0.35 : 0.75)); // clearings
      }
      switch (letter) {
        case "F": {
          let out;
          if (mpp < 60) {
            const fx = x + noise(x, y, 4100, 91) * 420, fy = y + noise(x, y, 4100, 92) * 420;
            const across = floor(fx / 760), turned = hash(across, floor(fy / 760), 90) & 1; // blocks of fields, ploughed one way or the other
            const u = (turned ? fy : fx) / 250, v = (turned ? fx : fy) / 105, iu = floor(u), iv = floor(v), seen = step(60, 24, mpp);
            const k = hash(iu + across * 7, iv, 93 + turned), own = FIELDS[k & 7];
            out = mix([184, 178, 112], mix(own, FIELDS[(k >>> 4) & 7], ((k >>> 8) & 3) / 6), seen);
            if (mpp < 14) {
              const rim = Math.min((u - iu) * 250, (1 - u + iu) * 250, (v - iv) * 105, (1 - v + iv) * 105); // hedges
              out = mix(out, HEDGE, step(5 + mpp * 0.6, 1.5, rim) * 0.75);
              if (mpp < 3) { const f = 1 + 0.05 * Math.sin((turned ? fx : fy) * 0.9); out = [out[0] * f, out[1] * f, out[2] * f]; } // furrows
            }
          } else out = mix([176, 172, 104], [204, 192, 130], step(-0.6, 0.6, a * 0.6 + b * 0.6));
          return mix(out, mix(WOODS.f[0], WOODS.f[1], 0.45 + a * 0.6), step(0.5, 0.64, c * 0.85 + b * 0.35 + a * 0.12) * 0.9); // copses
        }
        case "g": {
          const streak = noise(x + y * 0.35, y * 2.8, w2, 74);
          return mix(mix([186, 178, 110], [152, 158, 92], step(-0.5, 0.6, c + b * 0.4)), [212, 198, 134], step(0, 0.9, streak * 0.8 + a * 0.4));
        }
        case "t": return mix(mix([196, 170, 120], [172, 146, 98], step(-0.6, 0.6, c + b * 0.4)), [110, 112, 70], step(0.18, 0.5, a + b * 0.35 - 0.12) * 0.75);
        case "d": {
          const way = (x * 0.42 + y * 0.9) / dune + noise(x, y, dune * 3.6, 75) * 1.5 + noise(x, y, dune * 1.1, 76) * 0.28, at = way - floor(way);
          const face = at < 0.72 ? at / 0.72 : (1 - at) / 0.28, sand = mix([200, 160, 106], [238, 208, 152], face * 0.8 + 0.1 + b * 0.12);
          const bare = step(0.42, 0.75, noise(x, y, w4, 74) + b * 0.3 + a * 0.2);
          return mix(sand, mix([176, 136, 96], [196, 156, 112], 0.5 + a * 0.6), bare);
        }
        case "G": { // glassy flats between the heath, a glint here and there
          const far = noise(x, y, w4, 74), flat = step(0.05, 0.5, c * 0.7 + far * 0.6 + b * 0.25);
          return mix(mix(mix([128, 146, 128], [150, 164, 140], step(-0.6, 0.6, a * 0.5 + b * 0.5)), [178, 204, 202], flat * 0.85), [236, 247, 246], step(0.52, 0.8, a * 0.8 + b * 0.35) * flat);
        }
        case "h": {
          const far = noise(x, y, w4, 74), out = mix(mix([146, 130, 104], [122, 116, 86], step(-0.8, 0.8, c * 0.5 + b * 0.4 + a * 0.3 + far * 0.4)), [146, 116, 124], step(0, 0.9, b * 0.6 + a * 0.45 + far * 0.5) * 0.6); // heather
          return mix(out, [88, 96, 94], step(0.62, 0.74, a * 0.2 + b * 0.35 + far * 0.85) * 0.6);
        }
        case "c": return mix(mix([206, 208, 204], [228, 232, 232], step(-0.4, 0.6, b)), [156, 154, 146], step(0.1, 0.6, c + a * 0.5) * 0.7);
        case "b": return mix(mix([126, 128, 88], [152, 144, 98], step(-0.5, 0.6, a * 0.6 + c * 0.5)), [66, 84, 86], step(0.3, 0.46, b + a * 0.3) * 0.85); // pools
        case "e": return mix(mix([112, 150, 88], [152, 176, 104], step(-0.6, 0.6, a * 0.5 + c * 0.6)), [104, 146, 158], step(0.1, 0.045, Math.abs(noise(x, y, w3 * 1.4, 77) + b * 0.12)) * 0.85); // arms of the river
        case "s": return mix(mix([206, 196, 156], [172, 176, 120], step(-0.5, 0.5, c + a * 0.4)), [138, 146, 92], step(0.3, 0.7, b) * 0.6);
        case "l": return mix(mix([142, 162, 104], [172, 182, 124], step(-0.6, 0.6, a * 0.5 + b * 0.5)), WOODS.f[0], step(0.45, 0.62, c + b * 0.3) * 0.75);
        default: { // mountains: woods and meadows below, then scree and rock; cliffs where it is steep
          let out = mix(ROCK, SCREE, step(-0.5, 0.7, b + a * 0.4));
          const low = step(1500, 700, h + c * 420);
          if (low > 0) out = mix(out, mix(ALP, FIR, step(-0.15, 0.25, b + a * 0.5 - 0.1)), low * step(1.5, 0.7, tilt) * 0.85);
          return mix(out, CLIFF, step(0.75, 1.7, tilt + a * 0.35) * 0.75);
        }
      }
    };
  }

  // Paints a square of the map: `x`, `y` its north-west corner in metres, `mpp` metres to a pixel, `size` pixels a side;
  // `land`: the painted landscape instead of the plain drawing; `realms`: with the borders, each side in the colour of its realm (`hues`), as in old atlases.
  const RIM = 5;
  function paint(ground, { x: x0, y: y0, mpp, size, dark, realms, hues, land }) {
    const colours = dark && !land ? DARK : LIGHT, wide = size + 2 * RIM, least = mpp * 2, bordered = realms && mpp > 45;
    const high = new Float32Array(wide * wide), out = new Uint8ClampedArray(size * size * 4);
    const share = new Float32Array(wide * wide), red = new Float32Array(wide * wide), green = new Float32Array(wide * wide), blue = new Float32Array(wide * wide);
    const wooded = new Uint8Array(wide * wide), rules = new Uint8Array(wide * wide);
    const kind = land && new Uint8Array(wide * wide), under = land && new Uint8Array(wide * wide), over = land && new Float32Array(wide * wide);
    const brush = land && painter(ground, mpp), ragged = land && GRAIN.filter((wave) => wave >= mpp * 4 && wave > 50 && wave < 24000).slice(0, 4), votes = {};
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
            if (land && sum) { // where two lands meet, the border frays
              let one = letter, two = "", most = 0, next = 0;
              for (let k = 0; k < 4; k++) if (!ground.wet[ci[k]] && ground.land[ci[k]] !== letter) { two = "?"; break; }
              if (two) {
                for (const key in votes) delete votes[key];
                for (let k = 0; k < 4; k++) if (!ground.wet[ci[k]]) votes[ground.land[ci[k]]] = (votes[ground.land[ci[k]]] || 0) + cw[k];
                for (const key in votes) {
                  let vote = votes[key];
                  for (let k = 0; k < ragged.length; k++) vote += noise(x, y, ragged[k], 80 + (key.charCodeAt(0) & 63)) * Math.min(0.17, ragged[k] / 5200);
                  if (vote > most) { next = most; two = one; most = vote; one = key; } else if (vote > next || two === "?" || two === one) { next = vote; two = key; }
                }
                over[n] = step(Math.min(0.1, Math.max(0.012, mpp * 0.0012)), 0, most - next) * 0.5;
                under[n] = two.charCodeAt(0);
                letter = one;
              }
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
            if (land) { under[n] = (letter || own).charCodeAt(0); over[n] = 1 - much; }
            letter = own;
          } else if (land && letter && much > 0) { under[n] = own.charCodeAt(0); over[n] = much; }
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
        if (land) kind[n] = letter ? letter.charCodeAt(0) : 0;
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
        if (land) {
          const x = x0 + (c + 0.5) * mpp, y = y0 - (r + 0.5) * mpp;
          if (s < 0.5) {
            const deep = step(0, 0.42, 0.5 - s), swell = noise(x, y, GRAIN.find((wave) => wave > mpp * 26) || 170000, 78) * 0.07 + (mpp < 12 ? noise(x * 0.5 + y, y - x * 0.2, Math.max(9, mpp * 5), 79) * 0.03 : 0);
            const f = 1 + swell * (0.4 + deep);
            cr = (142 - 82 * deep) * f; cg = (186 - 74 * deep) * f; cb = (184 - 42 * deep) * f;
          } else {
            const gx = high[n + 1] - high[n - 1], gy = high[n - wide] - high[n + wide], ex = gx * lift, ey = gy * lift, tilt = Math.hypot(ex, ey);
            let own = brush(String.fromCharCode(kind[n] || 115), x, y, high[n], tilt);
            if (over[n] > 0.02 && under[n]) own = mix(own, brush(String.fromCharCode(under[n]), x, y, high[n], tilt), over[n]);
            [cr, cg, cb] = own;
            const cold = 9 - (y / 1000) * (y > 0 ? 0.0142 : 0.0165) - high[n] * 0.0055;
            const snow = step(-4.4, -7.8, cold + noise(x, y, 5000, 95) * 1.2 + noise(x, y, Math.max(60, mpp * 5), 96) * 1.6 + Math.max(0, tilt - 0.7) * 2.6);
            if (snow > 0) { cr += (246 - cr) * snow; cg += (249 - cg) * snow; cb += (251 - cb) * snow; }
            const shade = (0.62 * ex - 0.62 * ey + 0.95) / Math.sqrt(ex * ex + ey * ey + 1), lit = shade - 0.95; // light from the north-west, warm; shadows cool
            if (lit < 0) { const f = Math.max(0.42, 1 + lit * 0.55), g = 1 - f; cr = cr * f + 34 * g; cg = cg * f + 42 * g; cb = cb * f + 78 * g; }
            else { const f = Math.min(0.5, lit * 0.85); cr += (255 - cr) * f; cg += (250 - cg) * f; cb += (232 - cb) * f * 0.85; }
          }
          if (dark) { cr = cr * 0.44 + 4; cg = cg * 0.47 + 6; cb = cb * 0.54 + 14; } // by moonlight
        }
        const sx = share[n + 1] - share[n - 1], sy = share[n - wide] - share[n + wide], steepShore = Math.hypot(sx, sy) / 2;
        const edge = steepShore > 1e-9 ? Math.abs(s - 0.5) / steepShore : 9;
        if (s >= 0.5) {
          const gx = high[n + 1] - high[n - 1], gy = high[n - wide] - high[n + wide], ex = gx * lift, ey = gy * lift;
          if (!land) {
            const shade = (0.62 * ex - 0.62 * ey + 0.95) / Math.sqrt(ex * ex + ey * ey + 1); // the light falls from the north-west
            const f = dark ? 0.52 + shade * 0.5 : 0.5 + Math.min(1.24, Math.max(0.1, shade)) * 0.53;
            cr *= f; cg *= f; cb *= f + (1 - f) * 0.12;
          }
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
            } else if (mpp < 220 && !land) {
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
          if (lines && !land) {
            const slope = Math.hypot(gx, gy) / 2;
            if (slope > 0.004 * lines) {
              const bold = lines * 5, away = Math.abs(high[n] - Math.round(high[n] / lines) * lines) / slope;
              const strong = Math.abs(high[n] - Math.round(high[n] / bold) * bold) < lines / 2;
              const k = step(1.1, 0.25, away) * (strong ? 0.4 : 0.17) * step(2.4 * lines, 0.8 * lines, slope);
              cr += (colours.ink[0] - cr) * k; cg += (colours.ink[1] - cg) * k; cb += (colours.ink[2] - cb) * k;
            }
          }
        } else if (edge < 12 && !land) { // the shallows, lighter in rings as on old charts
          const ring = step(12, 0, edge) * 0.22;
          cr += (colours.shallow[0] * (dark ? 1.35 : 1.12) - cr) * ring; cg += (colours.shallow[1] * (dark ? 1.35 : 1.1) - cg) * ring; cb += (colours.shallow[2] * (dark ? 1.3 : 1.08) - cb) * ring;
        }
        const k = step(1.25, 0.35, edge) * (land ? 0.4 : 0.85);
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
