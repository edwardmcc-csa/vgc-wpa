"use strict";
const el = id => document.getElementById(id);
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const svg = (tag, attrs) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
};
const signed = n => (n > 0 ? "+" + n : n < 0 ? "−" + -n : "0");

const games = [];
let team = [];
let open = null; // the game being read
let at = 0; // the decision being read

// ---------------------------------------------------------------- the list

const names = side => side.map(m => m.species).join(", ");
const outcome = g => (g.won === true ? "Won" : g.won === false ? "Lost" : "Game");
const dated = g => (g.played ? new Date(g.played * 1000).toLocaleDateString(undefined, {day: "numeric", month: "short"}) : "");

function spark(g) {
  const values = [...g.decisions.map(d => d.before), g.decisions.at(-1).after];
  const x = i => 2 + (92 * i) / (values.length - 1);
  const y = v => 46 - 44 * v;
  const box = svg("svg", {viewBox: "0 0 96 48", "aria-hidden": "true"});
  box.append(
    svg("line", {class: "grid", x1: 0, x2: 96, y1: y(0.5), y2: y(0.5)}),
    svg("polyline", {class: "path", points: values.map((v, i) => x(i) + "," + y(v)).join(" ")}),
  );
  return box;
}

function showList() {
  el("games-list").replaceChildren(...games.map(g => {
    const line = make("li");
    const button = make("button", undefined, "open");
    const first = g.decisions[0], last = g.decisions.at(-1);
    const about = [g.format, dated(g)].filter(Boolean).join(", ");
    button.append(
      make("span", `${outcome(g)} from ${percent(first.before)}` + (about ? `, ${about}` : ""), "score"),
      make("span", g.they.length ? "Against " + names(g.they) :
        `${g.id}, seen from ${g.side === "p1" ? "the first" : "the second"} player`, "who"),
      spark(g),
    );
    button.onclick = () => show(g);
    line.append(button);
    return line;
  }));
  el("empty").hidden = games.length > 0;
  el("save").disabled = games.length === 0 && team.length === 0;
  showTeam();
}

function card(m) {
  const item = make("li");
  item.append(make("b", m.species + (m.item ? ", " + m.item : "")));
  const more = [m.ability, [m.nature, m.points].filter(Boolean).join(" ")].filter(Boolean).join(", ");
  if (more) item.append(make("span", more));
  if (m.moves.length) item.append(make("span", m.moves.join(", ")));
  return item;
}

function showTeam() {
  el("team-list").replaceChildren(...team.map(card));
  const mine = games.filter(g => sameTeam(team, g.you));
  const won = mine.filter(g => g.won).length;
  el("team-games").textContent = !team.length ? "" :
    mine.length ? `${mine.length} of these games ${mine.length === 1 ? "is" : "are"} with this team, ${won} won.` :
      "None of these games is with this team.";
  el("team-clear").hidden = !team.length;
}

function add(found) {
  for (const g of found) {
    const old = games.findIndex(x => x.id === g.id && x.side === g.side);
    if (old >= 0) games[old] = g; // the same game reviewed again replaces it
    else games.push(g);
  }
  games.sort((a, b) => (b.played || 0) - (a.played || 0));
}

function complain(lines) {
  el("error").hidden = !lines.length;
  el("error").textContent = lines.join(" ");
}

el("files").onchange = async event => {
  const wrong = [];
  for (const file of Array.from(event.target.files)) {
    try {
      add(readGames(await file.text(), file.name));
    } catch (e) {
      const why = e instanceof SyntaxError ? "it is not a file the engine made" : e.message;
      wrong.push(`${file.name} was not added: ${why}.`);
    }
  }
  event.target.value = "";
  complain(wrong);
  showList();
};
el("demo").onclick = () => { add(readGames(JSON.stringify(exampleGame))); showList(); show(games.at(-1)); };

// ---------------------------------------------------------------- one game

