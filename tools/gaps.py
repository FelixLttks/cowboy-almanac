#!/usr/bin/env python3
"""What is missing: technical details in the sources that no fact holds, and months whose posts were never downloaded.

  gaps.py                 how many there are, in texts marked as read and in the others
  gaps.py list [WORD]     each detail with the words around it, only from texts marked as read
  gaps.py SOURCE...       the same for these texts or whole threads, read or not
  gaps.py months          months of r/cowboybikes with far fewer posts or comments than usual

Run it for a thread before `kb.py done`: every line is either worth a fact or left out on purpose.
A detail counts as held if a fact of the same thread has it, or a fact from elsewhere that shares a word around it.
"""
import collections
import json
import re
import statistics
import sys
import time

import kb

WORD = re.compile(
    r"batter|akku|charg|ladeger|motor|torque|sensor|controller|connector|stecker|kontakt|spacer|brake|brems|"
    r"\bpads?\b|disc|rotor|caliper|lever|bleed|belt|riemen|sprocket|crank|kurbel|pedal|bottom bracket|tretlager|"
    r"headset|bearing|lager|fork|gabel|frame|rahmen|saddle|sattel|seat ?(post|clamp|tube)|handlebar|lenker|"
    r"stem\b|grip|rim\b|felge|spoke|speiche|wheel|hub\b|axle|achse|tyre|tire|reifen|tube|schlauch|puncture|"
    r"mudguard|fender|rack|kickstand|light|licht|cable|kabel|wire|screw|bolt|schraube|nut\b|allen|torx|wrench|"
    r"\bnm\b|loctite|grease|fett|lubri|silicon|wd-?40|firmware|bluetooth|\bble\b|modbus|register|\bapp\b|"
    r"back ?office|untamed|unleashed|bronco|hacs|api\b|gps|sim\b|find my|airtag|alarm|theft|lock|unlock|"
    r"adaptive|field weak|autostart|crash detect|water|rain|rust|corros|noise|creak|click|squeak|grind|error|"
    r"fault|\bcode\b|reset|pcb|bms|cell|solder|fuse|volt|amp|watt|\bwh\b|range|weight|warranty|garantie|insur|"
    r"recall|part number|manual|video|youtu|aliexpress|amazon|shimano|tektro|magura|sunrace|gates|schwalbe|"
    r"continental|panaracer|ergon|brooks|quad ?lock|spare|repair|reparat|workshop|bike shop|mechanic|colou?r|"
    r"paint|sticker|adapter|trailer|child|dimension|torque|gear|ratio|teeth|cadence|speed limit|km/?h|mph|"
    r"serial|qr", re.I)
UNIT = (r"mm|cm|nm|newton ?met(?:er|re)s?|volts?|v|ma|amps?|ah|mah|wh|watts?|w|kg|hz|khz|bar|psi|ohms?|kohm|°c|baud|"
        r"teeth|tooth|t|inch(?:es)?|zoll|zähne")
CANON = {"volt": "v", "volts": "v", "amp": "a", "amps": "a", "watt": "w", "watts": "w",
         "teeth": "t", "tooth": "t", "zähne": "t", "inches": "inch", "zoll": "inch"}
NUMU = re.compile(rf"(?<![\w.,/=-])(\d+(?:[.,]\d+)?)[ ,-]{{0,2}}({UNIT})(?![\w])", re.I)
AMP = re.compile(r"(?<![\w.,/=-])(\d+(?:[.,]\d+)?) ?A(?![\w'])")
DIM = re.compile(r"(?<![\w./=-])(\d+(?:[.,]\d+)?) ?[x×*] ?(\d+(?:[.,]\d+)?)(?: ?[x×*] ?(\d+(?:[.,]\d+)?))?(?![\w])")
THREAD = re.compile(r"(?<![\w/=-])(M\d{1,2}(?:[.,]\d)?(?: ?[x×*] ?\d+(?:[.,]\d+)?)?|T\d{1,2}|PH\d)(?![\w])")
PARTNO = re.compile(r"(?<![\w/=.@-])(?=[A-Za-z0-9.-]*\d)(?=[A-Za-z0-9.-]*[A-Z])[A-Z0-9][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*(?![\w/])")     # upper case, with a digit
SKIP = re.compile(r"^(C[1-5]|V[1-6]|CB\d|S[1-6]|X3|4ST|C4ST|ST4|[A-Z]\d|I\d+|iOS.*|COVID.*|\d{4}s|.{1,3}|"
                  r"\d+(KM|KMH|K|M|H|EUR|USD|AM|PM|th|nd|st|rd|Km|X|D|C|E|S))$", re.I)       # models, speeds, dates


