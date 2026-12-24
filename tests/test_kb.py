"""Run with: uv run python -m unittest discover tests. Needs the index (kb.py setup); tests about original texts need raw/."""
import http.client
import json
import re
import sys
import tempfile
import threading
import unittest
import unittest.mock
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "site")]
import build as site  # noqa: E402
import gaps  # noqa: E402
import kb as store  # noqa: E402
import paste  # noqa: E402
import web  # noqa: E402

KB = store.KB()
needs_originals = unittest.skipUnless((ROOT / "raw" / "reddit").exists(), "the original texts are not in raw/")


class Frames(unittest.TestCase):
    def test_published_frames(self):
        """Frames printed in Untamed's IOS.md, which work on real bikes."""
        self.assertEqual(store.frame(10, 242, 1), "0A 10 00 F2 00 01 02 00 01 01 B2")
        self.assertEqual(store.frame(1, 511, 0x7FFF), "01 10 01 FF 00 01 02 7F FF C2 EF")
        self.assertEqual(store.frame(1, 511, 0), "01 10 01 FF 00 01 02 00 00 A2 9F")

    def test_limits(self):
        for bad in ((300, 1), (1, 70000), (1, 1, 70000)):
            with self.assertRaises(ValueError):
                store.frame(*bad)


class Facts(unittest.TestCase):
    def test_every_fact_is_backed(self):
        for f in KB.facts.values():
            self.assertIn(f["c3"], store.C3, f["id"])
            self.assertTrue(f["tags"] and f["from"], f["id"])
            for e in f["from"]:
                s = KB.sources[e["src"]]
                if e["src"].startswith("reddit/"):
                    self.assertTrue(e.get("quote"), (f["id"], e))
                if e.get("quote") and s["text"]:
                    texts = [store.squash(s.get(k, "")).lower() for k in ("text", "original")]
                    self.assertTrue(any(e["quote"].lower() in t for t in texts), (f["id"], e))

    def test_a_copy_without_the_originals_knows_every_source(self):
        with unittest.mock.patch.object(store, "RAW", ROOT / "nowhere"):
            bare = store.KB()
        self.assertEqual({i: bare.card(i) for i in bare.facts}, {i: KB.card(i) for i in KB.facts})

    def test_links_lead_somewhere(self):
        for f in KB.facts.values():
            for rel, dst in f["links"]:
                self.assertIn(rel, store.RELS)
                self.assertIn(dst, KB.facts, f["id"])
                self.assertNotEqual(dst, f["id"])

    def test_frames_in_facts_have_valid_checksums(self):
        for f in KB.facts.values():
            for hexes in re.findall(r"\b(?:[0-9A-F]{2} ){7,}[0-9A-F]{2}\b", f["text"]):
                raw = bytes.fromhex(hexes)
                self.assertEqual(store.crc16(raw[:-2]), raw[-2:], f["text"])

    def test_nothing_twice(self):
        texts = [f["text"].lower() for f in KB.facts.values()]
        self.assertEqual(len(texts), len(set(texts)))
        self.assertEqual(sorted({r for f in KB.facts.values() if f["data"].get("unit") == 1 for r in [f["data"].get("register")] if r is not None}),
                         list(range(512)))

    def test_bad_facts_are_refused(self):
        good = {"text": "Test.", "tags": ["test"], "c3": "no", "from": [{"src": "reddit/1vldfzg", "quote": "never written there"}]}
        before = len(KB.facts)
        for bad in (good, {**good, "from": []}, {**good, "c3": "maybe"}, {**good, "from": [{"src": "nowhere"}]}):
            self.assertEqual(KB.add([bad])[0], 0)
        self.assertEqual(len(KB.facts), before)

    @needs_originals
    def test_marking_single_texts(self):
        """--only marks a post without its comments, the plain form marks the whole thread."""
        thread, saved, done = "reddit/1l1o38z", KB.save, set(KB.done)
        whole = {i for i, x in KB.sources.items() if x["thread"] == thread}
        try:
            KB.save = lambda: None
            KB.done = set()
            self.assertEqual(KB.mark({thread}, only=True), 1)
            self.assertEqual(KB.done, {thread})
            self.assertEqual(KB.mark({thread}), len(whole))
            self.assertEqual(KB.done, whole)
        finally:
            KB.save, KB.done = saved, done

    def test_unknown_source_is_no_empty_result(self):
        with self.assertRaises(SystemExit) as e:
            gaps.main(["1uln67r"])
        self.assertIn("no such source: 1uln67r", str(e.exception))

    def test_missing_months_are_noticed(self):
        full = [{"id": f"reddit/{y}{m}{n}", "date": f"{y}-{m:02}-01"} for y in (2024, 2025) for m in range(1, 13) for n in range(9)]
        self.assertEqual(gaps.months(full, "2025-12"), [])
        thin = [s for s in full if not s["date"].startswith("2025-05")] + [{"id": "reddit/x", "date": "2026-02-01"}]
        self.assertEqual([g["month"] for g in gaps.months(thin, "2026-03")], ["2025-05", "2026-01", "2026-02", "2026-03"])

    def test_copied_threads(self):
        page = """jump to content
this post was submitted on 02 Apr 2026
cowboybikes
7

Bike is deadCowboy 3 (self.cowboybikes)

submitted 8 months ago * by someone

It does not start.

    3 commentssharesavehidereportcrosspost

all 3 comments
sorted by: best

[–]helper[S] 2 points 10 days ago*

Pull the battery.

Wait 10 s.

    permalinkembedsavereportreply

[–][deleted] 4 months ago

[removed]

[–]other 1 point 8 months ago

Same here

    permalinkembedsaveparentreportreply

    about
"""
        now = 1798066800  # 23 December 2026
        [(post, comments)] = list(paste.threads(page, now))
        self.assertEqual((post["title"], post["author"], post["selftext"], post["num_comments"]),
                         ("Bike is dead", "someone", "It does not start.", 3))
        self.assertEqual([c["body"] for c in comments], ["Pull the battery.\n\nWait 10 s.", "Same here"])
        self.assertEqual(comments[0]["created_utc"], now - 10 * 86400)
        self.assertTrue(all(c["created_utc"] >= post["created_utc"] for c in comments))

    def test_copied_search_results(self):
        page = """links from: all time

Bike is dead
3 points 15 comments submitted 9 months ago by someone to r/cowboybikes

It does not start.

I tried twice.
more
Any tipsCowboy 4 ST
1 point 1 comment submitted 2 years ago by other to r/cowboybikes

https://www.reddit.com/gallery/1abcde
π jump to content
something else"""
        posts = list(paste.results(page, 1798066800))
        self.assertEqual([(p["title"], p["author"], p["num_comments"], p["selftext"]) for p in posts],
                         [("Bike is dead", "someone", 15, "It does not start.\n\nI tried twice."),
                          ("Any tips", "other", 1, "https://www.reddit.com/gallery/1abcde")])

    @needs_originals
    def test_missing_details_are_noticed(self):
        """A size that stands only in a post shows up as a gap; once a fact holds it, the gap is gone."""
        source, sizes = "reddit/147psk5/jnx0s7x", {"84mm", "125.5mm"}
        open_ones = lambda: {g["detail"] for g in gaps.gaps(KB) if g["source"] == source}  # noqa: E731
        self.assertFalse(open_ones() & sizes)
        saved = KB.facts
        try:
            KB.facts = {i: f for i, f in saved.items() if not any(e["src"].startswith("reddit/147psk5") for e in f["from"])
                        and not re.search(r"84 mm|125\.5", f["text"])}
            self.assertTrue(open_ones() & sizes)
        finally:
            KB.facts = saved


