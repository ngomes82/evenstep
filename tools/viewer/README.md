# Evenstep simulation viewer

Watch a running `rigid` or `scene` replay and inspect individual ticks. The
viewer uses Python's standard library and a browser canvas. Evenstep computes
all motion and collisions. The browser converts Q16.16 to display units.

![Tower strike paused at tick 216. The inspector shows body 0 awake with zero velocity.](example.png)

## Run the viewer

From the repository root, use the same terminal you use for Docker Compose.
On Windows this can be your WSL terminal.

```sh
python3 tools/viewer/serve.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) in your browser. The first
connection starts the replay through the project's `rattle` Compose service.
The initial layout stays visible while Bazel starts. Check the terminal for
build output. Use `--port 8766` to change the port or `--open` to open a browser
on the same host. **Ctrl+C** stops the server.

The default [tower scene](tower-strike.txt) has 14 dynamic bodies and three static
walls. At normal speed, 600 ticks take ten seconds if the source keeps up.

### Inspect step cost

```sh
python3 tools/viewer/serve.py --demo wheel-suspension --profile
```

For a breakdown by physics phase, the separate
[profiler](../profiler/README.md) accepts these same scene files.

After tick zero the **Step profile** panel shows engine time, substeps,
CCD flights, contact refreshes, solver calls, contact and joint rows, row
visits, CCD intervals and selected vector capacities. Pause and step
through an impact to compare its cost with adjacent ticks. Browser drawing
and playback speed are outside the timer. For a recorded stream, supply
`--profile` when the CSV contains `PF`, `PW` and `PM` rows. See the
[profiling guide](../../docs/performance.md) for workloads and units.

### Choose a scene

To switch scenes, stop the server, start it with a different `--demo` name
and reload the page. Try the [contact demos](#contact-demos),
[body motion demos](#body-motion-demos),
[outline demos](#outline-demos),
[terrain and runtime demos](#terrain-and-runtime-demos),
[compound demos](#compound-demos),
[polygon demos](#polygon-demos) or [joint demos](#joint-demos).
Use `--help` to list all available names.

### Why body 0 launches at tick 240

In the screenshot, body 0 has come to rest but is still dynamic. Four
seconds into the demo, the replay applies this scripted impulse just
before stepping tick 240.

```text
at 240 kick 0 1310720 2359296 0 49152
```

In world units, the impulse is (20, 36). Body 0 has mass 4, so the kick
adds (5, 9) units per second to its velocity before gravity and collisions
act. Applying it 0.75 units above the center of mass also adds clockwise spin.

To watch the tower settle without the kick, copy `tower-strike.txt` to
`tools/viewer/no-kick.txt`, comment out the `at 240 kick` line with `#`,
and run `python3 tools/viewer/serve.py --scene tools/viewer/no-kick.txt`.

## Inspect a branch point

```sh
python3 tools/viewer/serve.py --demo branch-point
```

