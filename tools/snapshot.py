"""Inspect an Evenstep EVSN file without running Rattle or replaying the episode."""

import argparse
import json
import re
import struct
import sys
from functools import lru_cache
from pathlib import Path


ONE = 65536
MASK = (1 << 64) - 1
FORMAT = 2
SCHEMA = Path(__file__).resolve().parents[1] / "engine/src/snapshot.rt"
if not SCHEMA.is_file():  # Compose mounts engine/ as the evenstep crate.
    SCHEMA = Path("/opt/rattle/rattle/evenstep/src/snapshot.rt")
WIDTH = {"bool": 1, "u8": 1, "u32": 4, "i32": 4, "usize": 8, "u64": 8, "i128": 16}
BACKENDS = {1: "DynamicTree", 2: "Exhaustive"}


def digest(data):
    """FNV-1a, matching the engine's unsigned 64-bit accumulator."""
    value = 0xCBF29CE484222325
    for byte in data:
        value = ((value ^ byte) * 0x100000001B3) & MASK
    return value


# Read only declarative field lists. This is a small grammar for records,
# tuples, Vec and Option. No code in the source or the snapshot is executed.
def parse_fields(source):
    tokens = iter(re.findall(r"\w+|[^\s]", source))
    token = next(tokens, None)

    def take(expected=None):
        nonlocal token
        if token is None or (expected is not None and token != expected):
            raise ValueError(f"invalid snapshot schema near {token!r}")
        result = token
        token = next(tokens, None)
        return result

    def data_type():
        name = take()
        if name == "(":
            items = [data_type()]
            while token == ",":
                take(",")
                items.append(data_type())
            take(")")
            return tuple(items)
        if name in ("Vec", "Option"):
            take("<")
            item = data_type()
            take(">")
            return (name, item)
        return name

    fields = []
    while token is not None:
        key = take()
        take(":")
        kind = data_type()
        default = None
        if token == "=":
            take("=")
            parts = []
            while token != ",":
                parts.append(take())
            default = "".join(parts)
        fields.append((key, kind, default))
        take(",")
    return fields


@lru_cache(maxsize=1)
def schema():
    source = SCHEMA.read_text(encoding="utf-8")
    version = re.search(r"pub const SNAPSHOT_VERSION: u32 = (\d+);", source)
    world = re.search(r"^world_fields!\((.*?)\);", source, re.M | re.S)
    if not version or int(version[1]) != FORMAT or not world:
        raise ValueError("incompatible engine snapshot schema")
    result = {name: parse_fields(body) for name, body in
              re.findall(r"^record!\((\w+) \{(.*?)\}", source, re.M | re.S)}
    result["World"] = parse_fields(world[1])
    return result


class Reader:
    def __init__(self, data, version=FORMAT):
        self.version = version
        self.data = memoryview(data)
        self.pos = 0
        self.records = schema()

    def read(self, kind):
        if kind in WIDTH:
            start = self.pos
            self.pos += WIDTH[kind]
            if self.pos > len(self.data):
                raise ValueError(f"truncated {kind} at byte {start}")
            n = int.from_bytes(self.data[start:self.pos], "little", signed=kind.startswith("i"))
            if kind == "bool":
                if n > 1:
                    raise ValueError(f"invalid boolean at byte {start}")
                return bool(n)
            return n
        if isinstance(kind, tuple):
            if kind[0] == "Option":
                return self.read(kind[1]) if self.read("bool") else None
            if kind[0] == "Vec":
                size = self.read("usize")
                if size > len(self.data) - self.pos:
                    raise ValueError(f"invalid vector length at byte {self.pos - 8}")
                return [self.read(kind[1]) for _ in range(size)]
            return [self.read(member) for member in kind]
        if kind == "V":
            return self.read(("i128", "i128"))
        if kind == "Point":
            return self.read(("i32", "i32"))
        if kind == "Bounds":
            return self.read(("i128",) * 4)
        if kind == "JointCache":
            if self.read("usize") != 5:
                raise ValueError("invalid joint cache length")
            return self.read(("i128",) * 5)
        if kind not in self.records:
            raise ValueError(f"unknown snapshot record {kind}")
        result = {}
        for key, field, default in self.records[kind]:
            if self.version == 1 and default is not None:
                result[key] = [] if default == "Vec::new()" else None if default == "None" else int(default)
            else:
                result[key] = self.read(field)
        return result


