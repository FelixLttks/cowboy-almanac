"""The search page (page.html) and the search behind it, for browsers on this computer only."""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PAGE = Path(__file__).with_name("page.html")
POLICY = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'"


class Answers:
    """What the page asks for. Finding and sorting have a lock each, so typing never waits for the slow sorting."""

    def __init__(self, kb):
        self.kb, self.finding, self.sorting = kb, threading.Lock(), threading.Lock()

    def search(self, q="", tags=(), c3_only=True, fast=False, limit=40):
        q = q.strip()[:300]
        with self.finding:
            if q:
                r = self.kb.search(q, tags, limit, 4, c3_only, fast=True)
                cards, passages = [f for f in r["facts"] if "via" not in f], r["passages"]
            else:           # only tags: the best backed facts first
                hit = [f for f in self.kb.facts.values() if tags and set(tags) <= set(f["tags"]) and not (c3_only and f["c3"] == "no")]
                hit.sort(key=lambda f: (f["data"].get("register") is not None, -len(f["from"]) - len(f["links"])))
                cards, passages = [self.kb.card(f["id"]) for f in hit[:200]], []
        if q and not fast:
            with self.sorting:
                order = self.kb.sharpen(q, [f["id"] for f in cards])
            cards.sort(key=lambda f: order.index(f["id"]))
        return {"facts": cards, "passages": passages}

    def fact(self, i):
        with self.finding:
            out = self.kb.fact(i)
            for e in out["evidence"] if out else ():
                e.update({k: self.kb.sources[e["src"]][k] for k in ("title", "kind")})
        return out


def server(kb, port):
    answers = Answers(kb)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            ask = parse_qs(url.query)
            one = lambda k: ask.get(k, [""])[0]     # noqa: E731
            # a foreign website that points its own name at this computer must not read along
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, {"error": "only for this computer"})
            if url.path == "/":
                return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            try:
                if url.path == "/api/search":
                    return self.reply(200, answers.search(one("q"), ask.get("tag", []), not one("all"), bool(one("fast"))))
                if url.path == "/api/fact" and (found := answers.fact(one("id"))):
                    return self.reply(200, found)
            except (BrokenPipeError, ConnectionResetError):
                return                              # the page has already asked something newer
            except Exception as e:
                self.log_error("%r", e)
                return self.reply(500, {"error": "the search failed, see the terminal"})
            self.reply(404, {"error": "not found"})

        def reply(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store",
                         "Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

        def log_error(self, text, *a):
            print("search page:", text % a, flush=True)

    s = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    s.daemon_threads = True
    s.answers = answers
    return s


def run(kb, port=8321, show=True):
    s = server(kb, port)
    url = f"http://127.0.0.1:{s.server_port}/"
    print(f"{url}  (Ctrl+C ends it)", flush=True)
    threading.Thread(target=s.answers.search, args=("warm up",), daemon=True).start()       # load the models meanwhile
    if show:
        webbrowser.open(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
