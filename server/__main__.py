"""Run the server:  uv run python -m server [--host H] [--port P] [--debug]

Environment:
  BASZKU_DB         SQLite file (default data/baszku.db)
  BASZKU_TZ         IANA time zone for days/weeks (default: server local time)
  BASZKU_SECURE     1 to mark cookies Secure (set this behind HTTPS)
  BASZKU_CONTENT    content directory (default content/)
  BASZKU_AUDIO      audio directory (default audio/)
"""

from __future__ import annotations

import argparse
import logging
import os
import socketserver
import subprocess
import sys
import time
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import bottle

from server import db
from server.app import ensure_invite_code, make_app


class ThreadingWSGIServer(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


class LoggingHandler(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        logging.getLogger("baszku.http").info("%s %s", self.address_string(), fmt % args)

    def address_string(self):
        return self.headers.get("X-Real-IP") or self.client_address[0]


class ThreadedServer(bottle.ServerAdapter):
    def run(self, handler):
        srv = make_server(self.host, self.port, handler,
                          server_class=ThreadingWSGIServer, handler_class=LoggingHandler)
        srv.serve_forever()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Baszku learning server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--debug", action="store_true",
                    default=os.environ.get("BASZKU_DEBUG") == "1",
                    help="debug mode with auto-reload of Python code")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.debug and not os.environ.get(CHILD_ENV):
        return run_with_reloader()

    version = db.migrate()
    code = ensure_invite_code(db.DEFAULT_DB)
    if not os.environ.get(RESTARTED_ENV):
        logging.info("database %s at schema version %s", db.DEFAULT_DB, version)
        logging.info("invite code: %s (the first account needs none and becomes admin)", code)
        logging.info("listening on http://%s:%s/", args.host, args.port)

    app = make_app(secure_cookies=os.environ.get("BASZKU_SECURE") == "1")
    bottle.debug(args.debug)
    bottle.run(app, server=ThreadedServer, host=args.host, port=args.port, quiet=True)


# --- Development auto-reload -------------------------------------------------
# bottle's own reloader mis-builds the child command for `python -m server`,
# so this one runs the server in a child process and restarts it whenever a
# Python file changes. Content files need no restart (they hot-reload).

CHILD_ENV, RESTARTED_ENV = "BASZKU_CHILD", "BASZKU_RESTARTED"
WATCH_DIRS = ("server", "tools")


def _snapshot() -> dict:
    root = Path(__file__).resolve().parent.parent
    stamps = {}
    for d in WATCH_DIRS:
        for f in (root / d).rglob("*.py"):
            try:
                stamps[f] = f.stat().st_mtime_ns
            except FileNotFoundError:
                pass
    return stamps


def run_with_reloader():
    cmd = [sys.executable, "-m", "server", *sys.argv[1:]]
    env = dict(os.environ, **{CHILD_ENV: "1"})
    first = True
    while True:
        child = subprocess.Popen(cmd, env=env if first else dict(env, **{RESTARTED_ENV: "1"}))
        first = False
        stamps = _snapshot()
        try:
            while True:
                time.sleep(1)
                if _snapshot() != stamps:
                    logging.info("code changed: restarting")
                    break
                if child.poll() is not None:
                    logging.warning("server exited (status %s); waiting for a code change",
                                    child.returncode)
                    while _snapshot() == stamps:
                        time.sleep(1)
                    break
        except KeyboardInterrupt:
            child.terminate()
            child.wait()
            return
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
