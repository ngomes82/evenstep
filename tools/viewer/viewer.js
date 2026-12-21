import { ONE, Viewport, color } from './viewport.js';

const el = id => document.getElementById(id);
const text = (id, value) => {
  const node = el(id);
  if (node.textContent !== String(value)) node.textContent = String(value);
};
const rate = 60;
const history = new Map();
let meta, view, preview, selected = 0, follow = false, capacity;
let selectedJoint = 0, selectedCollider = 0;
const polygons = new Map();
let massTick = -1, massSnapshot = new Map();

function geometry({G, V, I, M, X, tick, resolved}) {
  if (resolved) {
    Object.assign(meta, resolved);
    capacity = bufferCapacity();
  }
  polygons.clear();
  massTick = tick;
  massSnapshot = new Map(M);
  for (const [id, ...part] of I) meta.parts[id] = part;
  for (const [id, area, mass, cx, cy, radius] of G) {
    meta.parts[id][6] = mass;
    polygons.set(id, {area: area / ONE, mass: mass / ONE, radius: radius / ONE,
                      cx: cx / ONE, cy: cy / ONE, vertices: [], w: 0, h: 0});
  }
  for (const [id, , x, y, nx, ny] of V) {
    const p = polygons.get(id);
    p.vertices.push({x: x / ONE, y: y / ONE, nx: nx / ONE, ny: ny / ONE});
    p.w = Math.max(p.w, Math.abs(x / ONE) + p.radius);
    p.h = Math.max(p.h, Math.abs(y / ONE) + p.radius);
  }
  for (const [id, , mask] of X) polygons.get(id).seams = mask;
}
let tick = 0, newest = -1, oldest = 0, done = false, failure = null;
let playing = true, dirty = true, pendingStep = false, previousTime = 0, carry = 0;

function time(t) {
  const n = Math.floor(t * 100 / rate);
  const two = x => String(x).padStart(2, '0');
  return two(Math.floor(n / 6000)) + ':' + two(Math.floor(n / 100) % 60) + '.' + two(n % 100);
}

