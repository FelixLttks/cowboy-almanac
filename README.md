# Cowboy Almanac

5,360 facts about Cowboy e-bikes: repairs, part numbers, torque values, faults, firmware, Modbus registers. Each fact is one short statement with tags and a link to where it comes from.

**Search it in your browser: https://felixlttks.github.io/cowboy-almanac/**

The Cowboy 3 is covered best. The C1, C2, C4, Cruiser and Cross are in there too.

## Install

The website matches words. The local version searches by meaning, in English or German, and works offline once it is set up. You need Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and about 3 GB of disk space.

```bash
git clone https://github.com/FelixLttks/cowboy-almanac.git
cd cowboy-almanac
uv run tools/kb.py setup
```

`setup` downloads the search model (1.1 GB) and a ready-made index. Then ask:

```bash
uv run tools/kb.py search "bike dies on bumps"
uv run tools/kb.py search "what can break" +battery +c3   # only facts with these tags
uv run tools/kb.py fact f1234567                          # quotes, links and similar facts
uv run tools/kb.py view                                   # search page in your browser
```

`uv run tools/kb.py setup --reranker` adds a second model (2.3 GB) that puts the best 40 hits in a better order. In a test with 70 everyday questions and the original posts in the index, the right fact was among the first five 40 times instead of 28. Each search then takes 3 to 4 seconds longer.

## MCP quick start

Install first. Then, from inside the folder, for Claude Code:

```bash
claude mcp add cowboy-almanac -- uv run --directory "$PWD" tools/mcp_server.py
```

Any other MCP client:

```json
{
  "mcpServers": {
    "cowboy-almanac": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/cowboy-almanac", "tools/mcp_server.py"]
    }
  }
}
```

| Tool | What it does |
|---|---|
| `search` | Finds facts by meaning, optionally narrowed by tags |
| `fact` | One fact with quotes, links and similar facts |
| `source` | A source and the facts taken from it |
| `tags` | All tags with their number of facts |
| `register` | Everything known about one Modbus register |
| `modbus_frame` | Builds the bytes to read or write a register. Sends nothing |
| `add_facts`, `mark_read`, `next_unread` | For adding facts, see [CONTRIBUTING.md](CONTRIBUTING.md) |

## Use the data

Everything is in [`data/facts.jsonl`](data/facts.jsonl), one JSON object per line:

```json
{"id": "f003e34ee", "text": "The charger also stays green when its plug is not pushed deep enough into the battery.",
 "c3": "likely", "tags": ["battery", "charger", "charging", "connector", "symptom"],
 "from": [{"src": "reddit/nlf8z0/gzkabwl", "quote": "if you don't push the charging connector deep enough into the battery, the light is green but not charging"}]}
```

- `c3` says whether it holds for the Cowboy 3: `confirmed`, `likely`, `unverified` or `no`.
- `from` names the evidence. Titles and links are in `data/sources.json` and `data/reddit.json`.
- `links` connects facts, for example `fixes`, `causes` or `contradicts`. Contradictions are kept.

## Sources

| Source | Used | Facts |
|---|---|---|
| [r/cowboybikes](https://www.reddit.com/r/cowboybikes/) on Reddit, 2019 to 2026 | 2,217 threads | 3,482 |
| [ASI BAC parameter dictionary](https://support.acceleratedsystems.com/BAC6/reference/parameter_dictionary/) | 1 page | 513 |
| [Cowboy Help Center](https://help.cowboy.com) | 117 articles | 369 |
| [Cowboy shop](https://cowboy.com) | 305 pages | 316 |
| [Cowboy C3 Service Wiki](https://cowboyrepairwiki.notion.site/Cowboy-3-Service-Wiki-e3ae078de46a82169355812f07ef186e) | 11 pages | 180 |
| Cowboy manuals, PDF tutorials, declarations of conformity and recall notice | 25 files | 145 |
| [cowboy.tools](https://cowboy.tools) | 63 pages | 65 |
| [Cowboy Bike Service Copenhagen](https://www.cowboybikeservice.dk) | 42 pages | 52 |
| Cowboy tutorial slides on Google Slides | 18 decks | 42 |
| [Cowboy Bike Components & Accessories](https://docs.google.com/spreadsheets/d/1utZIlmQoFHlSdFcziecjjaWt5Zo03uvdl2JsaD_JFRI/), a table kept by owners | 1 sheet | 40 |
| [ASI BAC500 manual](https://www.ebikes.ca/downloads/BAC500_Controller_Manual_Rev%201.0.pdf) | 1 file | 38 |
| [Unofficial firmware changelog](https://hackmd.io/Vu2kBZ77TbSQHqlGPrkF8g) | 1 page | 7 |
| [Levy Fleets](https://fleets.levyelectric.com) on ASI controllers | 2 pages | 7 |

Open-source projects and apps for Cowboy bikes:
[Cowboy Untamed](https://github.com/Imaginous/Cowboy_Untamed),
[Bronco Unleashed](https://github.com/runerune/BroncoUnleashed),
[cowboy-bike-remote-ble](https://github.com/jtwaleson/cowboy-bike-remote-ble),
[Lasso](https://github.com/mcosti/lasso),
[cowboy-ha](https://github.com/elsbrock/cowboy-ha),
[com.gruijter.cowboybike](https://github.com/gruijter/com.gruijter.cowboybike),
[mycowboy.fun](https://mycowboy.fun),
[cowboy-dashboard](https://github.com/badsmoke/cowboy-dashboard),
[cowboyunleashed](https://github.com/mmmago/cowboyunleashed),
[cowboyheatmap](https://github.com/mmmago/cowboyheatmap),
[cowboy-bike-api-client](https://github.com/solec0der/cowboy-bike-api-client),
[cowboy-rs](https://github.com/toksdotdev/cowboy-rs),
[decibici](https://github.com/Michal-Szczepaniak/decibici),
[gladys-cowboy-electric-bikes](https://github.com/gboulvin/gladys-cowboy-electric-bikes),
[mycowboy](https://github.com/pvdabeel/mycowboy),
[cowboy-backup](https://github.com/jimwebeu/cowboy-backup),
[Node-RED-Cowboybike-Strava-sync](https://github.com/MauroDruwel/Node-RED-Cowboybike-Strava-sync),
[cowboybike-strava-sync](https://github.com/sam-dumont/cowboybike-strava-sync),
[node-cowboybike](https://github.com/StefanIndustries/node-cowboybike),
[glance-cowboy](https://github.com/nichtlegacy/glance-cowboy).

One fact can have several sources. Reddit history up to 2025 comes from the [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift) dumps. Most comments from 2026 are still missing.

## How reliable is it?

Many facts are single reports from riders. The search shows who said it, how many independent sources there are and whether another fact disagrees. Open the source before you work on brakes, battery or motor, and before you write a register. Riding faster than the legal limit for e-bikes is not allowed on public roads in many countries.

## What is where

| Path | Content |
|---|---|
| `data/` | The facts, tags and sources |
| `tools/kb.py` | Search and editing, built on [txtai](https://github.com/neuml/txtai) |
| `tools/mcp_server.py` | The MCP server |
| `site/` | The public search page. GitHub Actions builds it from `data/` on every push |
| `tests/` | `uv run python -m unittest discover tests`, about 10 minutes |

## License

The code is under the [MIT license](LICENSE). Quotes belong to their authors and are kept short, with a link to the original. This project is not affiliated with Cowboy.
