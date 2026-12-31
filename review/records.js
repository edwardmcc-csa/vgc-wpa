"use strict";
// Reads what the engine writes into the one shape the page shows. Three sources:
//   vgc-review-2   one reviewed game, from `wpa.review_page` (names, what happened,
//                  other choices)
//   vgc-engine-1   the engine's own answer to a replay review (`wpa.engine_api`)
//   older exports  decision records, bare or as vgc-review-1
const PARTS = ["choice", "position", "theirs", "dice"];
const THRESHOLD = 0.03;
const number = v => typeof v === "number" && Number.isFinite(v);
const chance = v => number(v) && v >= 0 && v <= 1;
const words = v => (typeof v === "string" ? v : "");
const list = v => (Array.isArray(v) ? v : []);

function parse(text) {
  const source = String(text).trim();
  try {
    return JSON.parse(source);
  } catch {
    return source.split(/\r?\n/).filter(x => x.trim()).map(line => JSON.parse(line));
  }
}

function labelOf(r) {
  if (r.kind === "preview") return "Team preview";
  if (r.kind === "replacement") return "After turn " + r.turn;
  return "Turn " + (Number.isInteger(r.turn) ? r.turn : "?");
}

function decision(r) {
  if (!chance(r?.before) || !chance(r?.after)) {
    throw Error("a decision has no win chance before and after it");
  }
  const parts = r.parts === undefined ? r : r.parts;
  const split = parts && PARTS.every(k => number(parts[k]));
  const others = r.alternatives;
  return {
    label: words(r.label) || labelOf(r),
    kind: words(r.kind) || "turn",
    turn: Number.isInteger(r.turn) ? r.turn : null,
    before: r.before,
    after: r.after,
    parts: split ? Object.fromEntries(PARTS.map(k => [k, parts[k]])) : null,
    vsBest: number(r.vs_best) ? r.vs_best : null,
    compared: Number.isInteger(r.compared) ? r.compared : null,
    best: words(r.best) || null,
    happened: list(r.happened).filter(x => typeof x === "string"),
    doubts: list(r.doubts).filter(x => typeof x === "string"),
    planDisruptors: words(r.plan_disruptors),
    others: others && list(others.choices).length ? {
      typical: chance(others.typical) ? others.typical : null,
      allowed: Number.isInteger(others.allowed) ? others.allowed : null,
      choices: others.choices.filter(c => words(c?.text) && chance(c.win))
        .map(c => ({text: c.text, win: c.win, often: chance(c.often) ? c.often : null})),
      replies: list(others.replies).filter(c => words(c?.text) && chance(c.chance)),
    } : null,
  };
}

function oldDoubts(r) {
  const out = [];
  if (r.skipped) out.push("This change could not be split into choices and luck: " + r.skipped + ".");
  if (r.found === false) {
    out.push("The engine did not have what really happened among its outcomes, so how much of this was luck is a rough figure.");
  }
  if (list(r.partial).length) out.push("Not fully modelled: " + r.partial.join(", ") + ".");
  return out;
}

function eventWords(line) {
  const [kind, actor, what, target, ...notes] = String(line).split("|");
  if (kind === "move") {
    const at = target && target !== actor ? " at " + target : "";
    return [actor + " used " + what + at, ...notes].join(" ").trim();
  }
  return [kind.replace(/^-/, ""), actor, what, target, ...notes].filter(Boolean).join(" ");
}

function fromRecords(rows, id) {
  const sides = ["p1", "p2"].filter(s => rows.some(r => r?.role === s));
  if (!rows.length || rows.some(r => !sides.includes(r?.role))) {
    throw Error("expected decision records with a side");
  }
  return sides.map(side => {
    const mine = rows.filter(r => r.role === side);
    const events = r => list(r.events).length ? r.events :
      list(rows.find(x => x.kind === r.kind && x.turn === r.turn && list(x.events).length)?.events);
    const last = mine.find(r => number(r.result))?.result;
    return {
      id: words(mine[0].tag) || id,
      side,
      format: "",
      played: null,
      won: last === 1 ? true : last === 0 ? false : null,
      you: [],
      they: [],
      engine: null,
      ownStatsNotes: Array.from(new Set(mine.flatMap(r => list(r.own_stats_notes)).filter(x => typeof x === "string"))),
      threshold: THRESHOLD,
      decisions: mine.map(r => decision({
        ...r,
        parts: undefined,
        best: "",
        happened: events(r).map(eventWords),
        doubts: oldDoubts(r),
      })),
    };
  });
}