function decode(frame) {
  if (frame.snapshot) geometry(frame);
  const motion = new Map((frame.BM ?? []).map(([id, ...values]) => [id, values]));
  const rotation = new Map(frame.R.map(r => [r[0], r]));
  const frozen = new Set(frame.F.flat());
  frame.bodies = frame.B.map(([id, x, y, vx, vy, island, quiet, sleep]) => {
    const [, a, spin, inertia] = rotation.get(id) || [id, 0, 0];
    const [kind, scale, linear, angular] = frame.BM
      ? motion.get(id) ?? [0, ONE, 0, 0] : meta.motion[id];
    const poly = polygons.get(meta.primary[id]);
    const [, , , , w, h, , restitution] = meta.bodies[id];
    const idle = kind === 1 || (kind === 2 && !vx && !vy && !spin);
    return {id, x: x / ONE, y: y / ONE, vx: kind === 1 ? 0 : vx / ONE, vy: kind === 1 ? 0 : vy / ONE,
            a: a / ONE, spin: kind === 1 ? 0 : spin / ONE, w: poly?.w ?? w / ONE, h: poly?.h ?? h / ONE,
            mass: 0, restitution, friction: meta.friction, parts: [], kind,
            gravityScale: scale / ONE, linear: linear / ONE, angular: angular / ONE,
            forces: [], fx: 0, fy: 0, commandKind: meta.motion[id][0],
            inertia: inertia == null ? null : Number(inertia) / ONE, locks: meta.locks[id],
            island, quiet, sleep: frame.BM ? sleep : Number(idle), frozen: frozen.has(id)};
  });
  frame.byId = new Map(frame.bodies.map(b => [b.id, b]));
  frame.colliders = [];
  meta.parts.forEach(([owner, ox, oy, angle, w, h, mass], id) => {
    if (meta.partBirth[id] > frame.tick || meta.partEnd[id] <= frame.tick) return;
    const body = frame.byId.get(owner);
    if (!body) return;
    const c = Math.cos(body.a), s = Math.sin(body.a);
    const poly = polygons.get(id);
    const part = {id, owner, ox: ox / ONE, oy: oy / ONE, localAngle: angle / ONE,
      x: body.x + (ox * c - oy * s) / ONE, y: body.y + (ox * s + oy * c) / ONE,
      a: body.a + angle / ONE, w: poly?.w ?? w / ONE, h: poly?.h ?? h / ONE,
      poly, shape: meta.shapes[id], filter: meta.filters[id], surface: meta.surfaces[id],
      material: meta.materials[id],
      mass: mass / ONE, sleep: body.sleep, frozen: body.frozen, kind: body.kind};
    body.mass += part.mass;
    body.parts.push(part);
    frame.colliders.push(part);
  });
  frame.byCollider = new Map(frame.colliders.map(c => [c.id, c]));
  for (const body of frame.bodies) {
    if (massSnapshot.has(body.id)) body.mass = massSnapshot.get(body.id) / ONE;
  }
  frame.joints = frame.J.map(([id, ...row]) => {
    const [ax, ay, bx, by, nx, ny, q, reference, fx, fy, torque, effort] = row.map(v => v / ONE);
    return {...meta.joints[id], id, ax, ay, bx, by, nx, ny, q, reference, fx, fy, torque, effort};
  });
  const joints = new Map(frame.joints.map(j => [j.id, j]));
  for (const [id, speed] of frame.JM) joints.get(id).rampSpeed = speed / ONE;
  delete frame.J;
  frame.gravity = meta.gravity / ONE;
  frame.wallFilters = meta.wallFilters;
  frame.wallMaterials = meta.wallMaterials;
  const rules = new Map();
  function rule(action, a, b, mode, ...surface) {
    const wall = action === 'wall-rule';
    if (!wall && a < b) [a, b] = [b, a];
    const key = [wall, a, b].join();
    if (mode === 'default') rules.delete(key);
    else rules.set(key, {wall, a, b, mode, surface});
  }
  for (const spec of meta.rules) rule(...spec);
  frame.activity = [];
  for (const [id, step, fx, fy, torque] of frame.JB) {
    frame.activity.push('Joint ' + id + ' broke · step ' + step + ' · F '
      + (Math.hypot(fx, fy) / ONE).toFixed(2) + ' · τ ' + (torque / ONE).toFixed(2));
  }
  for (const [a, b, wall, , , , , speed, impulse] of frame.IM) {
    frame.activity.push('Hit C' + a + ' / ' + (wall ? 'wall ' : 'C') + b + ' · '
      + (speed / ONE).toFixed(2) + ' u/s · J ' + (Number(impulse) / ONE / ONE).toFixed(2));
  }
  if (frame.sensorLimits) frame.activity.push('Unresolved sensor sweeps · ' + frame.sensorLimits);
  for (const [t, action, id, ...args] of meta.events) {
    if (t > frame.tick) break;
    if (t === frame.tick) frame.activity.push(action === 'gravity' ? 'Gravity changed' : action + ' ' + id);
    if (action === 'gravity') frame.gravity = id / ONE;
    if (action === 'lock' && frame.byId.has(id)) frame.byId.get(id).locks = args[0];
    const j = joints.get(id);
    if (j) {
      if (['servo', 'motor', 'drive', 'brake', 'ramp', 'limited-servo'].includes(action)) j.motor = [action, ...args];
      if (action === 'break') j.thresholds = args;
      if (action === 'ratio') j.params = args;
      if (action === 'stop') j.motor = null;
      if (action === 'limits') j.limits = args;
      if (action === 'unlimit') j.limits = null;
      if (action === 'length' || action === 'tune') {
        j.params = [...j.params];
        const index = (j.kind === 'wheel' ? 1 : 0) + (action === 'tune' ? 1 : 0);
        j.params.splice(index, args.length, ...args);
      }
    }
    const body = frame.byId.get(id), part = frame.byCollider.get(id);
    if (body && action === 'type' && body.commandKind !== args[0]) {
      body.commandKind = args[0];
      body.fx = body.fy = body.forces.length = 0;
    }
    if (t === frame.tick && body && body.commandKind === 0 && (action === 'force' || action === 'force-at')) {
      const [fx, fy, rx = 0, ry = 0] = args;
      body.forces.push({fx: fx / ONE, fy: fy / ONE, rx: rx / ONE, ry: ry / ONE});
      body.fx += fx / ONE;
      body.fy += fy / ONE;
    }
    if (action === 'material' && body) {
      if (t > massTick) body.mass = args[0] / ONE;
      body.restitution = args[1];
    }
    if (action === 'friction' && body) body.friction = args;
    if (action === 'filter' && part) part.filter = args;
    if (action === 'surface' && part) part.surface = args;
    if (action === 'contact-material' && part) part.material = args;
    if (action === 'wall-material') {
      if (frame.wallMaterials === meta.wallMaterials) frame.wallMaterials = meta.wallMaterials.slice();
      frame.wallMaterials[id] = args;
    }
    if (action === 'rule' || action === 'wall-rule') rule(action, id, ...args);
    if (action === 'wall-filter') {
      if (frame.wallFilters === meta.wallFilters) frame.wallFilters = meta.wallFilters.slice();
      frame.wallFilters[id] = args;
    }
  }
  frame.rules = [...rules.values()].filter(r => frame.byCollider.has(r.a) && (r.wall
    ? meta.wallEnd[r.b] > frame.tick : frame.byCollider.has(r.b)));
  for (const [a, b, wall, sensor, begin] of frame.E) {
    const name = sensor ? 'Sensor' : 'Contact';
    frame.activity.push(name + (begin ? ' begin' : ' end') + ' · C' + a + ' / ' + (wall ? 'wall ' : 'C') + b);
  }
  delete frame.B;
  delete frame.BM;
  delete frame.R;
  return frame;
}