# Questions in other words than the facts, half of them German, and what the answer contains.
QUESTIONS = [
    ('my bike shuts down whenever I hit a pothole', 'bumps usually has a worn battery conn|connector is a known weak|guards it against losses of power on bumps'),
    ('Akku fällt bei Schlaglöchern aus', 'bumps usually has a worn battery conn|connector is a known weak'),
    ('Netzteil Lampe springt sofort wieder auf grün', 'red to green after 5'),
    ('power brick light goes to finished right away and nothing is loaded', 'red to green after 5'),
    ('left it in the garage for two years and now it is totally dead', 'deep discharged|two years was'),
    ('Was kostet ein neuer Akku?', '500 € for a new C3'),
    ('Zahnräder im Motor kaputt, Ersatz', 'G310.250.DC'),
    ('where do I solder a hand accelerator', 'Hall throttle can replace'),
    ('which ball bearings are in the back hub', '61901 2RS, also'),
    ('Ladegerät komplett tot', 'Cowboy chargers fail completely'),
    ('replace the socket of the battery myself', 'can be replaced through the adapter'),
    ('Wie öffne ich den Freilauf ohne Spezialwerkzeug', 'Vice Whip|HCW-17'),
    ('bike feels sluggish some days', 'few pedal strokes'),
    ('im Winter keine Unterstützung', '12 °C or colder'),
    ('Riemen wie lange haltbar', '8,000–10,000 km'),
    ('is it allowed to ride faster than 25', 'not legal on public roads'),
    ('app says motor cable, no help from the motor', 'motor cable" error and there is no'),
    ('rear lamp never goes off', 'rear light of a C3 stayed on|rear light in a C3 battery can stay on|rear light that no longer goes out'),
    ('who makes the engine', 'Bafang G310|C2 and C3 have Bafang'),
    ('how do I make settings permanent', '0x7FFF and then 0'),
    ('Rahmen gebrochen, gibt es einen Rückruf', 'recalled the C4 ST|broke while riding'),
    ('bike shoots off by itself when I touch the pedals', 'speeds up by itself while you barely pedal|full power'),
    ('Kabel hat sich um die Achse gewickelt', 'wound around the axle'),
    ('Sattelstütze Schraube abgerissen, wie bekomme ich sie raus', 'left-hand drill'),
    ('Can I run a chain instead of the belt', 'single-speed chain drive'),
    ('Zahnriemen auf Gates umbauen', 'Gates CDX'),
    ('App zeigt dauernd 500 Watt', 'constant 500 W'),
    ('neues Lager eingebaut und jetzt spinnt der Drehmomentsensor', 'magnetic field|clean and grease the old bearing|between 0.4 and 0.7 V'),
    ('someone took my bike, can I locate it', 'last known location'),
    ('speichen reißen aus der felge', 'rim cracked'),
    ('does the rear wheel of another model fit the Cruiser', 'Cowboy Core fits'),
    ('lohnt es sich die Radmuttern fester anzuziehen', 'Overtightening the axle nuts'),
    ('Welche Artikelnummer hat der Riemen vom C3', 'A2-4310-03'),
    ('how tight do the crank arms go', '45 Nm'),
    ('which chip box drives the motor in my bike', 'BAC350'),
    ('Fahrrad einschalten wenn das Handy leer ist', '[Mm]anual [Uu]nlock|battery key'),
    ('Wie viel Luft muss in die Reifen', r'\bbar\b'),
    ('Mutter am Hinterrad im Baumarkt kaufen, welches Gewinde', 'M12'),
    ('can I still buy the part that senses my pedalling force', 'torque sensor for the C3|[Tt]orque sensor.*(discontinued|no longer)'),
    ('Bremsscheibe hinten welche Größe', '165 ?mm'),
    ('gebraucht gekauft, App verbindet nicht mit meinem Konto', 'unlink'),
    ('what does a replacement rear hub motor wheel cost', '605 €|A2-3200-01'),
    ('Drehmoment Hinterradmutter', '35 Nm'),
    ('Wie groß und schwer ist der Akku', '48 × 6'),
    ('bike reboots and locks itself in the middle of a ride, can it reopen on its own', 'Lasso'),
    ('Darf ich das Rad mit dem Hochdruckreiniger waschen', 'high-pressure'),
    ('download the GPS track of my rides', '/charts'),
    ('how cold may it be for the assistance to work', '−10 °C|12 °C'),
]