function sheet(team) {
  return list(team).filter(m => words(m?.species)).map(m => ({
    species: m.species,
    item: words(m.item),
    ability: words(m.ability),
    moves: list(m.moves).filter(x => typeof x === "string"),
  }));
}

function readOne(doc, id) {
  if (doc?.schema === "vgc-review-2") {
    const rows = list(doc.decisions).map(decision);
    if (!rows.length) throw Error("the game has no decisions");
    return [{
      id: words(doc.game) || id,
      side: doc.side === "p2" ? "p2" : "p1",
      format: words(doc.format),
      played: number(doc.played) ? doc.played : null,
      won: typeof doc.won === "boolean" ? doc.won : null,
      you: sheet(doc.you),
      they: sheet(doc.they),
      engine: doc.engine && typeof doc.engine === "object" ? words(doc.engine.models) : null,
      ownStatsNotes: list(doc.own_stats_notes).filter(x => typeof x === "string"),
      threshold: chance(doc.threshold) ? doc.threshold : THRESHOLD,
      decisions: rows,
    }];
  }
  if (doc?.schema === "vgc-engine-1") {
    if (doc.kind !== "replay" || doc.status !== "complete") {
      throw Error("only a finished review of a whole game can be opened here");
    }
    return fromRecords(list(doc.result?.records), words(doc.game) || id);
  }
  if (doc?.schema === "vgc-review-1") {
    if (!words(doc.model).trim()) throw Error("the export does not name its model");
    return fromRecords(list(doc.records), id);
  }
  if (doc?.schema !== undefined) throw Error("this page does not know " + doc.schema);
  throw Error("this is not a reviewed game");
}

// Every game in a file, each as the page shows it: one game seen from one side.
function readGames(text, id = "game") {
  const data = parse(text);
  if (!Array.isArray(data)) return readOne(data, id);
  if (!data.length) throw Error("the file is empty");
  if (data.every(x => x?.schema !== undefined)) return data.flatMap(x => readOne(x, id));
  return fromRecords(data, id);
}

// A team pasted from Showdown's teambuilder.
function readTeam(text) {
  const team = [];
  for (const block of String(text).replace(/\r/g, "").split(/\n\s*\n/)) {
    const lines = block.split("\n").map(x => x.trim()).filter(Boolean);
    if (!lines.length || /^=+/.test(lines[0])) continue;
    const [name, item = ""] = lines[0].split(" @ ");
    const inside = [...name.matchAll(/\(([^()]+)\)/g)].map(m => m[1]).filter(x => !/^[MF]$/.test(x));
    const mon = {
      species: (inside.at(-1) || name.replace(/\([^()]*\)/g, "")).trim(),
      item: item.trim(), ability: "", nature: "", points: "", moves: [],
    };
    for (const line of lines.slice(1)) {
      const said = /^(Ability|EVs|SPs|Stat Points):\s*(.+)$/i.exec(line);
      if (line.startsWith("-")) mon.moves.push(line.replace(/^-\s*/, ""));
      else if (/^\w+ Nature$/.test(line)) mon.nature = line.split(" ")[0];
      else if (said && /^ability$/i.test(said[1])) mon.ability = said[2];
      else if (said) mon.points = said[2];
    }
    if (mon.species && (mon.moves.length || mon.ability)) team.push(mon);
  }
  if (!team.length) throw Error("no Pokémon found. Paste the team as Showdown's teambuilder exports it");
  return team.slice(0, 6);
}

const plain = s => words(s).toLowerCase().replace(/[^a-z0-9]/g, "");
function sameTeam(a, b) {
  const six = t => t.map(m => plain(m.species)).sort().join();
  return a.length > 0 && six(a) === six(b);
}

const percent = v => (number(v) ? Math.round(v * 100) + "%" : "unknown");
const points = v => Math.round(v * 100);
// The change between two percentages as they are shown, so the sum always fits.
const change = (a, b) => points(b) - points(a);

if (typeof module !== "undefined") {
  module.exports = {readGames, readTeam, sameTeam, percent, points, change, PARTS};
}