function current() { return history.get(tick) || preview; }

// The size of a list can stay constant across a removal and an insertion.
// Compare slot IDs too, including when scrubbing back across the edit.
function syncOptions(menu, items, selectedId, label) {
  if (menu.options.length !== items.length ||
      items.some((item, i) => menu.options[i].value !== String(item.id))) {
    menu.replaceChildren(...items.map(item => new Option(label(item), item.id)));
  }
  if (selectedId !== null && menu.value !== String(selectedId)) menu.value = String(selectedId);
}

function inspectJoint(frame) {
  const list = frame.joints;
  const steps = meta.substeps ?? (list.length || frame.JB.length || (frame === preview && meta.joints.length) ? 4 : 1);
  text('description', [meta.mode.toUpperCase(), meta.method.toUpperCase(), '60 Hz',
    ...(steps > 1 ? [steps + ' substeps'] : [])].join(' · '));
  el('jointPanel').hidden = !list.length;
  if (!list.length) return;
  const menu = el('joint');
  const j = list.find(item => item.id === selectedJoint) || list[0];
  selectedJoint = j.id;
  syncOptions(menu, list, j.id, item => 'Joint ' + item.id + ' · ' + item.kind);
  const angular = ['revolute', 'weld', 'gear'].includes(j.kind);
  const measure = n => angular ? (n * 180 / Math.PI).toFixed(1) + '°' : n.toFixed(3) + ' u';
  text('ends', j.a + ' ↔ ' + (j.b < 0 ? 'World' : j.b));
  text('coordinateLabel', j.kind === 'gear' ? 'Phase error' : angular ? 'Angle' :
    ['prismatic', 'wheel'].includes(j.kind) ? 'Travel' : 'Length');
  text('coordinate', measure(j.q));
  text('limits', j.limits ? j.limits.map(v => measure(v / ONE)).join(' … ') :
    ['rope', 'spring', 'distance'].includes(j.kind) ? measure(j.params[0] / ONE) : '—');
  el('couplingLabel').hidden = el('coupling').hidden = !['wheel', 'gear'].includes(j.kind);
  text('couplingLabel', j.kind === 'gear' ? 'Ratio' : 'Rest / spring');
  text('coupling', j.kind === 'gear' ? (j.params[0] / ONE).toFixed(3) :
    j.kind === 'wheel' ? measure(j.params[1] / ONE) + ' / ' + (j.params[2] / ONE).toFixed(2) + ' Hz' : '—');
  text('thresholds', (j.thresholds || [0, 0]).map(x => x ? (x / ONE).toFixed(2) : '—').join(' / '));
  let drive = j.kind === 'spring' ? (j.params[1] / ONE).toFixed(2) + ' Hz' : 'Off';
  if (j.motor) {
    const [mode, value] = j.motor;
    const unit = j.kind === 'prismatic' ? ' u' : ' rad';
    const target = (value / ONE).toFixed(2);
    if (mode === 'drive') drive = 'Effort ' + target;
    else if (mode === 'brake') drive = 'Brake ≤ ' + target;
    else if (mode === 'ramp') drive = 'Ramp ' + (j.rampSpeed?.toFixed(2) ?? '—') + ' → ' + target + unit + '/s';
    else if (mode === 'motor') drive = 'Speed ' + target + unit + '/s';
    else {
      const position = j.kind === 'prismatic' ? measure(value / ONE) :
        (value / ONE * 180 / Math.PI).toFixed(1) + '°';
      drive = 'Servo ' + position + (j.motor[5] ? ' ≤ ' + (j.motor[5] / ONE).toFixed(2) + unit + '/s' : '');
    }
  }
  text('drive', drive);
  text('effort', j.motor ? j.effort.toFixed(3) : '—');
  text('reaction', j.fx.toFixed(2) + ', ' + j.fy.toFixed(2));
  text('reactionTorque', j.torque.toFixed(3));
}