# Threads whose titles are always measured, so that the result stays comparable while the collection grows.
FIXED = """
15nniu8 18f5jl9 1d13etp 1r5s8ma 1rhrsy3 1tz9p4d 1u0v41e 1u88eyv 1uauzrq 1ubnmdg 1uhrdrk 1uln67r 1uuc00r
1uud93x 1uwo5l0 1v4eovh 1v6l5wk 1vg7fj9 1vhzbko 1vjapgs 1vldfzg 1vlh56p 1vm7p4a 1vmidsz 1vp272z 1vpzbc1
1vu9oux 1vwg37i 1vwv86f 1vzchzs 1vzpfji 1w64reg 1w6yr4j 1w9m8o7 1wegz4y 1wg708r 1wjnt1x 1wjqobv 1wogrpz
1wvrwnp 1wwhfrh 1wxjgnf 1x0t4w5
""".split()


class Page(unittest.TestCase):
    """The search page and its small server."""
    @classmethod
    def setUpClass(cls):
        cls.server = web.server(KB, 0)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path, host="127.0.0.1"):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=60)
        self.addCleanup(c.close)
        c.request("GET", path, headers={"Host": host})
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_same_answers_as_the_agents_get(self):
        for q in ("Akku lädt nicht", "register 279"):
            code, body = self.get("/api/search?" + urllib.parse.urlencode({"q": q}))
            self.assertEqual(code, 200)
            want = [f["id"] for f in KB.search(q, limit=40, c3_only=True)["facts"] if "via" not in f]
            self.assertEqual([f["id"] for f in json.loads(body)["facts"]], want)

    def test_tags_narrow_down(self):
        for path in ("/api/search?tag=belt&tag=noise", "/api/search?q=squeak&tag=belt&tag=noise&fast=1"):
            facts = json.loads(self.get(path)[1])["facts"]
            self.assertTrue(facts)
            self.assertTrue(all({"belt", "noise"} <= set(f["tags"]) and f["c3"] != "no" for f in facts))
        self.assertTrue(any(f["c3"] == "no" for f in json.loads(self.get("/api/search?tag=belt&all=1")[1])["facts"]))

    def test_one_fact_with_evidence(self):
        i = next(iter(KB.facts))
        f = json.loads(self.get("/api/fact?id=" + i)[1])
        self.assertEqual(f["fact"], KB.facts[i]["text"])
        self.assertTrue(all(e["title"] and e["url"] for e in f["evidence"]))
        self.assertEqual(self.get("/api/fact?id=nothing")[0], 404)

    def test_only_for_this_computer(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.get("/", "evil.example")[0], 403)
        self.assertEqual(self.get("/../data/facts.jsonl")[0], 404)

    def test_page_knows_all_words_of_the_data(self):
        page = self.get("/")[1]
        for w in (*store.RELS, *store.C3, *store.KINDS):
            self.assertRegex(page, rf"\b{w}:")
        parts = json.loads(re.search(r"PARTS=(\[.*?\])", page)[1])
        self.assertLessEqual(set(parts), set(KB.tags()))


