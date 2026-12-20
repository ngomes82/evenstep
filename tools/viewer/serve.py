"""Serve a local, paced view of one Evenstep replay using Python's standard library."""

import argparse
import csv
import json
import shlex
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from replay import frames, scene

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT = HERE / "tower-strike.txt"
DEMOS = {path.stem: path for path in (HERE / "scenes").glob("*.txt")}
DEMOS.update({path.stem: path for path in (DEFAULT, HERE / "sensor-gate.txt")})
ASSETS = {"/": ("index.html", "text/html"), "/viewer.js": ("viewer.js", "text/javascript"),
          "/viewport.js": ("viewport.js", "text/javascript"),
          "/viewer.css": ("viewer.css", "text/css")}


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode()


class Session:
    """Share one producer between tabs. The furthest reader sets the pace."""

    def __init__(self, meta, command, source):
        self.meta = meta
        self.command = command
        self.source = source
        self.process = None
        self.changed = threading.Condition()
        self.started = self.closed = self.done = False
        self.error = None
        self.demand = 0
        self.next_tick = 0
        self.geometry = None
        size = max(1, len(meta["parts"]) + len(meta["walls"]))
        self.lead = max(2, min(12, 24000 // size))
        self.window = deque(maxlen=max(2 * self.lead, min(600, 90000 // size)))

    def read(self, stream):
        resolved = None
        for frame in frames(stream, self.meta):
            if frame.get("snapshot") or (frame["tick"] == 0 and (frame["G"] or frame["I"] or frame["N"])):
                # Share the applicable geometry across buffered frames. A late
                # reader must get the snapshot for its first returned tick.
                resolved = frame.pop("resolved", resolved)
                self.geometry = {key: frame[key] for key in ("I", "G", "V", "N", "M", "X", "tick")}
                if resolved:
                    self.geometry["resolved"] = resolved
                if frame["tick"] == 0:
                    for key in ("I", "G", "V", "N", "M", "X"):
                        frame.pop(key)
            data = encode(frame)
            with self.changed:
                self.changed.wait_for(lambda: self.closed or self.next_tick < self.demand + self.lead)
                if self.closed:
                    return
                self.window.append((data, self.geometry))
                self.next_tick += 1
                self.changed.notify_all()

    def produce(self):
        error = None
        try:
            if self.source == "-":
                self.read(sys.stdin)
            elif self.source:
                with open(self.source, encoding="utf-8-sig", newline="") as stream:
                    self.read(stream)
            else:
                with self.changed:
                    if self.closed:
                        return
                    self.process = subprocess.Popen(self.command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.PIPE, text=True, encoding="utf-8")
                with self.process.stdout as stream:
                    self.read(stream)
                status = self.process.wait()
                if status:
                    raise ValueError(f"replay exited with status {status}. See the launcher terminal.")
        except (ValueError, OSError, csv.Error, subprocess.SubprocessError) as exc:
            error = str(exc)
            if self.command and isinstance(exc, FileNotFoundError):
                error = f"Cannot start {self.command[0]}. Check PATH or use --input with a replay CSV."
            if not self.closed:
                print("Viewer:", error, file=sys.stderr, flush=True)
        finally:
            self.stop_process()
            with self.changed:
                self.done = True
                self.error = error
                self.changed.notify_all()

    def batch(self, start):
        initial = start == 0
        with self.changed:
            if not self.started:
                self.started = True
                threading.Thread(target=self.produce, daemon=True).start()
            if start > self.next_tick:
                start = self.next_tick
            self.demand = max(self.demand, start)
            self.changed.notify_all()
            self.changed.wait_for(lambda: self.next_tick > start or self.done or self.closed, timeout=1)
            oldest = self.next_tick - len(self.window)
            start = max(start, oldest)
            end = min(start + self.lead, self.next_tick)
            payload = [self.window[i - oldest][0] for i in range(start, end)]
            geometry = self.window[start - oldest][1] if payload and (initial or start == oldest) else None
            status = encode({"done": self.done and end == self.next_tick,
                             "geometry": geometry,
                             "error": self.error if end == self.next_tick else None})
        return status[:-1] + b',"frames":[' + b','.join(payload) + b']}'

    def stop_process(self):
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()
        self.stop_process()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.send_error(403)
            return
        url = urlsplit(self.path)
        mime = "application/json"
        session = self.server.session
        if url.path in ASSETS:
            name, mime = ASSETS[url.path]
            data = (HERE / name).read_bytes()
        elif url.path == "/scene":
            data = encode({key: value for key, value in session.meta.items() if key != "outlineArgs"})
        elif url.path == "/frames":
            try:
                start = int(parse_qs(url.query)["start"][0])
                if start < 0:
                    raise ValueError
            except (KeyError, ValueError):
                self.send_error(400)
                return
            data = session.batch(start)
        else:
            self.send_error(404)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="After --, pass rigid or scene arguments.")
    scenes = parser.add_mutually_exclusive_group()
    scenes.add_argument("--scene", type=Path, help="replay arguments from a text file")
    scenes.add_argument("--demo", choices=sorted(DEMOS), help="run a bundled scene")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--input", help="read CSV from a file or - for stdin instead of launching Docker")
    group.add_argument("--executable", type=Path, help="run a local replay executable instead of Docker")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="open the default browser")
    parser.add_argument("--profile", action="store_true", help="show step timing, work and memory")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    args = options.args
    if args and args[0] == "--":
        args = args[1:]
    if (options.scene or options.demo) and args:
        parser.error("choose one of --scene, --demo or inline arguments")
    title = "Custom scene"
    try:
        if not args:
            path = options.scene or DEMOS.get(options.demo, DEFAULT)
            title = path.stem.replace("-", " ").replace("_", " ").capitalize()
            args = shlex.split(path.read_text(encoding="utf-8-sig"), comments=True)
        if options.profile and args[1:2] != ["--profile"]:
            args.insert(1, "--profile")
        meta = scene(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    command = None
    if options.input:
        source = "Standard input" if options.input == "-" else "Recorded CSV"
    elif options.executable:
        source = "Native replay"
        command = [str(options.executable.resolve()), *args]
    else:
        source = "Docker replay"
        command = ["docker", "compose", "run", "--rm", "-T", "rattle", "bazel", "--batch",
                   "run", "//evenstep/replay", "--", *args]
    meta.update(title=title, source=source)
    session = Session(meta, command, options.input)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", options.port), Handler)
    except OSError as exc:
        parser.error(f"{exc}. Try --port 8766.")
    server.session = session
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Evenstep viewer  {url}   |   {source}   |   Ctrl+C to stop", flush=True)
        try:
            if options.open:
                webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            session.close()


if __name__ == "__main__":
    main()
