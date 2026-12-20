// Coordinates in the replay are Q16.16 and Y-up. Only the viewport uses pixels.
export const ONE = 65536;
const el = id => document.getElementById(id);
const on = id => el(id).checked;
const clamp = (n, a, b) => Math.min(b, Math.max(a, n));
const TAU = 2 * Math.PI;

// Local, Y-up coordinates. The signed half-planes cover the core. The
// nearest clamped edge also includes the circular sectors at convex tips.
function contains({vertices, radius}, x, y) {
  let inside = true;
  for (let i = 0; i < vertices.length; ++i) {
    const p = vertices[i], q = vertices[(i + 1) % vertices.length];
    const dx = q.x - p.x, dy = q.y - p.y, u = x - p.x, v = y - p.y;
    if (dx * v < dy * u) inside = false;
    const t = clamp((dx * u + dy * v) / (dx * dx + dy * dy), 0, 1);
    if (Math.hypot(u - t * dx, v - t * dy) <= radius) return true;
  }
  return inside;
}

function polygonPath(ctx, {vertices, radius}, scale) {
  let previous = vertices[vertices.length - 1];
  for (const p of vertices) {
    const x = p.x * scale, y = -p.y * scale;
    if (radius) {
      ctx.arc(x, y, radius * scale, Math.atan2(-previous.ny, previous.nx),
              Math.atan2(-p.ny, p.nx), true);
    } else ctx.lineTo(x, y);
    previous = p;
  }
  ctx.closePath();
}

function hullOverlay(ctx, poly, scale) {
  const vertices = poly.vertices;
  const labels = on('vertices'), normals = on('faces');
  if (!labels && !normals) return;
  ctx.fillStyle = '#ffecad';
  ctx.font = 'bold 10px Consolas, monospace';
  ctx.textAlign = 'left';
  for (let i = 0; i < vertices.length; ++i) {
    const p = vertices[i], q = vertices[(i + 1) % vertices.length];
    if (normals && !(poly.seams & (1 << i))) {
      const x = (p.x + q.x) / 2 + poly.radius * p.nx;
      const y = (p.y + q.y) / 2 + poly.radius * p.ny;
      arrow(ctx, x * scale, -y * scale, p.nx * 19, -p.ny * 19, '#78e6e1');
    }
    if (labels) {
      ctx.fillStyle = '#ffecad';
      dot(ctx, p.x * scale, -p.y * scale, 2.8);
      ctx.fillText(i, p.x * scale + 5, -p.y * scale - 4);
    }
  }
}

function outlineEdges(ctx, poly, scale, split) {
  const vertices = poly.vertices;
  for (let i = 0; i < vertices.length; ++i) {
    const p = vertices[i], q = vertices[(i + 1) % vertices.length];
    const seam = poly.seams & (1 << i);
    if (seam && !split) continue;
    ctx.save();
    if (seam) {
      ctx.strokeStyle = '#ffd78e';
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.25;
    }
    // Draw a diagonal once, always in the same local direction.
    if (!seam || p.x < q.x || (p.x === q.x && p.y < q.y)) {
      line(ctx, p.x * scale, -p.y * scale, q.x * scale, -q.y * scale);
    }
    ctx.restore();
  }
}

export function color(b) {
  if (b.frozen) return '#fb8177';
  if (b.kind === 1) return '#91a6c6';
  if (b.kind === 2) return '#42e2d2';
  if (b.sleep) return '#8999b3';
  if (b.poly?.seams != null) {
    const id = on('pieces') ? b.id : b.owner;
    return ['#ffab65', '#bc9cff', '#6ddcc8', '#70bfff', '#f4cf70'][id % 5];
  }
  if (b.w > 2 * b.h) return '#63dec5';
  if (b.h > 1.2 * b.w) return '#79abff';
  return ['#ffab65', '#bc9cff', '#6ddcc8', '#70bfff', '#f4cf70'][b.id % 5];
}

function line(ctx, x1, y1, x2, y2) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

function dot(ctx, x, y, r) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, TAU);
  ctx.fill();
}