function show(g, i = 0) {
  open = g;
  complain([]);
  el("home").hidden = true;
  el("game").hidden = false;
  el("back").hidden = false;
  const turns = Math.max(0, ...g.decisions.map(d => d.turn || 0));
  const end = {true: "You won", false: "You lost", null: "It ended"}[String(g.won)];
  el("result").textContent = `${end} in ${turns} turns` + (g.they.length ? `, against ${names(g.they)}.` : ".");
  whole(g);
  choose(i);
  scrollTo(0, 0);
}
el("remove").onclick = () => { games.splice(games.indexOf(open), 1); el("back").click(); };
el("back").onclick = () => {
  open = null;
  el("home").hidden = false;
  el("game").hidden = true;
  el("back").hidden = true;
  showList();
};

// The win chance through the game. It is also how to move: drag along it, or use the
// arrow keys.
const BOX = {w: 640, h: 200, left: 38, right: 10, top: 12, bottom: 26};
const px = (i, n) => BOX.left + ((BOX.w - BOX.left - BOX.right) * i) / Math.max(1, n);
const py = v => BOX.top + (BOX.h - BOX.top - BOX.bottom) * (1 - v);

function chart() {
  const rows = open.decisions, n = rows.length;
  const values = [...rows.map(d => d.before), rows.at(-1).after];
  const wide = el("chart").clientWidth || 640;
  BOX.w = wide;
  BOX.h = innerWidth >= 960 ? 260 : wide > 520 ? 200 : 136;
  const box = svg("svg", {viewBox: `0 0 ${BOX.w} ${BOX.h}`, height: BOX.h, "aria-hidden": "true"});
  for (const v of [0, 0.5, 1]) {
    box.append(svg("line", {class: "grid", x1: BOX.left, x2: BOX.w - BOX.right, y1: py(v), y2: py(v)}));
    const t = svg("text", {class: "axis", x: BOX.left - 6, y: py(v) + 4, "text-anchor": "end"});
    t.textContent = percent(v);
    box.append(t);
  }
  const every = Math.ceil(n / (wide > 520 ? 14 : 7));
  let shown = -every;
  rows.forEach((d, i) => {
    if (d.kind !== "turn" || i - shown < every || i === n - 1 && n - shown < 2) return;
    shown = i;
    const t = svg("text", {class: "axis", x: px(i, n), y: BOX.h - 6, "text-anchor": "middle"});
    t.textContent = d.turn;
    box.append(t);
  });
  box.append(svg("line", {class: "now", x1: px(at, n), x2: px(at, n), y1: BOX.top, y2: BOX.h - BOX.bottom}));
  box.append(svg("polyline", {class: "path", points: values.map((v, i) => px(i, n) + "," + py(v)).join(" ")}));
  for (const i of [at, at + 1]) box.append(svg("circle", {class: "dot", cx: px(i, n), cy: py(values[i]), r: 5}));
  el("chart").replaceChildren(box);
  el("chart").setAttribute("aria-valuemax", n);
  el("chart").setAttribute("aria-valuenow", at + 1);
  el("chart").setAttribute("aria-valuetext",
    `${rows[at].label}, ${percent(rows[at].before)} to ${percent(rows[at].after)}`);
}
function drag(event) {
  const r = el("chart").getBoundingClientRect(), n = open.decisions.length;
  const x = ((event.clientX - r.left) / r.width) * BOX.w;
  const i = Math.round(((x - BOX.left) / (BOX.w - BOX.left - BOX.right)) * n);
  const next = Math.max(0, Math.min(n - 1, i));
  if (next !== at) choose(next);
}
el("chart").onpointerdown = e => { el("chart").setPointerCapture(e.pointerId); drag(e); };
el("chart").onpointermove = e => { if (e.buttons) drag(e); };
addEventListener("resize", () => { if (open) chart(); });

const PART_NAMES = {choice: "Your choice", theirs: "Their choice", dice: "Luck", position: "The position"};

