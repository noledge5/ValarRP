// Decision 408: the weather and the light of the game over its pictures. Drawn from what the server says of the place
// (valar/sky.py): what falls, how the light stands, whether there is a roof. It lies only on pictures and beside the column of
// text, never behind words, and rests when nobody looks, when the reader asked for less motion or switched it off.
"use strict";
window.Himmel = (() => {
  const FRAME = 1000 / 30;
  const skies = new Set();
  let running = 0, last = 0;

  const still = () => document.documentElement.dataset.bewegung === "aus" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const any = (from, to) => from + Math.random() * (to - from);

  // How much of what, by weather; numbers for a picture of 600 by 340 points.
  const WEATHER = {
    storm: { rain: 150, slant: 0.34, flash: [7, 16], bolt: true },
    rain: { rain: 95, slant: 0.12 },
    sleet: { rain: 45, slant: 0.22, snow: 45 },
    snow: { snow: 95 },
    fog: { fog: 4 },
    wind: { leaves: 13 },
    dust: { fog: 3, sand: 120 },
    lightning: { flash: [7, 15], bolt: true },
    clear: {},
  };

  class Sky {
    // `box` holds the picture, `about` carries the server's words on the sky
    constructor(box, about) {
      this.box = box;
      const roof = "dach" in about.dataset;
      const what = WEATHER[about.dataset.himmel] || {};
      // under a roof only motes drift in the light, and a storm shines in through the windows
      this.what = roof ? { motes: 22, flash: what.flash } : what;
      this.night = about.dataset.lichtSteht === "night";
      box.classList.add("unter-himmel");
      box.dataset.lichtSteht = about.dataset.lichtSteht;
      box.toggleAttribute("data-dach", roof);
      this.canvas = document.createElement("canvas");
      this.canvas.className = "himmel";
      this.canvas.setAttribute("aria-hidden", "true");
      box.append(this.canvas);
      this.pen = this.canvas.getContext("2d");
      this.seen = false;
      this.light = 0; // of a flash, fading
      this.nextFlash = this.what.flash ? any(1.5, 5) : Infinity;
      this.watch = new IntersectionObserver(([entry]) => {
        this.seen = entry.isIntersecting;
        if (this.seen) start();
      });
      this.size = new ResizeObserver(() => this.fit());
      this.size.observe(box);
      this.watch.observe(box);
      this.fit();
    }

    fit() {
      const sharp = Math.min(window.devicePixelRatio || 1, 1.5);
      this.w = this.box.clientWidth;
      this.h = this.box.clientHeight;
      this.canvas.width = Math.round(this.w * sharp);
      this.canvas.height = Math.round(this.h * sharp);
      this.pen.setTransform(sharp, 0, 0, sharp, 0, 0);
      const room = Math.min(2.4, (this.w * this.h) / (600 * 340)) || 0;
      const many = (count, make) => Array.from({ length: Math.round((count || 0) * room) }, make);
      const place = () => ({ x: Math.random() * this.w, y: Math.random() * this.h, near: Math.random() });
      this.rain = many(this.what.rain, place);
      this.snow = many(this.what.snow, () => ({ ...place(), sway: any(0, 6.3) }));
      this.sand = many(this.what.sand, place);
      this.motes = many(this.what.motes, () => ({ ...place(), sway: any(0, 6.3) }));
      this.leaves = many(this.what.leaves, () => ({ ...place(), turn: any(0, 6.3), brown: any(18, 44) }));
      this.fog = Array.from({ length: this.what.fog || 0 }, (_, n) => ({ x: any(-0.2, 1), y: 0.35 + 0.18 * n, wide: any(0.5, 0.9), pace: any(0.006, 0.02) }));
      this.draw(0);
    }

    // Lightning; also called from outside when magic is worked. Two beats a third of a second apart, never a flicker.
    strike(power = 1) {
      this.light = 0.4 * power;
      this.echo = 0.16;
      if (this.what.bolt || power > 1) this.bolt = { age: 0, line: this.branch(any(0.2, 0.8) * this.w, -4, any(0.45, 0.8) * this.h, 1) };
      start();
    }

    branch(x, y, end, weight) {
      const line = [[x, y]], parts = [];
      while (y < end) {
        x += any(-0.055, 0.055) * this.w;
        y += any(0.05, 0.11) * this.h;
        line.push([x, y]);
        if (weight === 1 && Math.random() < 0.28) parts.push(...this.branch(x, y, Math.min(end, y + 0.25 * this.h), 0.45));
      }
      return [{ line, weight }, ...parts];
    }

    draw(step) {
      const { pen, w, h } = this;
      if (!w || !h) return;
      pen.clearRect(0, 0, w, h);
      const slant = this.what.slant || 0;
      if (this.fog.length) {
        for (const bank of this.fog) {
          bank.x = (bank.x + bank.pace * step + 1.2) % 2.4 - 1.2;
          const x = (bank.x + 0.5) * w, y = bank.y * h, r = bank.wide * w;
          pen.save();
          pen.translate(x, y);
          pen.scale(1, 0.34);
          const cloud = pen.createRadialGradient(0, 0, 0, 0, 0, r);
          const tone = this.what.sand ? "196,168,124" : this.night ? "150,164,190" : "232,236,240";
          cloud.addColorStop(0, `rgba(${tone},.5)`);
          cloud.addColorStop(1, `rgba(${tone},0)`);
          pen.fillStyle = cloud;
          pen.fillRect(-r, -r, 2 * r, 2 * r);
          pen.restore();
        }
      }
      if (this.rain.length) {
        for (const depth of [0, 1]) { // the far drops first, thinner and slower
          pen.beginPath();
          for (const drop of this.rain) {
            if ((drop.near > 0.5) !== Boolean(depth)) continue;
            const pace = (depth ? 1.9 : 1.25) * h, long = (depth ? 0.075 : 0.045) * h + 5;
            drop.y += pace * step;
            drop.x -= pace * slant * step;
            if (drop.y > h) {
              drop.y = -long;
              drop.x = Math.random() * w * (1 + slant);
            }
            pen.moveTo(drop.x, drop.y);
            pen.lineTo(drop.x - long * slant, drop.y + long);
          }
          pen.strokeStyle = depth ? "rgba(222,232,246,.5)" : "rgba(205,218,238,.28)";
          pen.lineWidth = depth ? 1.2 : 0.8;
          pen.stroke();
        }
      }
      if (this.snow.length) {
        pen.fillStyle = "rgba(255,255,255,.85)";
        pen.beginPath();
        for (const flake of this.snow) {
          flake.sway += step * 1.4;
          flake.y += (0.07 + 0.12 * flake.near) * h * step;
          flake.x += Math.sin(flake.sway) * 9 * step - (slant * 0.5 + 0.02) * h * step;
          if (flake.y > h + 4) flake.y = -4;
          if (flake.x < -4) flake.x = w + 4;
          const r = 0.7 + 1.9 * flake.near;
          pen.moveTo(flake.x + r, flake.y);
          pen.arc(flake.x, flake.y, r, 0, 6.3);
        }
        pen.fill();
      }
      if (this.sand.length) {
        pen.fillStyle = "rgba(222,190,138,.55)";
        for (const grain of this.sand) {
          grain.x += (0.35 + 0.6 * grain.near) * w * step;
          if (grain.x > w) grain.x = -8;
          pen.fillRect(grain.x, grain.y, 3 + 6 * grain.near, 1);
        }
      }
      for (const leaf of this.leaves) {
        leaf.turn += step * (2 + 3 * leaf.near);
        leaf.x += (0.16 + 0.22 * leaf.near) * w * step;
        leaf.y += Math.sin(leaf.turn * 0.6) * 0.09 * h * step + 0.015 * h * step;
        if (leaf.x > w + 12) Object.assign(leaf, { x: -12, y: Math.random() * h * 0.9 });
        if (leaf.y > h) leaf.y = 0;
        pen.save();
        pen.translate(leaf.x, leaf.y);
        pen.rotate(leaf.turn);
        pen.scale(1, 0.35 + 0.65 * Math.abs(Math.sin(leaf.turn * 0.8)));
        pen.fillStyle = `hsla(${leaf.brown},62%,46%,.9)`;
        pen.beginPath();
        pen.ellipse(0, 0, 3 + 3 * leaf.near, 1.6 + 1.6 * leaf.near, 0, 0, 6.3);
        pen.fill();
        pen.restore();
      }
      for (const mote of this.motes) {
        mote.sway += step * 0.5;
        mote.x += Math.cos(mote.sway) * 5 * step;
        mote.y -= (2 + 5 * mote.near) * step;
        if (mote.y < -3) Object.assign(mote, { x: Math.random() * w, y: h + 3 });
        const glow = 0.18 + 0.34 * Math.abs(Math.sin(mote.sway * 1.7));
        pen.fillStyle = this.night ? `rgba(255,200,120,${glow})` : `rgba(255,246,222,${glow})`;
        pen.beginPath();
        pen.arc(mote.x, mote.y, 0.7 + 1.5 * mote.near, 0, 6.3);
        pen.fill();
      }
      this.nextFlash -= step;
      if (this.nextFlash <= 0) {
        this.strike(0.8);
        this.nextFlash = any(...this.what.flash);
      }
      if (this.light > 0.01) {
        pen.fillStyle = `rgba(206,222,255,${this.light})`;
        pen.fillRect(0, 0, w, h);
        this.light *= Math.exp(-step * 5.5);
        if (this.echo > 0 && (this.echo -= step * 0.45) <= 0) this.light = Math.max(this.light, 0.22);
      }
      if (this.bolt && (this.bolt.age += step) < 0.42) {
        pen.lineJoin = "round";
        for (const [wide, tone] of [[9, "rgba(150,180,255,.22)"], [2.2, "rgba(244,248,255,.95)"]]) {
          pen.strokeStyle = tone;
          for (const { line, weight } of this.bolt.line) {
            pen.globalAlpha = 1 - this.bolt.age / 0.42;
            pen.lineWidth = wide * weight;
            pen.beginPath();
            line.forEach(([x, y], n) => (n ? pen.lineTo(x, y) : pen.moveTo(x, y)));
            pen.stroke();
          }
        }
        pen.globalAlpha = 1;
      }
    }

    get lively() {
      return this.seen && this.w > 0 && (this.light > 0.01 || Object.values(this.what).some(Boolean));
    }

    end() {
      this.watch.disconnect();
      this.size.disconnect();
      this.canvas.remove();
      skies.delete(this);
    }
  }

  function tick(now) {
    running = 0;
    if (still() || document.hidden) return;
    const step = Math.min((now - last) / 1000, 0.1);
    let more = false;
    if (now - last >= FRAME - 4) {
      last = now;
      for (const sky of [...skies]) {
        if (!sky.box.isConnected) sky.end();
        else if (sky.lively) {
          sky.draw(step);
          more = true;
        }
      }
    } else more = true;
    if (more) running = requestAnimationFrame(tick);
  }

  function start() {
    if (running || still()) return;
    last = performance.now();
    running = requestAnimationFrame(tick);
  }

  function over(box, about) {
    if (!box || !about) return null;
    for (const sky of skies) if (sky.box === box) sky.end();
    if (still()) { // the light stays, nothing moves
      box.classList.add("unter-himmel");
      box.dataset.lichtSteht = about.dataset.lichtSteht;
      box.toggleAttribute("data-dach", "dach" in about.dataset);
      return null;
    }
    const sky = new Sky(box, about);
    skies.add(sky);
    return sky;
  }

  document.addEventListener("visibilitychange", () => document.hidden || start());
  return { over, still, strike: (power) => still() || skies.forEach((sky) => sky.seen && sky.strike(power)), stop: () => skies.forEach((sky) => sky.end()) };
})();
for (const box of document.querySelectorAll(".himmel-bild, .ankommen")) window.Himmel.over(box, box.querySelector("[data-himmel]"));