class PublicPage(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            site.build(Path(tmp))
            data, page = json.loads((Path(tmp) / "data.json").read_text()), (Path(tmp) / "index.html").read_text()
        self.assertEqual({f[0]: f[1] for f in data["facts"]}, {i: f["text"] for i, f in KB.facts.items()})
        self.assertNotIn("{{", page)
        for title, url, kind, _ in data["sources"]:
            self.assertTrue(title and url.startswith("https://") and kind in store.KINDS, (title, url))
        for f in data["facts"][::50]:
            self.assertEqual([data["sources"][s][1] for s, _ in f[4]], [KB.sources[e["src"]]["url"] for e in KB.facts[f[0]]["from"]])


class Search(unittest.TestCase):
    def test_questions(self):
        """The right fact is among the 20 shown for nearly every question. Misses are printed, not hidden."""
        KB.prepare([q for q, _ in QUESTIONS])
        missed = [q for q, part in QUESTIONS
                  if not any(re.search(part, f["fact"]) for f in KB.search(q, passages=0)["facts"])]
        print(f"\nfound {len(QUESTIONS) - len(missed)} of {len(QUESTIONS)}; missed: {missed}")
        # the original texts also help to find facts: measured 43 without them and without the second model
        self.assertGreaterEqual(len(QUESTIONS) - len(missed), 45 if (ROOT / "raw" / "reddit").exists() else 42)

    def titles_found(self, part=slice(None)):
        """Which titles of Reddit threads lead to a fact from their thread. The threads with 2 or more facts, or a part of them."""
        threads = {}
        for i, f in KB.facts.items():
            for e in f["from"]:
                if e["src"].startswith("reddit/"):
                    threads.setdefault("/".join(e["src"].split("/")[:2]), set()).add(i)
        fit = sorted(t for t, ids in threads.items() if t in KB.sources and len(ids) > 1
                     and len((KB.sources[t]["title"] or "").split()) > 3)
        chosen = fit[part] if isinstance(part, slice) else [t for t in part if t in fit]
        KB.prepare([KB.sources[t]["title"] for t in chosen])
        return {t: bool(threads[t] & set(KB.ranked(KB.sources[t]["title"])[:20])) for t in chosen}

    @needs_originals
    def test_other_peoples_questions(self):
        """Titles that others wrote lead to the right facts. Always the same threads, so that the result stays comparable."""
        found = self.titles_found([f"reddit/{t}" for t in FIXED])
        self.assertEqual(len(found), len(FIXED))
        print(f"\nfound {sum(found.values())} of {len(found)} fixed thread titles")
        self.assertGreaterEqual(sum(found.values()) / len(found), 0.8)

    # The share of all threads is only printed: the more facts there are, the more often a right answer from another
    # thread takes the place, and that counts as a miss here. In quarters, so that they can run side by side.
    def share(self, n):
        found = self.titles_found(slice(n, None, 4))
        print(f"\nall threads, quarter {n + 1}: found {sum(found.values())} of {len(found)}")
        self.assertTrue(found)

    def test_all_threads_1(self):
        self.share(0)

    def test_all_threads_2(self):
        self.share(1)

    def test_all_threads_3(self):
        self.share(2)

    def test_all_threads_4(self):
        self.share(3)

    def test_ways_of_asking(self):
        self.assertLessEqual(set(KB.asks), set(KB.facts))
        self.assertEqual(KB.ranked("Rad an Freunde verleihen")[0], "f4554b28e")
        self.assertTrue(KB.search("select a new belt")["facts"])

    def test_second_look(self):
        """The second model only changes the order, moves the fitting fact up, and is left out for numbers or if it is missing."""
        q = "Wie viel Luft gehört in die Reifen?"
        first = KB.ranked(q)
        facts = sorted(first[:12]) + [i for i in first if i not in first[:12]]            # the best ones out of order
        self.assertEqual(KB.sharpen("61901", facts), facts)
        with unittest.mock.patch.object(store.rerank, "available", lambda: False):
            self.assertEqual(KB.sharpen(q, facts), facts)
        if not store.rerank.available():
            self.skipTest("the second model is not in models/")
        new = KB.sharpen(q, facts, 12)
        self.assertEqual((sorted(new[:12]), new[12:]), (sorted(facts[:12]), facts[12:]))
        self.assertRegex(KB.facts[new[0]]["text"], r"\d bar")

    def test_searching_while_an_index_is_built(self):
        """Unsaved changes of a build neither lock the index for others nor show up in it."""
        before = KB.ranked("Rad an Freunde verleihen")
        self.assertIn("f4554b28e", before[:5])
        with KB.editable("asks") as e:
            e.upsert([("new#0", {"text": "Rad an Freunde verleihen"})])
            other = store.KB()
            self.assertEqual(other.ranked("Rad an Freunde verleihen"), before)
            self.assertNotIn("new#0", [h["id"] for h in other.engine("asks").search("Rad an Freunde verleihen", 5)])

    def test_numbers(self):
        for number in ("STC-9128LC-C", "61901", "G310.250.DC"):
            self.assertIn(number, KB.search(number, limit=2, passages=0)["facts"][0]["fact"])

    @needs_originals
    def test_original_posts_are_found(self):
        hits = [p["source"] for p in KB.search("charger opened, no 5 volt on the logic part")["passages"]]
        self.assertIn("reddit/1w9zplr", hits)

    def test_tags_and_links(self):
        hits = KB.search("contact problem", ["akku", "stecker"])["facts"]
        self.assertTrue(hits and all({"battery", "connector"} <= set(f["tags"]) for f in hits if "via" not in f))
        weak = next(i for i, f in KB.facts.items() if f["text"].startswith("The battery connector is a known weak spot"))
        found = KB.fact(weak)
        self.assertIn("fixes", {x["relation"] for x in found["links"]})
        self.assertTrue(found["close_in_meaning"])


if __name__ == "__main__":
    unittest.main()
