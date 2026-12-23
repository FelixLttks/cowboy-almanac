"use strict";
{
const GROUPS = {
  "Models": ["c1", "c2", "c3", "c4", "c4-st", "cruiser", "cruiser-st", "cross", "cross-st"],
  "Drive": ["motor", "motor-controller", "torque-sensor", "belt", "sprocket", "freewheel", "crank", "bottom-bracket", "pedals", "gates-cdx", "gears"],
  "Battery": ["battery", "charger", "charging", "bms", "connector", "range", "cells", "backup-battery", "deep-discharge", "voltage"],
  "Brakes and wheels": ["brakes", "brake-pads", "brake-lever", "bleeding", "rear-wheel", "front-wheel", "tyres", "inner-tube", "spokes", "rim", "axle"],
  "Frame and cockpit": ["frame", "fork", "headset", "handlebar", "saddle", "seat-post", "seat-clamp", "lights", "bearing", "paint"],
  "Faults": ["diagnosis", "fault", "fault-code", "noise", "no-assist", "power-loss", "weak-spot", "damage", "water", "cold", "bumps", "wear"],
  "Repair": ["repair", "procedure", "spare-part", "part-number", "price", "screws", "torque-spec", "dimensions", "tool", "compatibility", "maintenance", "video", "workaround"],
  "App and electronics": ["app", "firmware", "bluetooth", "pairing", "gps", "cloud", "api", "modbus", "register", "main-board", "adaptive-power", "speed-limit", "untamed", "home-assistant"],
  "Accessories": ["accessories", "mudguard", "rack", "kickstand", "child-seat", "trailer", "phone-mount", "airtag", "3d-print"],
  "Owning one": ["warranty", "support", "delivery", "recall", "theft", "lock", "insurance", "legal", "used", "shop", "history"],
};
const SPECIAL = {api: "API", bms: "BMS", gps: "GPS", usa: "USA", uk: "UK", led: "LED", leds: "LEDs", ios: "iOS", sim: "SIM", uuid: "UUID",
  "c4-st": "C4 ST", "cruiser-st": "Cruiser ST", "cross-st": "Cross ST", "gates-cdx": "Gates CDX", airtag: "AirTag", "3d-print": "3D print", esp32: "ESP32"};
const FITS = [["Confirmed for the C3", "yes"], ["Probably fits the C3", ""], ["Not sure for the C3", ""], ["Other model, not the C3", ""]];
const KIND = {measurement: "Measured", official: "From Cowboy", vendor: "From a shop or maker", code: "From software", community: "From riders"};
const LINK = {causes: ["Causes", "Caused by"], fixes: ["Fixes", "Fixed by"], diagnoses: ["Helps to diagnose", "Diagnosed by"], contradicts: ["Others disagree", "Others disagree"],
  supports: ["Supports", "Supported by"], part_of: ["Part of", "Includes"], requires: ["Needs", "Needed for"], replaces: ["Replaces", "Replaced by"], about: ["See also", "See also"]};
// words of a question that say nothing about the answer
const STOP = new Set(("a an the is are was be do does did can could i my me you your it its of to in on at for with and or how what which when why where who will has have if " +
  "der die das ein eine einen ist sind mein meine ich wie was wo wann warum welche welcher welches und oder mit bei für von zu im am auf den dem es nicht kann man").split(" "));
const PAGE = 10, $ = i => document.getElementById(i);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const label = t => SPECIAL[t] || (/^c\d$/.test(t) ? t.toUpperCase() : (t[0].toUpperCase() + t.slice(1)).replace(/-/g, " "));
const plain = w => w.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

let facts, sources, engine, back = new Map(), state, typing;

// ---------- the address holds the search, so that every result can be shared ----------
const read = () => { const p = new URLSearchParams(location.search); return {q: p.get("q") || "", tags: p.getAll("tag"), c3: p.has("c3"), id: p.get("id") || ""}; };
function go(change, keep) {
  state = {...state, id: "", ...change};
  const p = new URLSearchParams();
  if (state.q) p.set("q", state.q);
  for (const t of state.tags) p.append("tag", t);
  if (state.c3) p.set("c3", "1");
  if (state.id) p.set("id", state.id);
  const url = p.size ? "?" + p : location.pathname;
  if (keep) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
  show();
  const top = document.querySelector(".search").previousElementSibling.getBoundingClientRect().bottom + scrollY;
  if (!keep && scrollY > top) scrollTo(0, top);
}

// ---------- search ----------
function prepare(d) {
  sources = d.sources;
  facts = d.facts.map(([id, text, c3, tags, from, links, data, asks], n) => ({n, id, text, c3, tags: tags.map(t => d.tags[t]), from, links, data, asks}));
  for (const f of facts) for (const [rel, to] of f.links) back.set(to, [...(back.get(to) || []), [rel, f.n]]);
  if (typeof MiniSearch === "undefined") return;             // the library did not load: search() then compares words itself
  engine = new MiniSearch({
    idField: "n", fields: ["text", "tags", "names", "asks", "quotes", "data"],
    extractField: (f, k) => k === "n" ? f.n : k === "tags" ? f.tags.join(" ") : k === "names" ? f.tags.flatMap(t => d.names[t] || []).join(" ")
      : k === "asks" ? f.asks.join(" ") : k === "quotes" ? f.from.map(e => e[1]).join(" ") : k === "data" ? Object.values(f.data || {}).join(" ") : f.text,
    processTerm: w => { w = plain(w); return STOP.has(w) ? null : w.length > 4 ? w.replace(/(?:ies|es|s)$/, "") : w; },
    searchOptions: {boost: {text: 3, asks: 2, tags: 2, names: 1.5, quotes: 0.6, data: 1}, prefix: w => w.length > 2, fuzzy: w => w.length > 5 && !/\d/.test(w) ? 0.15 : false},
  });
  engine.addAll(facts);
}
function search() {
  const fits = f => state.tags.every(t => f.tags.includes(t)) && !(state.c3 && f.c3 === 3);
  if (state.id) return facts.filter(f => f.id === state.id);
  if (!state.q) return facts.filter(fits).sort((a, b) => weight(b) - weight(a));
  if (!engine) { const words = plain(state.q).split(/\s+/); return facts.filter(f => fits(f) && words.every(w => plain(f.text + " " + f.tags.join(" ")).includes(w))); }
  const all = engine.search(state.q, {filter: r => fits(facts[r.id])});
  // a fact that holds more of the words comes first
  const words = r => new Set(r.queryTerms).size;
  return all.map(r => [facts[r.id], r.score * words(r) ** 1.5]).sort((a, b) => b[1] - a[1]).map(r => r[0]);
}
// without a question: facts with much evidence first, bare lists of parts and registers last
const weight = f => f.from.length + f.links.length - 20 * (f.data && (f.data.part_number || f.data.register !== undefined || f.data.quantity) ? 1 : 0);

// ---------- drawing ----------
function show() {
  if (!facts) return;
  if ($("q").value.trim() !== state.q) $("q").value = state.q;
  $("c3").checked = state.c3;
  const start = !state.q && !state.tags.length && !state.id;
  $("index").hidden = !start;
  const found = start ? [] : search();
  $("list").replaceChildren();
  const next = () => {
    const at = $("list").children.length;
    $("list").append(...found.slice(at, at + (at ? 40 : PAGE)).map(card));
    const left = found.length - $("list").children.length;
    $("rest").hidden = left <= 0;
    $("rest").textContent = `Show ${Math.min(left, 40)} more`;
    if (at) $("list").children[at].firstChild.focus();
  };
  $("rest").hidden = true;
  $("rest").onclick = next;
  if (found.length) next();
  if (state.id && found.length) $("list").firstChild.open = true;
  const n = found.length.toLocaleString("en");
  $("say").textContent = start ? `${facts.length.toLocaleString("en")} facts, or pick a tag` : !found.length ? "Nothing found. Try fewer or other words." : found.length === 1 ? "1 fact" : `${n} facts` + (state.q ? ", best match first" : "");
  const count = {};
  for (const f of state.q ? found.slice(0, 100) : found) for (const t of f.tags) count[t] = (count[t] || 0) + 1;
  const useful = Object.entries(count).filter(([t, c]) => c > 1 && c < found.length && !state.tags.includes(t)).sort((a, b) => b[1] - a[1]).slice(0, 14);
  $("tags").replaceChildren(...(start || state.id ? (state.id ? [clear()] : []) : [...state.tags.map(t => chip(t, true)), ...useful.map(([t]) => chip(t, false)), ...(state.tags.length || state.q ? [clear()] : [])]));
}
function clear() { const b = el("button", {type: "button", className: "tag", textContent: "Back to all tags"}); b.onclick = () => go({q: "", tags: []}); return b; }
function chip(t, on) {
  const b = el("button", {type: "button", className: "tag"}, label(t) + (on ? " ×" : ""));
  b.setAttribute("aria-pressed", on);
  if (on) b.setAttribute("aria-label", `Remove ${label(t)}`);
  b.onclick = () => go({tags: on ? state.tags.filter(x => x !== t) : [...state.tags, t]});
  return b;
}
function drawIndex() {
  const count = {}, used = new Set(Object.values(GROUPS).flat());
  for (const f of facts) for (const t of f.tags) count[t] = (count[t] || 0) + 1;
  const rest = Object.keys(count).filter(t => !used.has(t)).sort((a, b) => count[b] - count[a]);
  const group = (name, tags) => el("div", {className: "group"}, el("h2", {textContent: name}),
    ...tags.filter(t => count[t]).map(t => { const b = el("button", {type: "button", className: "entry"}, label(t), el("span", {textContent: count[t].toLocaleString("en")})); b.onclick = () => go({tags: [t]}); return b; }));
  const all = el("button", {type: "button", className: "all", textContent: `Show ${rest.length} more tags`});
  all.onclick = () => { const g = group("More", rest); all.replaceWith(g); g.children[1].focus(); };
  $("index").replaceChildren(...Object.entries(GROUPS).map(([name, tags]) => group(name, tags)), all);
}
function card(f) {
  const [fits, look] = FITS[f.c3], kinds = [...new Set(f.from.map(e => sources[e[0]][2]))].map(k => KIND[k]);
  const disputed = [...f.links, ...(back.get(f.n) || [])].some(l => l[0] === "contradicts");
  const meta = el("span", {className: "meta"}, el("span", {className: look, textContent: fits}), ` · ${kinds.join(", ").replace(/, From/g, ", from")}`, ...(disputed ? [" · ", el("span", {className: "no", textContent: "Disputed"})] : []));
  const d = el("details", {}, el("summary", {}, el("b", {textContent: f.text}), meta));
  d.addEventListener("toggle", () => { if (d.open && d.children.length === 1) d.append(more(f)); });
  return d;
}
function more(f) {
  const box = el("div", {className: "more"}, el("h3", {textContent: f.from.length > 1 ? "Sources" : "Source"}));
  for (const [s, quote] of f.from) {
    const [title, url, , date] = sources[s], a = el("a", {textContent: title || url, target: "_blank", rel: "noreferrer"});
    if (/^https?:/.test(url)) a.href = url;
    box.append(el("blockquote", {}, ...(quote ? [el("p", {textContent: `“${quote}”`})] : []), el("span", {className: "meta"}, a, date ? ` · ${date.slice(0, 10)}` : "")));
  }
  if (f.data) box.append(el("h3", {textContent: "Details"}), el("p", {textContent: Object.entries(f.data).map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ")}));
  const groups = {};
  for (const [side, links] of [[0, f.links], [1, back.get(f.n) || []]]) for (const [rel, n] of links) (groups[LINK[rel][side]] ??= []).push(facts[n]);
  for (const [name, others] of Object.entries(groups)) box.append(el("h3", {textContent: name}), ...others.map(o => { const b = el("button", {type: "button", className: "go", textContent: o.text}); b.onclick = () => go({id: o.id}); return b; }));
  box.append(el("h3", {textContent: "Tags"}), el("div", {className: "wrap"}, ...f.tags.map(t => { const b = el("button", {type: "button", className: "tag", textContent: label(t)}); b.onclick = () => go({q: "", tags: [t]}); return b; })));
  const link = el("a", {textContent: "Link to this fact", href: "?id=" + f.id});
  box.append(el("p", {className: "meta"}, link));
  return box;
}

// ---------- start ----------
for (const box of document.querySelectorAll(".code")) {
  const b = el("button", {type: "button", className: "copy", textContent: "Copy"});
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(box.querySelector("code").textContent); b.textContent = "Copied"; }
    catch { getSelection().selectAllChildren(box.querySelector("code")); b.textContent = "Selected"; }
    setTimeout(() => b.textContent = "Copy", 1600);
  };
  box.append(b);
}
$("q").oninput = () => { clearTimeout(typing); typing = setTimeout(() => go({q: $("q").value.trim()}, !!state.q), 120); };
$("q").onkeydown = e => { if (e.key === "Enter") $("q").blur(); };
$("c3").onchange = () => go({c3: $("c3").checked});
addEventListener("keydown", e => { if (e.key === "/" && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) { e.preventDefault(); $("q").focus(); } });
addEventListener("popstate", () => { state = read(); show(); });
state = read();
fetch("data.json").then(r => { if (!r.ok) throw Error(r.status); return r.json(); }).then(d => { prepare(d); drawIndex(); show(); })
  .catch(e => { console.error(e); $("say").textContent = "The facts did not load. Reload the page to try again."; });
}