Pause at tick 60, just before the impulse. The inspector shows a 16-digit
state hash for each frame when a scene uses `--hashes`. Compare it with
`python3 tools/snapshot.py build/base.evs` from the
[branching example](../../docs/engine.md#save-once-try-two-actions). The fast
branch uses the same impulse as this demo. At world tick 180 their hashes
should agree. Timeline scrubbing only changes the displayed frame. Use the
replay CLI or the Rattle API to restore a checkpoint and change the inputs.

## Contact demos

```sh
python3 tools/viewer/serve.py --demo conveyor-transfer
```

| Demo | What to watch |
| --- | --- |
| [conveyor-transfer](scenes/conveyor-transfer.txt) | A fixed deck feeds crates onto a lower belt. At tick 300 the floor reverses. At 455 it stops. |
| [jump-through](scenes/jump-through.txt) | Both boxes jump up through the decks. The right deck moves with its rider. At tick 170 the left box drops through, then jumps again at 245. |
| [rolling-race](scenes/rolling-race.txt) | Three disks start at equal speed and spin. The lower lanes have progressively more rolling resistance. |
| [impact-gallery](scenes/impact-gallery.txt) | Three disks share one floor. The left settles, the center rebounds and the right crosses to the lower shelf. |

**Surface marks** show gold belt arrows, mint one-way markers and purple
rolling resistance on rectangular surfaces. Select a collider to see its
belt speed, rolling length and active pair rules. With `--stats`, a contact
with a belt or rolling resistance also shows the other collider or wall,
the mixed settings and the signed rolling impulse on the selected collider.
**Impact rings** highlight
the reported contact point and normal for ten ticks. Pause and step back
to the first ring for the incoming speed and normal impulse in the activity log.

The inspector counts physical **Impact events** separately from **CCD impacts**.
The first uses the speed threshold and accepted impulse. The second counts
sweep work. Set `--impact-threshold 98304` after `--events` to show only
impacts faster than 1.5 units per second. See the
[material commands](../../docs/engine.md#surface-motion-and-rolling-resistance)
and [pair rules](../../docs/engine.md#pre-solve-rules) for custom scenes.

## Body motion demos

```sh
python3 tools/viewer/serve.py --demo moving-platforms
```

Select a body to see its **Body type**, gravity scale, linear and angular
damping, and total applied force for the displayed tick. Teal bodies are
kinematic, slate blue bodies are static, and sleeping dynamic bodies are
grey. Fixed and idle supports do not count toward **Awake**. The mass and
inertia fields show the geometric properties retained across type changes.

| Demo | What to watch |
| --- | --- |
| [`moving-platforms`](scenes/moving-platforms.txt) | The riders settle first. At tick 61 the left platform picks up its stack through friction. The elevator starts at 91. Watch the riders wake, stop and return. |
| [`kinematic-paddle`](scenes/kinematic-paddle.txt) | Select body 0. Its angular speed stays prescribed through impacts and reverses at tick 210. |
| [`body-switch`](scenes/body-switch.txt) | The shelf starts static, travels as a kinematic body at tick 61 and reaches its exact target at tick 181. At tick 210 it becomes dynamic and an off-center force tips it. |
| [`gravity-lab`](scenes/gravity-lab.txt) | Four disks start with gravity scales 1, 0.25, 0 and −1. At tick 180 each gets a new scale. |
| [`force-lab`](scenes/force-lab.txt) | Slow playback to ⅛× at tick 30. Ten ticks of equal thrust start at 31. The upper box coasts, the middle box has drag and the bottom box spins from the offset. Its damping changes at tick 181. |

**Applied forces** draws pink arrows from the commanded offsets relative
to the displayed center. The arrows show the direction of each force for
that tick, with length scaled for readability. Yellow velocity vectors
show the resulting motion. Gravity, impulses and contact reactions are
separate from the force display. See the [body commands](../../docs/replay.md#commands).

## Outline demos

```sh
python3 tools/viewer/serve.py --demo concave-catcher
```

Each scene uses the engine's [ordered outline command](../../docs/engine.md#define-an-outline).
The server reads the partition from the replay. While the launcher starts,
the preview uses the supplied half-sizes. Tick zero replaces those boxes
with the actual shapes.

| Demo | What to watch |
| --- | --- |
| [`concave-catcher`](scenes/concave-catcher.txt) | Disks, a box and a capsule drop through the opening of a static U. Scripted impulses lift two disks at ticks 220 and 310. |
| [`spinning-stars`](scenes/spinning-stars.txt) | Three five-point stars spin freely and exchange momentum at their tips and recesses. Select different pieces to see the shared body ID and angular velocity. |
| [`puzzle-lock`](scenes/puzzle-lock.txt) | A flared tab fits inside a matching socket. The two bodies can slide only along X. Opposing impulses pull them together and apart at ticks 100, 200 and 300. |
| [`concave-gears`](scenes/concave-gears.txt) | Only the left hinge has a motor. The right gear turns through tooth contacts. The motor reverses at tick 210. |
| [`outline-seams`](scenes/outline-seams.txt) | A disk slides along the top of an inverted U and receives a reverse impulse at tick 168. At ticks 0, 90, 180, 270 and 360, a ray crosses the entire beam. Look for one entry on the outside. |

Turn **Decomposition** on to color the individual pieces and trace their
shared edges with dashed amber lines. Turn it off to see the exterior
silhouette. **Face normals** skips shared edges. **Hull vertices** labels
each piece in its own local order. Click inside a piece to inspect its
area and centroid, or click inside a recess to pick an object behind it.
Sleeping and CCD warning colors take precedence over piece colors.

## Terrain and runtime demos

Run one command at a time from the repository root.

```sh
python3 tools/viewer/serve.py --demo terrain-run
python3 tools/viewer/serve.py --demo terrain-loop
python3 tools/viewer/serve.py --demo runtime-workshop
```

Under **Display layers**, enable **Terrain normals and IDs**. Each blue
arrow points toward the blocking side. Labels such as **W4** identify
wall slots. The dots mark shared vertices. Use **Contact normals** to
compare each impact direction with the terrain arrows.

| Demo | What to inspect |
| --- | --- |
| [`terrain-run`](scenes/terrain-run.txt) | Follow disk 2 as it rises through W4 from below. Watch the other shapes cross the joint between ramps W2 and W3. At tick 0 the downward ray hits the ramp and the upward ray passes through the floor. |
| [`terrain-loop`](scenes/terrain-loop.txt) | The outer boundary faces inward and the diamond faces outward. Step from tick 239 to 240 to see the entire inner loop disappear. |
| [`runtime-workshop`](scenes/runtime-workshop.txt) | Select body 0 and enable **Centers of mass**. Step through the edits below and scrub backward to inspect earlier collider layouts. |

### Runtime workshop timeline

| Tick | Change |
| --- | --- |
| 45 | The shuttle gains circular sensor C1. Its mass and center stay fixed relative to the chassis. |
| 80 and 90 | Static trigger W2 appears, then body 1 spawns with collider C2. |
| 120 | Bumper C3 adds mass. The center shifts toward it while the original chassis continues along its path. |
| 185 and 190 | The sensor retires, followed by the bumper. Select the chassis to compare the mass and inertia with tick 120. |
| 210 and 280 | The trigger retires, then body 1 disappears. |
| 300 and 320 | Body 2 spawns with capsule C4. Gravity switches on. |
| 360 and 365 | Both floor segments disappear and a lower rectangular floor arrives. |

Use [runtime edit commands](../../docs/engine.md#edit-a-running-world) to write
your own timeline. The body menu follows the live body IDs. The collider
menu lists that body's surviving parts in attachment order.

## Compound demos

Start the hammer from the repository root and open
[127.0.0.1:8765](http://127.0.0.1:8765/).

```sh
python3 tools/viewer/serve.py --demo compound-hammer
```

Pause with **Space** and enable **Centers of mass**. Click the handle,
then the head. The **Body inspector** stays on body 0 and shows one center
of mass, velocity, mass and inertia. The **Collider inspector** changes
from collider 0 to collider 7. Compare their offsets, part masses,
filters and surface coefficients. Use the collider menu to reach parts
that overlap on screen.

| Demo | What to inspect |
| --- | --- |
| [`compound-hammer`](scenes/compound-hammer.txt) | The head has three times the handle's mass. Joint 0 pins the whole hammer. Its servo engages at tick 230 and turns off at 380. |
| [`compound-vehicle`](scenes/compound-vehicle.txt) | Body 0 combines the chassis and cab. Wheel motors on joints 0 and 1 reverse at tick 180 and brake at 390. |
| [`mechanical-claw`](scenes/mechanical-claw.txt) | Select jaws 1 and 2 to inspect high-friction tips 4 and 5. The servos start closing at tick 70, lifting at 160 and opening at 360. Follow body 3 for the payload. |
| [`compound-sensor`](scenes/compound-sensor.txt) | One body has two feet, a sensor and a vertical bumper. Watch sensor C3 pass through the post before bumper C4 hits it. Enable **Spatial queries** at tick 0 to see the sensor hit. |

Event labels such as **C3** identify colliders. The camera, trail,
velocity arrows and center markers follow the owning body. The preview
estimates centers from the supplied masses until the replay delivers the
engine's local transforms and density-derived masses. See
[Attach a collider](../../docs/engine.md#attach-a-collider) for the scene syntax.

## Polygon demos

Start with the avalanche and open [127.0.0.1:8765](http://127.0.0.1:8765/).

```sh
python3 tools/viewer/serve.py --demo polygon-avalanche
```

Press **Space** to pause. Under **Display layers**, enable **Hull vertices**
and **Face normals**. Select body 0, a sharp triangle, then body 1, a rounded
quadrilateral. On body 1, the numbered vertices lie inside the outline.
The gap from each straight edge of the hull to the surface is the **Radius**
shown in the **Collider inspector**.

Replace `polygon-avalanche` with any name below. The links open the scene
files so you can inspect the geometry and scheduled commands.

| Demo | What to inspect |
| --- | --- |
| [`polygon-avalanche`](scenes/polygon-avalanche.txt) | Compare the area, mass and inertia of 15 polygons at the same density. Body 2 gets an impulse at tick 260. |
| [`hexagon-stack`](scenes/hexagon-stack.txt) | Enable **Contact feature IDs** and zoom in on two flat faces. Step from tick 299 to 300 to see the side impulse on body 4. |
| [`spinning-blade`](scenes/spinning-blade.txt) | Pause, press **Home**, then **→**. Compare the blade-to-disk distance at ticks 0 and 1 with the **CCD impacts** counter for the intervening motion. |
| [`polygon-pinball`](scenes/polygon-pinball.txt) | Follow body 0 as it hits rounded bumpers. The script adds impulses at ticks 220 and 470. |
| [`inclined-ramps`](scenes/inclined-ramps.txt) | At tick 0, enable **Spatial queries** to see the clearance above each ramp. Select bodies 2 and 3 to inspect the static polygons. |

### Read the polygon overlays

While the replay starts, dashed rectangles show the supplied half sizes.
The first frame replaces them with the engine's convex hulls. Click inside
a polygon or its rounded margin to select it.

| Display layer | What it shows |
| --- | --- |
| **Hull vertices** | Numbered corners of the convex core after the engine removes duplicate, interior and collinear points. |
| **Face normals** | Outward arrows on the polygon's faces, visible even when the body is clear of other objects. |
| **Centers of mass** | A crosshair at each body's world position. **Local centroid** in the inspector is the center measured in the original input coordinates. |
| **Contact feature IDs** | Numbers beside polygon contact points. Compare IDs within the same pair of colliders as a face slides or tilts. |
| **Spatial queries** | For `query T distance A B`, a yellow line between the two surface points and the gap in world units on tick `T`. |

See the [polygon scene syntax](../../docs/engine.md#define-a-polygon) and
[distance example](../../docs/engine.md#measure-the-gap-between-two-bodies)
to create your own scene.

## Joint demos

Run the robotic arm from the repository root and open
[127.0.0.1:8765](http://127.0.0.1:8765/).

```sh
python3 tools/viewer/serve.py --demo robotic-arm
```

Select **Joint 1 · revolute** in the **Joint inspector**. Pause at tick
179 and press **→** once. The elbow's **Drive** target changes from about
−46° to +80°. Compare it with **Angle** as the arm moves, then select
joint 2 to see the load on the weld holding the payload.

Replace `robotic-arm` with any name below. The links open the editable
scene files.

| Demo | What to inspect |
| --- | --- |
| [`wheel-suspension`](scenes/wheel-suspension.txt) | Select axle 0 or 1. Watch the coil compress over the ramp and compare travel with rest and stops. The brakes engage at tick 165. |
| [`gear-train`](scenes/gear-train.txt) | Joint 0 drives the input. Inspect ratios and phase errors on joints 1 and 2. The output changes direction at tick 150. |
| [`breakaway`](scenes/breakaway.txt) | Pause at ticks 75 and 165. A downward impulse overloads the rope, then applied torque overloads the arm's brake. The activity log shows each break load. |
| [`motor-controls`](scenes/motor-controls.txt) | Compare the upper slider's ramped speed with the lower slider's capped position servo. The upper slider coasts at tick 290 and brakes at 320. |
| [`pendulum`](scenes/pendulum.txt) | Compare joint 0's measured length with its five-unit target during a swing. |
| [`double-pendulum`](scenes/double-pendulum.txt) | Compare joint 0's fixed world anchor with joint 1's moving anchor on the first disk. |
| [`hanging-chain`](scenes/hanging-chain.txt) | Follow body 6 as opposite impulses at ticks 45 and 300 travel through seven hinged links. |
| [`suspension-bridge`](scenes/suspension-bridge.txt) | Inspect the two ropes on joints 9 and 10 as a disk lands on the hinged deck. Slack ropes are dashed. |
| [`motorized-wheel`](scenes/motorized-wheel.txt) | The motor reverses at tick 240, switches to constant torque at 480 and brakes at 660. Compare motor effort with the wheel's angular speed. |
| [`piston`](scenes/piston.txt) | The slider switches from a servo to speed control at tick 300. Select body 1 to see why the spring follower can move only along X. |
| [`robotic-arm`](scenes/robotic-arm.txt) | Watch two servos change targets every 180 ticks while the third joint holds the payload. |

### Read the joint overlay

Click an anchor or choose a joint by ID. The selected joint turns gold.
A triangle marks a world anchor, a square marks a weld and coils mark a
spring. Orange arcs and stops show allowed travel. Green arrows show the
commanded direction and green dots or bars mark servo targets.

On a wheel the green crossbar marks suspension rest travel and the circular
arrow shows axle drive. Gear rings visualize the ratio using the current
shaft spacing. The rings are decorative and have no collision geometry.
**Break F / τ** gives the force and direct torque limits. A dash means the
corresponding check is off. The activity log reports the failing substep's
average loads. Broken joints disappear from the inspector at that tick.

The inspector shows the current **Angle**, **Travel** or **Length**.
**Force on A** gives the world X and Y components of the load on the first
body. **Torque** shows direct joint torque. **Motor effort** shows the
signed torque or force supplied by the drive. These loads are averages
over one 60 Hz tick, including all substeps. Stepping the timeline advances
one whole tick.

The viewer displays angular targets in degrees. Scene files use Q16.16
radians. See the [joint syntax and example](../../docs/engine.md#define-a-joint)
to build your own mechanism.

## Try circles, capsules and sensors

```sh
python3 tools/viewer/serve.py --demo sensor-gate
```

In [Sensor gate](sensor-gate.txt), a disk crosses the dashed purple
sensor and hits a capsule. The gate lights up while the disk is inside.
The inspector shows the selected collider's shape, category and mask.
Select the capsule to see its angular speed after the off-center hit.

Use `rigid --stats --events` to include impacts, contact transitions and sensor
overlaps. The viewer shows the latest tick with events for up to 45 ticks.
Scheduled edits such as the tower's kick also appear here. Step through
the timeline to distinguish a begin and end in the same tick from a
persistent overlap. See the [engine guide](../../docs/engine.md#shapes-and-filters)
for the scene syntax.

## Controls

| Control | Effect |
| --- | --- |
| Space | Pause or resume playback |
| ← / → | Step one tick backward or forward |
| Timeline, Home / End | Seek within the buffered history, or jump to its ends |
| Speed | Play at ⅛× through 4× |
| Select a body ID | Inspect motion, total mass, inertia, island and locked axes |
| Click a shape or select a collider ID | Inspect that part's shape, transform, filter and surface |
| Click an anchor or select a joint ID | Inspect endpoints, position, limits, drive and loads |
| Joints and anchors / Limits and motors | Toggle joint geometry and drive overlays in Display layers |
| Terrain normals and IDs | Show the solid side, shared vertices and wall IDs of chain segments |
| Applied forces | Show force directions and application points for the displayed tick |
| Decomposition | Show individual convex pieces and dashed internal edges of filled outlines |
| Target icon | Follow the selected body |
| Drag, scroll, F | Pan, zoom or fit the current scene |
| Panel icon | Show or hide the inspector and display layers |

Hatched rectangles are static walls. Sleeping bodies turn grey. Red bodies
indicate a per-body CCD limit. Coral markers show contact points and normals.
For axis-aligned `scene` contacts the viewer estimates the point from the
overlap midpoint. Yellow outlines and markers show queries and their hits
on the requested tick. Use `rigid --stats` to see broad-phase candidates,
CCD impacts and per-body limits.

## Supply a scene

Pass the replay arguments after `--`. For example, this drops a spinning
box onto a floor and casts a ray on tick 30.

```sh
python3 tools/viewer/serve.py -- rigid --stats -642908 240 1 \
  0 327680 0 0 32768 32768 65536 32768 0 65536 \
  -327680 -32768 327680 0 \
  query 30 ray 0 524288 0 -65536
```

You can also copy [piston.txt](scenes/piston.txt), edit it and pass
`--scene my-scene.txt`. For example, change `--substeps 4` to `--substeps 8`
to compare the same motion at a shorter internal time step. Playback stays
at 60 ticks per second. A scene file contains replay arguments separated by
whitespace. Lines can include `#` comments. Use a full replay starting at tick
zero. The `rigid-final` and `scene-final` commands omit intermediate frames.

## Other sources

Use a local replay executable, a captured CSV file, or a live pipe. Supply
the **same scene arguments** that produced the stream. The viewer uses
them for shape kinds, rectangle bounds, joint definitions, lock masks, scheduled edits and
query shapes. A jointed replay needs one `J` row per live joint in each
frame, including tick zero. Evenstep emits these rows automatically.
Keep `JB` rows so the viewer knows which joints broke during a step.
`JM` rows supply the current speed setpoint of a ramped motor.

Keep `BM` rows for body types, damping and gravity scales. An absent row
means the default dynamic settings for that frame. Keep the scene's
`force` and `force-at` commands for the force overlay.
Keep the `N` rows for terrain edges. For runtime edits keep the `Z`
markers and the accompanying `M`, `I`, `X`, `G`, `V` and `N` rows. Each snapshot
replaces the previous geometry. The server retains the applicable snapshot
for a browser that connects after the first frame has left the buffer.

For compound recordings, keep the tick-zero `I` rows for every collider.
They map the replay IDs to body IDs and supply the centered transforms.
For outlines, keep every `X` row, including tick zero and zero masks. These
identify generated colliders, their owners and which edges are internal.
For polygon recordings, keep the tick-zero `G` and `V` rows. They carry
the mass properties, centered vertices and normals used for drawing and
picking. The viewer reads contact IDs from `K` rows and distance results
from `A` rows. See the [CSV reference](../../docs/replay.md#replay-records)
for field order.

```sh
python3 tools/viewer/serve.py --executable ./replay --scene my-scene.txt
python3 tools/viewer/serve.py --input run.csv --scene my-scene.txt
```

To pipe a replay in a POSIX shell, keep stdout for CSV and leave diagnostics
on stderr. The following example uses shell positional arguments to pass
the same geometry to both programs.

```sh
set -- scene -642908 240 1 0 327680 0 0 32768 32768 65536 0 -327680 -32768 327680 0
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- "$@" | \
  python3 tools/viewer/serve.py --input - -- "$@"
```

The reader publishes a tick when the next `W` header arrives or the stream
ends. Playback targets 60 ticks per second at 1× and waits if the source
falls behind. Producer buffering can delay updates. Pausing or rewinding
stops new requests once a small buffer fills, so a piped producer can block.
Tabs share a single run. The browser keeps up to 1,801 frames, fewer for
large scenes. Restart the launcher to repeat a run from the beginning once
the initial frames have been discarded.

Run the viewer reader checks with `python3 -B tools/viewer/test_viewer.py`.
They use synthetic CSV and require no Rattle build.
