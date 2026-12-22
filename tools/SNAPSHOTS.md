# Evenstep snapshot format 2

The simulation writes one **EVSN** file per checkpoint. A file is
self-contained for a world at a public API boundary. The
[replay commands](../docs/engine.md#save-once-try-two-actions) and the library
use the same encoding. Both persistent AABB scenes and rigid scenes support it.

Evenstep v0.8.14 introduced format 2. It preserves the gear ratio and reference
phase, suspension and drive settings, fractional ramp setpoint, break limits
and the ordered `world.breaks` events for the current tick. A live ramp
stores its Q16.16 speed multiplied by `60 × 2³⁰` so even very small speed
increments survive rollback.

v0.8.15 keeps format 2. The inline joint cache still writes a length of
five followed by five signed 128-bit loads. Per-step profiling counters,
clock readings and reusable buffers are excluded from snapshots and
state hashes. Forked and restored worlds allocate their own buffers on demand.

The engine and inspector can read format 1 from v0.8.13. Fields with a
default in the codec take that value when reading an older file. Existing
joints have their break thresholds disabled and no ramp in progress.
The inspector reports the hash of the original file's simulation prefix.
After loading, the engine hashes and saves the world in format 2, so the
hash changes even before the next step. Compare decoded fields across formats.

## Pick a representation

| Task | Representation |
| --- | --- |
| Evaluate candidate actions in one process | `world.fork()` or `Rollback::branch(tick)` |
| Save a training checkpoint or transfer to another worker | `world.snapshot()` bytes |
| Compare long runs | `--hashes` or `world.state_hash()` at matching ticks |
| Supply a compact, stable body matrix to an agent | `python3 tools/snapshot.py FILE --observations` |
| Inspect positions and velocities in world units | `python3 tools/snapshot.py FILE` |
| Examine contacts, joint caches or the broad phase | `python3 tools/snapshot.py FILE --json` |
| Locate the first differing simulation field | `python3 tools/snapshot.py FILE --diff OTHER` |

`--diff` exits with 0 for identical simulation state, 1 for a difference
and 2 for a read or format error. It ignores the backend and diagnostics.
The JSON dump contains exact Python integers, including signed 128-bit
values. Use an integer-preserving JSON reader for those fields. Only the
binary file is intended for restoration.

## Python access

Run from the repository root with Python 3.10 or later. No third-party
packages are required. The decoder reads the field declarations in
[the Rattle codec](../engine/src/snapshot.rt) from this checkout.

```python
from pathlib import Path
from tools.snapshot import decode, observations

checkpoint = decode(Path("build/base.evs").read_bytes())
obs = observations(checkpoint)
print(obs["tick"], obs["state_hash"], obs["columns"])
for body_id, row in enumerate(obs["bodies"]):
    if row[0]:
        print(body_id, row)
```

The row index is the stable body ID. The `live` column is the mask.
Retired rows preserve their previous data and must be masked out.
New bodies append rows. Kind codes are 0 dynamic, 1 static and 2 kinematic.
Divide position, velocity, angle, angular velocity and mass by `scale`
(65536). Angles use radians. Flags, IDs and ticks are unscaled. AABB
worlds use zero for angle and spin. Static and idle kinematic bodies also
report the sleeping flag. This is a body observation, so tasks that need
terrain, shape geometry, contacts, joints or other hidden state should
also read the corresponding fields of `checkpoint["world"]`.

## What a checkpoint preserves

- Tick, gravity, solver and sleep settings, substeps, CCD limits, awake
  state, live and retired slots, body motion, unwrapped phases, locks,
  pending forces, torques and one-tick targets.
- Collision filters, materials, pair rules, geometry, compound membership,
  mass and inertia, polygon seams, directed chain adjacency, and the
  current set of parts passing through the backs of edges.
- Island IDs, quiet counters, support and frozen flags, manifolds, feature
  IDs, cached normal, tangent and rolling impulses, sliding state, joint
  definitions, reference phases, motor impulses and reaction caches.
- Contact pairs, event batches, impact thresholds, impact records and
  edits waiting for the next step.
- Broad-phase proxy bounds, tree topology, free-list order, backend-specific
  slots and the last step's performance counters. Reusable query scratch
  and allocation capacity are omitted. Authored outlines have already been
  expanded into their bound colliders.

Snapshotting does not run a contact refresh. A refresh on restore could
change the warm start, wake an island or emit an extra transition. A
checkpoint taken after an API edit includes that edit. A replay file's
future command list, external integrator, agent state and random-number
streams are separate. Keep those inputs alongside the checkpoint if the
same future actions must be reproduced.

## Binary layout

Each scalar is little-endian with no implicit padding. Signed integers use
two's complement. IDs and lengths occupy eight bytes. The all-ones ID
represents the tree's empty slot. Booleans are a single 0 or 1. An option
starts with a boolean and has a payload only when present. A vector starts
with a length and stores its elements consecutively. Tuples and records
follow declaration order in the codec.

| Order | Contents |
| --- | --- |
| 1 | Four ASCII bytes `EVSN`, then the format version as u32 |
| 2 | Simulation fields in `world_fields!` order, starting with the u64 world tick |
| 3 | Backend tag as u32, 1 for DynamicTree and 2 for Exhaustive |
| 4 | CcdStats, BroadPhaseStats, body proxy bounds and backend record |
| 5 | u64 checksum over all preceding bytes |

The state hash is FNV-1a-64 over sections 1 and 2. The file checksum uses
the same algorithm over sections 1 through 4. The initial value is
`0xcbf29ce484222325`. For each byte, XOR it into the accumulator and
multiply by `0x100000001b3` modulo 2⁶⁴. The replay prints unsigned decimal
hashes. The viewer and inspector use 16 hexadecimal digits.

State hashes include tick, retained slots, cached loads and observable
event order. Two worlds with the same visible poses can therefore hash
differently. Tree and exhaustive rollouts can share a state hash while
their checkpoint files differ. Compare the decoded simulation fields when
exact equality matters.

Use trusted checkpoints. The checksum detects accidental corruption and
does not authenticate a file. The engine rejects unknown versions, backend
mismatches, truncated or trailing data, invalid tags and inconsistent
references before replacing a world. The inspector checks the envelope
and encoding. The engine performs the additional structural checks.

Use a matching engine build and backend to resume. A custom broad phase can
implement `SnapshotBackend` with a distinct tag, deep copy, encoder, decoder
and proxy validation. The Python reader understands the two built-in tags.
Changes to the binary schema require a format version change independent
of the release number.