function choose(i) {
  at = Math.max(0, Math.min(open.decisions.length - 1, i));
  const d = open.decisions[at];
  const moved = change(d.before, d.after);
  el("turn").textContent = d.label;
  el("prev").disabled = at === 0;
  el("next").disabled = at === open.decisions.length - 1;
  el("wp").textContent = `${percent(d.before)} to ${percent(d.after)}`;
  el("moved").textContent = moved === 0 ? "Your win chance did not move." :
    `Your win chance ${moved > 0 ? "rose" : "fell"} ${Math.abs(moved)} point${Math.abs(moved) === 1 ? "" : "s"}.`;

  el("happened").replaceChildren(...(d.happened.length ? d.happened : ["This file does not say."]).map(line => {
    const item = make("li"), cut = line.indexOf(": ");
    if (/^(You|They|Fainted|Luck): /.test(line)) item.append(make("b", line.slice(0, cut + 1)), line.slice(cut + 1));
    else item.textContent = line;
    return item;
  }));

  el("plan-disruptors").textContent = d.planDisruptors || "";
  el("plan-disruptors").hidden = !d.planDisruptors;

  el("split").hidden = !d.parts;
  if (d.parts) {
    const most = Math.max(0.1, ...Object.values(d.parts).map(Math.abs));
    el("parts").replaceChildren(...["choice", "theirs", "dice", "position"].map(k => {
      const v = d.parts[k], row = make("div", undefined, "part"), track = make("dd", undefined, "bar");
      const bar = make("i", undefined, v < 0 ? "minus" : "");
      bar.style.width = (50 * Math.abs(v)) / most + "%";
      if (points(v)) track.append(bar);
      row.append(make("dt", PART_NAMES[k]), track, make("dd", signed(points(v)), "num"));
      return row;
    }));
  }

  others(d);
  const small = points(open.threshold);
  el("doubts").replaceChildren(...[
    ...d.doubts, `A difference under ${small} points is too small to trust on its own.`,
  ].map(x => make("li", x)));
  chart();
}

function others(d) {
  const gap = d.vsBest === null ? null : -d.vsBest;
  const against = d.compared ? `, of ${d.compared} compared` : "";
  el("best").textContent =
    gap === null ? (d.others ? "" : "No other choices were compared here.") :
    gap < 0.005 ? `Your choice was the best of the likely ones${against}.` :
    `The best of your likely choices${against}, was worth ${points(gap)} point${points(gap) === 1 ? "" : "s"} more` +
      (d.best && !d.others ? `: ${d.best}.` : ".") +
      (gap < open.threshold ? " That is too close to call." : "");
  const rows = d.others ? d.others.choices : [];
  el("others").replaceChildren(...rows.map(c => {
    const line = make("li"), track = make("div", undefined, "track"), bar = make("i");
    bar.style.width = 100 * c.win + "%";
    track.append(bar);
    line.append(make("span", c.text), make("span", percent(c.win), "num"), track);
    if (c.often !== null) line.append(make("small", c.often < 0.01 ? "Players choose it less than 1% of the time" :
      `Players choose it ${percent(c.often)} of the time`));
    return line;
  }));
  if (rows.length) {
    const near = rows.filter(c => rows[0].win - c.win < open.threshold).length;
    if (near > 1) el("best").textContent += ` The first ${near} below are too close to tell apart.`;
  }
  el("typical").textContent = d.others && d.others.typical !== null ?
    `What players usually choose here comes to ${percent(d.others.typical)} on average.` : "";
  el("replies").textContent = d.others && d.others.replies.length ?
    "Their likeliest replies: " + d.others.replies.map(r => `${r.text} (${percent(r.chance)})`).join("; ") + "." : "";
}

