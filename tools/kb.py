#!/usr/bin/env python3
"""Cowboy Almanac: single facts, tagged, linked, found by meaning.

  kb.py setup [--reranker]           download the search model and the index; --reranker adds the second model
  kb.py search QUESTION [+tag ...]   facts and original passages; +tag narrows
  kb.py fact ID                      one fact: evidence, links, closest facts
  kb.py source ID                    an original text and the facts taken from it
  kb.py tags [WORD]                  tags with counts
  kb.py next [TOPIC]                 the unread thread that fits TOPIC best
  kb.py add FILE.jsonl               add facts (format: CONTRIBUTING.md)
  kb.py done SOURCE...               mark a source or a whole thread as read (--only: just the texts named)
  kb.py merge KEEP DROP              two facts say the same: join them
  kb.py drop ID                      remove a wrong fact
  kb.py build                        bring the search index up to date
  kb.py pack FILE.tar.gz             the index as one file, for the release that setup downloads
  kb.py view [PORT]                  open the search page (until Ctrl+C); with PORT only print its address
  kb.py frame UNIT REG [VALUE]       Modbus frame with checksum

data/ is what counts and belongs in Git. db/ is the txtai index made from data/ and, if you have them, the
original texts in raw/.
"""
import contextlib
import hashlib
import html
import json
import os
import re
import numpy as np
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rerank  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA, RAW, DB, MODEL = ROOT / "data", ROOT / "raw", ROOT / "db", ROOT / "models" / "multilingual-e5-base"