function updateInspector(frame) {
  inspectJoint(frame);
  const bodies = frame.bodies;
  text('bodyCount', bodies.length);
  text('awakeCount', bodies.reduce((n, b) => n + !b.sleep, 0));
  text('contacts', frame === preview ? '—' : frame.P.length + frame.C.length);
  text('gravity', frame.gravity.toFixed(2));
  text('candidates', frame.Q?.[2] ?? frame.PW?.[2] ?? '—');
  text('impacts', frame.D?.[2] ?? frame.PW?.[7] ?? '—');
  el('profilePanel').hidden = !frame.PF;
  if (frame.PF) {
    const [ns, , substeps, flights, refreshes, solves, contacts, joints, visits] = frame.PF;
    text('stepTime', (ns / 1e6).toFixed(3) + ' ms');
    text('stepFlights', substeps + ' / ' + flights);
    text('stepSolves', refreshes + ' / ' + solves);
    text('stepRows', contacts + ' / ' + joints);
    text('rowVisits', visits.toLocaleString());
    text('stepIntervals', frame.PW[6].toLocaleString());
    text('stepCapacity', (frame.PM.reduce((sum, n) => sum + n, 0) / 1024).toFixed(1) + ' KiB');
  }
  text('hitCount', meta.report && frame !== preview ? frame.IM.length : '—');
  text('sensorCount', meta.report && frame !== preview ? frame.S.length : '—');
  el('hashLabel').hidden = el('stateHash').hidden = !frame.stateHash;
  text('stateHash', frame.stateHash ?? '');
  let message = '';
  for (let t = tick; t >= Math.max(oldest, tick - 44); --t) {
    const items = history.get(t)?.activity;
    if (items?.length) {
      message = items.slice(0, 3).map(item => t + '  ' + item).join('\n');
      if (items.length > 3) message += '\n+' + (items.length - 3) + ' more';
      break;
    }
  }
  text('activity', message);
  const menu = el('body');
  if (!frame.byId.has(selected)) {
    selected = bodies[0]?.id ?? null;
    setFollow(false);
  }
  syncOptions(menu, bodies, selected, b => 'Body ' + String(b.id).padStart(2, '0'));
  const body = frame.byId.get(selected);
  const parts = body?.parts ?? [];
  const part = parts.find(p => p.id === selectedCollider) ?? parts[0];
  selectedCollider = part?.id ?? null;
  const picker = el('collider');
  syncOptions(picker, parts, selectedCollider, p =>
    'Collider ' + p.id + (p.id === meta.primary[p.owner] ? ' · primary' : ''));
  picker.disabled = parts.length < 2;
  for (const node of document.querySelectorAll('.partInfo')) node.hidden = !part ||
    (parts.length === 1 && part.id === meta.primary[part.owner] && !part.localAngle);
  menu.disabled = el('follow').disabled = !body;
  el('swatch').style.background = part ? color(part) : 'transparent';
  text('state', !body ? 'No bodies' : frame === preview ? 'Initial' : body.frozen ? 'Limited'
    : body.kind === 1 ? 'Fixed' : body.kind === 2 ? (body.sleep ? 'Idle' : 'Moving')
    : body.sleep ? 'Sleeping' : 'Awake');
  el('state').style.color = body?.frozen ? '#ff9686' : body?.sleep ? '#a4b2c9' : '';
  const pair = (x, y) => x.toFixed(3) + ', ' + y.toFixed(3);
  text('position', body ? pair(body.x, body.y) : '—');
  text('bodyType', body ? ['Dynamic', 'Static', 'Kinematic'][body.kind] : '—');
  text('gravityScale', body?.kind === 0 ? body.gravityScale.toFixed(3) : '—');
  text('damping', body?.kind === 0 ? pair(body.linear, body.angular) : '—');
  text('force', body?.kind === 0 ? pair(body.fx, body.fy) : '—');
  text('velocity', body ? pair(body.vx, body.vy) : '—');
  text('angle', body ? (body.a * 180 / Math.PI).toFixed(1) + '°' : '—');
  text('spin', body ? body.spin.toFixed(3) + ' rad/s' : '—');
  text('mass', body ? body.mass.toFixed(3) : '—');
  text('inertia', body?.inertia == null ? '—' : body.inertia.toFixed(4));
  const poly = part?.poly;
  const shape = poly ? (poly.seams != null ? 'Piece · ' : poly.radius ? 'Rounded ' : '')
    + poly.vertices.length + '-gon' : part?.shape;
  const [speed, length, oneWay] = part?.material ?? [0, 0, 0];
  text('shape', part ? shape + (part.filter[3] ? ' · sensor' : oneWay ? ' · one-way' : '') : '—');
  text('beltSpeed', part ? (speed / ONE).toFixed(2) : '—');
  text('rollingLength', part ? (length / ONE).toFixed(4) : '—');
  const rules = frame.rules.filter(r => r.a === part?.id || (!r.wall && r.b === part?.id));
  text('rules', rules.map(r => (r.wall ? 'W' : 'C') + (r.a === part.id ? r.b : r.a) + ' ' + r.mode)
    .join(', ') || '—');
  const patches = frame.RM.filter(([a, b, wall]) => a === part?.id || (!wall && b === part?.id));
  for (const item of document.querySelectorAll('.patchInfo')) item.hidden = !patches.length;
  if (patches.length) {
    text('patchPeer', patches.map(([a, b, wall]) =>
      (wall ? 'W' : 'C') + (a === part.id ? b : a)).join(', '));
    text('patchMaterial', patches.map(([, , , belt, roll]) =>
      (belt / ONE).toFixed(2) + ' / ' + (roll / ONE).toFixed(4)).join(', '));
    text('patchImpulse', patches.map(([a, , , , , j]) =>
      ((a === part.id ? 1 : -1) * Number(j) / ONE ** 3).toFixed(5)).join(', '));
  }
  text('offset', part ? pair(part.ox, part.oy) : '—');
  text('localAngle', part ? (part.localAngle * 180 / Math.PI).toFixed(1) + '°' : '—');
  text('partMass', part ? part.mass.toFixed(3) : '—');
  const surface = part && (part.surface ?? [body.restitution, ...body.friction]);
  text('bounce', surface ? (surface[0] / ONE).toFixed(3) : '—');
  text('friction', surface ? pair(surface[1] / ONE, surface[2] / ONE) : '—');
  for (const item of document.querySelectorAll('.polygonInfo')) item.hidden = !poly;
  if (poly) {
    text('area', poly.area.toFixed(4));
    text('radius', poly.radius.toFixed(4));
    text('centroid', pair(poly.cx, poly.cy));
  }
  text('filter', part ? part.filter[0] + ' / ' + part.filter[1] : '—');
  text('island', body?.kind === 0 && frame !== preview ? body.island : '—');
  text('locks', body ? ['X', 'Y', 'Rotation'].filter((_, i) => body.locks & (1 << i)).join(', ') || 'None' : '—');
  el('warning').hidden = !frame.limited;
}

