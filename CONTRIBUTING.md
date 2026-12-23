# Adding facts

Found a mistake or something missing? [Open an issue](https://github.com/FelixLttks/cowboy-almanac/issues) with a link to the source. That is enough.

To add facts yourself, write one JSON object per line and run `uv run tools/kb.py add FILE.jsonl`:

```json
{"ref": "a", "text": "Cowboy's standard charger has the model number STC-9128LC-C.", "tags": ["charger", "part-number", "c3"],
 "c3": "confirmed", "from": [{"src": "reddit/1uauzrq", "quote": "Model: STC-9128LC-C"}], "links": [["about", "f1234567"]]}
```

The quote is checked against the original text, which has to be in `raw/` (see below).

- **One detail per fact.** It must make sense alone: name the part, the model and the unit.
- **Known already?** Repeat its exact text, and the new source is added as evidence.
- **`c3`** says whether it holds for the Cowboy 3. `confirmed` needs a source that saw it on one.
- **Contradictions stay**, linked with `contradicts`.
- **Links:** `causes`, `fixes`, `diagnoses`, `contradicts`, `supports`, `part_of`, `requires`, `replaces`, `about`.
- **Parts:** one fact per part number. Price, date, delivery and assembly go in `data`.
- **Variants** also carry the tag of their base model: `c4-st` implies `c4`, likewise for Cruiser and Cross.
- **`"ask": ["…"]`** (optional) holds everyday questions that this fact answers. They go to `data/asks.json` and help the search.

## Original texts

The original posts and documents belong to their authors, so they are not in this repository. To check quotes or read new threads, put them here:

- `raw/reddit/*_submission.jsonl` and `raw/reddit/*_comment.jsonl`: one Reddit object per line, as [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift) exports them. The history up to 2025 is in the two `cowboybikes` files of [this torrent](https://academictorrents.com/details/3e3f64dee22dc304cdd2546254ca1f8e8ae542b4).
- Threads copied by hand: open one on old.reddit.com, press Ctrl+A and Ctrl+C, paste it into a text file and run `uv run tools/paste.py FILE --save`. Many threads can be in one file.
- Documents: the path is the `file` of each entry in `data/sources.json`. A new document needs an entry there.
- `data/english.json` (not in Git): English versions of foreign posts, by source id.

Then run `uv run tools/kb.py build`. The search now covers the original texts too.

```bash
uv run tools/kb.py next battery        # the unread thread that fits a topic best
uv run tools/gaps.py reddit/ID         # sizes, values and part numbers of a thread that no fact holds
uv run tools/kb.py done reddit/ID      # mark the thread as read (--only: just this text)
uv run tools/gaps.py months            # months of Reddit that are missing
```

Run `gaps.py` before `done`: store each detail it lists, or leave it out on purpose.

`compiled: true` marks a source that collects other people's findings, like the service wiki. It counts as evidence, but not as an independent confirmation.

## The website

```bash
python3 site/build.py
python3 -m http.server -d _site
```
