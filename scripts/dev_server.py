#!/usr/bin/env python3
"""Try the whole website on this computer, without GitHub.

    python scripts/dev_server.py --data path/to/a/COPY/of/the/data

Then open http://127.0.0.1:8000/triage/ and sign in with the token "test".
Submitting really changes the files in --data, exactly as the GitHub job would.
"""
import argparse
import base64
import json
import re
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from build_site import build
from merge_decisions import merge
from store import Store

CONTENTS = re.compile(r"/api/repos/[^/]+/[^/]+/contents/([\w\-./]+)$")
LOCK = Lock()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, store, site, **kw):
        self.store, self.site = store, site
        super().__init__(*args, directory=str(site), **kw)

    def reply(self, code, body=b"{}", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def target(self):
        """The data file an API call refers to, or None after sending an error."""
        m = CONTENTS.match(self.path.split("?")[0])
        if self.headers.get("Authorization") != "Bearer test":
            self.reply(401)
        elif not m or ".." in m.group(1):
            self.reply(404)
        else:
            return self.store.root / m.group(1)

    def do_GET(self):
        if self.path.split("?")[0] == "/config.js":
            text = (self.site / "config.js").read_text(encoding="utf-8")
            text = text.replace('"https://api.github.com"', '"/api"')
            return self.reply(200, text.encode(), "text/javascript")
        if not self.path.startswith("/api/"):
            return super().do_GET()
        path = self.target()
        if path:
            self.reply(200, path.read_bytes()) if path.is_file() else self.reply(404)

    def do_PUT(self):
        path = self.target()
        if not path:
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with LOCK:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(base64.b64decode(body["content"]))
            print("merged:", merge(self.store))
            build(self.store, self.site)
        self.reply(201)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    store = Store(args.data)
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        build(store, site)
        print(f"http://127.0.0.1:{args.port}/ and http://127.0.0.1:{args.port}/triage/ (token: test)", flush=True)
        try:
            ThreadingHTTPServer(("127.0.0.1", args.port),
                                partial(Handler, store=store, site=site)).serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