function render() {
  const frame = current();
  updateInspector(frame);
  view.draw(frame, history, selected, follow, selectedJoint, selectedCollider);
  text('elapsed', time(tick));
  text('tick', tick.toLocaleString('en-US'));
  const seek = el('seek');
  seek.min = oldest;
  seek.max = Math.max(meta.ticks, oldest + 1);
  seek.value = tick;
  const percent = v => (100 * Math.max(v - oldest, 0) / (seek.max - oldest)) + '%';
  seek.style.setProperty('--played', percent(tick));
  seek.style.setProperty('--loaded', percent(newest));
  seek.title = 'Buffered ticks ' + oldest + '–' + Math.max(newest, 0);
  seek.disabled = newest <= oldest;
  el('first').disabled = el('back').disabled = tick <= oldest;
  el('next').disabled = newest < 0 || (tick >= newest && done);
  el('play').disabled = done && newest <= oldest;
  el('playerIcon').setAttribute('href', playing ? '#i-pause' : '#i-play');
  el('play').setAttribute('aria-label', playing ? 'Pause' : 'Play');
  const state = el('status');
  let label, style = '';
  if (failure) { label = 'Source error'; style = 'error'; }
  else if (newest < 0) label = meta.source === 'Docker replay' ? 'Starting replay' : 'Waiting for frames';
  else if (done && tick >= newest) { label = 'Complete'; style = 'done'; }
  else if (!playing) label = 'Paused';
  else if (tick === newest) label = 'Buffering';
  else { label = meta.source === 'Recorded CSV' || done ? 'Playing' : 'Streaming'; style = 'playing'; }
  text('status', label);
  state.className = 'status ' + style;
  dirty = false;
}

