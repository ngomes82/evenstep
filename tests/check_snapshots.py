"""Cross-process EVSN persistence, in-memory rewind and branch determinism."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from check_rotation import FLOOR, ONE, box
from check_outlines import U, outline

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from snapshot import Reader, decode, digest, observations  # noqa: E402


def run(launcher, *args, mode="rigid", save=None, check=False, invalid=False):
    command = ["bash", launcher, mode]
    if mode.startswith("rigid"):
        command.append("--stats")
    command.extend(("--events", "--hashes"))
    if check:
        command.append("--check-rollback")
    if save:
        command.extend(("--save", *save))
    command.extend(args)
    result = subprocess.run(list(map(str, command)), capture_output=True)
    if invalid:
        assert result.returncode == 2, (command, result)
        return []
    assert result.returncode == 0, (command, result.stderr)
    return result.stdout.decode("ascii").splitlines()


def hashes(lines):
    result = {}
    for line in lines:
        if line.startswith("HS,"):
            _, local, tick, value = line.split(",")
            assert int(local) == len(result), line
            result[int(tick)] = int(value)
    return result


def physical(lines, start):
    # A resumed local tick zero includes an extra geometry snapshot.
    for line in lines:
        tag, t, *row = line.split(",")
        if int(t) >= start and tag not in ("Z", "N", "M", "I", "G", "V", "X"):
            yield [tag, str(int(t) - start), *row]


def resume(launcher, folder):
    # Frozen stable IDs, a sleeping contact, a wake-up, an edit and a fresh
    # allocation after the checkpoint. A regenerated tree need not have the
    # same fat leaves or free-list order, so include Q and D in the comparison.
    first, second, third = (folder / name for name in ("first.evs", "second.evs", "third.evs"))
    start = ("--substeps", 2, "--friction", ONE, ONE, -10 * ONE, 45, 2,
             *box(y=ONE), *box(10 * ONE, 4 * ONE), *FLOOR, "lock", 0, 4,
             "at", 1, "remove", 1, "at", 2, "add-trigger", -ONE, 0, ONE, 3 * ONE)
    edits = ((1, "wall-material", 0, ONE, ONE // 16, 0),
             (2, "force-at", 0, ONE, ONE, 0, ONE),
             (3, "spawn", "circle", *box(10 * ONE, 5 * ONE)),
             (4, "remove-solid", 1), (5, "gravity-scale", 2, -ONE))

    def actions(base):
        return [item for dt, *edit in edits for item in ("at", base + dt, *edit)]

    original = run(launcher, *start, *actions(40), save=(40, first))
    stored = first.read_bytes()
    state = decode(stored)
    assert state["world"]["tick"] == 40 and state["world"]["states"][0]["sleeping"]
    assert not state["world"]["states"][1]["live"]
    assert int(state["state_hash"], 16) == hashes(original)[40]
    assert state["world"]["contacts"][0]["impulse"] > 0
    resumed = run(launcher, "--load", first, 5, *actions(0), save=(5, second), check=True)
    assert list(physical(original, 40)) == list(physical(resumed, 0))
    run(launcher, *start, *actions(40), save=(45, third))
    assert second.read_bytes() == third.read_bytes()
    run(launcher, "--load", first, 0, save=(0, second))
    assert second.read_bytes() == stored
    # Restoring the same file multiple times is independent of all siblings.
    plus = hashes(run(launcher, "--load", first, 2, "at", 1, "impulse", 0, ONE, 0))
    minus = hashes(run(launcher, "--load", first, 2, "at", 1, "impulse", 0, -ONE, 0))
    assert plus[40] == minus[40] and plus[41] != minus[41]
    assert plus == hashes(run(launcher, "--load", first, 2, "at", 1, "impulse", 0, ONE, 0))
    assert first.read_bytes() == stored
    output = subprocess.check_output([sys.executable, "-B", TOOLS / "snapshot.py", first, "--observations"])
    assert json.loads(output) == observations(state)
    assert observations(state)["bodies"][1][0] == 0
    assert json.loads(subprocess.check_output([sys.executable, "-B", TOOLS / "snapshot.py",
                                               first, "--json"])) == state


def coverage(launcher, folder):
    snap = folder / "case.evs"
    # Capture pending inputs and restore before integration on each step.
    cases = [
        # Recreate cached potential pairs from padded leaves even before
        # the first actual overlap. A new wall also reaches unchanged IDs.
        (0, 5, 2, *box(vx=90000), *box(2 * ONE + 6000, vx=-90000),
         "filter", 0, 1, 1, 0, 1,
         "at", 2, "add-trigger", -ONE, -ONE, ONE, ONE,
         "at", 4, "remove-solid", 0, "at", 5, "remove", 0),
        (0, 4, 1, *box(mass=12 * ONE), *outline(U),
         "at", 1, "torque", 0, 4 * ONE, "at", 2, "force-at", 0, ONE, ONE, 0, ONE),
        (0, 4, 1, *box(), "joint", "revolute", 0, -1, 0, 0, 0, 0,
         "motor", 0, ONE, 20 * ONE, "at", 3, "remove-joint", 0),
        (0, 6, 2, *box(), *box(4 * ONE), "joint", "wheel", 0, -1, 0, 0, 0, 0,
         0, 0, 2 * ONE, ONE, "ramp", 0, 4 * ONE, 20 * ONE, 3 * ONE,
         "joint", "gear", 0, 1, 0, 0, 0, 0, 2 * ONE, "at", 3, "ratio", 1, -ONE),
        (0, 3, 1, *box(), "joint", "revolute", 0, -1, 0, 0, 0, 0,
         "break", 0, ONE, 0, "at", 1, "impulse", 0, ONE, 0),
        (0, 5, 2, *box(), *box(4 * ONE), "type", 0, "kinematic",
         "rule", 0, 1, "surface", ONE, ONE, ONE,
         "at", 1, "target", 0, ONE, 0, 0, "at", 2, "sensor", 0, "circle", 3 * ONE, 0, 0, ONE, ONE,
         "at", 3, "remove-sensor", 2, "at", 4, "rule", 1, 0, "ignore"),
        (0, 5, 1, *box(), "part", 0, 3 * ONE, 0, 0, ONE, ONE, 0,
         "at", 1, "remove-collider", 0, "at", 2, "remove-collider", 1,
         "at", 3, "attach", 0, "box", 0, 0, 0, ONE, ONE, 2 * ONE),
        (0, 9, 1, *box(y=-2 * ONE, vy=30 * ONE),
         "chain", "open", 2, -5 * ONE, 0, 5 * ONE, 0),
        (0, 3, 1, *box(y=3 * ONE, vy=-240 * ONE, e=ONE), *FLOOR),
        (0, 2, 0),
    ]
    for args in cases:
        tree = run(launcher, *args, check=True, save=(1, snap))
        saved = decode(snap.read_bytes())
        assert int(saved["state_hash"], 16) == hashes(tree)[1]
        assert tree == run(launcher, *args)
        reference = run(launcher, "--broad-phase", "exhaustive", *args, check=True, save=(1, snap))
        assert hashes(tree) == hashes(reference), args
        assert decode(snap.read_bytes())["backend"] == "Exhaustive"
        restored = run(launcher, "--broad-phase", "exhaustive", "--load", snap, 0)
        assert hashes(restored)[1] == hashes(reference)[1]
        run(launcher, "--load", snap, 0, invalid=True)
    # AABB mode has no rigid spin or index slots, but its contact cache matters.
    rows = run(launcher, -60 * ONE, 6, 1, *box(y=ONE)[:8], *FLOOR,
               mode="scene", save=(3, snap), check=True)
    resumed = run(launcher, "--load", snap, 3, mode="scene", check=True)
    assert list(physical(rows, 3)) == list(physical(resumed, 0))


def migration(launcher, folder):
    # Strip format-2 additions from a legacy hinge with nonzero warm starts.
    path = folder / "hinge.evs"
    run(launcher, 0, 1, 1, *box(), "joint", "revolute", 0, -1, 0, 0, 0, 0,
        "motor", 0, 2 * ONE, ONE, save=(1, path))
    current = path.read_bytes()
    reader = Reader(current)
    reader.pos = 8
    old = bytearray(b"EVSN" + struct.pack("<I", 1))
    for key, kind, _ in reader.records["World"]:
        start = reader.pos
        reader.read(kind)
        if key == "joints":
            # Count, hinge with world endpoint, no limits, speed motor.
            # The old record ends after motor_impulse. Keep collide_connected.
            end_motor = start + 8 + 1 + 8 + 1 + 16 + 16 + 1 + 17
            old.extend(current[start:end_motor])
            old.extend(current[end_motor + 4:end_motor + 5])
            old.extend(current[end_motor + 17:reader.pos - 1])
        elif key != "breaks":
            old.extend(current[start:reader.pos])
    old.extend(current[reader.pos:-8])
    old.extend(struct.pack("<Q", digest(old)))
    assert decode(old)["world"] == decode(current)["world"]
    path.write_bytes(old)
    upgraded = folder / "upgraded.evs"
    run(launcher, "--load", path, 0, save=(0, upgraded))
    assert upgraded.read_bytes() == current


def corruption(launcher, folder):
    path = folder / "bad.evs"
    run(launcher, 0, 0, 1, *box(), save=(0, path))
    original = path.read_bytes()
    payload = original[:-8]

    def sealed(data):
        return data + struct.pack("<Q", digest(data))

    # Invalid content with recomputed checksums exercises structural checks.
    cases = (original[:-1], original[:30] + b"\xff" + original[31:],
             sealed(b"FAIL" + payload[4:]), sealed(payload[:4] + struct.pack("<I", 3) + payload[8:]),
             sealed(payload + b"\x00"), sealed(payload[:16] + b"\xff" * 8 + payload[24:]),
             sealed(payload[:48] + b"\x00" * 4 + payload[52:]))
    for data in cases:
        path.write_bytes(data)
        run(launcher, "--load", path, 0, invalid=True)
    path.write_bytes(original)
    run(launcher, "--load", path, 0, mode="scene", invalid=True)
    run(launcher, "--load", path, 0, save=(1, path), invalid=True)
    assert path.read_bytes() == original


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        for check in (resume, coverage, migration, corruption):
            check(sys.argv[1], Path(root))
    print("Snapshots, atomic restore, rollback, branch isolation and state hashes match.")