function arrow(ctx, x, y, dx, dy, ink) {
  const len = Math.hypot(dx, dy);
  if (len < 4) return;
  const size = Math.min(7, len * .35);
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(Math.atan2(dy, dx));
  ctx.strokeStyle = ctx.fillStyle = ink;
  ctx.lineWidth = 1.6;
  line(ctx, 0, 0, len - size, 0);
  ctx.beginPath();
  ctx.moveTo(len, 0);
  ctx.lineTo(len - size, -size * .5);
  ctx.lineTo(len - size, size * .5);
  ctx.fill();
  ctx.restore();
}

export class Viewport {
  constructor(canvas, meta) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.meta = meta;
    this.zoom = 1;
    this.cx = this.cy = 0;
    this.resize();
  }

  resize() {
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    const ratio = Math.min(3, window.devicePixelRatio || 1);
    this.canvas.width = this.width * ratio;
    this.canvas.height = this.height * ratio;
    this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  fit(frame) {
    let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
    const include = (x0, y0, x1, y1) => {
      left = Math.min(left, x0);
      right = Math.max(right, x1);
      bottom = Math.min(bottom, y0);
      top = Math.max(top, y1);
    };
    for (const b of frame.colliders) {
      const c = Math.abs(Math.cos(b.a)), s = Math.abs(Math.sin(b.a));
      const w = b.w * c + b.h * s, h = b.h * c + b.w * s;
      include(b.x - w, b.y - h, b.x + w, b.y + h);
    }
    this.meta.walls.forEach((wall, id) => {
      if (this.meta.wallBirth[id] <= frame.tick && this.meta.wallEnd[id] > frame.tick)
        include(...wall.map(x => x / ONE));
    });
    for (const j of this.meta.joints) {
      if (j.b >= 0) continue;
      const [x, y] = j.pb.map(v => v / ONE);
      const body = frame.byId.get(j.a);
      if (!body) continue;
      if ((j.kind === 'prismatic' || j.kind === 'wheel') && j.limits) {
        const angle = j.params[0] / ONE;
        const c = Math.cos(body.a), s = Math.sin(body.a);
        const ax = body.x + (j.pa[0] * c - j.pa[1] * s) / ONE;
        const ay = body.y + (j.pa[0] * s + j.pa[1] * c) / ONE;
        for (const q of j.limits) {
          for (const part of body.parts) {
            const u = x + q / ONE * Math.cos(angle) + part.x - ax;
            const v = y + q / ONE * Math.sin(angle) + part.y - ay;
            const ca = Math.abs(Math.cos(part.a)), sa = Math.abs(Math.sin(part.a));
            const w = part.w * ca + part.h * sa, h = part.h * ca + part.w * sa;
            include(u - w, v - h, u + w, v + h);
          }
        }
      } else {
        let radius = 0;
        for (const part of body.parts) {
          radius = Math.max(radius, Math.hypot(part.x - x, part.y - y) + Math.hypot(part.w, part.h));
        }
        include(x - radius, y - radius, x + radius, y + radius);
      }
    }
    if (!Number.isFinite(left)) include(-5, -3, 5, 3);
    this.cx = (left + right) / 2;
    this.cy = (top + bottom) / 2;
    this.base = Math.max(.0001, Math.min(this.width * .86 / (right - left),
      Math.max(10, this.height - 128) * .89 / (top - bottom)));
    this.zoom = 1;
  }

  get scale() { return this.base * this.zoom; }
  X(x) { return this.width / 2 + (x - this.cx) * this.scale; }
  Y(y) { return this.height / 2 + 12 - (y - this.cy) * this.scale; }

  zoomAt(factor, x = this.width / 2, y = this.height / 2 + 12) {
    const old = this.scale;
    this.zoom = clamp(this.zoom * factor, .025, 10000);
    const diff = 1 / old - 1 / this.scale;
    this.cx += (x - this.width / 2) * diff;
    this.cy -= (y - this.height / 2 - 12) * diff;
  }

  pick(frame, screenX, screenY) {
    for (let i = frame.colliders.length - 1; i >= 0; --i) {
      const b = frame.colliders[i];
      const dx = screenX - this.X(b.x), dy = this.Y(b.y) - screenY;
      const c = Math.cos(b.a), s = Math.sin(b.a);
      if (b.poly) {
        if (contains(b.poly, (dx * c + dy * s) / this.scale, (dy * c - dx * s) / this.scale)) return b.id;
        continue;
      }
      const x = Math.abs(dx * c + dy * s), y = Math.abs(dy * c - dx * s);
      const h = Math.max(3, b.h * this.scale);
      if (b.shape === 'box') {
        if (x <= Math.max(3, b.w * this.scale) && y <= h) return b.id;
      } else if (Math.hypot(Math.max(0, x - (b.w - b.h) * this.scale), y) <= h) return b.id;
    }
    return null;
  }

  grid() {
    const ctx = this.ctx;
    const raw = 65 / this.scale;
    const power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].find(n => n * power >= raw) * power;
    const pixels = step * this.scale;
    el('scaleText').textContent = Number(step.toPrecision(4)) + ' u';
    el('scaleLine').style.width = pixels + 'px';
    el('zoom').textContent = Math.round(this.zoom * 100) + '%';
    if (!on('grid')) return;
    const ox = this.X(0) % pixels, oy = this.Y(0) % pixels;
    ctx.lineWidth = 1;
    ctx.strokeStyle = '#8199b512';
    for (let x = ox; x < this.width; x += pixels) {
      const p = Math.round(x) + .5;
      line(ctx, p, 0, p, this.height);
    }
    for (let y = oy; y < this.height; y += pixels) {
      const p = Math.round(y) + .5;
      line(ctx, 0, p, this.width, p);
    }
    ctx.fillStyle = '#9bb4cf36';
    for (let x = ox; x < this.width; x += pixels / 2)
      for (let y = oy; y < this.height; y += pixels / 2)
        ctx.fillRect(Math.round(x), Math.round(y), 1.5, 1.5);
    ctx.strokeStyle = '#92abb733';
    line(ctx, this.X(0), 0, this.X(0), this.height);
    line(ctx, 0, this.Y(0), this.width, this.Y(0));
  }

  segment(id, sensor, active, marked) {
    const [, , ax, ay, bx, by] = this.meta.edges[id];
    const x = this.X(ax / ONE), y = this.Y(ay / ONE);
    const u = this.X(bx / ONE), v = this.Y(by / ONE);
    const length = Math.hypot(u - x, v - y);
    if (!length) return;
    const nx = (v - y) / length, ny = (x - u) / length;
    const ctx = this.ctx;
    ctx.save();
    ctx.lineCap = 'round';
    if (!sensor && !marked) {
      ctx.strokeStyle = '#34475c';
      ctx.lineWidth = 5;
      line(ctx, x - 3 * nx, y - 3 * ny, u - 3 * nx, v - 3 * ny);
    }
    if (sensor) ctx.setLineDash([6, 4]);
    ctx.lineWidth = marked || active ? 3 : 2;
    ctx.strokeStyle = marked ? '#f6df73' : sensor ? '#ccadff' : '#93bdde';
    line(ctx, x, y, u, v);
    if (!marked && on('terrain')) {
      ctx.setLineDash([]);
      const mx = (x + u) / 2, my = (y + v) / 2;
      ctx.fillStyle = '#b7d8f1';
      for (const [cx, cy] of [[x, y], [u, v]]) {
        ctx.beginPath();
        ctx.arc(cx, cy, 2.8, 0, TAU);
        ctx.fill();
      }
      if (length > 24) arrow(ctx, mx, my, nx * 17, ny * 17, '#89d6ea');
      if (length > 45) {
        ctx.font = '11px Consolas, monospace';
        ctx.textAlign = 'center';
        ctx.fillText('W' + id, mx + nx * 28, my + ny * 28 + 4);
      }
    }
    ctx.restore();
  }

  wall(rect, sensor, active) {
    const ctx = this.ctx;
    const [l, b, r, t] = rect.map(v => v / ONE);
    const x = this.X(l), y = this.Y(t);
    const w = Math.max(1, this.X(r) - x), h = Math.max(1, this.Y(b) - y);
    const x0 = Math.max(x, 0), x1 = Math.min(this.width, x + w);
    const y0 = Math.max(y, 0), y1 = Math.min(this.height, y + h);
    if (x1 < x0 || y1 < y0) return;
    ctx.save();
    if (sensor) {
      ctx.fillStyle = active ? '#bc9cff66' : '#bc9cff18';
      ctx.strokeStyle = '#ccadff';
      ctx.setLineDash([6, 4]);
      ctx.fillRect(x, y, w, h);
      ctx.strokeRect(x, y, w, h);
      ctx.restore();
      return;
    }
    ctx.fillStyle = '#27323f';
    ctx.strokeStyle = '#738193';
    ctx.lineWidth = 1;
    ctx.fillRect(x, y, w, h);
    ctx.strokeRect(x, y, w, h);
    ctx.beginPath();
    ctx.rect(x, y, w, h);
    ctx.clip();
    ctx.strokeStyle = '#425062';
    const offset = (x0 + y0) % 10;
    for (let i = x0 - offset; i < x1 + y1 - y0; i += 10)
      line(ctx, i, y0, i - (y1 - y0), y1);
    ctx.restore();
  }

  body(b, selected, marked, active) {
    const ctx = this.ctx;
    const x = this.X(b.x), y = this.Y(b.y);
    const w = Math.max(.6, b.w * this.scale), h = Math.max(.6, b.h * this.scale);
    if (x < -w-h || x > this.width+w+h || y < -w-h || y > this.height+w+h) return;
    const outline = b.poly?.seams != null;
    const split = outline && on('pieces');
    const ink = color(b);
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(-b.a);
    ctx.fillStyle = ink + (selected ? '83' : b.sleep && !b.kind ? '24' : '53');
    ctx.strokeStyle = marked ? '#ffed97' : ink;
    ctx.lineWidth = selected || marked ? 2 : 1.35;
    if (b.filter[3]) {
      ctx.fillStyle = active ? '#bc9cff66' : '#bc9cff18';
      ctx.strokeStyle = marked ? '#ffed97' : '#ccadff';
      ctx.setLineDash([6, 4]);
    }
    ctx.beginPath();
    if (b.poly) polygonPath(ctx, b.poly, this.scale);
    else if (b.shape === 'polygon') {
      // The canonical hull arrives in the first replay batch.
      ctx.setLineDash([3, 5]);
      ctx.fillStyle = 'transparent';
      ctx.rect(-w, -h, w * 2, h * 2);
    }
    else if (b.shape === 'circle') ctx.arc(0, 0, h, 0, TAU);
    else if (b.shape === 'capsule') ctx.roundRect(-w, -h, w * 2, h * 2, h);
    else ctx.rect(-w, -h, w * 2, h * 2);
    ctx.fill();
    if (outline) outlineEdges(ctx, b.poly, this.scale, split);
    else ctx.stroke();
    ctx.setLineDash([]);
    if (b.poly) hullOverlay(ctx, b.poly, this.scale);
    else if (b.shape !== 'polygon' && Math.min(w, h) > 5) {
      ctx.lineWidth = 2.5;
      line(ctx, -Math.min(6, w / 2), -h + 3, Math.min(6, w / 2), -h + 3);
    }
    if (selected && (!outline || split)) {
      ctx.strokeStyle = '#eff5ff';
      ctx.lineWidth = 1.7;
      const d = Math.min(10, w + 3, h + 3);
      for (const i of [-1, 1]) for (const j of [-1, 1]) {
        const u = i * (w + 5), v = j * (h + 5);
        ctx.beginPath();
        ctx.moveTo(u - i * d, v);
        ctx.lineTo(u, v);
        ctx.lineTo(u, v - j * d);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  motion(b) {
    const ctx = this.ctx;
    const x = this.X(b.x), y = this.Y(b.y);
    const w = b.w * this.scale, h = b.h * this.scale;
    if (on('centers')) {
      ctx.strokeStyle = '#eefbff';
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, TAU);
      ctx.stroke();
      line(ctx, x - 8, y, x + 8, y);
      line(ctx, x, y - 8, x, y + 8);
    }
    if (on('ids') && Math.min(w, h) >= 8) {
      ctx.font = 'bold 12px Consolas, monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = '#f0f6ff';
      ctx.fillText(b.id, x, y - (on('centers') ? 15 : 0));
    }
    if (on('forces')) {
      for (const {fx, fy, rx, ry} of b.forces) {
        const length = Math.hypot(fx, fy);
        if (!length) continue;
        const scale = clamp(Math.sqrt(length) * 6, 20, 130) / length;
        const px = this.X(b.x + rx), py = this.Y(b.y + ry);
        ctx.fillStyle = '#ff82c6';
        dot(ctx, px, py, 3.5);
        arrow(ctx, px, py, fx * scale, -fy * scale, '#ff82c6');
      }
    }
    if (on('vectors')) {
      const length = Math.hypot(b.vx, b.vy);
      const factor = Math.min(this.scale * .24, 175 / Math.max(length, .00001));
      if (length * factor > 5) {
        const dx = b.vx / length, dy = -b.vy / length;
        const pad = on('ids') ? 11 : 0;
        arrow(ctx, x + dx * pad, y + dy * pad, b.vx * factor, -b.vy * factor, '#ffdc94');
      }
    }
  }

  trail(frame, history, selected) {
    const ctx = this.ctx;
    const start = frame.tick - 90;
    const b = frame.byId.get(selected);
    if (!b) return;
    ctx.fillStyle = color(b);
    for (let t = frame.tick - 1; t >= start; t -= 3) {
      const p = history.get(t)?.byId.get(selected);
      if (!p) break;
      ctx.globalAlpha = .65 * (t - start) / 90;
      dot(ctx, this.X(p.x), this.Y(p.y), 2);
    }
    ctx.globalAlpha = 1;
  }

  surface(x, y, angle, width, material) {
    const [speed, length, oneWay] = material;
    const ctx = this.ctx;
    ctx.save();
    ctx.translate(this.X(x), this.Y(y));
    ctx.rotate(-angle);
    const half = width * this.scale / 2;
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = oneWay ? '#75f1cd' : speed ? '#ffcb71' : '#bc9cff';
    if (speed || oneWay || length) line(ctx, -half, 0, half, 0);
    const count = clamp(Math.floor(half / 20), 1, 48);
    for (let i = 0; i < count; i++) {
      const u = half * ((2 * i + 1) / count - 1);
      if (oneWay) arrow(ctx, u, -3, 0, -11, '#75f1cd');
      if (speed) arrow(ctx, u - Math.sign(speed) * 8, 6, Math.sign(speed) * 16, 0, '#ffcb71');
    }
    ctx.restore();
  }

  impacts(frame, history) {
    const ctx = this.ctx;
    ctx.save();
    ctx.strokeStyle = '#ffca74';
    ctx.lineWidth = 2;
    for (let age = 0; age < 10; age++) {
      const recent = age ? history.get(frame.tick - age) : frame;
      if (!recent?.IM.length) continue;
      ctx.globalAlpha = 1 - age / 10;
      for (const [, , , x, y, nx, ny, speed] of recent.IM) {
        const u = this.X(x / ONE), v = this.Y(y / ONE);
        const r = 5 + age * 1.7 + Math.min(12, speed / ONE);
        ctx.beginPath();
        ctx.arc(u, v, r, 0, TAU);
        ctx.stroke();
        arrow(ctx, u, v, r * nx / ONE, -r * ny / ONE, '#ffca74');
      }
    }
    ctx.restore();
  }

  contacts(frame) {
    const ctx = this.ctx;
    const mark = (x, y, nx, ny) => {
      const u = this.X(x), v = this.Y(y);
      ctx.fillStyle = '#ff937f';
      dot(ctx, u, v, 3);
      arrow(ctx, u, v, nx * 17, -ny * 17, '#ff937f');
    };
    const features = new Map();
    if (on('features')) {
      for (const [a, b, wall, first, second] of frame.K)
        features.set([a, b, wall].join(), [first, second]);
    }
    for (const [a, b, wall, x, y, nx, ny] of frame.P) {
      if (on('normals')) mark(x / ONE, y / ONE, nx / ONE, ny / ONE);
      const feature = features.get([a, b, wall].join())?.shift();
      if (feature >= 0) {
        ctx.fillStyle = '#ffddac';
        ctx.font = 'bold 11px Consolas, monospace';
        ctx.textAlign = 'left';
        ctx.fillText('#' + feature, this.X(x / ONE) + 5, this.Y(y / ONE) - 8);
      }
    }
    if (!on('normals')) return;
    // Legacy C rows contain only an axis and side. Draw the overlap midpoint.
    for (const [a, b, wall, vertical, sign] of frame.C) {
      const owner = frame.byId.get(a), other = frame.byId.get(b);
      const r = wall ? this.meta.walls[b]?.map(v => v / ONE)
        : other && [other.x - other.w, other.y - other.h, other.x + other.w, other.y + other.h];
      if (!owner || !r) continue;
      const x = (Math.max(r[0], owner.x - owner.w) + Math.min(r[2], owner.x + owner.w)) / 2;
      const y = (Math.max(r[1], owner.y - owner.h) + Math.min(r[3], owner.y + owner.h)) / 2;
      mark(x, y, vertical ? 0 : sign, vertical ? sign : 0);
    }
  }

  queries(frame) {
    const ctx = this.ctx;
    ctx.save();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = ctx.fillStyle = '#f6df73';
    for (const [index] of frame.U) {
      const [, kind, ...raw] = this.meta.queries[index];
      const [x, y, a, b, angle, ex, ey] = raw.map(v => v / ONE);
      const u = this.X(x), v = this.Y(y);
      ctx.setLineDash([5, 4]);
      if (kind === 'distance') {
        const [, distance, ax, ay, bx, by] = frame.A.find(row => row[0] === index);
        const l = this.X(ax / ONE), t = this.Y(ay / ONE), r = this.X(bx / ONE), b = this.Y(by / ONE);
        line(ctx, l, t, r, b);
        dot(ctx, l, t, 3);
        dot(ctx, r, b, 3);
        ctx.textAlign = 'center';
        ctx.font = 'bold 12px Consolas, monospace';
        ctx.fillText((distance / ONE).toFixed(3) + ' u', (l + r) / 2, (t + b) / 2 - 10);
      } else if (kind === 'circle') {
        ctx.beginPath();
        ctx.arc(u, v, a * this.scale, 0, TAU);
        ctx.stroke();
      } else if (kind === 'point') {
        dot(ctx, u, v, 4);
      } else if (kind === 'aabb') {
        ctx.strokeRect(u, v, this.X(a) - u, this.Y(b) - v);
      } else if (kind.startsWith('ray')) {
        line(ctx, u, v, this.X(a), this.Y(b));
      } else {
        const outline = (px, py) => {
          ctx.save();
          ctx.translate(this.X(px), this.Y(py));
          ctx.rotate(-angle);
          ctx.strokeRect(-a * this.scale, -b * this.scale, 2 * a * this.scale, 2 * b * this.scale);
          ctx.restore();
        };
        outline(x, y);
        if (kind.startsWith('cast')) {
          outline(ex, ey);
          line(ctx, u, v, this.X(ex), this.Y(ey));
          for (const [id, , , , cx, cy] of frame.H)
            if (id === index) outline(cx / ONE, cy / ONE);
        }
      }
    }
    ctx.setLineDash([]);
    for (const [, , , , , , x, y, nx, ny] of frame.H) {
      const u = this.X(x / ONE), v = this.Y(y / ONE);
      dot(ctx, u, v, 4);
      arrow(ctx, u, v, nx / ONE * 25, -ny / ONE * 25, '#f6df73');
    }
    ctx.restore();
  }

  pickJoint(frame, x, y) {
    if (!on('joints')) return null;
    for (const j of frame.joints) {
      if (Math.hypot(x - this.X(j.ax), y - this.Y(j.ay)) < 10 ||
          Math.hypot(x - this.X(j.bx), y - this.Y(j.by)) < 10) return j.id;
    }
    return null;
  }

  joint(j, frame, selected) {
    const ctx = this.ctx;
    const x = this.X(j.ax), y = this.Y(j.ay), u = this.X(j.bx), v = this.Y(j.by);
    const ink = selected ? '#ffdc94' : '#c4d7ed';
    const mint = '#68e0c2';
    ctx.save();
    ctx.strokeStyle = ink + '70';
    ctx.lineWidth = 1.5;
    const a = frame.byId.get(j.a), b = frame.byId.get(j.b);
    if (a) line(ctx, this.X(a.x), this.Y(a.y), x, y);
    if (b) line(ctx, this.X(b.x), this.Y(b.y), u, v);
    ctx.lineWidth = selected ? 2.5 : 1.7;
    ctx.strokeStyle = ink;
    if (j.kind === 'gear') {
      const ratio = j.params[0] / ONE;
      const distance = Math.hypot(x - u, y - v);
      const r = distance / (1 + Math.abs(ratio));
      ctx.setLineDash([4, 5]);
      line(ctx, x, y, u, v);
      ctx.setLineDash([]);
      for (const [cx, cy, radius, angle] of [[x, y, r, a.a], [u, v, distance - r, b.a]]) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(-angle);
        ctx.beginPath();
        ctx.arc(0, 0, radius, 0, 2 * Math.PI);
        ctx.stroke();
        const count = Math.max(6, Math.min(48, Math.round(radius * .42)));
        for (let i = 0; i < count; i++) {
          line(ctx, radius, 0, radius + 4, 0);
          ctx.rotate(2 * Math.PI / count);
        }
        line(ctx, 0, 0, radius, 0);
        ctx.restore();
      }
    } else if (j.kind === 'spring' || (j.kind === 'wheel' && j.params[2] > 0)) {
      const size = Math.hypot(x - u, y - v);
      ctx.save();
      ctx.translate(u, v);
      ctx.rotate(Math.atan2(y - v, x - u));
      ctx.beginPath();
      ctx.moveTo(0, 0);
      for (let i = 1; i < 20; ++i) ctx.lineTo(size * i / 20, (i % 2 ? 1 : -1) * Math.min(5, size / 12));
      ctx.lineTo(size, 0);
      ctx.stroke();
      ctx.restore();
    } else {
      if (j.kind === 'rope' && j.q < j.params[0] / ONE - .001) ctx.setLineDash([4, 5]);
      line(ctx, u, v, x, y);
      ctx.setLineDash([]);
    }
    if (!b) {
      line(ctx, u - 9, v + 9, u + 9, v + 9);
      line(ctx, u - 9, v + 9, u, v);
      line(ctx, u + 9, v + 9, u, v);
    }
    if (on('drives')) this.drive(j, x, y, u, v, mint, a.a);
    if (j.kind === 'weld') ctx.strokeRect(x - 7, y - 7, 14, 14);
    for (const [px, py] of [[u, v], [x, y]]) {
      ctx.fillStyle = '#121923';
      dot(ctx, px, py, 6);
      ctx.fillStyle = ink;
      dot(ctx, px, py, 3.6);
    }
    if (selected) {
      ctx.fillStyle = ink;
      ctx.font = 'bold 11px Consolas, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('J' + j.id, x + 9, y - 10);
    }
    ctx.restore();
  }

  drive(j, x, y, u, v, mint, angle) {
    const ctx = this.ctx;
    const wheel = j.kind === 'wheel';
    const servo = ['servo', 'limited-servo'].includes(j.motor?.[0]);
    const target = j.motor?.[0] === 'brake' ? 0 : j.rampSpeed ?? (j.motor?.[1] ?? 0) / ONE;
    const sign = Math.sign(servo ? (wheel ? j.effort : target - j.q) : target);
    ctx.save();
    ctx.strokeStyle = '#ffbc75';
    ctx.lineWidth = 2;
    if (j.kind === 'prismatic' || wheel) {
      ctx.save();
      const stops = j.limits ? j.limits.map(q => q / ONE * this.scale) : [-50, 50];
      ctx.translate(u, v);
      ctx.rotate(Math.atan2(-j.ny, j.nx));
      ctx.setLineDash([5, 5]);
      line(ctx, stops[0], 0, stops[1], 0);
      ctx.setLineDash([]);
      if (j.limits) for (const d of stops) line(ctx, d, -9, d, 9);
      if (wheel) {
        const rest = j.params[1] / ONE * this.scale;
        ctx.strokeStyle = mint;
        line(ctx, rest, -7, rest, 7);
      } else if (servo) {
        ctx.strokeStyle = mint;
        line(ctx, target * this.scale, -13, target * this.scale, 13);
      }
      if (sign && !wheel) arrow(ctx, j.q * this.scale, -15, sign * 32, 0, mint);
      ctx.restore();
    }
    if (j.kind === 'revolute' || wheel) {
      ctx.translate(x, y);
      ctx.rotate(-j.reference);
      if (!wheel && j.limits) {
        ctx.beginPath();
        ctx.arc(0, 0, 27, -j.limits[1] / ONE, -j.limits[0] / ONE);
        ctx.stroke();
        for (const q of j.limits) {
          const c = Math.cos(q / ONE), s = -Math.sin(q / ONE);
          line(ctx, 22 * c, 22 * s, 33 * c, 33 * s);
        }
      }
      if (servo) { ctx.fillStyle = mint; dot(ctx, 27 * Math.cos(target), -27 * Math.sin(target), 4); }
      ctx.rotate(wheel ? j.reference - angle : -j.q);
      line(ctx, 6, 0, 22, 0);
      if (sign) {
        ctx.strokeStyle = mint;
        ctx.beginPath();
        ctx.arc(0, 0, 17, sign * 1.8, 0, sign > 0);
        ctx.stroke();
        arrow(ctx, 17, 0, 0, -sign * 8, mint);
      }
    }
    ctx.restore();
  }

  draw(frame, history, selected, follow, selectedJoint, selectedCollider) {
    const b = frame.byId.get(selected);
    if (follow && b) { this.cx = b.x; this.cy = b.y; }
    this.ctx.clearRect(0, 0, this.width, this.height);
    this.grid();
    const bodies = new Set(), walls = new Set();
    for (const [a, b, wall] of frame.S) {
      bodies.add(a);
      (wall ? walls : bodies).add(b);
    }
    this.meta.walls.forEach((r, id) => {
      if (this.meta.wallBirth[id] > frame.tick || this.meta.wallEnd[id] <= frame.tick) return;
      const sensor = frame.wallFilters[id][3];
      if (this.meta.edges[id]) this.segment(id, sensor, walls.has(id), false);
      else this.wall(r, sensor, walls.has(id));
      if (on('materials') && frame.wallMaterials[id] && !sensor && !this.meta.edges[id]) {
        this.surface((r[0] + r[2]) / (2 * ONE), r[3] / ONE, 0, (r[2] - r[0]) / ONE, frame.wallMaterials[id]);
      }
    });
    if (on('trail')) this.trail(frame, history, selected);
    const marked = new Set();
    if (on('queries')) {
      for (const [, wall, id] of [...frame.O, ...frame.H]) {
        if (!wall) marked.add(id);
        else if (this.meta.edges[id]) this.segment(id, false, false, true);
        else {
          const [l, b, r, t] = this.meta.walls[id].map(v => v / ONE);
          this.ctx.strokeStyle = '#f6df73';
          this.ctx.lineWidth = 2;
          this.ctx.strokeRect(this.X(l), this.Y(t), (r-l)*this.scale, (t-b)*this.scale);
        }
      }
    }
    for (const part of frame.colliders) {
      const whole = part.poly?.seams != null && !on('pieces');
      const highlight = whole ? part.owner === selected : part.id === selectedCollider;
      this.body(part, highlight, marked.has(part.id), bodies.has(part.id));
      if (on('materials') && part.material && !part.filter[3] && part.shape === 'box') {
        this.surface(part.x - part.h * Math.sin(part.a), part.y + part.h * Math.cos(part.a),
                     part.a, part.w * 2, part.material);
      }
    }
    for (const body of frame.bodies) this.motion(body);
    if (on('normals') || on('features')) this.contacts(frame);
    if (on('hitRings')) this.impacts(frame, history);
    if (on('joints')) {
      for (const j of frame.joints) this.joint(j, frame, j.id === selectedJoint);
    }
    if (on('queries')) this.queries(frame);
  }
}