function seekTo(value) {
  if (newest < 0) return;
  tick = Math.min(newest, Math.max(oldest, value));
  playing = pendingStep = false;
  carry = 0;
  dirty = true;
}

function step(n) {
  const wait = !done && tick === newest && n > 0;
  seekTo(tick + n);
  pendingStep = wait;
}

function toggle() {
  if (!playing && done && tick >= newest) tick = oldest;
  pendingStep = false;
  playing = !playing;
  carry = 0;
  dirty = true;
}

function setFollow(value) {
  follow = value;
  el('follow').setAttribute('aria-pressed', String(value));
  dirty = true;
}

function fit() {
  setFollow(false);
  view.fit(current());
}

function animate(now) {
  const dt = Math.min(150, now - previousTime);
  previousTime = now;
  if (playing && tick < newest) {
    carry += dt * rate * Number(el('speed').value) / 1000;
    if (carry >= 1) {
      tick = Math.min(newest, tick + Math.floor(carry));
      carry %= 1;
      dirty = true;
    }
  }
  if (playing && done && tick >= newest) {
    playing = false;
    dirty = true;
  }
  if (dirty) render();
  requestAnimationFrame(animate);
}

async function get(path) {
  const response = await fetch(path, {cache: 'no-store'});
  if (!response.ok) throw new Error('Viewer server returned HTTP ' + response.status);
  return response.json();
}

function fail(message) {
  failure = message;
  done = dirty = true;
  el('notice').hidden = false;
  text('notice', message);
  text('status', 'Source error');
  el('status').className = 'status error';
}

async function pump() {
  while (!done) {
    // Stop requesting frames while paused or reviewing the retained past.
    if (newest - tick >= Math.min(8, Math.floor(capacity / 3))) {
      await new Promise(resolve => setTimeout(resolve, 24));
      continue;
    }
    const response = await get('/frames?start=' + (newest + 1));
    if (response.geometry) geometry(response.geometry);
    for (const f of response.frames) {
      if (f.tick !== newest + 1) {
        // A second tab may have advanced beyond our server window.
        history.clear();
        oldest = tick = f.tick;
      }
      history.set(f.tick, decode(f));
      if (newest < 0 && response.geometry && view.zoom === 1 && !follow) view.fit(history.get(f.tick));
      newest = f.tick;
      while (history.size > capacity) history.delete(oldest++);
      if (tick < oldest) tick = oldest;
    }
    if (pendingStep && newest > tick) seekTo(tick + 1);
    done = response.done;
    if (response.error) fail(response.error);
    dirty = true;
  }
}

