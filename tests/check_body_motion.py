"""Rigid body modes, externally driven motion and per-body loads."""

import sys

from check_rotation import ONE, QUARTER, TURN, box, replay


def modes(launcher):
    # Geometry and mass remain valid on prescribed bodies. Neither responds
    # to momentum, force, torque, drag or world gravity.
    bodies = [box(vx=ONE, omega=ONE), box(-4 * ONE, vx=60 * ONE, omega=ONE)]
    setup = [("type", 0, "static"), ("type", 1, "kinematic"),
             ("gravity-scale", 1, -ONE), ("damping", 1, ONE, ONE)]
    edits = [(1, action, i, *args) for i in range(2) for action, args in (
        ("impulse", (ONE, ONE)), ("torque", (ONE,)), ("force-at", (ONE, ONE, ONE, 0)))]
    trace = replay(launcher, 5, bodies, *edits, gravity=-60 * ONE, colliders=setup)
    for t, frame in trace.items():
        assert frame["B"][0][:4] == (0, 0, 0, 0) and frame["R"][0][:2] == (0, 0)
        assert frame["B"][1][:4] == ((t - 4) * ONE, 0, 60 * ONE, 0)
        assert frame["R"][1][:2] == (t * (ONE // 60), ONE)
        assert frame["BM"] == {0: (1, ONE, 0, 0), 1: (2, -ONE, ONE, ONE)}
        assert not frame["P"] and not frame["limited"]

    # Two prescribed bodies may intersect. Promotion must validate the pose.
    replay(launcher, 1, [box(), box()], (1, "type", 1, "dynamic"),
           colliders=setup[:2], invalid=True)
    trace = replay(launcher, 3, [], (1, "spawn", "static", "box", *box()),
                   (2, "type", 0, "kinematic"), (2, "velocity", 0, 60 * ONE, 0, 0),
                   (3, "type", 0, "dynamic"), (3, "force", 0, 60 * ONE, 0))
    assert trace[1]["BM"][0][0] == 1 and trace[2]["BM"][0][0] == 2
    assert "BM" not in trace[3] and trace[3]["B"][0][2] == 61 * ONE


def prescribed(launcher):
    # Exercise each possible collider order. Solid body contacts still name
    # two body colliders even when one participant has infinite solver mass.
    for anchor in (0, 1):
        other = 1 - anchor
        bodies = [box(), box()]
        bodies[anchor] = box(-4 * ONE, vx=240 * ONE)
        f = replay(launcher, 1, bodies, colliders=[("type", anchor, "kinematic")], stats=True)[1]
        assert f["stats"]["impacts"] >= 1 and not f["limited"], f
        assert f["B"][anchor][:4] == (0, 0, 240 * ONE, 0), f
        assert abs(f["B"][other][2] - 240 * ONE) <= 1 and f["B"][other][0] >= 2 * ONE - 1, f
        bodies[anchor] = box(e=ONE)
        bodies[other] = box(-4 * ONE, vx=300 * ONE, e=ONE)
        f = replay(launcher, 1, bodies, colliders=[("type", anchor, "static")])[1]
        assert f["B"][anchor][:4] == (0, 0, 0, 0) and f["B"][other][2] == -300 * ONE, f

    target = (1, "target", 0, 2 * ONE, ONE, 0)
    trace = replay(launcher, 2, [box(angle=TURN - QUARTER)], target,
                   colliders=[("type", 0, "kinematic")], substeps=4)
    for tick in (1, 2):
        assert trace[tick]["B"][0][:4] == (2 * ONE, ONE, 0, 0)
        assert trace[tick]["R"][0][:2] == (0, 0)
    # A sensor still sees a kinematic body sweep through a static trigger.
    f = replay(launcher, 1, [box(), box(-4 * ONE, vx=480 * ONE)], report=True,
               colliders=[("type", 0, "static"), ("filter", 0, 1, 1, 0, 1),
                          ("type", 1, "kinematic")])[1]
    assert f["E"] == [(1, 0, 0, 1, 1), (1, 0, 0, 1, 0)] and not f["P"], f


def riders(launcher):
    # A stationary support is a boundary between sleeping islands. Starting
    # the belt wakes both riders and static friction transfers its speed.
    bodies = [box(-2 * ONE, ONE), box(2 * ONE, ONE), box(y=-ONE, w=6 * ONE)]
    specs = [("type", 2, "kinematic"), ("lock", 0, 4), ("lock", 1, 4)]
    speed = ONE // 16
    trace = replay(launcher, 44, bodies, (41, "velocity", 2, speed, 0, 0),
                   gravity=-10 * ONE, friction=(ONE, ONE), colliders=specs)
    a, b = trace[40]["B"][0], trace[40]["B"][1]
    assert a[4] != b[4] and a[-1] == b[-1] == 1, trace[40]
    for i in (0, 1):
        rider = trace[44]["B"][i]
        assert rider[-1] == 0 and abs(rider[2] - speed) <= 1, trace[44]
    # Both idle and moving first endpoints must drive their dynamic peer.
    joint = ("joint", "weld", 0, 1, 2 * ONE, 0, 0, 0)
    fixed = replay(launcher, 3, [box(), box(2 * ONE)], gravity=-60 * ONE,
                   colliders=[("type", 0, "static"), joint])[3]
    assert abs(fixed["B"][1][1]) <= 4 and abs(fixed["B"][1][3]) < ONE // 20, fixed
    f = replay(launcher, 3, [box(vx=ONE), box(2 * ONE)],
               colliders=[("type", 0, "kinematic"), joint])[3]
    assert f["B"][0][2] == ONE and abs(f["B"][1][2] - ONE) < 256, f


def loads(launcher):
    for steps in (1, 4, 8):
        trace = replay(launcher, 2, [box(mass=2 * ONE)],
                       (1, "force", 0, 40 * ONE, 0), (1, "force", 0, 80 * ONE, 0),
                       substeps=steps)
        assert trace[1]["B"][0][2] == trace[2]["B"][0][2] == ONE
        spin = replay(launcher, 2, [box()], (1, "force-at", 0, 0, 60 * ONE, ONE, 0),
                      substeps=steps)
        assert spin[1]["B"][0][3] == spin[2]["B"][0][3] == ONE
        assert spin[1]["R"][0][1] == spin[2]["R"][0][1] == 3 * ONE // 2

    trace = replay(launcher, 2, [box()], (1, "gravity-scale", 0, -ONE // 2),
                   (2, "gravity-scale", 0, 0), gravity=-60 * ONE)
    assert trace[1]["B"][0][3] == trace[2]["B"][0][3] == ONE // 2
    # Reversed gravity needs support from above. Scale zero permits free sleep.
    sleepers = replay(launcher, 42, [box(), box(4 * ONE), box(y=2 * ONE)],
                      gravity=-10 * ONE, colliders=[("gravity-scale", 0, -ONE),
                          ("gravity-scale", 1, 0), ("type", 2, "static")])
    assert sleepers[42]["B"][0][-1] == sleepers[42]["B"][1][-1] == 1, sleepers[42]
    trace = replay(launcher, 2, [box(vx=4 * ONE, omega=-2 * ONE)],
                   (2, "damping", 0, 0, 0), colliders=[("damping", 0, 60 * ONE, 60 * ONE)])
    for tick in (1, 2):
        assert trace[tick]["B"][0][2] == 2 * ONE and trace[tick]["R"][0][1] == -ONE
    # An unrelated time of impact must not restart drag or acceleration.
    specs = [("damping", 0, ONE, 2 * ONE), ("gravity-scale", 0, 0)]
    event = (1, "force-at", 0, 0, 60 * ONE, ONE, 0)
    body = box(y=8 * ONE, vx=2 * ONE)
    solo = replay(launcher, 1, [body], event, colliders=specs)[1]
    scene = replay(launcher, 1, [body, box(-4 * ONE, vx=300 * ONE), box()], event,
                   colliders=specs + [("type", 2, "static")], stats=True)[1]
    assert scene["stats"]["impacts"] >= 1 and scene["B"][0] == solo["B"][0]
    assert scene["R"][0] == solo["R"][0]


def invalid(launcher):
    for command in (("type", 0, "unknown"), ("damping", 0, -1, 0), ("damping", 0, 0, -1)):
        replay(launcher, 0, [box()], colliders=[command], invalid=True)
    replay(launcher, 1, [box()], (1, "target", 0, ONE, 0, 0), invalid=True)
    for x in (ONE, 2**31 - 1):
        specs = [("type", 0, "kinematic")]
        if x == ONE:
            specs.append(("lock", 0, 1))
        replay(launcher, 1, [box()], (1, "target", 0, x, 0, 0), colliders=specs, invalid=True)


if __name__ == "__main__":
    modes(sys.argv[1])
    prescribed(sys.argv[1])
    riders(sys.argv[1])
    loads(sys.argv[1])
    invalid(sys.argv[1])
    print("Body types, moving supports, targets, forces, damping and scaled gravity match.")