function whole(g) {
  const cost = g.decisions.map((d, i) => [d, i]).filter(([d]) => d.vsBest !== null && -d.vsBest >= g.threshold)
    .sort((a, b) => a[0].vsBest - b[0].vsBest).slice(0, 3);
  el("lessons").replaceChildren(...(cost.length ? cost.map(([d, i]) => {
    const line = make("li"), go = make("button");
    go.append(make("b", `${d.label}: ${points(-d.vsBest)} points below your best likely choice`),
      make("span", d.best ? "Better: " + d.best : ""));
    go.onclick = () => { choose(i); el("decision").scrollIntoView({block: "nearest"}); el("turn").focus?.(); };
    line.append(go);
    return line;
  }) : [make("li", "No choice was clearly below the best of your likely ones.")]));
  const head = make("tr");
  for (const h of ["Decision", "Before", "After", "Your choice", "Luck", "Against best"]) head.append(make("th", h));
  el("table").replaceChildren(head, ...g.decisions.map(d => {
    const row = make("tr");
    const cell = v => (v === null ? "not known" : signed(points(v)));
    for (const v of [d.label, percent(d.before), percent(d.after), cell(d.parts && d.parts.choice),
      cell(d.parts && d.parts.dice), cell(d.vsBest)]) row.append(make("td", v));
    return row;
  }));
  el("sheets").hidden = !g.you.length;
  el("you").replaceChildren(...g.you.map(card));
  el("they").replaceChildren(...g.they.map(card));
  el("source").textContent = [g.engine ? `Worked out by engine ${g.engine}.` : "",
    ...(g.ownStatsNotes || [])].filter(Boolean).join(" ");
  const link = el("replay");
  link.hidden = !/^[a-z0-9]+-\d+$/.test(g.id);
  if (!link.hidden) link.href = "https://replay.pokemonshowdown.com/" + g.id;
}

el("prev").onclick = () => choose(at - 1);
el("next").onclick = () => choose(at + 1);
addEventListener("keydown", e => {
  if (!open || e.target.matches?.("textarea,input") || e.altKey || e.ctrlKey || e.metaKey) return;
  const to = {ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: open.decisions.length - 1}[e.key];
  if (to === undefined || (e.key.length < 5 && document.activeElement !== el("chart"))) return;
  e.preventDefault();
  choose(to);
});

// ---------------------------------------------------------------- the team

el("team-save").onclick = () => {
  try {
    team = readTeam(el("team-text").value);
    complain([]);
    el("team-edit").open = false;
  } catch (e) { complain([`The team was not added: ${e.message}.`]); }
  showList();
};
el("team-clear").onclick = () => { team = []; el("team-text").value = ""; showList(); };

// ---------------------------------------------------------------- on this device

const KEY = "vgc-match-review-2";
el("save").onclick = () => {
  try {
    localStorage.setItem(KEY, JSON.stringify({games, team}));
    el("storage").textContent = `Kept ${games.length} game${games.length === 1 ? "" : "s"} on this device.`;
  } catch { el("storage").textContent = "This browser did not keep them. Private browsing can be why."; }
};
el("clear").onclick = () => {
  try {
    localStorage.removeItem(KEY);
    localStorage.removeItem("vgc-postgame-history-v1");
    el("storage").textContent = "Cleared. The games you see now go when you close this page.";
  } catch { el("storage").textContent = "This browser did not let the page clear them."; }
};
try {
  const kept = JSON.parse(localStorage.getItem(KEY) || "null");
  if (kept) {
    games.push(...kept.games.filter(g => g.decisions.length));
    team = kept.team;
  } else { // games kept by the page before this one
    for (const old of JSON.parse(localStorage.getItem("vgc-postgame-history-v1") || "[]")) {
      add(readGames(JSON.stringify(old.rows), String(old.name)));
    }
  }
} catch { el("storage").textContent = "Kept games could not be read. Add the files again."; }

// Games that came inside the page (`wpa.review_page`)
if (el("games")) {
  try { add(readGames(el("games").textContent)); } catch (e) { if (el("games").textContent !== "[]") complain([`The games in this page could not be read: ${e.message}.`]); }
}
showList();
try {
  // an offline copy, where the page has an https address of its own
  if (location.protocol === "https:") navigator.serviceWorker?.register("sw.js").catch(() => {});
} catch { /* not allowed inside another page */ }