function controls() {
  el('play').onclick = toggle;
  el('back').onclick = () => step(-1);
  el('next').onclick = () => step(1);
  el('first').onclick = () => seekTo(oldest);
  el('seek').oninput = event => seekTo(Number(event.target.value));
  el('body').onchange = event => { selected = Number(event.target.value); dirty = true; };
  el('collider').onchange = event => { selectedCollider = Number(event.target.value); dirty = true; };
  el('joint').onchange = event => { selectedJoint = Number(event.target.value); dirty = true; };
  el('follow').onclick = () => setFollow(!follow);
  el('fit').onclick = fit;
  for (const input of document.querySelectorAll('.layers input')) input.onchange = () => { dirty = true; };
  const panel = visible => {
    el('inspector').hidden = !visible;
    el('panel').setAttribute('aria-expanded', String(visible));
  };
  const compact = matchMedia('(max-width: 850px)');
  panel(!compact.matches);
  compact.onchange = () => panel(!compact.matches);
  el('panel').onclick = () => panel(el('inspector').hidden);
  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.matches('input,select')) return;
    if (event.code === 'Space' && !event.target.matches('button')) toggle();
    else if (event.code === 'ArrowLeft') step(-1);
    else if (event.code === 'ArrowRight') step(1);
    else if (event.code === 'Home') seekTo(oldest);
    else if (event.code === 'End') seekTo(newest);
    else if (event.code === 'KeyF') fit();
    else if (event.code === 'Escape') panel(false);
    else return;
    event.preventDefault();
  });
  const canvas = el('world');
  let press;
  canvas.onpointerdown = e => {
    canvas.setPointerCapture(e.pointerId);
    press = {x: e.offsetX, y: e.offsetY, cx: view.cx, cy: view.cy, moved: false};
  };
  canvas.onpointermove = e => {
    if (!press) return;
    const dx = e.offsetX - press.x, dy = e.offsetY - press.y;
    if (Math.hypot(dx, dy) < 3 && !press.moved) return;
    press.moved = true;
    setFollow(false);
    view.cx = press.cx - dx / view.scale;
    view.cy = press.cy + dy / view.scale;
  };
  canvas.onpointerup = e => {
    if (press && !press.moved) {
      const joint = view.pickJoint(current(), e.offsetX, e.offsetY);
      const id = view.pick(current(), e.offsetX, e.offsetY);
      if (joint !== null || id !== null) {
        if (joint !== null) selectedJoint = joint;
        if (id !== null) {
          selectedCollider = id;
          selected = current().byCollider.get(id).owner;
        }
        if (compact.matches) panel(true);
        dirty = true;
      }
    }
    press = null;
  };
  canvas.onpointercancel = () => { press = null; };
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    view.zoomAt(Math.exp(-.0015 * e.deltaY), e.offsetX, e.offsetY);
    dirty = true;
  }, {passive: false});
  el('plus').onclick = () => { view.zoomAt(1.25); dirty = true; };
  el('minus').onclick = () => { view.zoomAt(.8); dirty = true; };
  new ResizeObserver(() => {
    view.resize();
    if (view.zoom === 1 && !follow) view.fit(current());
    dirty = true;
  }).observe(canvas);
}

function bufferCapacity() {
  return Math.max(12, Math.min(1801, Math.floor(150000 / Math.max(1, meta.parts.length + meta.joints.length))));
}

async function main() {
  meta = await get('/scene');
  document.title = meta.title + ' · Evenstep';
  text('title', meta.title);
  text('source', meta.source);
  text('total', '/ ' + meta.ticks.toLocaleString('en-US'));
  text('duration', time(meta.ticks));
  capacity = bufferCapacity();
  // Approximate the preview from the supplied masses until I rows arrive.
  // Density and rounding are resolved exclusively by the engine.
  const sums = meta.bodies.map(() => [0, 0, 0]);
  for (const [slot, [owner, x, y, , , , m]] of meta.parts.entries()) {
    if (meta.partBirth[slot]) continue;
    sums[owner][0] += x * m;
    sums[owner][1] += y * m;
    sums[owner][2] += m;
  }
  for (const part of meta.parts) {
    const [x, y, mass] = sums[part[0]];
    if (mass > 0) { part[1] -= x / mass; part[2] -= y / mass; }
  }
  // Show the supplied initial geometry while Bazel starts. The first
  // actual W frame replaces this preview, including contact and island data.
  preview = decode({tick: 0, F: [], P: [], C: [], O: [], H: [], U: [], E: [], S: [], J: [], JB: [], JM: [], K: [], A: [], IM: [], RM: [],
    B: meta.bodies.slice(0, meta.initialCount).map(([x, y, vx, vy], id) => [id, x, y, vx, vy, id, 0, 0]),
    R: meta.bodies.slice(0, meta.initialCount).map((b, id) => [id, b[8], b[9]])});
  view = new Viewport(el('world'), meta);
  view.fit(preview);
  controls();
  requestAnimationFrame(animate);
  await pump();
}

main().catch(error => fail(error.message + ' Check the viewer terminal and reload.'));
