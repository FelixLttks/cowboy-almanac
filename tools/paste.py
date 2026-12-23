#!/usr/bin/env python3
"""Take over threads copied by hand from old.reddit.com (Ctrl+A, Ctrl+C on the page of a thread).

  paste.py FILE          show what is in the file: threads, comments, what is new
  paste.py FILE --save   add it to raw/reddit/pasted_*.jsonl; then run `kb.py build`

FILE may hold many pages one after the other. A page shows no ids: a post that is known by its title keeps its real id,
others get `pasted-` and their title. Dates of posts are exact, those of comments follow from "4 months ago".
Pages of search results count too: they hold the whole text of every post, but no comments and no exact date.
"""
import calendar
import hashlib
import json
import re
import sys
import time
from pathlib import Path

REDDIT = Path(__file__).resolve().parent.parent / "raw" / "reddit"
FLAIR = re.compile(r"(?<=\S)(Cowboy (1|2|3|4 ST|4)|Question|Delivery update|Photo|Announcement)$")
SECONDS = {"minute": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2629800, "year": 31557600}
HEAD = re.compile(r"\[[–-]\](\[deleted\]|[\w-]+)(?:\[[^\]]*\])*\s+(?:(?:-?[\d.,k]+ points?|\[score hidden\]) )?(.+? ago)\*?\s*(?:\(.*\))?\s*$")


def plain(text):
    return re.sub(r"\W+", "", text.lower())


def when(age, now, earliest):
    m = re.match(r"(\d+|an?) (\w+?)s? ago", age)
    n = int(m[1]) if m and m[1].isdigit() else 1
    return int(max(earliest, now - n * SECONDS.get(m[2], 0))) if m else earliest


def body(lines):
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def threads(text, now):
    """Every thread in the text as (post, comments)."""
    lines = [x.strip() for x in text.splitlines()]
    starts = [i for i, x in enumerate(lines) if x.startswith("this post was submitted on ")] + [len(lines)]
    for a, b in zip(starts, starts[1:]):
        page = lines[a:b]
        day = calendar.timegm(time.strptime(page[0].split(" on ")[1], "%d %b %Y")) + 43200
        at = next(i for i, x in enumerate(page) if re.match(r"submitted .+ ago", x))
        title = re.sub(r" \([^()\s]+\)$", "", next(x for x in reversed(page[:at]) if x))
        bar = next(i for i, x in enumerate(page) if re.search(r"comments?\s*share", x))
        first = next((i for i, x in enumerate(page) if HEAD.match(x)), len(page))
        # with a picture or a link the text of the post stands below the bar
        listed = next((i for i, x in enumerate(page) if re.match(r"(all \d+ comments|no comments)", x)), first)
        who = re.search(r" by (\S+)", page[at])
        said = re.match(r"(\d+) comment", page[bar])
        post = {"title": FLAIR.sub("", title), "author": who[1] if who else "[deleted]", "created_utc": day,
                "num_comments": int(said[1]) if said else 0, "selftext": body(page[at + 1:bar] + page[bar + 1:listed])}
        comments, i = [], first
        while i < len(page):
            head = HEAD.match(page[i])
            i += 1
            if not head:
                continue
            j = i
            while j < len(page) and not page[j].startswith("permalinkembed") and not HEAD.match(page[j]):
                j += 1
            said = body(page[i:j])
            if said and said not in ("[removed]", "[deleted]"):
                comments.append({"author": head[1], "created_utc": when(head[2], now, day), "body": said})
            i = j
        yield post, comments


def results(text, now):
    """Every post on a page of search results."""
    lines = [x.strip() for x in text.splitlines()]
    found = [(i, m) for i, x in enumerate(lines)
             if (m := re.match(r"[\d.,k-]+ points?\s*([\d,]+)? ?comments?\s*submitted (.+? ago)\*? by (\S+) to r/cowboybikes", x))]
    for (i, m), (after, _) in zip(found, found[1:] + [(len(lines), None)]):
        title_at = lambda k: next((n for n in range(k - 1, -1, -1) if lines[n]), 0)  # noqa: E731
        stop = title_at(after) if after < len(lines) else after
        page_end = next((n for n in range(i, stop) if re.match(r"(π )?jump to content|this post was submitted|view more:|about$", lines[n])), stop)
        said = [x for x in lines[i + 1:page_end] if x != "more" and not re.fullmatch(r"https://[iv]\.redd\.it/\S+|\d+:\d\d", x)]
        yield {"title": FLAIR.sub("", lines[title_at(i)]), "author": m[3], "created_utc": when(m[2], now, 0),
               "num_comments": int((m[1] or "0").replace(",", "")), "selftext": body(said), "about": True}


def stored(kind, name="*"):
    return [json.loads(x) for p in sorted(REDDIT.glob(f"{name}_{kind}.jsonl")) for x in p.read_text(encoding="utf-8").splitlines()]


def main(file, save):
    now = Path(file).stat().st_mtime
    posts, said = {}, {}
    for p in stored("submission"):
        posts.setdefault(p["id"], p)
    for c in stored("comment"):
        said.setdefault(c["link_id"].split("_", 1)[-1], set()).add(plain(c["body"]))
    own = {p: stored(p, "pasted") for p in ("submission", "comment")}
    origin = {"pasted_by_owner": time.strftime("%F", time.localtime(now)), "via": "old.reddit.com page"}
    text = Path(file).read_text(encoding="utf-8")
    for post, comments in [*threads(text, now), *((p, []) for p in results(text, now))]:
        rough = {"date": "about"} if post.pop("about", False) else {}
        known = [p for p in posts.values() if plain(p["title"]) == plain(post["title"])
                 and (abs(float(p["created_utc"]) - post["created_utc"]) < (15 if not rough else 40) * 86400 or p.get("author") == post["author"])]
        old = known[0] if known else None
        # the link to a post's own pictures gives its id away
        gallery = re.search(r"reddit\.com/gallery/(\w+)\s*$", post["selftext"])
        i = old["id"] if old else gallery[1] if gallery else "pasted-" + re.sub(r"\W+", "-", post["title"].lower()).strip("-")[:45].strip("-")
        if not old:
            assert i not in posts, f"two different posts would be {i}"
            new = {"id": i, **post, "_meta": {**origin, **rough, **({"no_id": True} if i.startswith("pasted-") else {})}}
            posts[i] = new
            own["submission"].append(new)
        elif len(post["selftext"]) > len(old.get("selftext") or "") and old.get("_meta", {}).get("pasted_by_owner"):
            for p in own["submission"]:
                if p["id"] == i:
                    p.update(post, _meta={**origin, **rough, **({"no_id": True} if i.startswith("pasted-") else {})})
        fresh = [c for c in comments if plain(c["body"]) not in said.get(i, set())]
        for c in fresh:
            said.setdefault(i, set()).add(plain(c["body"]))
            key = hashlib.sha1(f"{i} {c['author']} {c['body']}".encode()).hexdigest()[:10]
            own["comment"].append({"id": "p" + key, "link_id": "t3_" + i, **c, "_meta": {**origin, "date": "about"}})
        print(f"{'known' if old else 'new  '} {i}: {len(fresh)} new of {len(comments)} comments, {post['num_comments']} announced")
    if save:
        REDDIT.mkdir(parents=True, exist_ok=True)
        for kind, rows in own.items():
            (REDDIT / f"pasted_{kind}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], "--save" in sys.argv)
