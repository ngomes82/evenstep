# Evenstep replay CLI

[Project overview](../README.md) · [Library and simulation guide](engine.md) · [Viewer](../tools/viewer/README.md)

The replay executable reads a scene and scheduled actions from its command
line. It writes tagged CSV records to standard output. Run the examples
from the repository root. The `--` after `//evenstep/replay` separates the
Bazel options from the replay arguments.

- [Scene format](#scene-format) lists the flags and initial geometry.
- [Commands](#commands) apply changes before a numbered step.
- [Replay queries](#replay-queries) inspect a frame after the step.
- [Replay records](#replay-records) describe each CSV tag.
- [Save once, try two actions](engine.md#save-once-try-two-actions) shows how to branch from a snapshot.
- [Axis-aligned scenes](#axis-aligned-scenes-and-sleeping) and [earlier modes](#earlier-replay-commands) cover the simpler input formats.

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
- [Friction coefficients](../engine/src/friction.rt) must satisfy
  `0 ≤ dynamic_mu ≤ static_mu`. Values above `65536` are valid. The engine
  takes the integer square root of the product of the two surfaces'
  coefficients, separately for static and dynamic friction. A zero on
  either surface makes the corresponding mixed coefficient zero.

### Commands

Body, collider, wall and joint IDs each start at zero in input order and survive removals.
See [runtime edits](engine.md#edit-a-running-world) for creation and removal commands.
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
| `at T rule A B ...` or `at T wall-rule A W ...` | Apply or clear a [pre-solve rule](engine.md#pre-solve-rules) |
| `at T filter ID category mask group sensor` | Replace one collider's collision filter |
| `at T wall-filter ID category mask group sensor` | Replace a wall's collision filter |
| `at T lock ID bits` | Replace the body's [axis locks](engine.md#lock-individual-axes) |
| `at T wake ID` | Wake the whole contact and joint island |
| `at T remove ID` | Remove a body, its colliders and joints and wake its old island |
| `at T remove-solid ID` | Remove a static rectangle and wake its dependents |
| `at T gravity ay` | Change gravity and wake dynamic bodies |

Use a joint ID `J` for the following commands. The [drive and limit
settings](engine.md#motors-servos-and-limits) also accept the `at T` prefix.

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

For two distinct live rigid bodies, use [`query T distance A B`](engine.md#measure-the-gap-between-two-bodies)
or `world.shape_distance(a, b)`. The result is the smallest distance across
all their collider pairs. Use `world.collider_distance(a, b)` to select two
specific collider IDs. Both methods ignore collision
filters and take no query flags. The returned [`ShapeDistance`](../engine/src/convex.rt)
has fields `distance`, `a`, `b` and `normal`. Touching or overlapping bodies
report zero distance. For penetration the points can lie on opposing surfaces.

### Replay records

| Tag | Fields after the tag |
| --- | --- |
| `W` | tick, number of bodies active at the start of the step |
| `HS` | with `--hashes`, local tick, absolute world tick, unsigned decimal state hash |
| `PF`, `PW`, `PM` | with `--profile`, [timing, work and capacity](performance.md#replay-rows) after each completed step, including in final-only mode |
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

## Axis-aligned scenes and sleeping

`scene` and `scene-final` are frictionless. They use the same body format
without `angle omega` and omit the rotation and friction commands.
They retain swept X-then-Y collision
detection and the [stack solver](../engine/src/constraints.rt). Their `C`
rows contain tick, body A, partner B, static flag, axis (X=0, Y=1),
normal sign and accumulated impulse. This example removes a supporting
box after both bodies fall asleep.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- scene -7200 34 2 \
  0 1 0 0 1 1 65536 0   0 3 0 0 1 1 65536 0   -50 -1 50 0   at 32 remove 0
```

Both modes cache impulses and group touching bodies into
[islands](../engine/src/contacts.rt). A shared floor leaves islands independent.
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
| No arguments | Original four-row [replay](../tests/replay.csv) |

The first three commands accept trailing static rectangles in the scene format.
