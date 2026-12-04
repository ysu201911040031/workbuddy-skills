# -*- coding: utf-8 -*-
"""本地检索服务（标准库 http.server，无第三方依赖）。

用法：python serve.py [--port 8731]
接口：GET /search?q=查询&mode=hybrid&top=6   → JSON
      GET /health                            → 索引元信息
"""
import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from search import Retriever  # noqa: E402

R = None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        if u.path == "/health":
            self._send(200, {"ok": True, "meta": R.meta})
            return
        if u.path != "/search":
            self._send(404, {"error": "use /search?q=... or /health"})
            return
        q = (qs.get("q") or [""])[0].strip()
        mode = (qs.get("mode") or ["hybrid"])[0]
        top = int((qs.get("top") or ["6"])[0])
        if not q:
            self._send(400, {"error": "missing q"})
            return
        res = R.search(q, mode=mode, top=top)
        self._send(200, {"query": q, "mode": mode, "hits": [
            {"rank": x["rank"], "score": round(x["score"], 6), "path": x["chunk"]["path"],
             "text": x["chunk"]["text"][:600]} for x in res]})

    def log_message(self, fmt, *args):
        sys.stderr.write("[serve] " + fmt % args + "\n")


def main():
    global R
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8731)
    args = ap.parse_args()
    R = Retriever()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"[serve] listening on http://127.0.0.1:{args.port}  ({R.n_docs} chunks)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
