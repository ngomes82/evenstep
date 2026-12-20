"""Stable namespaces, edit ordering and body mass frame checks."""

import sys

from check_rotation import ONE, QUARTER, box, replay


def stable_ids(launcher):
    # Body 1 is born after collider 1. Neither namespace reuses a retired ID.
    initial = [("part", 0, 3 * ONE, 0, 0, ONE, ONE, 0)]
    trace = replay(launcher, 4, [box()],
                   (1, "spawn", "circle", *box(7 * ONE)),
                   (2, "remove-collider", 0), (2, "remove", 1),
                   (3, "spawn", "box", *box(7 * ONE)),
                   (3, "remove-collider", 1),
                   (4, "attach", 0, "box", 0, 0, 0, ONE, ONE, 2 * ONE),
                   colliders=initial, queries=[(i, "circle", 0, 0, 12 * ONE) for i in range(5)])
    expected = [[0, 1], [0, 1, 2], [1], [3], [3, 4]]
    for t, ids in enumerate(expected):
        assert list(trace[t]["I"]) == ids and trace[t]["queries"][t] == [(0, i) for i in ids]
    assert trace[1]["I"][2][0] == 1 and trace[3]["I"][3][0] == 2
    assert trace[3]["M"] == {0: ONE, 2: ONE}, trace[3]
    assert trace[4]["M"][0] == 2 * ONE, trace[4]
    assert list(trace[4]["B"]) == [0, 2]


def rebasing(launcher):
    # The hinge remains at the original body's center throughout both edits.
    pin = ("joint", "revolute", 0, -1, 0, 0, 0, 0)
    events = [(1, "attach", 0, "box", 4 * ONE, 0, 0, ONE, ONE, ONE),
              (2, "remove-collider", 1)]
    trace = replay(launcher, 2, [box(angle=QUARTER)], *events, colliders=[pin])
    assert trace[1]["B"][0][:2] == (0, 2 * ONE)
    assert trace[1]["I"][0][1:3] == (-2 * ONE, 0)
    assert trace[1]["R"][0][2] == 28 * ONE // 3 and trace[1]["M"][0] == 2 * ONE
    assert trace[2]["B"][0][:2] == (0, 0) and trace[2]["R"][0][2] == 2 * ONE // 3
    for f in trace.values():
        assert f["J"][0][:4] == (0, 0, 0, 0), f
    # A rotating frame has nonzero velocity at the new center.
    f = replay(launcher, 1, [box(omega=ONE)], events[0])[1]
    assert f["B"][0][2:4] == (0, 2 * ONE)
    assert f["R"][0][1] == ONE


def sensors(launcher):
    trace = replay(launcher, 3, [box(), box(4 * ONE)],
                   (1, "sensor", 0, "circle", 4 * ONE, 0, 0, ONE, ONE),
                   (2, "remove-sensor", 2),
                   (3, "add-trigger", -ONE, -ONE, ONE, ONE),
                   report=True, queries=[(1, "point", 4 * ONE, 0), (2, "point", 4 * ONE, 0)])
    assert trace[1]["E"] == [(2, 1, 0, 1, 1)] and trace[1]["S"] == [(2, 1, 0)]
    assert trace[2]["E"] == [(2, 1, 0, 1, 0)]
    assert trace[3]["E"] == [(0, 0, 1, 1, 1)]
    assert trace[1]["queries"][0] == [(0, 1), (0, 2)] and trace[2]["queries"][1] == [(0, 1)]
    assert all(f["R"][0] == trace[0]["R"][0] and not f["P"] for f in trace.values())


def terrain(launcher):
    trace = replay(launcher, 4, [], (1, "add-chain", "open", 3, -4 * ONE, 0, 0, 0, 4 * ONE, 0),
                   (2, "spawn", "box", *box(x=-2 * ONE, y=ONE)), (3, "remove-chain", 0),
                   (4, "add-solid", -5 * ONE, -ONE, 5 * ONE, 0), report=True,
                   queries=[(3, "walls", "point", -2 * ONE, 0), (4, "walls", "point", -2 * ONE, 0)])
    assert trace[1]["N"][1][:2] == (0, 2)
    assert trace[2]["E"] == [(0, 0, 1, 0, 1)] and trace[3]["E"] == [(0, 0, 1, 0, 0)]
    assert trace[3]["queries"][0] == [] and trace[4]["queries"][1] == [(1, 2)]
    assert trace[4]["P"][0][:3] == (0, 2, 1)
    for edit in ((1, "remove-sensor", 0), (1, "remove-collider", 5),
                 (1, "attach", 0, "circle", 0, 0, 0, ONE, 1, 0),
                 (1, "spawn", "box", *box()), (1, "add-solid", -ONE, -ONE, ONE, ONE)):
        replay(launcher, 1, [box()], edit, invalid=True)


if __name__ == "__main__":
    stable_ids(sys.argv[1])
    rebasing(sys.argv[1])
    sensors(sys.argv[1])
    terrain(sys.argv[1])
    print("Runtime bodies, collider slots, sensors, anchors and terrain edits match.")
