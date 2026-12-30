// Decision 408: the player's own d20, on the page. They roll the real one and tap its number (decisions 9, 244, 299); the die
// here turns and lands on exactly that number while the code settles the check. It decides nothing. A solid with twenty faces,
// drawn on a canvas without a library: opposite faces add up to 21, as on the die in the hand.
"use strict";
window.Wuerfel = (() => {
  const G = (1 + Math.sqrt(5)) / 2;
  const minus = (a, b) => a.map((v, i) => v - b[i]);
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const unit = (a) => a.map((v) => v / Math.hypot(...a));

  const corners = [];
  for (const a of [-1, 1]) for (const b of [-G, G]) corners.push([0, a, b], [a, b, 0], [b, 0, a]);
  const faces = [];
  for (let i = 0; i < 12; i += 1) for (let j = i + 1; j < 12; j += 1) for (let k = j + 1; k < 12; k += 1) {
    const [a, b, c] = [corners[i], corners[j], corners[k]];
    if ([[a, b], [b, c], [a, c]].some(([p, q]) => Math.abs(Math.hypot(...minus(p, q)) - 2) > 0.01)) continue;
    const middle = [0, 1, 2].map((n) => (a[n] + b[n] + c[n]) / 3);
    const out = unit(middle), up = unit(minus(a, middle));
    faces.push({ points: [a, b, c], middle, out, up, side: cross(up, out), number: 0 });
  }
  let next = 1;
  for (const face of faces) {
    if (face.number) continue;
    face.number = next % 2 ? next : 21 - next; // high and low take turns, as on a die
    faces.find((other) => dot(other.out, face.out) < -0.99).number = 21 - face.number;
    next += 1;
  }

  const turn = (axis, angle) => { // Rodrigues, as three rows
    const [x, y, z] = axis, c = Math.cos(angle), s = Math.sin(angle), d = 1 - c;
    return [[c + x * x * d, x * y * d - z * s, x * z * d + y * s], [y * x * d + z * s, c + y * y * d, y * z * d - x * s], [z * x * d - y * s, z * y * d + x * s, c + z * z * d]];
  };
  const by = (m, v) => m.map((row) => dot(row, v));

  function draw(pen, size, shown, spin, tone) {
    const scale = size * 0.245, half = size / 2;
    // the shown face looks at the reader with its point up; `spin` turns the whole from there
    const place = (v) => by(spin, [dot(v, shown.side) * -1, dot(v, shown.up), dot(v, shown.out)]);
    pen.clearRect(0, 0, size, size);
    pen.lineJoin = "round";
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    for (const face of faces) {
      const out = place(face.out);
      if (out[2] <= 0.02) continue;
      const points = face.points.map((p) => place(p)).map(([x, y]) => [half + x * scale, half - y * scale]);
      const lit = Math.max(0, dot(out, unit([-0.45, 0.75, 0.75])));
      pen.beginPath();
      points.forEach(([x, y], n) => (n ? pen.lineTo(x, y) : pen.moveTo(x, y)));
      pen.closePath();
      pen.fillStyle = `hsl(${tone[0]} ${tone[1]}% ${tone[2] + 30 * lit * lit}%)`;
      pen.fill();
      pen.strokeStyle = `hsl(${tone[0]} ${tone[1]}% ${Math.min(88, tone[2] + 44)}% / .55)`;
      pen.lineWidth = size / 170;
      pen.stroke();
      // the number lies on its face: the face's own right and up, seen from here
      const m = place(face.middle), r = place(face.side.map((v) => -v)), q = place(face.up);
      pen.save();
      pen.transform(r[0] * scale, -r[1] * scale, -q[0] * scale, q[1] * scale, half + m[0] * scale, half - m[1] * scale);
      pen.fillStyle = `rgba(255,255,255,${0.35 + 0.65 * out[2] ** 3})`;
      pen.font = '700 .74px "Source Sans", sans-serif';
      pen.fillText(face.number, 0, 0.05);
      if (face.number === 6 || face.number === 9) pen.fillRect(-0.17, 0.36, 0.34, 0.055);
      pen.restore();
    }
  }

  const TONE = { plain: [229, 44, 24], best: [262, 52, 34], worst: [225, 8, 30] };
  const settle = (t) => 1 - (1 - t) ** 3;

  // The die comes from under the finger, bounces twice and lies still. Resolves when it has landed.
  function roll(canvas, number, from) {
    const size = canvas.clientWidth, sharp = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = canvas.height = size * sharp;
    const pen = canvas.getContext("2d");
    pen.scale(sharp, sharp);
    const shown = faces.find((face) => face.number === number) || faces[0];
    const tone = number === 20 ? TONE.best : number === 1 ? TONE.worst : TONE.plain;
    const axis = unit([Math.random() - 0.5, 1, Math.random() * 0.8 - 0.4]), much = 13 + Math.random() * 5;
    const box = canvas.getBoundingClientRect();
    const start = from ? { x: from.x - box.left - box.width / 2, y: from.y - box.top - box.height / 2 } : { x: 0, y: window.innerHeight / 2 };
    const LONG = 1250;
    return new Promise((landed) => {
      let begun = 0;
      const step = (now) => {
        begun ||= now;
        const t = Math.min(1, (now - begun) / LONG);
        draw(pen, size, shown, turn(axis, much * (1 - settle(t))), tone);
        const way = 1 - settle(Math.min(1, t * 1.5));
        const hop = t < 0.92 ? Math.abs(Math.cos(t * 9.2)) * (1 - t / 0.92) ** 1.6 * size * 0.55 : 0;
        canvas.style.transform = `translate(${start.x * way}px, ${start.y * way - hop}px) scale(${0.35 + 0.65 * settle(Math.min(1, t * 1.8))})`;
        if (t < 1 && canvas.isConnected) requestAnimationFrame(step);
        else landed();
      };
      requestAnimationFrame(step);
    });
  }

  return { roll, faces };
})();
