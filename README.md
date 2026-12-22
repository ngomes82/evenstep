# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a deterministic 2D physics engine written in
[Rattle](https://github.com/anthropics/rattle). It explores **how to write and
maintain formal proofs for real-time systems whose state changes every tick**.
A body can wake a stack, hit a moving platform and break a joint, all within
one step. What can we prove about that step, and which guarantees survive
when we change the algorithm to make it faster?

The engine runs headless at 60 Hz and emits CSV replays. Fixed-point arithmetic
gives us precise rules for rounding and overflow. Replays let us compare the
state at every tick as we change the implementation and, eventually, compare
CPU, SIMD and GPU backends.

Two of the most interesting questions are still open. With a fixed number
of solver iterations, how much constraint error can remain in a stack after
an impact? When a thin box rotates through another body between samples,
under what conditions can continuous collision detection safely rule out a
hit? Answering either question takes mathematical work as well as engine
development. We start with small proofs that later work can build on.

## Watch a simulation

![Evenstep’s tower demo at tick 216 with body 0 selected and contact normals visible](tools/viewer/example.png)

Run the standalone [simulation viewer](tools/viewer/README.md) from the
repository root in a terminal where Docker Compose works.

```sh
python3 tools/viewer/serve.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) to launch the tower demo.
At tick 240 (4 seconds), the [demo script](tools/viewer/tower-strike.txt)
gives body 0 an off-center kick that sends it back toward the tower.
Press **Space** to pause, use **←** and **→** to step through a collision,
and click a box to inspect it. Stop the viewer with **Ctrl+C**.

The viewer reads CSV from the replay program and runs outside the physics
library. It needs only Python 3 and a browser in addition to the replay source.

## v0.8.16 · Formal verification foundations

Consider a box just touching a platform. The broad phase must keep the
pair as a candidate, while scene validation must allow the box to start
there. The [interval specifications](engine/specs/Lib.antt) express those
two rules with inclusive and strict comparisons. The
[padding proof](engine/proofs/Lib.antt) shows that replacing each interval
with an enclosing interval preserves contact. Applying it on both axes
explains why extra padding cannot separate an overlapping pair.

| Area | What the contracts ask Rattle to check |
| --- | --- |
| [Fixed-point motion](engine/src/motion.rt) and [conversions](engine/src/obb.rt) | Displacements truncate toward zero before addition. Positions saturate at the signed 32-bit limits. Conversion from sweep coordinates rounds half ties toward positive infinity. |
| [Built-in integrators](engine/src/integrator.rt) | For constant acceleration, `rk4_axis` and `euler_axis` return the specified full-tick displacement slope and end velocity for the requested duration. |
| [Bounds](engine/src/broad_phase.rt) and [tree padding](engine/src/tree.rt) | A union encloses both inputs, a translation sweep encloses both endpoints, and predictive padding retains the original bounds. |
| [Linear CCD](engine/src/ccd.rt) | The slab routine implements integer entry rounding. A positive hit time is within the remaining duration, equals the later axis entry and passes both slab checks. |
| [Collider IDs](engine/src/collider.rt) and [proxy lanes](engine/proofs/Invariants.antt) | Appending preserves existing parts, lookup reverses the primary-slot offset, and a 32-lane scan emits at most 32 IDs. |
| [Contact impulses](engine/src/rigid_solver.rt) | Separating and below-threshold contacts get no bounce target. Normal loads stay nonnegative, single-point contacts leave the second load at zero, and accepted stack pressure splits sum to the requested load. |
| [Friction](engine/src/rigid_solver.rt) | The search terminates and the returned tangent impulse fits the budget of the returned normal loads. Sliding and reattachment use the dynamic limit. Rolling resistance caps the accumulated angular impulse. |
| [Joint limits and motors](engine/src/joint_solver.rt) | With ordered limits, projected impulses stay in range. Equal limits prescribe the impulse. A nonnegative ramp step moves toward the target without overshooting it. |
| [Cached contacts](engine/src/contacts.rt) | Clearing a contact resets the impulses, solved load and sliding flag while preserving body and collider IDs, geometry and friction coefficients. |

The `.rt` files bind these rules to the runtime with `requires` and
`ensures`. Callers must establish the preconditions. Postconditions describe
what holds on return. `#[total]` additionally asks Rattle to check termination
and freedom from panics under those preconditions. The build uses the core
proof tactic alongside the [explicit proofs](engine/proofs/Lib.antt) and
[loop invariants](engine/proofs/Invariants.antt). For example, the
`tick_residual` proof bounds the rounding error in one axis of free
motion. Before saturation, truncation loses less than one raw unit
(1/65,536 of a world unit) per tick.

### What can we prove about one solver pass?

Imagine a box resting on two corners. A trial friction impulse can lift
one corner, changing the normal loads and the friction budget. With a
coefficient of ½, a total load of 10 permits a tangent impulse of 5. If
the trial reduces the load to 6, only 3 is admissible. Checking against
the old load would accept too much friction.

The [search invariant](engine/proofs/Invariants.antt) keeps the accepted
impulse together with the pair of loads that justifies it. Rejecting a
trial preserves that pair. The termination proof also accounts for the
first probe, which can be zero before the search interval starts shrinking.

The [projection proofs](engine/proofs/Lib.antt) cover a different question.
With fixed limits, projecting a value twice gives the same result as
projecting it once. Projection also cannot increase the distance between
two trial values. Other contacts can change the next trial and its limits,
so convergence of a whole stack remains an open problem.

These guarantees cover individual operations. Proving that every tree
traversal visits every relevant pair, that CCD never misses an impact or
that the entire world step is deterministic remains open. Replays still
exercise those behaviors, including custom integrators and rotating shapes.

### Check the proofs

Run from the repository root. The first command builds the library with
proofs enabled. The second prints the per-module contract inventory.
The third builds an unchanged temporary copy, then checks six deliberately
incorrect implementations. They change the tick rate, count touching as
penetration, delay slab entry, reverse a limit comparison, stall the
friction search on adjacent integers and accept an over-budget impulse.
The mounted engine sources stay read-only.

```sh
docker compose run --rm -T rattle bazel --batch build //evenstep:evenstep
python3 tools/verification.py engine
docker compose run --rm -T rattle python3 -B /tests/check_verification.py
```

CI publishes the [inventory](tools/verification.py) in the build summary
and runs the [negative checks](tests/check_verification.py) before packaging.
The inventory counts functions with explicit contracts and flags missing
solver clauses by name. A successful proof build establishes the stated
properties. The [replay suite](tests/check-rattle.sh) runs with
`docker compose run --rm -T rattle`, which includes the proof build.
The inventory and negative checks run separately.

## v0.8.15 · Performance profiling and memory reuse

Measure step latency, solver work and retained buffer capacity on your own
machine. Run a single workload or inspect a mechanism in the viewer.

```sh
docker compose run --rm -T rattle bash /tests/bench.sh --scene gears --backend tree
python3 tools/viewer/serve.py --demo wheel-suspension --profile
```

The benchmark prints progress and saves one timestamped JSON Lines report
per run in `benchmarks/`. Run `--scene tower` to check resting loads,
CCD event counts and the first tick when the whole stack sleeps.
Use `--suite v5` for the 22 original workload/backend combinations or
`--suite dense` for grids of 256, 1,024 and 10,000 colliding boxes.

```sh
docker compose run --rm -T rattle bash /tests/bench.sh --suite v5
docker compose run --rm -T rattle bash /tests/bench.sh --suite dense
```

Use the separate [phase profiler](tools/profiler/README.md) to see how
much time each step spends on motion, collision detection, contact
generation and solver work. Open the resulting HTML file in
`benchmarks/profiles/` to inspect individual ticks.

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene dense-1024 --perf
```

The phase report separates geometry, tree updates and pair maintenance.
It counts analytical sweeps and reused solver rows. With Linux `perf` and
access to the CPU counters, it can also show L1 data and L2 miss rates.

The engine reuses exact collider transforms and translates cached vertices
and tight bounds on fixed-angle motion. The dynamic tree groups 32 padded
proxies per block and can reject horizontal misses before loading vertical
bounds. Motion prediction groups 32 bodies per block and processes active
lanes by axis. Both passes run on one thread.

Rigid contacts reuse their geometry when both collider poses match
exactly. Matching contact rows also reuse lever arms and effective mass
coefficients. Each solve refreshes velocity targets and warm-start loads.
The solver stops iterating when a complete pass changes no impulses.
The iteration setting remains an upper bound.

Worlds now reuse prediction, contact, solver and CCD buffers across ticks.
Each joint stores five impulses inline. CCD trajectories refer to geometry
by stable slot and reuse transformed polygon storage. Scratch storage stays
out of snapshots, forks and state hashes. EVSN stays at format 2.

Use `world.step_stats()` for deterministic work counts, `world.memory_stats()`
for selected capacity totals and `world.release_scratch()` to discard spare
step buffers after a large rollout. The [profiling guide](docs/performance.md)
explains the timing boundary, benchmark workloads and memory accounting.

## Advanced constraints

Build a sprung axle, couple two shafts or release a load when its joint
fails. The new [joint settings](#motors-servos-and-limits) include brakes,
acceleration ramps and speed-limited servos. All use the same fixed-point
solver and substep clock as contacts.

```sh
python3 tools/viewer/serve.py --demo wheel-suspension
```

Select a wheel joint and watch **Travel** as the car crosses the ramp.
The [joint demos](tools/viewer/README.md#joint-demos) also include
`gear-train`, `breakaway` and `motor-controls`.

Snapshots now use [EVSN format 2](tools/SNAPSHOTS.md). The engine and
inspector read format 1 files. Rebuild hash baselines after upgrading
because the version and new fields participate in the state hash.

## Snapshots and rollback

Save a decision point once and try different actions from it. For AI
rollouts, use `fork()` in the same process and send a binary `.evs` snapshot
to another worker when needed. The [snapshot tool](tools/snapshot.py)
reads that same file as a body table, an observation matrix or full JSON.
No compiler or replay is needed for inspection.

### Branch a world in Rattle

```rust
use evenstep::{DynamicTree, Rollback, World};

fn rollout(world: &mut World) -> Option<()> {
    let tick = world.tick();
    let mut history = Rollback::<DynamicTree>::new(120)?;
    history.capture(world);

    let mut left = history.branch(tick)?;
    let mut right = world.fork();
    left.impulse(0, -65536, 0)?;
    right.impulse(0, 65536, 0)?;
    left.step();
    right.step();

    let bytes = right.snapshot();
    let worker = World::from_snapshot(bytes.as_slice())?;
    if worker.state_hash() != right.state_hash() { return None; }

    world.restore(bytes.as_slice())?;
    history.capture(world);
    history.rewind(world, tick)
}
```

| Operation | Behavior |
| --- | --- |
| `world.tick()` | Counts completed public ticks, including sleeping ticks. Substeps share one tick. |
| `world.fork()` | Deep-copy the world directly, with independent caches, IDs and events. |
| `world.snapshot()` | Return a versioned, little-endian byte vector. |
| `World::from_snapshot(bytes)` | Construct an independent world without stepping or rebuilding contacts. |
| `world.restore(bytes)` | Replace the world only after decoding and structural checks succeed. |
| `world.state_hash()` | Compute a 64-bit fingerprint of the simulation state without building a byte vector. |
| `history.capture(world)` | Keep up to the requested number of checkpoints. Replacing a tick discards its later history. |
| `history.branch(tick)` | Copy an exact saved tick and keep the original timeline. |
| `history.rewind(world, tick)` | Restore an exact saved tick and discard checkpoints after it. A missing tick returns `None`. |

Capture between public calls, including after applying a force or scheduling
a kinematic target. Pending inputs are part of the checkpoint. Reapply
only commands that follow it. Future replay commands, the integrator passed
to `step_with`, agent memory and external RNG state belong to the caller.

### Save once, try two actions

From WSL, save tick 60 of the [branch point demo](tools/viewer/scenes/branch-point.txt)
and try two different impulses. The extra volume makes the files survive
the temporary container.

```sh
mkdir -p build
run_evenstep() {
  docker compose run --rm -T -v "$PWD/build:/snapshots" rattle \
    bazel --batch run //evenstep/replay -- "$@"
}

run_evenstep rigid-final --hashes --save 60 /snapshots/base.evs \
  --substeps 4 --friction 49152 32768 -642908 60 4 \
  -262144 32768 0 0 32768 32768 65536 0 0 0 \
  0 32768 0 0 32768 32768 65536 0 0 0 \
  0 98304 0 0 32768 32768 65536 0 0 0 \
  0 163840 0 0 32768 32768 65536 0 0 0 \
  -589824 -32768 589824 0 shape 0 circle

run_evenstep rigid-final --hashes --save 120 /snapshots/fast.evs \
  --load /snapshots/base.evs 120 at 1 impulse 0 786432 0
run_evenstep rigid-final --hashes --save 120 /snapshots/slow.evs \
  --load /snapshots/base.evs 120 at 1 impulse 0 131072 0

python3 tools/snapshot.py build/base.evs
python3 tools/snapshot.py build/fast.evs --observations
python3 tools/snapshot.py build/slow.evs --json > build/slow.json
python3 tools/snapshot.py build/fast.evs --diff build/slow.evs
```

The two branches start at the same world tick. Replay commands and queries
use local ticks starting at zero, so `at 1` acts on world tick 61.
`--save T PATH` writes after local tick T, including tick zero, and works
with final-only output. `--load PATH ticks` replaces the initial gravity,
body records and geometry. Use the original scene mode, broad phase and
integration method. Solver settings and materials come from the file.

Use `--check-rollback` for a slower diagnostic that checks byte equality
across in-memory branches, rewinds and restored steps. The
[format and inspection guide](tools/SNAPSHOTS.md) covers the saved state,
hash boundaries, Python API and file compatibility.

## v0.8.12 · Advanced contacts and physics materials

Ride a conveyor, jump up through a moving deck, or let just one collider
fall through a shared floor. The [contact demos](tools/viewer/README.md#contact-demos)
show all three and a rolling-resistance comparison.

```sh
python3 tools/viewer/serve.py --demo jump-through
```

### Surface motion and rolling resistance

In a rigid scene, use `contact-material` for a collider or `wall-material`
for a static rectangle or chain segment. The three settings are signed belt
speed, nonnegative rolling resistance length and a one-way flag. All default
to zero. Set them initially or with an `at T` edit. The existing `surface`
command still sets restitution and friction independently.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- \
  rigid --stats --events --friction 65536 49152 -642908 180 1 \
  -196608 32768 0 0 32768 32768 65536 0 0 0 \
  -524288 -32768 524288 0 \
  wall-material 0 131072 0 0 at 91 wall-material 0 -131072 0 0
```

- **Conveyors** drive the contact tangent through the ordinary friction
  constraint. Positive speed runs clockwise around a shape, toward +X on a
  horizontal top face. Opposing belt speeds add in the relative slip equation.
  A zero friction coefficient on either surface gives no traction under normal
  mixing. A belt edit wakes sleeping riders. Geometry stays in place.
- **Rolling resistance** opposes relative angular velocity. The solver uses
  the larger of the two resistance lengths and limits the angular impulse
  to that length times the sum of both normal impulses. A length of `3277`
  is about 0.05 world units. There is no rolling drag in free flight.
- **One-way platforms** use the local +Y face of a box or the top of a
  rectangular wall. The rider's nearest point must approach from above
  the face plane, within one raw unit of tolerance. The normal must lie
  within 45° of the face normal. Sweeps and contact refresh use the same
  face tests. The platform can move and rotate. A jump that starts below
  and lands within a single flight uses the apex of the relative path
  when both orientations are fixed. Use smaller substeps if either shape
  rotates during such a reversal. Chain segments already
  have a directed front face. Leave their one-way flag at zero. Start
  riders clear of the platform's interior.

### Pre-solve rules

Rules are persistent data keyed by **collider IDs**. Use `rule A B` for a
body pair in either order or `wall-rule A W` for a collider and wall.
Only the chosen pair changes, even on a compound body. The last rule wins.

| Example | Effect |
| --- | --- |
| `wall-rule 1 0 surface 58982 65536 32768` | Override the pair's restitution and static and kinetic friction. |
| `at 170 rule 2 0 ignore` | Drop through collider 0. Keep overlap transitions and skip physical response. |
| `at 220 rule 2 0 default` | Remove the rule once clear and resume normal mixing. |

Filters, joint exclusions and sensors take priority. An ignored pair has
no physical manifold, support, impulse or impact event. It still produces
`E` transitions, including swept crossings. Restoring response during a
solid penetration fails. Spatial queries continue to see the full geometry.

### Impact events

After each public step, `world.impact_events()` contains the accepted hits
in solve order. An [ImpactEvent](engine/src/material.rt) identifies both
owners and collider slots, a wall flag, the fastest closing point, the
normal toward A, incoming normal speed and the summed normal impulse for
that solve. A two-point face produces one event. Separate rebounds can
produce several events in a tick, even if the bodies finish apart.

Use `--events` for `IM` rows. The solver requires a positive normal impulse
and a closing speed strictly above `--impact-threshold` (default `65536`,
one unit per second). This threshold affects reporting only. Gravity on
a resting contact and cached loads alone do not count as impacts.

For the Rattle API, configure the initial `Colliders` or edit a live
`World` with the same setters. The boolean selects the wall namespace for
the material target or the second member of a rule.

```rust
use evenstep::{ContactMaterial, Friction, PreSolve, World};

fn configure(world: &mut World) -> Option<()> {
    world.set_all_friction(Friction::new(65536, 49152)?)?;
    world.set_contact_material(true, 0, ContactMaterial::new(131072, 3277, true)?)?;
    world.set_pre_solve(1, true, 0, PreSolve::surface(58982, Friction::zero())?)?;
    world.set_impact_threshold(98304)
}
```

Read current settings with `world.contact_material(wall, id)` and
`world.pre_solve(a, wall, b)`. Use `PreSolve::ignore()` to disable response
and `PreSolve::standard()` to clear the rule.

## v0.8.11 · Body types and moving platforms

Give a platform a prescribed velocity and let contact friction carry its
riders. The [moving platforms demo](tools/viewer/scenes/moving-platforms.txt)
starts with two stationary platforms. At tick 61 the left one starts moving
horizontally. At tick 91 the right one rises.

```sh
python3 tools/viewer/serve.py --demo moving-platforms
```

See the [body motion demos](tools/viewer/README.md#body-motion-demos) for a
rotating paddle, a shelf that becomes dynamic, and side-by-side comparisons
of gravity, drag and off-center thrust.

| Rigid body type | Motion | Response to contacts and joints |
| --- | --- | --- |
| `dynamic` (default) | Integrates gravity, forces, torque and damping | Finite mass and inertia. Can sleep in a supported island |
| `static` | Stays at the authored pose with zero velocity | Fixed support with zero inverse mass and inertia |
| `kinematic` | Follows a prescribed linear and angular velocity or one-tick target | Pushes dynamic bodies and supplies surface velocity to friction and joints |

All three types support the same shapes, compounds, filters, sensors and
body queries. Keep a positive mass for geometry and later type changes.
Only pairs with a dynamic participant generate physical contacts. Static
and kinematic bodies may overlap each other and legacy walls. Sensors still
report overlaps. A shared platform keeps independent stacks in separate
sleep islands. Moving or editing the platform wakes its riders.

### Drive a platform

This replay starts a box on a stationary platform. The platform travels
right for 60 ticks, then stops. Friction determines how far the box rides.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid --events --substeps 4 --friction 65536 52429 -642908 180 2 \
  0 0 0 0 196608 16384 65536 0 0 0 \
  0 49152 0 0 32768 32768 65536 0 0 0 \
  type 0 kinematic \
  at 61 velocity 0 98304 0 0 \
  at 121 velocity 0 0 0 0
```

Use `velocity` for continuous travel. Use `target` for a new world center
and angle over one tick. The engine derives a swept velocity along the
shortest angular arc and stops it at the end of the tick. Locked-axis
changes and speeds outside Q16.16 are rejected. CCD safety limits can
stop travel early. The existing `move` command changes pose immediately.

### Forces, damping and gravity

Use `type ID dynamic|static|kinematic`, `gravity-scale ID scale` and
`damping ID linear angular` during setup or after `at T`. Body settings
use signed Q16.16. The type can change without reallocating collider IDs.
Switching to static clears velocity. Other type changes preserve velocity.
Changing type clears pending forces and torque. Promotion to dynamic fails
if the pose would create an overlapping solid pair.

- **Forces** add up across commands and act for one public tick, including
  its substeps and CCD intervals. Apply a sustained load once each tick.
  `force-at` uses a world-axis offset from the center of mass and adds
  torque `rx * fy - ry * fx`. An impulse changes velocity immediately.
  Static and kinematic bodies ignore forces, impulses and torque.
- **Gravity scale** multiplies world gravity for each dynamic body.
  `65536` gives full gravity, `32768` gives half, `0` disables it and
  `-65536` reverses it. Other applied forces keep their original signs.
- **Damping** uses independent nonnegative linear and angular rates in
  inverse seconds, both zero by default. For a prediction of duration
  `h`, the engine uses the implicit drag update
  `v1 = (v0 + h * a) / (1 + h * rate)` within fixed-point limits.
  A constant equivalent acceleration lets the integrator and CCD sample
  the same flight. Changing the substep count can change drag and rounding.

### Body motion in Rattle

```rust
use evenstep::{body_motion, Spin, World};

fn platform() -> Option<Spin> {
    let mut spin = Spin::new(0, 0);
    spin.motion.set_kind(body_motion::KINEMATIC)?;
    Some(spin)
}

fn drive(world: &mut World, platform_id: usize, crate_id: usize) -> Option<()> {
    world.set_velocity(platform_id, 98304, 0, 0)?;
    world.set_gravity_scale(crate_id, 32768)?;
    world.set_damping(crate_id, 16384, 65536)?;
    world.apply_force_at(crate_id, 0, 131072, 32768, 0)
}
```

Configure `spin.motion` before construction or `add_body`. In a live world,
use `body_type`, `set_body_type`, `set_kinematic_target`, `apply_force` and the methods
above. Read `world.spin(id)?.motion.kind()`, `gravity_scale` and
`damping()` for the current settings. See [BodyMotion](engine/src/body_motion.rt)
and the [world API](engine/src/scene.rt).

## Automatic convex decomposition

Draw a single ordered outline to make a **filled concave rigid body**.
Evenstep partitions it into convex colliders that share one pose, mass,
inertia and sleep state. A disk can fall into a U-shaped catcher through
its open mouth. The same points passed to `Polygon::hull` would close it.

```sh
python3 tools/viewer/serve.py --demo concave-catcher
```

Toggle **Decomposition** to see the pieces and their shared edges.
Try [all five outline demos](tools/viewer/README.md#outline-demos), including
interlocking sliders and two gears driven through tooth contacts.

### Define an outline

```text
outline BODY [simplify tolerance] count (x y)...
```

Use this command once per initial rigid body. Supply 3–64 ordered local
Q16.16 points in either direction, spanning at most 1,024 units on each
axis. The final edge closes automatically. Each outline describes one
simple boundary with sharp edges. Holes, disconnected regions, crossings,
backtracking and nonadjacent touches are unsupported. Each resulting
piece must meet the [polygon limits](#define-a-polygon).

This U has area 12 and its local centroid is at (0, −0.5). With mass 12
its center inertia is 73. The point query misses in the opening. The ray
enters the solid base once, even though it crosses several pieces.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid 0 0 1 \
  0 0 0 0 196608 163840 786432 0 0 0 \
  outline 0 8 -196608 -131072 196608 -131072 196608 131072 131072 131072 \
    131072 -65536 -131072 -65536 -131072 131072 -196608 131072 \
  query 0 point 0 65536 \
  query 0 ray-all -262144 -65536 262144 -65536
```

- **Cleanup.** Consecutive repeats, a closing duplicate and collinear
  subdivisions disappear automatically. Optional `simplify 64` allows up
  to 64 raw units of perpendicular error per shortcut. Errors can accumulate.
  The engine revalidates the boundary after each accepted shortcut.
- **Partition.** [Outline construction](engine/src/outline.rt) chooses a
  canonical start and winding, clips ears, then greedily merges neighbors
  into strictly convex pieces of at most 16 vertices. Reversing or cycling
  the same input gives the same piece order. The partition runs once at
  creation and makes no claim of a minimum piece count.
- **Mass.** Use the body row's total mass and world center of mass. Its
  positive half-sizes are placeholders. The outline supplies the real sizes.
  Evenstep integrates the full boundary for the centroid and inertia and
  allocates mass by area with cumulative rounding. Explicit extra parts
  contribute their own mass under the [compound rules](#attach-a-collider).
- **Identity.** The first piece uses the primary collider ID. Extra pieces
  follow all explicit `part` slots in outline declaration order, before
  runtime spawns. Set the initial primary filter and surface to apply them
  to all pieces. Use the [replay records](#replay-records) for per-piece IDs.
- **Shared edges.** SAT keeps all separating axes. Contact generation, CCD
  and cast entry normals reject hidden edges and use the original boundary
  at split corners. Overlaps and sensor events still identify individual
  parts. Removing a piece or assigning different filters to neighbors
  exposes their shared edge. Matching the filters again restores the seam.

### Geometry tools in Rattle

```rust
use evenstep::{Colliders, Outline};

fn prepare(shapes: &mut Colliders, id: usize, points: &[(i32, i32)],
           density: i32) -> Option<i32> {
    let outline = Outline::new(points)?;
    let mass = outline.mass(density)?;
    shapes.set_outline(id, outline)?;
    Some(mass)
}
```

Assign the returned mass to the body before constructing the world.
`Outline::with_tolerance(points, tolerance)` enables optional simplification.
For geometry processing alone, use `outline::simplify` or
`outline::simplify_with_tolerance`. Inspect the boundary with `count` and
`vertex`, the triangulation with `triangle_count` and `triangle`, and the
partition with `piece_count`, `piece` and `neighbor(piece, edge)`.
`area()`, `centroid()`, `mass(density)` and `inertia(mass)` refer to the
whole outline. In a bound world, `collider.is_outline_piece()` identifies
generated pieces and `collider.geometry()?.neighbor(edge)` gives the
adjacent collider ID on an internal edge.

## Static terrain and runtime editing

Use directed edge chains for ramps, platforms and boundaries. A rigid
world can now start empty. Between steps you can spawn bodies, fit or
remove individual colliders and sensors, and change the static terrain.

```sh
python3 tools/viewer/serve.py --demo terrain-run
```

Enable **Terrain normals and IDs** to see the blocking side of each edge.
Try [the loop and runtime demos](tools/viewer/README.md#terrain-and-runtime-demos)
to inspect closed boundaries and step through geometry changes.

### Build a chain

```text
chain open|loop count (x y)...
```

Use absolute Q16.16 coordinates. An open chain needs at least two vertices,
and a loop needs at least three. A loop closes automatically. Omit the
repeated first vertex. Avoid zero-length edges, immediate reversals and
self-intersections. Each segment gets a consecutive wall ID in input order.

- **The left side blocks motion.** Draw a floor from left to right. Use
  counterclockwise loops to keep objects inside a boundary, or clockwise
  loops to let objects collide with its exterior. The interior is hollow.
- **Connect adjacent edges in one chain.** Each segment knows its neighbors.
  The [terrain code](engine/src/terrain.rt) rejects endpoint normals pointing
  into a seam or valley. At a convex peak the adjacent edges share the
  allowed directions and assign the vertex to one edge. The same rule
  applies to continuous impacts and contact generation.
- **Queries** use the wall ID of each segment. Rays and box casts approach
  from the front. Overlap queries include either side. Wall filters,
  sensors and friction work per segment. Use the first segment's ID to
  remove a whole chain and preserve adjacency.

For example, start with an empty world, spawn a disk over a platform,
add a massless sensor and remove the platform after two seconds.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid --events -642908 150 0 \
  chain open 3 -327680 0 0 0 327680 0 \
  at 1 spawn circle -65536 196608 0 0 32768 32768 65536 0 0 0 \
  at 30 sensor 0 circle 0 -32768 0 16384 16384 \
  at 90 remove-sensor 1 \
  at 120 remove-chain 0
```

### Edit a running world

Replay edits run in input order before the specified tick. Body, collider
and wall IDs advance independently and are never reused. A spawn allocates
one body ID and one collider ID. After the first attachment these IDs
can differ. Use the [geometry records](#replay-records) to map them.

| Rigid replay command | Effect |
| --- | --- |
| `at T spawn [dynamic\|static\|kinematic] SHAPE x y vx vy hx hy mass restitution angle omega` | Create a body and its first collider. Defaults to dynamic |
| `at T attach BODY SHAPE x y angle hx hy mass` | Add a collider in the current center-of-mass frame |
| `at T sensor BODY SHAPE x y angle hx hy` | Add a massless overlap sensor in the same frame |
| `at T remove-collider ID` | Retire any live collider, including the primary |
| `at T remove-sensor ID` | Retire a collider only if its sensor flag is set |
| `at T remove BODY` | Retire the body, its colliders and its joints |
| `at T add-solid left bottom right top` | Add a static rectangle |
| `at T add-trigger left bottom right top` | Add a static rectangular sensor |
| `at T remove-solid ID` | Remove a rectangle or trigger |
| `at T add-chain open\|loop count (x y)...` | Add a connected sequence of static edges |
| `at T remove-chain FIRST` | Remove the entire chain beginning at wall ID FIRST |

`SHAPE` is `box`, `circle`, `capsule` or `polygon radius count (x y)...`.
Supply positive half sizes even for polygon previews. A new physical
collider may touch another solid but cannot start inside it. A sensor
may overlap existing geometry. Use `at T filter` to switch an existing
collider between sensor and physical response without changing its mass.

Adding or removing a massive part recalculates the center of mass and
inertia. Evenstep shifts the surviving parts and joint anchors into the
new frame and adjusts linear velocity for the center's rotational motion.
The world-space geometry stays in place to fixed-point rounding accuracy.
When no massive collider remains, a body keeps its previous mass and
inertia. A bare body can still move and participate in joints. Adding a
massive part gives it a new mass distribution.

### Runtime edits in Rattle

```rust
use evenstep::{Chain, Collider, CollisionFilter, World};

fn install(world: &mut World, body: usize) -> Option<(usize, usize)> {
    let mut points = Vec::new();
    points.push((-327680, 0));
    points.push((0, 0));
    points.push((327680, 65536));
    let chain = Chain::new(points.as_slice(), false)?;
    let first = world.add_chain(&chain, CollisionFilter::standard())?;
    let sensor = world.add_sensor(body, Collider::circle(), (65536, 0), 0, (8192, 8192))?;
    Some((first, sensor))
}
```

Use [`world.add_body(body, spin, collider)`](engine/src/scene.rt) to get a
body ID and `world.body_collider(id, 0)` to find its first live collider.
`add_collider(body, shape, center, angle, half_size, mass)` and `add_sensor`
return collider IDs. Call `remove_collider`, `remove_sensor` or `remove_body`
between steps. For terrain, `world.edge(id)` exposes both endpoints and
the chain's first ID and segment count. `add_solid` takes an `Aabb` and
filter. The matching removal methods are `remove_solid` and `remove_chain`.

## Compound bodies and multiple colliders

Build a rigid body from boxes, circles, capsules and convex polygons. All
parts share one pose, velocity, mass, inertia and sleep state. Each collider
has its own local transform, filter, sensor flag and optional surface material.
Use a joint where two bodies need to move relative to each other.

```sh
python3 tools/viewer/serve.py --demo compound-hammer
```

Select the head (collider 7) or handle (collider 0). Both belong to body 0.
Enable **Centers of mass** to see how the heavier head shifts the balance.
The [compound demos](tools/viewer/README.md#compound-demos) also include
a vehicle, a mechanical claw and a shuttle with a massless sensor.

### Attach a collider

In a `rigid` replay, each body row defines its primary collider. Add a
`part` after the body and wall rows. For example, this single body has two
unit-mass boxes resting on one floor, with a gap between them.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid --events 0 0 1 \
  0 65536 0 0 65536 65536 65536 0 0 0 \
  -327680 -65536 327680 0 \
  part 0 262144 0 0 65536 65536 65536 \
  query 0 bodies point 131072 65536
```

The two `I` records show local centers at x = −2 and +2. Each collider
has its own floor contact. The point query hits collider 1 on the right.

```text
part BODY x y angle half_width half_height mass
surface COLLIDER restitution static_mu dynamic_mu
```

- **IDs** start at zero. With N initial bodies, primary collider IDs are 0 through
  N−1. Added colliders start at N in declaration order across all bodies.
  Use `shape`, polygon `density`, `filter` and `surface` with a collider ID
  after declaring it. Each part initially has a box shape and the standard
  collision filter. Wall IDs are separate.
- **Initial placement** uses the primary collider's center as the local origin for
  every `part`. Supply the new collider's center and local angle in Q16.16.
  Evenstep subtracts the mass-weighted center from all parts, including
  the primary. The body row places the resulting **center of mass** in
  world space. Joint anchors use this centered body frame.
- **Mass** adds across parts, including overlapping regions. The moment
  of inertia is the sum of each part's own inertia plus `mass × offset²`.
  Use zero mass for geometry that should leave the balance unchanged.
  A sensor flag alone does not change mass. The total must be positive
  and fit in signed Q16.16. A later `material` edit scales aggregate
  inertia with the new total mass and keeps the local centers fixed.
- **Contacts** are cached per collider pair. Siblings never collide.
  Joint exclusions apply to both bodies' full sets of colliders. Multiple
  parts can touch the same object and each contact acts on its owner at
  the contact point. CCD sweeps each offset around the body's center.
- **Materials** default to the parent body's restitution and friction.
  A `surface` override stays with that collider across body material edits.
  You can [edit parts at runtime](#edit-a-running-world). Removing a body
  retires all its collider IDs.

### Compound bodies in Rattle

```rust
use evenstep::{Collider, Colliders, Friction};

fn add_bumper(shapes: &mut Colliders, body: usize) -> Option<usize> {
    let mut bumper = Collider::capsule();
    bumper.set_surface(32768, Friction::new(49152, 32768)?)?;
    shapes.attach(body, bumper, (65536, 0), 102944, (32768, 8192), 0)
}
```

Call [`Colliders::attach`](engine/src/collider.rt) before
[`World::new_with_colliders`](#rattle-api) or `World::rigid_with_joints`.
It returns the new collider ID. Configure a slot with `shapes.get_mut(id)`.
In a live world, enumerate a body's parts with `world.body_collider(body, i)`
from index zero until `None`, or scan `0..world.collider_slots()` and skip
removed slots. Use `world.collider_owner(id)` to find the body.
`world.collider(id)` exposes `local_center()`, `local_angle()`, `half_size()`,
`initial_mass()`, geometry, filter and optional overrides. Change an override
with `world.set_surface(id, restitution, friction)`.

## Convex and rounded polygons

Drop 15 sharp and rounded polygons into a bin. Select body 1 and enable
**Hull vertices** and **Face normals** to see how the rounded surface
extends beyond its four vertices.

```sh
python3 tools/viewer/serve.py --demo polygon-avalanche
```

The [polygon demos](tools/viewer/README.md#polygon-demos) also cover
stacking, rotational impacts, ramps and pinball.

### Define a polygon

Add the shape after the body and wall rows in a `rigid` or `rigid-final`
replay. Use Q16.16 for the radius, coordinates and density. The collider ID
and point count are ordinary integers.

```text
shape ID polygon radius count (x y)...
[density ID value]
```

- Supply **3–64 local points** in any order. The [hull builder](engine/src/polygon.rt)
  removes duplicates, interior points and collinear subdivisions. It orders
  the remaining **3–16 vertices** counterclockwise, starting at the leftmost
  vertex and breaking ties by lowest Y. The hull fills any recesses in a
  concave outline. An entirely collinear point set is invalid.
- Use radius `0` for sharp edges. A positive radius moves each face outward
  by that distance and joins adjacent faces with circular arcs. The total
  width and height in local coordinates, including the radius on both
  sides, must each fit within 1,024 world units.
- The body position places the **center of mass** in the world. Evenstep
  recenters the vertices and derives the half sizes from the finished
  shape. Keep positive half sizes in the body row for the viewer preview.
  Subtract the reported local centroid from a point in the original drawing
  to get its collider-local coordinates. For a compound joint anchor,
  rotate those coordinates by the part angle and add its COM offset.
- The optional `density` line follows the polygon definition. Supply a
  positive density to set the initial mass to area × density. The result
  must fit in a positive Q16.16 value. Omit this line to use the mass in
  the body or part row. Area, centroid and inertia include the rounded edges and
  corners. A later `at T material` edit sets mass directly.

### Measure the gap between two bodies

This example places a rounded square at the origin and a unit disk at
(4, 5). The square's core extends from −1 to +1 on each axis. Its radius
adds half a unit to every side.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid 0 0 2 \
  0 0 0 0 98304 98304 65536 0 0 0 \
  262144 327680 0 0 65536 65536 65536 0 0 0 \
  shape 0 polygon 32768 4 -65536 -65536 65536 -65536 65536 65536 -65536 65536 \
  density 0 131072 \
  shape 1 circle \
  query 0 distance 0 1
```

Look for an `A` row beginning with `A,0,0,229376`. The disk center is five
units from the nearest core vertex at (1, 1). Subtracting the two radii
leaves **3.5 units** of clearance. The rest of the row gives both surface
points and a normal pointing from body 1 toward body 0.

### Polygons in Rattle

```rust
use evenstep::{Collider, Polygon};

fn rounded_part(points: &[(i32, i32)]) -> Option<Collider> {
    let hull = Polygon::hull(points, 32768)?;
    let mut part = Collider::polygon(hull);
    part.set_density(131072)?;
    Some(part)
}
```

Assign the primary collider to a slot in `colliders.bodies` or pass the
polygon to `colliders.attach` before calling
[`World::new_with_colliders`](#rattle-api). Read `world.collider(id)?.geometry()?`
for the polygon. Its `centroid()` is in the original local coordinates.
`vertex(i)` returns a centered vertex and `normal(i)` gives the outward
normal of the edge from that vertex to the next. Use `area()`,
`mass(density)` and `inertia(mass)` for the shape's mass properties.

## Joints, motors and substepping

Try the robotic arm. Two servos steer the shoulder and elbow while a weld
holds the payload. Pause at tick 179, select joint 1 and step forward once
to see the elbow target change.

```sh
python3 tools/viewer/serve.py --demo robotic-arm
```

The [joint demos](tools/viewer/README.md#joint-demos) also include
pendulums, a chain, a suspension bridge, wheels, gears and a piston.

### Unified constraint solver

The [rigid solver](engine/src/rigid_solver.rt) solves contacts, friction
and [joint constraints](engine/src/joint_solver.rt) in the same iteration
loop. It reuses accumulated impulses to start the next solve. Bodies linked
by joints share sleep and wake islands with bodies in physical contact.

Each replay tick still lasts 1/60 second. Two settings control the work
inside a tick.

| Rigid option | Default | What it changes |
| --- | --- | --- |
| `--substeps N` | 4 with any live joint, otherwise 1 | Split the whole world's tick into 1–32 shorter steps. Increase this first if a fast linkage drifts. |
| `--iterations N` | 8 | Make more passes over the constraints at each solve. Increase this if a long chain stretches under load. Use a positive integer. |

An explicit substep count stays in effect after the last joint is removed.
Motor force and torque limits scale with substep duration. Extra collision
passes within a substep do not grant another motor impulse budget. Scheduled
edits, sleep counters and replay frames still use whole ticks.

### Define a joint

This beam starts at (1, 0) with its left end pinned to the origin.
The servo aims for +1 radian, then switches to −1 radian at tick 120.
The stops allow a quarter turn in either direction.

```sh
python3 tools/viewer/serve.py -- rigid --substeps 4 --iterations 8 0 240 1 \
  65536 0 0 0 65536 8192 65536 0 0 0 \
  joint revolute 0 -1 -65536 0 0 0 \
  limits 0 -102944 102944 \
  servo 0 65536 655360 131072 65536 \
  at 120 servo 0 -65536 655360 131072 65536
```

Use `joint KIND A B ax ay bx by [parameters...]` after the bodies and walls.
Anchors are offsets from each body's center in its local frame. Use `B = -1`
to interpret `(bx, by)` as a fixed world point. Joint IDs start at zero in
definition order and stay stable after removals.

| Kind | Extra parameters | Behavior |
| --- | --- | --- |
| `distance` | `length` | Holds the anchors a fixed distance apart. |
| `rope` | `length` | Limits maximum separation and lets the rope go slack. |
| `spring` | `length hertz damping` | Pulls or pushes toward a rest length with damping. |
| `revolute` | None | Keeps the anchors together and allows relative rotation. |
| `prismatic` | `axis_angle` | Slides along an axis in B's frame while preserving the initial relative angle. Zero selects B's positive X axis. |
| `weld` | None | Holds the anchors together and preserves the initial relative angle. |
| `wheel` | `axis_angle rest hertz damping` | Guides the axle along B's local axis with optional suspension and travel stops. Relative rotation is free unless driven. |
| `gear` | `ratio` | Couples two bodies' unwrapped angles. Requires a body for B and a signed nonzero ratio. |

Connected bodies skip collision with each other by default. Add
`collide J 1` after the definition to allow normal collision filtering.
If several joints connect the same pair, each must allow collision.
Removing a body also removes all its joints.

### Wheel suspension and gears

For a wheel, use A for the wheel and B for the chassis. The spring seeks
the signed projection of anchor A minus anchor B along the suspension
axis. Zero frequency disables the spring. The side guide and optional
travel stops still work. `limits` controls translation, while the motor
controls axle rotation relative to B. The following axle rests one unit
below the chassis anchor and can move half a unit either way.

```text
joint wheel 1 0 0 0 -81920 0 102944 -65536 196608 45875
limits 0 -98304 -32768
ramp 0 -393216 983040 524288
at 165 brake 0 983040
```

A gear preserves `angle_A + ratio × angle_B` at its value when connected.
For example, `joint gear 0 1 0 0 0 0 131072` makes B turn opposite to A
at half speed. Negative ratios give the same direction. Anchor offsets
only position the overlay. Use hinges or X/Y locks to locate the shafts
and a separate hinge motor to drive one. `at T ratio J ratio` captures
the current phase as the new reference before enforcing the new speed
relation. The gear's reported coordinate is the signed phase error.

### Motors, servos and limits

Revolute and prismatic joints measure A relative to B. A hinge measures
rotation from the initial relative angle and tracks complete turns. A slider
measures the signed projection of anchor A minus anchor B onto its axis.
The drive uses radians and torque for a hinge, or distance and force for a
slider. Speeds are per second.

| Setting | Effect |
| --- | --- |
| `limits J low high` | Set lower and upper stops with `low ≤ high`. |
| `motor J speed maximum` | Track a speed up to the effort cap. A zero speed applies a brake. |
| `servo J target maximum hertz damping` | Track an angle or travel target up to the effort cap. |
| `drive J effort` | Apply a constant signed torque or force. |
| `brake J maximum` | Oppose relative speed up to the effort cap. Equivalent to a zero-speed motor. |
| `ramp J speed maximum acceleration` | Move the speed setpoint toward the target at a positive rate per second. |
| `limited-servo J target maximum hertz damping speed` | Cap the magnitude of the servo's requested speed. A zero cap restores ordinary servo behavior. |
| `break J force torque` | Set independent failure thresholds. Zero disables that check. |

Place settings after joint `J` or prefix them with `at T` to change them
during a replay. The latest drive replaces the previous mode. Use
`at T stop J` to switch the drive off and let the joint coast.

Ramps start at measured relative speed. Retargeting a running ramp preserves
its current setpoint, including fractional increments. The effort cap and
external loads determine how closely the body follows the command. A servo
speed cap limits the command, so an impact can still move the body faster.

Physical values use Q16.16, including frequency and damping ratio.
Distance, rope and spring lengths must be positive. Wheel rest travel can
be signed. Servos and distance springs need positive frequencies. Effort
caps, speed caps, damping ratios and break thresholds must be nonnegative.

### Breakable joints

Every joint can break. After each fixed substep the solver sums that
substep's impulses, including impact passes, and divides by its duration.
The joint breaks when the magnitude of the resulting force on A or the
absolute direct torque on A **exceeds** its enabled threshold. Torque
includes angular motor effort and excludes the moment of an anchor force.
For a gear the threshold applies to shaft A. A shorter substep can give
a larger average load for the same sudden impulse.

Simultaneous failures retire in joint ID order. Both sides wake, islands
and collision exclusions update before the next substep, and the ID stays
retired. `world.joint_breaks()` holds the current tick's `JointBreak`
records until the next step. Explicit removal produces no break event.

### Lock individual axes

`lock ID bits` freezes a body's motion along selected world axes. Add
`1` for X, `2` for Y and `4` for rotation. For example, `lock 1 6` lets
body 1 slide only along X. Use `7` to freeze all motion and `0` to unlock
everything. Each edit replaces the entire mask. The solver zeros locked
velocity components and accounts for the locks when distributing impulses.

### Joints in Rattle

For the beam above, add a [joint definition](engine/src/joint.rt) to a
rigid world with body 0 already in place.

```rust
use evenstep::{JointDef, Motor, World, joint};

fn pin_beam(world: &mut World) -> Option<usize> {
    let mut hinge = JointDef::new(joint::REVOLUTE, 0, None, (-65536, 0), (0, 0));
    hinge.limits = Some((-102944, 102944));
    hinge.motor = Motor::servo(65536, 655360, 131072, 65536);
    world.add_joint(hinge)
}
```

Use [`World::rigid_with_joints`](engine/src/scene.rt) to supply joints
before initial collision validation, for example when connected parts
overlap. At runtime, use `set_motor`, `set_joint_limits`, `set_joint_length`,
`set_spring`, `set_gear_ratio`, `set_break_limits` or `remove_joint`.
Set a body's locks with
`world.set_locks(id, MotionLocks::new(false, true, true))`.
Read `world.joint_geometry(id)` for the current anchors and coordinate,
and `world.joint(id)?.reaction()` for the last tick's average load.

```rust
fn mount_wheel(world: &mut World) -> Option<usize> {
    let mut axle = JointDef::wheel(1, Some(0), (0, 0), (-81920, 0),
                                   102944, -65536, 196608, 45875);
    axle.limits = Some((-98304, -32768));
    axle.motor = Motor::ramp(-393216, 983040, 524288);
    axle.break_force = 6553600;
    world.add_joint(axle)
}
```

Use `JointDef::gear(a, b, ratio)` for a shaft pair. `Motor::brake(maximum)`
and `Motor::limited_servo(target, maximum, hertz, damping, speed)` take
the same arguments as their replay equivalents. `Joint::ramp_speed()`
returns the current Q16.16 setpoint after the ramp has started.

## Collision filters, sensors, contact events and rounded bodies

Watch a disk cross a sensor and strike a vertical capsule off center.
The [sensor gate scene](tools/viewer/sensor-gate.txt) uses the same
fixed-point solver, continuous collision detection and replay format as
the tower demo.

```sh
python3 tools/viewer/serve.py --scene tools/viewer/sensor-gate.txt
```

### Shapes and filters

Rigid bodies default to boxes. Add collider definitions after the walls
and before scheduled edits. Boxes, disks and capsules use the body or part's
`half_width` and `half_height` fields. [Polygons](#define-a-polygon)
derive their dimensions from local points and a radius.

| Definition | Meaning |
| --- | --- |
| `shape 0 circle` | Collider 0 is a disk. Both half sizes equal the radius. |
| `shape 1 capsule` | Collider 1 has radius `half_height` and a center segment of half length `half_width - half_height` along local X. Rotate it by a quarter turn for a vertical capsule. |
| `filter 1 4 1 0 0` | Collider 1 belongs to category 4 and accepts category 1. |
| `wall-filter 0 2 1 0 1` | Wall 0 is a sensor in category 2 that detects category 1. |

Filters take `ID category mask group sensor`. Both 32-bit masks must
accept at least one bit of the other category. Two equal nonzero signed
groups override both masks. A positive group always allows the pair and
a negative group excludes it. The default is `1 4294967295 0 0`.
The last flag is 0 for a solid and 1 for a sensor. If either collider
is a sensor, the pair reports overlaps without applying impulses,
supporting stacks or connecting sleep islands. Static walls can be
rectangles or directed chain segments.

### Contact events

Use `--events` to include begin and end records. An initial overlap
begins at tick zero. Contact points can change without restarting a pair.
Removal or exclusion ends a pair. Switching between solid and sensor
ends the old pair and begins the new one if still touching.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid --events 0 1 1 \
  -262144 0 31457280 0 65536 65536 65536 0 0 0 \
  -32768 -131072 32768 131072 \
  shape 0 circle wall-filter 0 2 1 0 1
```

The disk travels from x = −4 to x = 4 in one tick. Look for
`E,1,0,0,1,1,1` followed by `E,1,0,0,1,1,0`. It leaves the gate before
the tick ends, so there is no active sensor pair in that frame.

Physical transitions follow accepted CCD poses. Sensor sweeps check only
the part of the trajectory the solver actually took. For a pair outside
at both ends, the viewer can report one crossing per accepted flight.
Multiple crossings within that flight can merge. An exhausted sensor
search can miss a transient crossing. It increments `CcdStats.sensor_limits`
and emits a `Y` record with `--events`. The body keeps moving.

### Rattle API

```rust
use evenstep::{Aabb, Body, Collider, Colliders, Spin, World};

fn gate(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>) -> Option<World> {
    let mut shapes = Colliders::new(bodies.len(), walls.len());
    *shapes.bodies.get_mut(0)? = Collider::circle();
    *shapes.bodies.get_mut(1)? = Collider::capsule();
    shapes.walls.get_mut(0)?.sensor = true;
    World::new_with_colliders(bodies, spins, walls, 0, shapes)
}
```

Read `world.contact_events()` after construction and after each step.
The first geometry or filter edit starts the next batch, and the next
step retains its transitions. `contact_pairs()` includes current sensor
overlaps. `contacts()` contains physical solver contacts. In both lists
`a` and `b` identify owners and `collider_a` and `collider_b` identify the
touching parts. For a wall, both B fields hold the wall ID. For a custom
broad phase, use `IndexedWorld::rigid_with_colliders`.
`world.set_filter(wall, id, filter)` returns `None` if enabling solid
collision would create an initial penetration.

## Raycasts, box casts and spatial queries

Find the first obstacle along a path, check whether a box will fit, or
list nearby bodies without advancing the world. Queries use the current
poses of bodies and walls. They leave velocities, contacts, sleep state
and simulation counters unchanged.

### Try a ray and a box cast

This scene places a box at `(3, 0)` and a wall at `x = 6`. Both casts
travel from `(0, 0)` to `(8, 0)`. The final query lists everything
within two units of the origin. Inputs use Q16.16, so `65536` is one unit.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 0 1 \
  196608 0 0 0 65536 65536 65536 0 0 0 \
  393216 -65536 458752 65536 \
  query 0 ray-all 0 0 524288 0 \
  query 0 cast 0 0 32768 32768 0 524288 0 \
  query 0 circle 0 0 131072
```

| Request | Expected result |
| --- | --- |
| `ray-all` | Body 0 at 25% of the path, then wall 0 at 75% |
| `cast` | The moving box first touches body 0 at `x = 2` while its center is at `x = 1.5` |
| `circle` | Body 0 touches the circle at its boundary |

### Query a world from Rattle

```rust
use evenstep::{CastHit, QueryBox, QueryFilter, World};

fn clearance(world: &mut World, self_id: usize) -> Option<CastHit> {
    let mut filter = QueryFilter::all();
    filter.exclude_body = Some(self_id);
    let probe = QueryBox::new((0, 0), (32768, 32768), 0)?;
    world.shape_cast(&probe, (524288, 0), &filter)
}
```

The [spatial queries](engine/src/scene.rt) below take a mutable borrow to reuse
index storage. Pass `&QueryFilter` as the last argument. The default
filter includes sleeping bodies and walls. Set `bodies`, `walls` or
`sleeping` to `false` to exclude a group, or use `exclude_body` and
`exclude_wall` to skip individual IDs.

| Library method | Replay arguments | Result |
| --- | --- | --- |
| `query_point` | `point x y` | Targets containing the point |
| `query_aabb` | `aabb left bottom right top` | Targets intersecting a closed axis-aligned region |
| `query_box` | `box x y hx hy angle` | Targets intersecting an oriented box |
| `query_circle` | `circle x y radius` | Targets intersecting a disk |
| `ray_cast`, `ray_cast_all` | `ray` or `ray-all` followed by `x y end_x end_y` | First or all hits along a finite segment |
| `shape_cast`, `shape_cast_all` | `cast` or `cast-all` followed by `x y hx hy angle end_x end_y` | First or all hits as a box translates at a fixed angle |

- `QueryBox::new(center, half_size, angle)` requires positive half sizes.
  Angles are in Q16.16 radians. Inverted AABBs and negative radii return
  `None`. Zero-radius disks and zero-length casts are valid.
- Overlap queries include edge contact. Results list walls first, then
  colliders, each in ascending ID order. `QueryTarget.id` identifies the
  body or wall and `QueryTarget.collider` identifies the hit collider or
  wall. One body may appear multiple times. `exclude_body` skips all its
  parts. Casts use the unrounded entry time,
  with the same ordering for ties. Closest casts return `None` on a miss.
- A [`CastHit`](engine/src/query.rt) includes the target, fraction, center,
  contact point, outward normal and `started_inside`. Divide the fraction
  by `evenstep::query::FRACTION_ONE` (2³⁰) to get the portion of the path
  traveled. A cast starting in penetration returns fraction zero, its
  initial center as the point and a zero normal. Starting exactly on a
  face returns a hit with that face's normal.
- The tree prunes branches along the cast. The narrow phase clips against
  box axes or searches for first contact on a disk, capsule or polygon using
  separating planes and 62 fractional time bits. A rotating body
  is sampled at its current angle. Use the simulation's continuous
  collision detection for motion that changes angle during a step.
  Legacy `scene` worlds use a linear scan for these queries.

## Replaceable broad phase

Rigid worlds use [dynamic AABB trees](engine/src/tree.rt) to find
potential collisions. One tree holds a leaf per moving collider and another holds the
walls. Each tree uses pooled nodes, perimeter-based insertion and local
balancing rotations. Moving proxies start with 1/16 world unit of padding
per side. At initial insertion and on swept updates, translation extends
the leading side and rotation extends both sides. The lookahead varies
from three to seven motion increments by collider ID to spread out updates
for similar movers. Extra padding per side is capped at a quarter of the
axis extent or a quarter world unit, whichever is smaller. After an edit,
the tree regroups overlapping branches along the affected path when
doing so reduces their combined perimeter and preserves balance.

The tree caches overlaps between padded leaves. A new, removed or
reinserted leaf updates its potential pairs. Each sweep and contact
refresh still checks the current bounds against those neighbors, so
two colliders can meet or separate inside the padding. A collider with
more than 64 lower-ID neighbors or 64 walls uses a direct tree search
for that list. This bounds cache storage without capping collisions.

Scene validation, edits, contact refresh and continuous collision
detection share the index. Each sweep publishes bounds for all remaining
trajectories before querying any of them. Bounds include the excursion
between endpoints from acceleration and spin. Sleeping and temporarily
stopped bodies stay in the tree. The solver receives candidates in stable
collider order, walls first, with duplicate IDs removed.
Custom backends may use `BroadPhase::seed_body` and `update_sweeps` to
read motion hints. The defaults delegate to `update` and `update_bodies`.

Use `--broad-phase tree` (the default) or `--broad-phase exhaustive` on a
rigid replay. The exhaustive backend scans live IDs independently of the
bounding boxes. This example prints work counts for two separated boxes.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats --broad-phase tree 0 1 2 \
  0 0 60 0 65536 65536 65536 0 0 0   262144 0 60 0 65536 65536 65536 0 0 0
```

### Static and dynamic friction

Rigid bodies and walls have separate static and dynamic friction
coefficients. Both default to zero so existing replays keep their behavior.
Use `--friction 49152 32768` for a static coefficient of 0.75 and a
dynamic coefficient of 0.5 on every surface without an override.

This box starts on the floor at two units per second. Gravity supplies
one unit of downward speed per tick. Sliding friction removes half a
unit of horizontal speed each tick, bringing the box to rest in four ticks.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats --friction 49152 32768 -3932160 4 1 \
  0 65536 131072 0 65536 65536 65536 0 0 0   -327680 -65536 327680 0
```

The [contact solver](engine/src/rigid_solver.rt) computes slip at the
contact, including both bodies' spin. A face shares one tangential
impulse across its normal contact points. The solver adjusts the pressure
at each end as friction applies torque. It cancels slip when the required
impulse fits the static limit `μs × total normal impulse`. After breakaway
it uses the dynamic limit `μd × total normal impulse` until that smaller
impulse can stop the slip. A box already sliding along a surface starts
with dynamic friction. Matching faces retain both the signed impulse and
sliding state for the next tick.

### Accelerated continuous collision detection

The `rigid` and `rigid-final` commands search for the first impact between
moving bodies or between a body and a static wall. This box travels four
world units per tick toward a wall only one raw unit thick. Its elastic
rebound carries it back past the starting point before the tick ends.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 1 1 \
  0 0 15728640 0 2 100 65536 65536 0 0   65659 -65536 65660 65536
```

The [sweep](engine/src/ccd.rt) fits a quadratic to the initial slope and
integrated displacement of each free axis, including angle. Gravity and
torque can reverse motion within one tick even when the endpoints match.
The search bounds relative acceleration and rotating corners, then checks
uncertain intervals in time order at a resolution of 2⁻³⁰ ticks. The
quadratic follows constant-acceleration RK4 up to rounding. A custom
integrator with higher-order motion is approximated by the same curve.

For linearly translating axis-aligned boxes, including box walls, the
engine can solve the entry time along X and Y directly. It checks both
intervals at the later entry time using fixed-point arithmetic. A resolved
pair costs one interval visit. Rotation, curved paths, one-way surfaces,
fractional slopes and ambiguous crossings retain the general search.
Setting a one-interval budget also keeps the general search for diagnostics.

This box rises under downward gravity, hits a ceiling at a quarter tick
and falls. Its free trajectory would have ended at the starting height.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats -943718400 1 1 \
  0 0 0 7864320 64 8 65536 0 0 0   -65536 24584 65536 24585
```

The default budget is 512 intervals per pair per sweep and 64 impact
times per island per tick. Simultaneous hits in an island use one event.
Merged islands inherit the highest count and split members keep their
count. When a budget or time resolution is exhausted, affected bodies
stop at the last safe time for that tick. Unrelated bodies finish the
tick. A stopped body remains an obstacle and a body reaching it also
stops. Budgets reset on the next tick.

Use `World::set_ccd_limits(CcdLimits { events: 64, intervals: 512 })`
to set positive limits. `World::ccd_stats()` reports the last step,
`World::ccd_limited()` flags any early stop and `World::body_ccd_limited(id)`
identifies affected bodies. Add `--stats` for the optional replay records
or `--limits 64 512` to adjust the budgets.

### Use Evenstep as a Rattle library

Download the source archive from [GitHub Releases](https://github.com/ngomes82/evenstep/releases)
and extract it at the root of your Rattle Bazel workspace. It creates
`evenstep/` with source, specifications, proofs and a replay example.
Add `"//evenstep"` to your target's `deps` alongside `"//library/std"`.
The [replay target](engine/replay/BUILD.bazel) imports the public crate
the same way.

```rust
use evenstep::{Aabb, Body, Friction, Spin, World};

fn simulate(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>) -> Option<World> {
    let mut world = World::new_rigid(bodies, spins, walls, -642908)?;
    world.set_all_friction(Friction::new(49152, 32768)?)?;
    world.step();
    Some(world)
}
```

Use `World::set_friction(id, material)` for a body and
`World::set_solid_friction(id, material)` for a wall. Read the values with
`friction(id)` and `solid_friction(id)`. A material change clears cached
loads and wakes affected islands. The setters return `None` for invalid
IDs and for legacy axis-aligned worlds.

`World` is an alias for `IndexedWorld<DynamicTree>`. To use the exhaustive
reference or supply a custom index, pass an empty backend at construction.

```rust
use evenstep::{Aabb, Body, Exhaustive, IndexedWorld, Settings, Spin};

fn reference(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>)
             -> Option<IndexedWorld<Exhaustive>> {
    IndexedWorld::rigid_with_broad_phase(
        bodies, spins, walls, -642908, Settings::standard(), Exhaustive::new(),
    )
}
```

Implement [`BroadPhase`](engine/src/broad_phase.rt) to replace the index.
Keep collider and wall IDs separate. `update` inserts or replaces a proxy,
`remove` retires it, and `query` appends live IDs below an exclusive upper
bound. Include every overlap, even exact edge contact. False positives are
safe. `Bounds` uses inclusive left, bottom, right and top coordinates in
raw Q16.16 units with 30 extra fractional bits. The engine handles ordering
and exact shape tests. The optional `cast` method can prune candidates
along a path. Its default implementation queries the swept bounds.
Backends may implement `sync_pairs` and `pairs` to reuse potential pairs.
The optional `update_bodies` hook receives a complete batch of bounds
and a live-slot mask. Its default calls `update` in ascending live ID order.
Backends can report derived bounds storage with `proxy_cache_bytes`.
The engine calls `sync_pairs` after publishing all proxies for a pass.
By default `pairs` delegates to `query`. Scene validation and spatial
queries work independently of the pair cache.

`//evenstep:evenstep` is the library. Use `//evenstep/replay:replay`
for the CLI. From this repository, build the library with
`docker compose run --rm rattle bazel --batch build //evenstep`.

The [workflow](.github/workflows/release.yml) builds and checks every
push to `main`. Successful runs retain downloadable artifacts for seven
days. Adding or increasing the repository [VERSION](VERSION) file in
`MAJOR.MINOR.PATCH` format also publishes a GitHub release for the pushed
commit. For example, `0.8.16` produces the tag `v0.8.16`. Unchanged versions
skip publishing. Existing tags and published artifacts are never replaced.
Each release includes a source archive, a Linux x86-64
archive with the six Rattle library files in `evenstep/lib/`, and
`SHA256SUMS`. Match precompiled files to the compiler revision and image
in `evenstep/toolchain.txt`. The source archive is the Bazel dependency.

## Rigid bodies

The `rigid` mode simulates boxes, circles, capsules and convex polygons
with angular velocity, torque and rotational inertia. This example starts
two boxes facing each other.
The first spins under a one-tick torque, then strikes the second off-center.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 24 2 \
  -131072 32768 393216 0 65536 32768 65536 32768 0 0 \
    65536     0      0 0 32768 65536 65536 32768 0 0 \
  at 1 torque 0 1966080
```

Look at the `R` rows for angular velocity and the `P` rows for contact
points. Use `rigid-final` to print only the final frame. To build and run
the full replay suite from the repository root, use `docker compose run --rm rattle`.

### Scene format

```text
rigid [--profile] [--stats] [--events] [--hashes] [--check-rollback] [--save T PATH]
  [--impact-threshold speed] [--substeps N] [--iterations N]
  [--broad-phase tree|exhaustive] [--limits events intervals]
  [--friction static_mu dynamic_mu]
  [rk4|euler] ay ticks count
  (x y vx vy half_width half_height mass restitution angle omega)...
  [left bottom right top]...
  [chain open|loop count (x y)...]...
  [part BODY x y angle half_width half_height mass]...
  [outline BODY [simplify tolerance] count (x y)...]...
  [shape ID box|circle|capsule]...
  [shape ID polygon radius count (x y)...]...
  [density ID value]...
  [surface ID restitution static_mu dynamic_mu]...
  [contact-material|wall-material ID belt_speed rolling_length one_way]...
  [rule|wall-rule A B ignore|default]...
  [rule|wall-rule A B surface restitution static_mu dynamic_mu]...
  [filter|wall-filter ID category mask group sensor]...
  [type ID dynamic|static|kinematic]...
  [gravity-scale ID scale]...
  [damping ID linear angular]...
  [lock ID bits]...
  [joint KIND A B ax ay bx by parameters...]...
  [collide J 0|1]...
  [limits J low high]...
  [break J force torque]...
  [motor J speed maximum | servo J target maximum hertz damping | drive J effort]...
  [brake J maximum | ramp J speed maximum acceleration]...
  [limited-servo J target maximum hertz damping speed]...
  [at T action args...]...
  [query T filters... operation args...]...

rigid [--profile] [--stats] [--events] [--hashes] [--check-rollback] [--save T PATH]
  [--broad-phase tree|exhaustive] [rk4|euler] --load PATH ticks
  [at T action args...]... [query T filters... operation args...]...
```

Supply one group per initial body, then optional static rectangles and chains.
Ticks, counts and IDs are integers. Physical inputs are signed Q16.16
integers, so `65536` means one unit.

- Positions are centers of mass, positive Y points up and `ay` is gravity.
  Velocities are per second. Half-sizes and total body mass must be positive.
  Colliding solids can start touching. Their interiors must be disjoint.
  Siblings, sensors, filtered or ignored pairs, pairs excluded by a joint and pairs
  with no dynamic participant may overlap.
- Angles increase counterclockwise in radians. A quarter turn is `102944`
  and angles wrap at `411775`. Angular velocity `omega` is in radians per second.
- Restitution runs from `0` to `65536` (elastic). Pairs use the lower value.
  A wall uses the moving collider's value. The default bounce threshold is
  `32768` raw units per second along the contact normal.
- [Friction coefficients](engine/src/friction.rt) must satisfy
  `0 ≤ dynamic_mu ≤ static_mu`. Values above `65536` are valid. The engine
  takes the integer square root of the product of the two surfaces'
  coefficients, separately for static and dynamic friction. A zero on
  either surface makes the corresponding mixed coefficient zero.

### Commands

Body, collider, wall and joint IDs each start at zero in input order and survive removals.
See [runtime edits](#edit-a-running-world) for creation and removal commands.
List events in tick order starting at tick 1. Events on the same tick run
in input order before integration.

| Command | Effect |
| --- | --- |
| `at T type ID KIND` | Switch to dynamic, static or kinematic motion |
| `at T velocity ID vx vy omega` | Set linear and angular velocity on a dynamic or kinematic body |
| `at T target ID x y angle` | Drive a kinematic body to a world pose over this tick |
| `at T gravity-scale ID scale` | Set this body's gravity multiplier |
| `at T damping ID linear angular` | Set both drag coefficients |
| `at T force ID fx fy` | Add force at the center of mass for this tick |
| `at T force-at ID fx fy rx ry` | Add force at a world-axis offset for this tick |
| `at T torque ID tau` | Add torque for this tick only |
| `at T kick ID jx jy rx ry` | Apply momentum at offset `(rx, ry)` from the center, measured along world axes |
| `at T spin ID angle omega` | Set a non-overlapping orientation and angular velocity |
| `at T impulse ID jx jy` | Apply momentum at the center |
| `at T move ID x y` | Set a non-overlapping center |
| `at T material ID mass restitution` | Change total body mass and default restitution, updating inertia |
| `at T friction ID static_mu dynamic_mu` | Set the body's friction coefficients |
| `at T solid-friction ID static_mu dynamic_mu` | Set the wall's friction coefficients |
| `at T surface ID restitution static_mu dynamic_mu` | Override one collider's surface |
| `at T contact-material ID speed length one_way` | Change the collider's belt speed, rolling resistance and platform flag |
| `at T wall-material ID speed length one_way` | Change a wall's contact material |
| `at T rule A B ...` or `at T wall-rule A W ...` | Apply or clear a [pre-solve rule](#pre-solve-rules) |
| `at T filter ID category mask group sensor` | Replace one collider's collision filter |
| `at T wall-filter ID category mask group sensor` | Replace a wall's collision filter |
| `at T lock ID bits` | Replace the body's [axis locks](#lock-individual-axes) |
| `at T wake ID` | Wake the whole contact and joint island |
| `at T remove ID` | Remove a body, its colliders and joints and wake its old island |
| `at T remove-solid ID` | Remove a static rectangle and wake its dependents |
| `at T gravity ay` | Change gravity and wake dynamic bodies |

Use a joint ID `J` for the following commands. The [drive and limit
settings](#motors-servos-and-limits) also accept the `at T` prefix.

| Command | Effect |
| --- | --- |
| `at T stop J` | Disable the motor, servo or constant drive |
| `at T unlimit J` | Clear both hinge, slider or wheel stops |
| `at T length J L` | Set a distance, rope maximum, spring length or signed suspension rest travel |
| `at T tune J hertz damping` | Change a spring or suspension's frequency and damping ratio |
| `at T ratio J ratio` | Change the signed gear ratio and bind at the current phase |
| `at T remove-joint J` | Disconnect the joint and retain both bodies |

### Replay queries

Append observations after all edits. Use any number of spatial queries
with the optional filters in the order shown below.

```text
query T [bodies|walls] [awake] [physical] [mask bits] [skip-body ID] [skip-wall ID] operation args...
```

Tick zero observes the initial scene. Later queries run after the specified
step, including that tick's edits. The `-final` modes accept only queries
for the final tick. `awake` excludes sleeping dynamics, static bodies
and stationary kinematic bodies. It keeps legacy walls.
In rigid worlds, `physical` excludes sensors and `mask` selects matching
category bits. Queries include all categories and sensors by default,
independently of the pair collision rules. In Rattle, start with
`QueryFilter::all()` and set `sensors` or `category_mask` as needed.
For example, `query 12 bodies awake skip-body 0 circle 0 0 131072` finds
colliders of awake bodies other than body 0 within two units of the origin at tick 12.

For two distinct live rigid bodies, use [`query T distance A B`](#measure-the-gap-between-two-bodies)
or `world.shape_distance(a, b)`. The result is the smallest distance across
all their collider pairs. Use `world.collider_distance(a, b)` to select two
specific collider IDs. Both methods ignore collision
filters and take no query flags. The returned [`ShapeDistance`](engine/src/convex.rt)
has fields `distance`, `a`, `b` and `normal`. Touching or overlapping bodies
report zero distance. For penetration the points can lie on opposing surfaces.

### Replay records

| Tag | Fields after the tag |
| --- | --- |
| `W` | tick, number of bodies active at the start of the step |
| `HS` | with `--hashes`, local tick, absolute world tick, unsigned decimal state hash |
| `PF`, `PW`, `PM` | with `--profile`, [timing, work and capacity](docs/performance.md#replay-rows) after each completed step, including in final-only mode |
| `L` | tick where at least one island stopped early, omitted on complete ticks |
| `D` | with `--stats`, tick, pair checks, interval visits, swept impacts, island event limits, pair search limits, time precision stops, limited body count |
| `Q` | with `--stats`, tick, queries, visits, candidates, reinserts, rotations, body height, wall height, body perimeter ratio, wall perimeter ratio |
| `F` | with `--stats`, tick and ID of each body stopped early |
| `B` | tick, ID, x, y, vx, vy, island, quiet ticks, sleeping (0/1) |
| `R` | tick, ID, angle, omega, moment of inertia |
| `BM` | tick, body ID, type (0 dynamic, 1 static, 2 kinematic), gravity scale, linear damping, angular damping |
| `N` | tick, wall ID, first wall ID of chain, segment count, start x and y, end x and y |
| `Z` | tick with a replacement geometry snapshot |
| `M` | tick, body ID, total body mass at the snapshot |
| `I` | tick, collider ID, body ID, COM-relative local x and y, local angle, half-width, half-height, part mass |
| `X` | tick, generated collider ID, body ID, internal edge mask. Bit i marks the edge from vertex i to the next vertex |
| `G` | tick, polygon collider ID, area, mass, original centroid x and y, radius, hull vertex count |
| `V` | tick, polygon collider ID, vertex index, centered local x and y, outward local normal x and y |
| `J` | tick, joint ID, ax, ay, bx, by, axis x, axis y, coordinate, frame angle, force x, force y, direct torque, motor effort |
| `JM` | tick, joint ID, current ramp speed setpoint, emitted for initialized ramps |
| `JB` | tick, retired joint ID, one-based substep, force x, force y, direct torque. Emitted even without `--events` |
| `E` | with `--events`, tick, A, B, B is a wall (0/1), sensor pair (0/1), begin (1) or end (0) |
| `IM` | with `--events`, tick, collider A, collider B, wall flag, point x and y, normal x and y, approach speed (Q16.16), normal impulse (Q32.32) |
| `RM` | with `--stats` and a nonzero belt speed or rolling length, tick, A, B, wall flag, combined belt speed, rolling length, signed angular impulse on A (48 fractional bits) |
| `S` | with `--events`, tick, A, B, B is a wall (0/1) for each current sensor pair |
| `Y` | with `--events`, tick and unresolved sensor sweep count, omitted when zero |
| `P` | tick, collider A, partner B, B is static (0/1), point x, point y, normal x, normal y, accumulated normal impulse |
| `K` | tick, collider A, partner B, B is a wall (0/1), first and second contact feature IDs (−1 when the second point is absent) |
| `T` | with `--stats` and nonzero mixed static friction, tick, A, B, B is static (0/1), mixed static and dynamic coefficients, signed tangent impulse, sliding (0/1) |
| `U` | tick, zero-based query index in input order, result count including zero for a miss |
| `A` | tick, query index, surface distance, world point A x and y, world point B x and y, normal x and y from B toward A |
| `O` | tick, query index, wall flag (0/1), ID of overlapping target |
| `H` | tick, query index, wall flag (0/1), target ID, Q30 fraction, center x and y, contact x and y, normal x and y, started inside (0/1) |

Each frame omits `BM` for bodies with the default settings
(`0,65536,0,0`). Use these defaults again whenever the row is absent.
The sleeping flag in `B` also marks static and idle kinematic bodies.
Their reported mass and inertia are the retained geometric values.

The first frame includes `N` for each chain segment and, for compounds,
`I` for each collider. A spawn, collider edit or static geometry addition
or chain removal emits a `Z` snapshot after that tick's edits. A filter edit
on an outline piece also refreshes the snapshot. Replace
the previous geometry with all live `I`, `X`, `G`, `V` and `N` records from the
frame, even when a list is empty. `M` gives the mass of each live body,
including those with no shapes. Ordinary body and rectangle removals
remain visible through the original scene commands and live body rows.

`B`, `M`, `R` and `F` use body IDs. `E`, `S`, `P`, `K`, `T`, `O` and `H`
use collider IDs for dynamic targets and wall IDs for static targets.

Each polygon emits one `G` row and one `V` row per hull vertex in the first
printed frame. This is tick zero for `rigid` and the final tick for
`rigid-final`. For contacts involving a polygon, `K` identifies the points
in the following one or two `P` rows. Feature IDs are local to the pair.

Each live joint emits a `J` row without extra flags. Anchors and axes are
in world space. The coordinate is length, signed slider or wheel travel,
unwrapped relative angle or gear phase error. For hinges, wheels and welds
the frame angle is B's current angle plus the initial relative angle.
For gears it is A's expected angle given B's current phase and ratio.
The last four fields report the tick's
average force on A, direct torque and signed motor effort in Q16.16.

The `Q` work counters cover both sweeps and contact refreshes. They reset
at the start of each step. Queries count tree searches or exhaustive
scans. Visits count tree nodes or exhaustive slots. Candidates count
unique hits returned to each caller, including hits from cached lists.
A step can have candidates with zero searches. Height counts edges. Perimeter
ratios are the sum of all node perimeters divided by the root perimeter,
scaled by 1000. `World::broad_phase_stats()` returns work counters.
`World::broad_phase_quality(wall)` computes height and ratio on demand.

Swept impacts count pairs at the selected times, excluding resting
constraints. A pair can be checked more than once in a tick.
Each touching rigid solid pair has one or two `P` rows. Points are in world coordinates,
normals point toward A and impulses use raw mass × raw velocity. A frame
shows contacts still present at its end. A bounce can separate the boxes
before the frame is printed. Each `T` row covers the whole face. Its
positive tangent on A points along `(normal_y, -normal_x)`, to the right
for a box on a horizontal floor.

### How rotation works

Create a [`World::new_rigid`](engine/src/scene.rt) with one
[`Spin::new(angle, omega)`](engine/src/rotation.rt) per body. A uniform
rectangle has center inertia `I = mass × (half_width² + half_height²) / 3`.
The engine keeps the full product when computing `torque / I` and angular
impulses. A disk uses `I = mass × radius² / 2`. A capsule combines
the central rectangle and two semicircles at uniform density.
Use `rotation::shape_inertia(body, spin)` with values from the same slot
for the reported Q16.16 inertia. The original `rotation::inertia(body)`
still assumes a box.

For box pairs the [collision detector](engine/src/obb.rt) checks the four
local face axes and clips the incident edge against the reference face.
[Disks and capsules](engine/src/rounded.rt) use a point or segment expanded
by a disk. The detector checks face normals and closest vertices, retaining
two contact points when parallel sides meet. The
[solver](engine/src/rigid_solver.rt) uses velocity at each contact point
and solves both ends of a face together.

For a flat stack on a stationary foundation, the solver works from the
leaves down, balancing vertical momentum and torque at each support.
If any face would need to pull, the load lies outside the contact patch,
or the island has competing supports, the whole island uses the iterative
solver. Restitution uses approach speeds measured before the gravity kick.
Stationary trajectories need no continuous search. Moving bodies still
sweep against the entire stack, including sleepers.

For [polygon contacts](engine/src/convex.rt), the separating axis test
(SAT) finds the reference face. Edge clipping produces up to two points.
Feature IDs let the solver reuse the impulse for a point that persists
when the other point disappears. The Gilbert–Johnson–Keerthi (GJK)
distance algorithm finds closest points on separated convex cores and
resolves rounded corner gaps. If GJK stalls or reaches 24 iterations,
the engine checks vertex and edge pairs directly.

The [rigid integrator](engine/src/rigid.rt) preserves fractional motion
between impacts. For sustained sliding without joints it uses the average of initial and
solved speeds on constrained axes. If an impact shortens a sweep, the
engine recomputes support and friction loads for the elapsed time and updates
the swept bounds for the next interval.

`World::step` defaults to RK4. `World::step_with` accepts a custom
[`Integrator`](engine/src/integrator.rt) for linear and angular free motion.
It receives position, speed, acceleration and duration in 2⁻³⁰ ticks and
returns displacement per full tick and final speed. The solver scales
displacement to the impact time and applies contact impulses. For a body
attached to a joint, the integrator updates velocity at the start of each
substep. The solver then applies constraints and advances the body at the
solved velocity until the next impact or substep boundary.

RK4 and semi-implicit Euler use a constant-speed path when acceleration
is zero. Custom integrators receive calls in body order, X then Y then
angle. Implement `independent_axes()` returning `true` only when changing
that order within a prediction block has no observable effect.

## v0.6 · Axis-aligned scenes and sleeping

`scene` and `scene-final` are frictionless. They use the same body format
without `angle omega` and omit the rotation and friction commands.
They retain swept X-then-Y collision
detection and the [stack solver](engine/src/constraints.rt). Their `C`
rows contain tick, body A, partner B, static flag, axis (X=0, Y=1),
normal sign and accumulated impulse. This example removes a supporting
box after both bodies fall asleep.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- scene -7200 34 2 \
  0 1 0 0 1 1 65536 0   0 3 0 0 1 1 65536 0   -50 -1 50 0   at 32 remove 0
```

Both modes cache impulses and group touching bodies into
[islands](engine/src/contacts.rt). A shared floor leaves islands independent.
The lowest live ID names each island. By default an island sleeps after
30 undisturbed ticks with unchanged poses and speeds at most 655 raw
units per second. Under gravity each body needs support from a static
face, directly or through other bodies. Edits and new contacts wake
affected islands. Use `World::with_settings` or `World::rigid_with_settings`
to adjust solver iterations, sleep and bounce thresholds.

### Earlier replay commands

| Arguments | Behavior |
| --- | --- |
| `simulate [rk4\|euler] ay ticks count` | Same boxes as `scene`, without events or persistent state |
| `world ay ticks count` | Equal-mass boxes, each given as `x y vx vy half_width half_height` |
| `gravity x y vx vy half_width half_height ay ticks` | One box falling among static rectangles |
| `x y vx vy ticks` | Constant point motion |
| No arguments | Original four-row [replay](tests/replay.csv) |

The first three commands accept trailing static rectangles in the scene format.

## Quick CPU check

From the repository root, run the reference tests with Docker Compose.

```sh
docker compose run --rm reference
```

With Python 3.10 or newer, the same check runs directly.

```sh
python3 -B tests/test_replay.py
```

The [reference](tests/test_replay.py) uses closed-form arithmetic for constant
motion and measures the distance to each obstacle for gravity replays.
The [dynamics fixtures](tests/dynamics_reference.py) use exact fractions and
known impact times to check integration and collision response.
Run the separate compiler check below to test the Rattle code itself.

## Build and check Rattle

Use Linux on x86-64 with AVX2 and Docker Compose v2. On Windows, use Linux
containers with WSL2. Compose uses the pinned Rattle Toolchain 0.1 image.
The first Bazel build needs network access for dependencies.

```sh
docker compose run --rm rattle
```

Compose mounts [engine/](engine) read-only as the
`//evenstep` package inside Rattle's Bazel workspace and retains a local cache.

The [runner](tests/check-rattle.sh) checks the reference, builds with proofs
enabled and compares independent runs of the [motion](tests/check_motion.py),
[stacking and sleep](tests/check_scene.py), [rotation](tests/check_rotation.py)
and [continuous collision](tests/check_ccd.py) replays. The
[stability checks](tests/check_stability.py) cover acceleration reversals,
island limits, momentum, kinetic energy and seeded stress cases.
The [friction checks](tests/check_friction.py) cover breakaway, stopping
distance, material mixing, wake behavior and tangential impact response.
The [joint checks](tests/check_joints.py) cover lock masks, drive limits,
substep budgets, continuous hinge angles, sliders, ropes, springs and
sleeping or removing connected bodies.
The [advanced joint checks](tests/check_advanced_joints.py) exercise wheel
travel, gear phase and ratio edits, break loads, brakes, ramps and servo caps.
The [polygon checks](tests/check_polygons.py) cover hull ordering, mass
and inertia, corner distances, contact IDs, casts and continuous sweeps.
The [compound checks](tests/check_compounds.py) cover parallel-axis inertia,
sibling exclusion, independent contacts and materials, slot removal,
queries and rotating attachments.
The [terrain checks](tests/check_terrain.py) cover seams, peaks, back-face
passage and casts. The [runtime checks](tests/check_runtime.py) cover
ID stability, mass changes, joint anchors, sensor events and static edits.
The [outline checks](tests/check_outlines.py) cover deterministic partitions,
mass integrals, hidden edges, casts through recesses, CCD and edited seams.
The [body motion checks](tests/check_body_motion.py) cover type changes,
kinematic sweeps, sleeping riders, joint anchors, drag and force duration.
The rigid checks compare physical replay rows against the exhaustive
backend, allowing work counts to change. The [broad-phase cases](tests/check_broad_phase.py)
exercise sorted insertion, overlapping walls, edits, sleeping bodies and
rotating sweeps. The [query checks](tests/check_queries.py) cover filters,
boundaries, thin walls, hit ordering and exact rational reference cases.
To include the optional 10,000-body workloads, run
`docker compose run --rm rattle bash /tests/check-rattle.sh --stress`.

Use `docker compose run --rm rattle bash /tests/check-rattle.sh --bench`
to save optional benchmark results under `benchmarks/`. Small scenes run on both backends.
The 1,024 and 10,000 body grids use the tree. Profiles include every tick
even when the replay only prints the final body poses. The [engineering targets](docs/engine-direction.md)
describe how to evaluate each subsystem against Box2D and Rapier. No
cross-engine performance comparison has been established.

To use another compiler, set `RATTLE_IMAGE` to its image name. For example,
to bootstrap from the [Dockerfile](docker/Dockerfile) locally, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm rattle
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).
