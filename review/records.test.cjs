const assert = require("node:assert/strict");
const {readGames, readTeam, sameTeam, percent, change} = require("./records.js");

const row = {role: "p1", turn: 1, kind: "turn", before: 0.6, after: 0.5, choice: -0.02, dice: -0.1, position: 0, theirs: 0.02};
const game = {
  schema: "vgc-review-2", game: "made-1", format: "Reg M-D", played: 1796303666, won: true, side: "p1",
  you: [{species: "Whimsicott", item: "Focus Sash", ability: "Prankster", moves: ["Tailwind"]}],
  they: [{species: "Kingambit"}], engine: {models: "abc"}, threshold: 0.03,
  decisions: [{label: "Turn 1", kind: "turn", turn: 1, before: 0.6, after: 0.5,
    parts: {choice: -0.02, position: 0, theirs: 0.02, dice: -0.1}, vs_best: -0.04, compared: 20, best: "Whimsicott Tailwind",
    happened: ["You: Whimsicott Moonblast"], doubts: ["One reason."],
    alternatives: {typical: 0.58, allowed: 20, choices: [{text: "Whimsicott Tailwind", win: 0.64, often: 0.3}], replies: []}}],
};

// a reviewed game
const [g] = readGames(JSON.stringify(game));
assert.equal(g.won, true);
assert.equal(g.decisions[0].best, "Whimsicott Tailwind");
assert.equal(g.decisions[0].others.choices[0].win, 0.64);
assert.deepEqual(g.decisions[0].parts, {choice: -0.02, position: 0, theirs: 0.02, dice: -0.1});
assert.equal(readGames(JSON.stringify([game, game])).length, 2);

// a part that could not be worked out is not shown as nought
const unsplit = structuredClone(game);
unsplit.decisions[0].parts = null;
assert.equal(readGames(JSON.stringify(unsplit))[0].decisions[0].parts, null);

// the engine's own answer: one game from each side it reviewed
const engine = {schema: "vgc-engine-1", kind: "replay", status: "complete", game: "made-2",
  result: {records: [row, {...row, role: "p2", before: 0.4, after: 0.5, found: false}]}};
const both = readGames(JSON.stringify(engine));
assert.deepEqual(both.map(x => x.side), ["p1", "p2"]);
assert.equal(both[1].id, "made-2");
assert.match(both[1].decisions[0].doubts[0], /rough figure/);
assert.throws(() => readGames(JSON.stringify({...engine, status: "running"})), /finished review/);
assert.throws(() => readGames(JSON.stringify({...engine, kind: "advice"})), /finished review/);

// files made before this page
assert.equal(readGames(JSON.stringify(row) + "\n" + JSON.stringify({...row, turn: 2}))[0].decisions.length, 2);
assert.equal(readGames(JSON.stringify({schema: "vgc-review-1", model: "m", records: [row]}))[0].decisions[0].label, "Turn 1");

// what must not be shown as a game
for (const bad of ["", "[]", "not json", "{}", '{"schema":"vgc-review-9"}', JSON.stringify([{...row, before: 1.2}]),
  JSON.stringify([{...row, role: "x"}]), JSON.stringify({...game, decisions: []}),
  JSON.stringify({schema: "vgc-review-1", model: " ", records: [row]})]) {
  assert.throws(() => readGames(bad), undefined, bad);
}

// a team from Showdown's teambuilder
const paste = `Windy (Whimsicott) (F) @ Focus Sash
Ability: Prankster
Level: 50
SPs: 2 HP / 32 SpA / 32 Spe
Timid Nature
- Tailwind
- Moonblast

Kingambit @ Black Glasses
Ability: Defiant
- Sucker Punch`;
const team = readTeam(paste);
assert.deepEqual(team.map(m => m.species), ["Whimsicott", "Kingambit"]);
assert.equal(team[0].item, "Focus Sash");
assert.equal(team[0].nature, "Timid");
assert.equal(team[0].points, "2 HP / 32 SpA / 32 Spe");
assert.deepEqual(team[0].moves, ["Tailwind", "Moonblast"]);
assert.throws(() => readTeam("hello"), /teambuilder/);
assert(sameTeam(team, [{species: "kingambit"}, {species: "Whimsicott"}]));
assert(!sameTeam(team, team.slice(1)));

assert.equal(percent(0.704), "70%");
assert.equal(percent(null), "unknown");
assert.equal(change(0.566, 0.704), 13); // as the two are shown: 57% and 70%

// VGC-101: both review documents and raw records preserve the same annotation.
const planned = structuredClone(game);
const sentence = "Plan disruptors: Sinistcha (Trick Room could reverse Trick Room).";
planned.decisions[0].plan_disruptors = sentence;
assert.equal(readGames(JSON.stringify(planned))[0].decisions[0].planDisruptors, sentence);
assert.equal(readGames(JSON.stringify({...row, plan_disruptors: sentence}) + "\n" + JSON.stringify({...row, turn: 2}))[0].decisions[0].planDisruptors, sentence);