def plain(x):
    x = x.replace(",", ".")
    return x.rstrip("0").rstrip(".") if "." in x else x


def tokens(t):
    """Details in one spelling, with the place where each stands first."""
    t, out = re.sub(r"https?://\S+", "", t), {}
    for m in NUMU.finditer(t):
        unit = m[2].lower()
        out.setdefault(plain(m[1]) + ("nm" if unit.startswith("newton") else CANON.get(unit, unit)), m.start())
    for m in AMP.finditer(t):
        out.setdefault(plain(m[1]) + "a", m.start())
    for m in DIM.finditer(t):
        out.setdefault("x".join(plain(g) for g in m.groups() if g), m.start())
    for m in THREAD.finditer(t):
        out.setdefault(re.sub(r"[ ×*]", "x", m[1].replace(" ", "")).lower().replace(",", "."), m.start())
    for m in PARTNO.finditer(t):
        w = m[0].strip(".-")
        if 3 < len(w) < 30 and not SKIP.match(w) and not NUMU.fullmatch(w):
            out.setdefault(re.sub(r"[-.]", "", w.lower()), m.start())
    return out


def words(t):
    return {m[0].lower()[:5] for m in WORD.finditer(t)}


def gaps(K):
    have, cited = collections.defaultdict(set), collections.defaultdict(set)
    for f in K.facts.values():
        full = f["text"] + " " + json.dumps(f.get("data", {})) + " "
        near = words(full + " ".join(f["tags"]))
        for k in tokens(full):
            have[k] |= near
        for e in f["from"]:
            cited["/".join(e["src"].split("/")[:2])] |= set(tokens(full + " " + e.get("quote", "")))
    for i, s in K.sources.items():
        text = kb.squash(s["text"])
        for k, at in tokens(text).items():
            around = text[max(0, at - 90):at + 90]
            near = words(around)
            if k not in cited["/".join(i.split("/")[:2])] and not (k in have and (have[k] & near or not near)):
                yield {"source": i, "detail": k, "around": around, "read": i in K.done}


def months(sources, until, back=12):
    """Months that are thin against the usual one: what was never downloaded cannot be missed in any other way."""
    count = {}
    for s in sources:
        if s["id"].startswith("reddit/"):
            count.setdefault(s["date"][:7], [0, 0])[s["id"].count("/") - 1] += 1
    first, out = min(count, default=until), []
    y, m = map(int, first.split("-"))
    seen = []
    while (now := f"{y}-{m:02}") <= until:
        posts, comments = count.get(now, (0, 0))
        usual = [statistics.median(x) for x in zip(*seen[-back:])] if len(seen) >= back else (0, 0)
        thin = posts < usual[0] / 3 or comments < usual[1] / 3
        if thin:
            out.append({"month": now, "posts": posts, "comments": comments, "usual": usual})
        else:
            seen.append((posts, comments))          # a thin month does not lower what counts as usual
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def main(args):
    if args == ["months"]:
        for g in months(kb.KB().sources.values(), time.strftime("%Y-%m")):
            print(f"{g['month']}  {g['posts']:4} posts, usually {g['usual'][0]:.0f}; {g['comments']:5} comments, usually {g['usual'][1]:.0f}")
        return
    db = kb.KB()
    unknown = [a for a in args if args[0] != "list" and not any(i == a or i.startswith(a + "/") for i in db.sources)]
    if unknown:
        sys.exit("no such source: " + " ".join(unknown) + "  (posts are written reddit/ID)")
    found = list(gaps(db))
    if not args:
        for (read, reddit), n in sorted(collections.Counter((g["read"], g["source"].startswith("reddit/")) for g in found).items()):
            print(f"{n:6} details in {'posts' if reddit else 'documents'} {'marked as read' if read else 'not read yet'}")
        return
    if args[0] == "list":
        found = [g for g in found if g["read"] and " ".join(args[1:]).lower() in g["around"].lower()]
    else:
        found = [g for g in found if any(g["source"] == a or g["source"].startswith(a + "/") for a in args)]
    for g in found:
        print(g["source"], "|", g["detail"], "|", g["around"])
    print(len(found), "details without a fact")


if __name__ == "__main__":
    main(sys.argv[1:])