def decode(data):
    """Decode the entire file, preserving fixed-point and wide fields as Python ints."""
    if len(data) < 16 or data[:4] != b"EVSN":
        raise ValueError("expected an EVSN snapshot")
    version, = struct.unpack_from("<I", data, 4)
    if version not in (1, FORMAT):
        raise ValueError(f"unsupported EVSN version {version}")
    payload = memoryview(data)[:-8]
    checksum, = struct.unpack_from("<Q", data, len(data) - 8)
    if digest(payload) != checksum:
        raise ValueError("snapshot checksum mismatch")
    reader = Reader(payload, version)
    reader.pos = 8
    world = reader.read("World")
    fingerprint = digest(payload[:reader.pos])
    tag = reader.read("u32")
    if tag not in BACKENDS:
        raise ValueError(f"unsupported broad phase {tag}")
    backend = BACKENDS[tag]
    diagnostics = {"ccd": reader.read("CcdStats"), "broad_phase": reader.read("BroadPhaseStats")}
    index = {"bounds": reader.read(("Vec", "Bounds")), "backend": reader.read(backend)}
    if reader.pos != len(payload):
        raise ValueError("trailing snapshot bytes")
    return {"format": version, "state_hash": f"{fingerprint:016x}", "checksum": f"{checksum:016x}",
            "backend": backend, "world": world, "diagnostics": diagnostics, "index": index}


def observations(snapshot):
    """Stable body slots, including tombstones, with an explicit live mask."""
    world = snapshot["world"]
    rows = []
    for i, (body, state) in enumerate(zip(world["bodies"], world["states"], strict=True)):
        spin = world["spins"][i] if world["colliders"]["rigid"] else {}
        rows.append([int(state["live"]), state["kind"], *body["position"], *body["velocity"],
                     spin.get("angle", 0), spin.get("omega", 0), body["mass"], int(state["sleeping"]),
                     state["island"], int(state["frozen"])])
    return {"tick": world["tick"], "state_hash": snapshot["state_hash"], "scale": ONE,
            "columns": ["live", "kind", "x", "y", "vx", "vy", "angle", "omega", "mass",
                        "sleeping", "island", "ccd_limited"], "bodies": rows}


def difference(a, b, path="world"):
    """First difference in schema order. Backend work counters are outside the world."""
    if type(a) is not type(b):
        return f"{path} differs in type"
    if isinstance(a, dict):
        for key in a:
            found = difference(a[key], b[key], f"{path}.{key}")
            if found:
                return found
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path} length {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            found = difference(x, y, f"{path}[{i}]")
            if found:
                return found
    elif a != b:
        return f"{path}  {a} != {b}"
    return None


def summary(snapshot):
    world = snapshot["world"]
    print(f"Tick {world['tick']}   {snapshot['backend']}   state hash {snapshot['state_hash']}")
    print(f"{len(world['contacts'])} contacts   {len(world['tracker']['impacts'])} impacts   "
          f"{sum(j['live'] for j in world['joints'])} live joints   {len(world['breaks'])} breaks")
    print("  ID  Kind              X          Y         Vx         Vy      Angle      Omega  Status")
    for i, row in enumerate(observations(snapshot)["bodies"]):
        live, kind, *_, sleeping, island, frozen = row
        if not live:
            print(f"{i:4}  retired")
            continue
        name = ("dynamic", "static", "kinematic")[kind] if kind < 3 else "unknown"
        status = "limited" if frozen else "idle" if sleeping else "active"
        values = "".join(f"{x / ONE:11.4f}" for x in row[2:8])
        print(f"{i:4}  {name:9}{values}  {status}  island {island}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="all fields, with exact integer values")
    mode.add_argument("--observations", action="store_true", help="body matrix with stable row IDs")
    mode.add_argument("--diff", type=Path, help="compare simulation state and report the first difference")
    args = parser.parse_args()
    try:
        snapshot = decode(args.file.read_bytes())
        if args.diff:
            other = decode(args.diff.read_bytes())
            delta = difference(snapshot["world"], other["world"])
            print(delta or "Simulation states match")
            return int(delta is not None)
        if args.json:
            json.dump(snapshot, sys.stdout, indent=2)
            print()
        elif args.observations:
            print(json.dumps(observations(snapshot), separators=(",", ":")))
        else:
            summary(snapshot)
        return 0
    except (OSError, ValueError, IndexError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