RELS = {"causes", "fixes", "diagnoses", "contradicts", "supports", "part_of", "requires", "replaces", "about"}
VARIANT_OF = {"c4-st": "c4", "cruiser-st": "cruiser", "cross-st": "cross"}      # +c4 also finds the C4 ST
C3 = ("confirmed", "likely", "unverified", "no")
# what setup downloads from Hugging Face, always the same version
MODELS = {MODEL.name: ("intfloat/multilingual-e5-base", "d128750597153bb5987e10b1c3493a34e5a4502a"),
          rerank.FOLDER.name: ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e")}
INDEX = "https://github.com/FelixLttks/cowboy-almanac/releases/download/index/index.tar.gz"      # made by kb.py pack
MODEL_FILES = ["config.json", "model.safetensors", "sentencepiece.bpe.model", "special_tokens_map.json",
               "tokenizer.json", "tokenizer_config.json"]
KINDS = ("measurement", "official", "vendor", "code", "community")    # most trusted first


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def write(path, text):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


# ---------- the originals ----------

def pieces(text, size=1100):
    """A long text in parts, cut between paragraphs, so that details can be found."""
    out, cur = [], ""
    for para in re.split(r"\n\s*\n|\n(?=[-*#\d])", text):
        for part in [para[i:i + size] for i in range(0, len(para), size)]:
            if cur and len(cur) + len(part) > size:
                out.append(cur)
                cur = ""
            cur += ("\n" if cur else "") + part
    return [p for p in out + [cur] if p.strip()]


def reddit_url(i):
    _, post, *comment = i.split("/")
    return f"https://www.reddit.com/r/cowboybikes/comments/{post}/" + (f"_/{comment[0]}/" if comment else "")


def load_sources():
    """Everything downloaded, in one shape. Foreign texts carry their English version as text."""
    out, english, titles, urls = {}, load("english.json", {}), {}, {}

    def put(s):
        if s["id"] in english:
            s = {**s, "original": s["text"], "text": english[s["id"]]}
        out.setdefault(s["id"], s)

    for s in load("sources.json", []):
        f = ROOT / s["file"] if s.get("file") else None
        put({"author": s["id"], "date": None, "thread": s["id"], **s,
             "text": f.read_text(errors="replace") if f and f.exists() else ""})
    day = lambda t: time.strftime("%F", time.gmtime(float(t)))
    lines = lambda kind: (json.loads(x) for p in sorted((RAW / "reddit").glob(f"*_{kind}.jsonl")) for x in p.open())
    for p in lines("submission"):
        i = f"reddit/{p['id']}"
        titles[i] = html.unescape(p["title"])
        # copied by hand from a list page, which does not show the id
        urls.setdefault(i, reddit_url(i) if not p.get("_meta", {}).get("no_id")
                        else "https://www.reddit.com/r/cowboybikes/search/?q=" + urllib.parse.quote(p["title"]))
        put({"id": i, "kind": "community", "title": titles[i], "author": p.get("author"), "date": day(p["created_utc"]),
             "thread": i, "url": urls[i],
             "text": f"{p['title']}\n\n{p.get('selftext') or ''}".strip()})
    for c in lines("comment"):
        if c["body"] in ("[deleted]", "[removed]"):
            continue
        post = c["link_id"].split("_")[-1]
        put({"id": f"reddit/{post}/{c['id']}", "kind": "community", "title": titles.get(f"reddit/{post}"),
             "author": c.get("author"), "date": day(c["created_utc"]), "thread": f"reddit/{post}", "text": c["body"],
             # a comment copied by hand has no id of its own either: link to its thread
             "url": urls.get(f"reddit/{post}", reddit_url(f"reddit/{post}")) if c.get("_meta", {}).get("pasted_by_owner")
             else reddit_url(f"reddit/{post}/{c['id']}")})
    # posts that facts rest on but whose text is not here: title, date and a number instead of the author's name
    for i, (title, date, author, *url) in load("reddit.json", {}).items():
        put({"id": i, "kind": "community", "title": title, "author": author, "date": date, "text": "",
             "thread": "/".join(i.split("/")[:2]), "url": url[0] if url else reddit_url(i)})
    return out


# ---------- tags ----------

def norm(tag):
    return re.sub(r"[^\w+.]+", "-", tag.lower()).strip("-")


def standard(scores):
    """Distance from the average in standard deviations, so that scores of two indexes can be added."""
    mean = sum(scores.values()) / max(len(scores), 1)
    spread = (sum((x - mean) ** 2 for x in scores.values()) / max(len(scores), 1)) ** 0.5 or 1
    return {i: (x - mean) / spread for i, x in scores.items()}


def aliases():
    return {norm(a): t for t, names in load("tags.json", {}).items() for a in [t, *names]}


class KB:
    def __init__(self):
        self.refresh()
        self._engine, self._models, self._stamp = {}, {}, None        # loaded on first use
        self._asked = {}              # question -> its vector, as every index asks for the same one

    def refresh(self):
        p = DATA / "facts.jsonl"
        self.facts = {f["id"]: f for f in map(json.loads, p.read_text().splitlines())} if p.exists() else {}
        self.sources = load_sources()
        self.done = set((DATA / "done.txt").read_text().split()) if (DATA / "done.txt").exists() else set()
        self.alias = aliases()
        self.asks = load("asks.json", {})

    # ---------- txtai ----------

    def engine(self, name):
        """The txtai index 'facts' (with graph), 'asks' (how people ask for them) or 'passages'."""
        stamp = (DB / "state.json").stat().st_mtime_ns if (DB / "state.json").exists() else None
        if stamp != self._stamp:
            if self._stamp:
                self.refresh()        # another process has added something
            self._engine, self._stamp = {}, stamp
        if name not in self._engine:
            folder = self.state().get(name, {}).get("folder")
            self._engine[name] = self.load(name, folder and DB / folder)
        return self._engine[name]

    def load(self, name, folder):
        """Open an index. Changing it locks the database in that folder, so build() only ever changes a copy."""
        os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        import torch
        from transformers.utils import logging
        from txtai import Embeddings
        logging.set_verbosity_error()
        logging.disable_progress_bar()
        torch.set_num_threads(int(os.environ.get("OMP_NUM_THREADS") or max(1, (os.cpu_count() or 4) // 2)))
        conf = {"path": str(MODEL), "instructions": {"query": "query: ", "data": "passage: "},
                "content": True, "hybrid": True, "backend": "numpy"}
        if name == "facts":       # the graph also links facts that are merely close in meaning
            conf["graph"] = {"backend": "networkx", "approximate": False, "limit": 6, "minscore": 0.88}
        e = Embeddings(conf, models=self._models)
        if folder:
            e.load(str(folder))
        encode = e.batchtransform

        def remember(queries, category=None, index=None):
            if category or index:
                return encode(queries, category, index)
            texts = [q[1] if isinstance(q, tuple) else q for q in queries]
            new = [t for t in dict.fromkeys(texts) if t not in self._asked]
            if new:
                if len(self._asked) > 5000:          # a server that runs for long
                    self._asked.clear()
                    new = list(dict.fromkeys(texts))
                self._asked.update(zip(new, encode([(None, t, None) for t in new])))
            return np.array([self._asked[t] for t in texts])

        e.batchtransform = remember
        return e

    def rows(self):
        """What the indexes should hold."""
        facts = {}
        for i, f in self.facts.items():
            extra = " ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in f.get("data", {}).items()
                             if k not in ("unit", "register"))
            facts[i] = {"text": f"{f['text']} [{', '.join(f['tags'])}] {extra}".strip(),
                        "labels": "".join(f"#{t}#" for t in f["tags"]), "c3": f["c3"]}
        passages = {f"{i}#{n}": {"text": t} for i, s in self.sources.items() if len(s["text"]) > 25
                    for n, t in enumerate(pieces(s["text"]))}
        asks = {f"{i}#{n}": {"text": a} for i, how in self.asks.items() if i in self.facts for n, a in enumerate(how)}
        return {"facts": facts, "asks": asks, "passages": passages}

    def state(self):
        return json.loads((DB / "state.json").read_text()) if (DB / "state.json").exists() else {}

    @contextlib.contextmanager
    def editable(self, name):
        """A private copy of an index, so that searching goes on with the saved one meanwhile."""
        folder = self.state().get(name, {}).get("folder")
        with tempfile.TemporaryDirectory(prefix="kb-") as tmp:
            e = self.load(name, folder and shutil.copytree(DB / folder, Path(tmp) / folder))
            try:
                yield e
            finally:
                e.close()

    def build(self, names=("facts", "asks", "passages"), step=3000):
        """Index what is new or changed, forget what is gone. Saved every few thousand texts, so it can be interrupted."""
        report = []
        for name in names:
            rows = self.rows()[name]
            new = {i: hashlib.sha1(json.dumps(r, ensure_ascii=False).encode()).hexdigest()[:12] for i, r in rows.items()}
            old = self.state().get(name, {}).get("rows", {})
            links = hashlib.sha1(json.dumps([[i, f["links"]] for i, f in sorted(self.facts.items())]).encode()).hexdigest()
            changed = sorted((i for i in rows if old.get(i) != new[i]), key=lambda i: len(rows[i]["text"]))
            gone = [i for i in old if i not in new and i != "links"]
            if not changed and not gone and (name != "facts" or old.get("links") == links):
                continue
            have = {i: h for i, h in old.items() if i in new}
            for n in range(0, max(len(changed), 1), step):
                part = changed[n:n + step]
                with self.editable(name) as e:
                    if gone and not n:
                        e.delete(gone)
                    if part:
                        e.upsert([(i, rows[i]) for i in part])
                    have.update((i, new[i]) for i in part)
                    if name == "facts" and n + step >= len(changed):
                        self.link_graph(e)
                        have["links"] = links
                    self.keep(name, e, have)
                if len(changed) > step:
                    print(f"{name}: {n + len(part)} of {len(changed)}", file=sys.stderr, flush=True)
            report.append(f"{name}: {len(rows)} ({len(changed)} new or changed, {len(gone)} gone)")
        return report

    def link_graph(self, e):
        node = {e.graph.attribute(n, "id"): n for n in e.graph.scan()}
        stale = [(a, b) for a, b, d in e.graph.backend.edges(data=True) if d.get("relationship")]
        e.graph.backend.remove_edges_from(stale)
        for i, f in self.facts.items():
            for rel, dst in f.get("links", []):
                e.graph.addedge(node[i], node[dst], weight=1.0, relationship=rel)

    def keep(self, name, e, rows):
        """Save one index to a new folder: files that another process still has open cannot be replaced."""
        folder = f"{name}-{time.time_ns()}"
        e.save(str(DB / folder))
        state = self.state()                  # read again: another process may have saved another index meanwhile
        state[name] = {"folder": folder, "rows": rows}
        write(DB / "state.json", json.dumps(state))
        self._stamp = (DB / "state.json").stat().st_mtime_ns
        self._engine = {}                     # the next use loads the new folder
        for d in DB.glob(f"{name}-*"):
            if d.name != folder:
                shutil.rmtree(d, ignore_errors=True)

    # ---------- writing ----------

    def save(self):
        write(DATA / "asks.json", "{\n" + ",\n".join(f"{json.dumps(i)}: {json.dumps(self.asks[i], ensure_ascii=False)}"
                                                    for i in sorted(self.asks)) + "\n}\n")
        write(DATA / "facts.jsonl", "".join(json.dumps(self.facts[i], ensure_ascii=False) + "\n" for i in sorted(self.facts)))
        self.save_reddit()
        write(DATA / "done.txt", "".join(f"{i}\n" for i in sorted(self.done)))

    def save_reddit(self):
        """Keep what a copy without raw/ needs to know about the posts behind the facts. Authors become numbers."""
        old, number = load("reddit.json", {}), {}
        cited = sorted({e["src"] for f in self.facts.values() for e in f["from"] if e["src"].startswith("reddit/")})
        for i in cited:
            if i in old:
                number.setdefault(self.sources[i]["author"], old[i][2])
        rows = {}
        for i in cited:
            s = self.sources[i]
            who = s["author"] if isinstance(s["author"], int) else number.setdefault(s["author"], max([0, *number.values()]) + 1)
            rows[i] = [s["title"], s["date"], who] + ([s["url"]] if s["url"] != reddit_url(i) else [])
        write(DATA / "reddit.json", "{\n" + ",\n".join(f"{json.dumps(i)}: {json.dumps(r, ensure_ascii=False)}"
                                                      for i, r in rows.items()) + "\n}\n")

    def add(self, items):
        """Add facts, or more evidence to known ones. All or nothing: returns (count, messages)."""
        errors, notes, refs, new = [], [], {}, {}
        for n, f in enumerate(items, 1):
            text, where = squash(f.get("text", "")), f"fact {n} ({f.get('text', '')[:50]!r})"
            if not text or not f.get("tags") or not f.get("from") or f.get("c3") not in C3:
                errors.append(f"{where}: needs text, tags, from, and c3 out of {C3}")
                continue
            for ev in f["from"]:
                s, quote = self.sources.get(ev["src"]), squash(ev.get("quote", "")).lower()
                if not s:
                    errors.append(f"{where}: unknown source {ev['src']}")
                elif not quote and s["id"].startswith("reddit/"):
                    errors.append(f"{where}: {ev['src']} needs the exact words as quote")
                elif quote and not any(quote in squash(s.get(k, "")).lower() for k in ("text", "original")):
                    errors.append(f"{where}: quote not found in {ev['src']}: {ev['quote']!r}")
            i = "f" + hashlib.sha1(text.encode()).hexdigest()[:8]
            refs[f.get("ref") or i] = refs[i] = i
            new[i] = {**f, "text": text}
        for f in new.values():
            for rel, dst in f.get("links", []):
                if rel not in RELS or refs.get(dst, dst) not in {**self.facts, **new}:
                    errors.append(f"{f['text'][:50]!r}: bad link {rel} -> {dst}")
        if not errors:
            errors = self.near_duplicates([f for i, f in new.items() if i not in self.facts and not f.get("distinct")])
        if errors:
            return 0, errors
        known = {t for f in self.facts.values() for t in f["tags"]} | set(self.alias.values())
        for i, f in new.items():
            old = self.facts.get(i, {"id": i, "text": f["text"], "c3": f["c3"], "tags": [], "data": {}, "from": [], "links": [],
                                     "added": time.strftime("%F")})
            tags = {self.alias.get(norm(t), norm(t)) for t in f["tags"]}
            tags |= {VARIANT_OF[t] for t in tags if t in VARIANT_OF}
            notes += [f"new tag: {t}" for t in sorted(tags - known)]
            known |= tags
            evidence = [{"src": e["src"], **({"quote": squash(e["quote"])} if e.get("quote") else {})} for e in f["from"]]
            links = [[r, refs.get(d, d)] for r, d in f.get("links", [])]
            self.facts[i] = {**old, "tags": sorted(tags | set(old["tags"])), "data": {**old["data"], **f.get("data", {})},
                             "from": old["from"] + [e for e in evidence if e not in old["from"]],
                             "links": old["links"] + [x for x in links if x not in old["links"]]}
            self.facts[i].pop("ask", None)
            if f.get("ask"):
                self.asks[i] = list(dict.fromkeys([*self.asks.get(i, []), *f["ask"]]))
        self.save()
        self.build(("facts", "asks"))
        return len(new), notes

    def near_duplicates(self, items):
        if not self.facts or not items:
            return []
        out, digits = [], lambda s: sorted(re.findall(r"\d+(?:[.,]\d+)?", s))
        hits = self.engine("facts").batchsearch([f["text"] for f in items], 3, 1.0)
        for f, close in zip(items, hits):
            for h in close:
                other = self.facts.get(h["id"])
                if other and h["score"] > 0.93 and digits(other["text"]) == digits(f["text"]):
                    out.append(f"already known? {f['text']!r}\n   {h['score']:.2f} {h['id']}: {other['text']!r}\n"
                               "   same thing: use that exact text, your source is added to it. Otherwise set \"distinct\": true")
                    break
        return out

    def merge(self, keep, gone):
        a, b = self.facts[keep], self.facts[gone]
        if keep == gone:
            raise ValueError("two different facts, please")
        a["tags"] = sorted({*a["tags"], *b["tags"]})
        a["data"] = {**b["data"], **a["data"]}
        a["from"] += [e for e in b["from"] if e not in a["from"]]
        a["links"] += b["links"]
        self.drop(gone, keep)

    def drop(self, i, instead=None):
        del self.facts[i]
        asks = self.asks.pop(i, [])
        if instead and asks:
            self.asks[instead] = list(dict.fromkeys([*self.asks.get(instead, []), *asks]))
        for f in self.facts.values():
            links = [[r, instead if d == i else d] for r, d in f["links"]]
            f["links"] = [x for n, x in enumerate(links) if x[1] not in (None, f["id"]) and x not in links[:n]]
        self.save()
        self.build(("facts", "asks"))

    def mark(self, ids, only=False):
        """Mark texts as read; the id of a post stands for its whole thread, unless only=True."""
        hit = {s["id"] for s in self.sources.values() if s["id"] in ids or not only and s["thread"] in ids}
        self.done |= hit
        self.save()
        return len(hit)

    # ---------- reading ----------

    def card(self, i):
        f = self.facts[i]
        src = [self.sources[e["src"]] for e in f["from"]]
        # a collection repeats what others wrote: it only counts if there is nothing else
        people = len({s["author"] or s["id"] for s in src if not s.get("compiled")}) or 1
        best = min((s["kind"] for s in src), key=KINDS.index)
        out = {"id": i, "fact": f["text"], "c3": f["c3"], "trust": f"{best}, {people} source{'s' * (people > 1)}", "tags": f["tags"]}
        if f["data"]:
            out["data"] = f["data"]
        against = [x["id"] for x in self.links(i) if x["relation"] == "contradicts"]
        return {**out, **({"contradicted_by": against} if against else {}), "urls": sorted({s["url"] for s in src})}

    def links(self, i):
        out = [{"id": d, "relation": r, "direction": "this -> other"} for r, d in self.facts[i]["links"]]
        return out + [{"id": o, "relation": r, "direction": "other -> this"} for o, f in self.facts.items()
                      for r, d in f["links"] if d == i]

    def widen(self, query):
        """Add the tags a question names in other words: Akku, pothole and Ladegerät become battery, bumps, charger."""
        words = re.findall(r"[^\W\d_]{4,}", query.lower())
        named = {t for a, t in self.alias.items() if len(a) > 3 and any(w.startswith(a) for w in words)}
        return f"{query} [{', '.join(sorted(named))}]" if named else query

    def prepare(self, queries):
        """Encode many questions in one go, which is much faster than one by one."""
        self.engine("facts").batchtransform([t for q in queries for t in (q, self.widen(q))])

    def hits(self, name, query, limit=None, words=0.0, columns="id, text, score"):
        """Search one index; words is the share of shared words against meaning. Safe for questions like 'select a belt'."""
        e = self.engine(name)
        limit = limit or max(e.count(), 1)
        return e.search(f"select {columns} from txtai where similar(:q, {limit}, {1 - words})", limit, parameters={"q": query})

    def ranked(self, query):
        """All facts, best first: how well their text fits, plus the original posts behind them and known ways of asking."""
        # mostly by meaning; shared words help a little, and count fully when a part or register number is asked for
        number, wide = re.search(r"\d{3}", query), self.widen(query)
        fit = {h["id"]: h["score"] for h in self.hits("facts", wide, words=0.5 if number else 0.1, columns="id, score")}
        score = standard({i: fit.get(i, 0) for i in self.facts})
        if number:
            return sorted(score, key=score.get, reverse=True)
        asked, posts, facts_of = {}, {}, {}
        for h in self.hits("asks", query, columns="id, score"):
            asked.setdefault(h["id"].split("#")[0], h["score"])         # best first
        for i, f in self.facts.items():
            for e in f["from"]:
                facts_of.setdefault(e["src"], set()).add(i)
        for h in self.hits("passages", wide, 400, 0.1, columns="id, score"):
            for i in facts_of.get(h["id"].rsplit("#", 1)[0], ()):
                posts.setdefault(i, h["score"])
        # weights measured on 600 thread titles and 600 held-out questions: only a close match of a known question counts
        for found, weight, least in ((asked, 0.9, 2.5), (posts, 0.3, 0)):
            for i, x in standard(found).items():
                if i in score:
                    score[i] += weight * max(0, x - least)
        return sorted(score, key=score.get, reverse=True)

    def sharpen(self, query, order, best=40):
        """The best hits in a better order: a second model reads the question together with each fact, if it is there."""
        if len(order) < 2 or re.search(r"\d{3}", query) or not rerank.available():
            return order
        head = order[:best]
        fit = standard(dict(zip(head, rerank.scores(query, [self.facts[i]["text"] for i in head]))))
        # the first order counts a little, as it also knows the original posts and earlier questions
        place = {i: n for n, i in enumerate(head)}
        return sorted(head, key=lambda i: 0.05 * place[i] - fit[i]) + order[best:]

    def search(self, query, tags=(), limit=20, passages=6, c3_only=False, fast=False):
        """Facts by meaning and words, plus what the best of them link to, plus original passages."""
        wanted = {self.alias.get(norm(t), norm(t)) for t in tags}
        order = [i for i in self.ranked(query) if wanted <= set(self.facts[i]["tags"]) and not (c3_only and self.facts[i]["c3"] == "no")]
        order = (order if fast else self.sharpen(query, order, max(40, limit)))[:limit]
        number, query = re.search(r"\d{3}", query), self.widen(query)
        via = {}
        for i in order[:5]:
            for x in self.links(i):
                o = x["id"]
                if o not in order and o not in via and not (c3_only and self.facts[o]["c3"] == "no"):
                    via[o] = f"{i} {x['relation']} this" if x["direction"] == "this -> other" else f"this {x['relation']} {i}"
        out = {"facts": [self.card(i) for i in order] + [{**self.card(o), "via": how} for o, how in list(via.items())[:limit]],
               "passages": []}
        if passages and not tags:
            for h in self.hits("passages", query, passages * 3, 0.5 if number else 0.1):
                i, n = h["id"].rsplit("#", 1)
                s = self.sources.get(i)
                if s and i not in [p["source"] for p in out["passages"]] and len(out["passages"]) < passages:
                    out["passages"].append({"source": i, "title": s["title"], "date": s["date"], "url": s["url"], "text": h["text"]})
        return out

    def fact(self, i, near=6):
        if i not in self.facts:
            return None
        out = self.card(i)
        del out["urls"]
        out["evidence"] = [{**e, **{k: self.sources[e["src"]][k] for k in ("url", "date")}} for e in self.facts[i]["from"]]
        out["links"] = [{**x, "fact": self.facts[x["id"]]["text"]} for x in self.links(i)]
        linked = {i, *(x["id"] for x in out["links"])}
        close = [h["id"] for h in self.engine("facts").search(self.facts[i]["text"], near + len(linked), 1.0)]
        out["close_in_meaning"] = [{"id": o, "fact": self.facts[o]["text"]} for o in close if o in self.facts and o not in linked][:near]
        return out

    def source(self, i):
        s = self.sources.get(i)
        return s and {**s, **({} if s["text"] else {"note": "the text is not in this copy, open the url"}), "read": i in self.done, "facts": [{"id": f["id"], "fact": f["text"]} for f in self.facts.values()
                                                             if any(e["src"] == i for e in f["from"])]}

    def tags(self, word=""):
        count = {}
        for f in self.facts.values():
            for t in f["tags"]:
                count[t] = count.get(t, 0) + 1
        return dict(sorted(((t, n) for t, n in count.items() if word in t), key=lambda x: (-x[1], x[0])))

    def register(self, unit, register):
        return [self.card(i) for i, f in self.facts.items()
                if f["data"].get("unit") == unit and register in (f["data"].get("register"), *f["data"].get("registers", []))]

    def next(self, topic=""):
        left = {}
        for i, s in self.sources.items():
            if i not in self.done and i.startswith("reddit/") and s["text"]:
                left.setdefault(s["thread"], []).append(s)
        if not left:
            return None
        pick = max(left, key=lambda t: sum(len(s["text"]) for s in left[t]))
        if topic:
            e = self.engine("passages")
            for h in e.search(self.widen(topic), 400, 1.0):
                s = self.sources.get(h["id"].rsplit("#", 1)[0])
                if s and s["thread"] in left:
                    pick = s["thread"]
                    break
        return {"thread": pick, "threads_left": len(left), "texts": [{k: s[k] for k in ("id", "date", "text")} for s in left[pick]]}


def setup(reranker=False):
    """Download the models that are not there yet, then build the index."""
    from huggingface_hub import snapshot_download
    for name in [MODEL.name] + [rerank.FOLDER.name] * reranker:
        folder, (repo, version) = MODEL.parent / name, MODELS[name]
        if not (folder / "model.safetensors").exists():
            snapshot_download(repo, revision=version, local_dir=folder, allow_patterns=MODEL_FILES)
    if not (DB / "state.json").exists():
        try:
            with urllib.request.urlopen(INDEX, timeout=60) as r, tempfile.TemporaryFile() as f:
                shutil.copyfileobj(r, f)
                f.seek(0)
                unpack(f)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"No ready-made index ({e}). Building it here takes about 20 minutes and can be interrupted", flush=True)
    print("\n".join(KB().build()) or "The index is up to date")       # only works out what the download does not hold


def pack(path):
    """The indexes of facts and questions in one file. The original texts stay out: they belong to other people."""
    state = {name: x for name, x in KB().state().items() if name in ("facts", "asks")}
    with tarfile.open(path, "w:gz") as tar, tempfile.TemporaryDirectory() as tmp:
        for x in state.values():
            tar.add(DB / x["folder"], x["folder"])
        write(Path(tmp) / "state.json", json.dumps(state))
        tar.add(Path(tmp) / "state.json", "state.json")


def unpack(file):
    with tarfile.open(fileobj=file) as tar:
        tar.extractall(DB, filter="data")              # state.json comes last, so half a download does not count


# ---------- Modbus ----------

def crc16(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return bytes([crc & 0xFF, crc >> 8])


def frame(unit, register, value=None):
    """Modbus RTU frame: read one register, or write a raw 16-bit value to it."""
    if not (0 <= unit <= 247 and 0 <= register <= 0xFFFF):
        raise ValueError("unit must be 0-247 and register 0-65535")
    if value is None:
        body = bytes([unit, 3, register >> 8, register & 0xFF, 0, 1])
    else:
        if not -0x8000 <= value <= 0xFFFF:
            raise ValueError("value must fit in 16 bits")
        value &= 0xFFFF
        body = bytes([unit, 16, register >> 8, register & 0xFF, 0, 1, 2, value >> 8, value & 0xFF])
    return (body + crc16(body)).hex(" ").upper()


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "frame" and len(args) in (2, 3):
        return print(frame(*(int(a, 0) for a in args)))
    if cmd not in ("search", "fact", "source", "tags", "next", "add", "done", "merge", "drop", "build", "view", "setup", "pack"):
        sys.exit(__doc__)
    if cmd == "setup":
        return setup("--reranker" in args)
    if cmd == "pack":
        return pack(args[0])
    kb = KB()
    if cmd in ("search", "fact", "view") and not kb.state():
        sys.exit("There is no search index yet. Run: uv run tools/kb.py setup")
    if cmd == "search":
        r = kb.search(" ".join(a for a in args if a[0] != "+"), [a[1:] for a in args if a[0] == "+"])
        for f in r["facts"]:
            print(f"{f['id']}  {f['fact']}\n           [{', '.join(f['tags'])}] C3 {f['c3']}; {f['trust']}"
                  + (f"; via {f['via']}" if "via" in f else "") + ("; CONTRADICTED" if "contradicted_by" in f else ""))
        for p in r["passages"]:
            print(f"\n~ {p['source']} {p['date']} {p['title']}\n  {squash(p['text'])[:400]}")
    elif cmd == "add":
        n, messages = kb.add([json.loads(x) for a in args for x in Path(a).read_text().splitlines() if x.strip()])
        print("\n".join(messages))
        sys.exit(f"{len(messages)} problems, nothing added") if not n else print(f"stored {n} facts, {len(kb.facts)} in total")
    elif cmd == "build":
        print("\n".join(kb.build()))
    elif cmd == "view":
        import web
        try:
            web.run(kb, int(args[0]) if args else 8321, show=not args)
        except OSError as e:
            sys.exit(f"{e.strerror}: is the page already open? Another port: kb.py view 8322")
    elif cmd == "done":
        print(kb.mark(set(args) - {"--only"}, "--only" in args), "texts marked as read")
    elif cmd == "tags":
        print("  ".join(f"{t}:{n}" for t, n in kb.tags(*args[:1]).items()))
    elif cmd in ("merge", "drop"):
        getattr(kb, cmd)(*args)
    else:
        r = getattr(kb, cmd)(" ".join(args)) if cmd == "next" else getattr(kb, cmd)(args[0])
        print(json.dumps(r, indent=1, ensure_ascii=False) if r else "nothing found")


if __name__ == "__main__":
    with contextlib.suppress(BrokenPipeError):
        main()
