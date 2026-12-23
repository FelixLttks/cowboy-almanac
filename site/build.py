#!/usr/bin/env python3
"""Build the public search page: python3 site/build.py [FOLDER], default _site. Needs nothing but Python.

GitHub Actions runs this on every push to main (.github/workflows/pages.yml).
"""
import html
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
C3 = ("confirmed", "likely", "unverified", "no")


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def pack():
    """Everything the page needs, with numbers instead of repeated names so that it loads fast."""
    facts = [json.loads(x) for x in (DATA / "facts.jsonl").read_text(encoding="utf-8").splitlines()]
    asks, reddit = read("asks.json"), read("reddit.json")
    known = {s["id"]: [s["title"], s["url"], s["kind"], s.get("date")] for s in read("sources.json")}
    for i, (title, date, _, *url) in reddit.items():
        _, post, *comment = i.split("/")
        link = f"https://www.reddit.com/r/cowboybikes/comments/{post}/" + (f"_/{comment[0]}/" if comment else "")
        known[i] = [title or "Thread on r/cowboybikes", url[0] if url else link, "community", date]
    cited = sorted({e["src"] for f in facts for e in f["from"]})
    tags = sorted({t for f in facts for t in f["tags"]})
    source, tag = {s: n for n, s in enumerate(cited)}, {t: n for n, t in enumerate(tags)}
    place = {f["id"]: n for n, f in enumerate(facts)}
    rows = [[f["id"], f["text"], C3.index(f["c3"]), [tag[t] for t in f["tags"]],
             [[source[e["src"]], html.unescape(e.get("quote", ""))] for e in f["from"]],
             [[r, place[d]] for r, d in f["links"]], f["data"] or 0, asks.get(f["id"], [])] for f in facts]
    names = {t: other for t, other in read("tags.json").items() if t in tag}
    numbers = {"FACTS": len(facts), "TAGS": len(tags), "THREADS": len({s.split("/")[1] for s in cited if s.startswith("reddit/")}),
               "DOCUMENTS": sum(not s.startswith("reddit/") for s in cited)}
    return {"facts": rows, "tags": tags, "names": names, "sources": [known[s] for s in cited]}, numbers


def build(out):
    data, numbers = pack()
    out.mkdir(parents=True, exist_ok=True)
    page = (HERE / "index.html").read_text(encoding="utf-8")
    for name, n in numbers.items():
        page = page.replace("{{" + name + "}}", f"{n:,}")
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for name in ("app.js", "style.css"):
        shutil.copyfile(HERE / name, out / name)
    return numbers


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "_site"))
