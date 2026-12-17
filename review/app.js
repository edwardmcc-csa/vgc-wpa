const el = id => document.getElementById(id);
const games = [];
let index = 0;
const current = () => games[el("game").selectedIndex];
el("demo").onclick = () => {
  games.push(exampleGame);
  el("game").add(new Option("Example · Archaludon and Farigiraf"));
  el("game").selectedIndex = games.length - 1;
  el("panel").hidden = false;
  choose();
  el("panel").scrollIntoView();
};

// Events are public to both perspectives. Keep replacement windows separate.
function showEvidence(row) {
  const replay = el("replay");
  replay.hidden = typeof row.tag !== "string" || !/^[a-z0-9]+-\d+$/.test(row.tag);
  if (!replay.hidden) replay.href = "https://replay.pokemonshowdown.com/" + row.tag;
  const source = current().find(r => r.turn === row.turn && r.kind === row.kind &&
    r.point === row.point && Array.isArray(r.events));
  const events = (source?.events || []).filter(e => typeof e === "string");
  el("evidence").textContent = events.length
    ? "Battle log in execution order. Unrevealed choices are unknown."
    : "No battle events in this export. Targets cannot be inferred from probabilities.";
  el("events").replaceChildren(...events.map(line => {
    const [kind, actor, move, target, ...notes] = line.split("|");
    const li = document.createElement("li");
    const side = actor?.startsWith(row.role + "a:") || actor?.startsWith(row.role + "b:");
    if (kind === "move") {
      li.textContent = actor + " used " + move +
        (target && target !== actor ? " → " + target : "") + " " + notes.join(" ");
      li.style.color = side ? "#94efd0" : "#ffcd9b";
    } else {
      li.textContent = [kind === "-anim" ? "target" : kind.replace(/^-/, ""), actor, move, target, ...notes].filter(Boolean).join(" · ");
    }
    return li;
  }));
  el("warning").textContent = row.found === false
    ? "Simulation did not reproduce the observed outcome. Treat the breakdown with caution." : "";
}

function render() {
  const rows = current().filter(r => r.role === el("side").value);
  const row = rows[index];
  showEvidence(row);
  el("save").disabled = false;
  el("point").replaceChildren(...rows.map((r,i) =>
    new Option((i+1) + " · " + (r.kind || "turn") + " " + (r.turn ?? ""), String(i))));
  el("point").selectedIndex = index;
  el("regret").textContent = row.best && Number.isFinite(row.vs_best)
    ? "Gap to best likely choice · " + (100 * Math.max(0,-row.vs_best)).toFixed(1) + " pp"
    : "Gap to best likely choice unavailable";
  el("turn").textContent = row.kind === "preview" ? "Preview" : row.kind === "replacement" ? "Replacement after turn " + row.turn : "Turn " + (row.turn ?? "?");
  el("wp").textContent = percent(row.before) + " → " + percent(row.after);
  el("parts").textContent = ["choice","dice","position","theirs"].map(key =>
    key + " " + (Number.isFinite(row[key]) ? (100*row[key]).toFixed(1)+" pp" : "—")).join(" · ");
  el("uncertainty").textContent = row.skipped ? "Unsplit · " + row.skipped :
    "Uncertainty · " + (row.uncertainty == null ? "Not quantified" : JSON.stringify(row.uncertainty));
  el("best").textContent = row.best ? JSON.stringify(row.best,null,2) : "No alternative recorded. The observed play is not a recommendation.";
  el("prev").disabled = index === 0;
  el("next").disabled = index === rows.length - 1;
}
function choose() {
  el("side").replaceChildren(...Array.from(new Set(current().map(r=>r.role)), s=>new Option(s,s)));
  index = 0;
  render();
}
el("files").onchange = async event => {
  const errors = [];
  for (const file of Array.from(event.target.files)) {
    try {
      games.push(readGame(await file.text()));
      el("game").add(new Option(file.name));
    } catch { errors.push(file.name + " · invalid replay records"); }
  }
  el("error").textContent = errors.join(" / ");
  if (games.length) {
    el("panel").hidden = false;
    el("game").selectedIndex = games.length - 1;
    choose();
  }
};
el("team").onchange = async e => { el("sheet").textContent = await e.target.files[0].text(); };
el("game").onchange = choose;
el("side").onchange = () => { index = 0; render(); };
el("prev").onclick = () => { index--; render(); };
el("next").onclick = () => { index++; render(); };
el("point").onchange = () => { index = el("point").selectedIndex; render(); };
const storageKey = "vgc-postgame-history-v1";
el("save").onclick = () => {
  try {
    const saved = games.map((rows, i) => ({name: el("game").options[i].text, rows}));
    localStorage.setItem(storageKey, JSON.stringify(saved));
    el("storage").textContent = "Saved " + games.length + " games on this device.";
  } catch { el("storage").textContent = "Unable to save. Check browser storage."; }
};
el("clear").onclick = () => {
  try {
    localStorage.removeItem(storageKey);
    el("storage").textContent = "Saved games cleared. Current session still open.";
  } catch { el("storage").textContent = "Could not clear browser storage."; }
};
try {
  const entries = JSON.parse(localStorage.getItem(storageKey) || "[]");
  const restored = entries.map(entry => [String(entry.name), readGame(JSON.stringify(entry.rows))]);
  for (const [name, rows] of restored) {
    games.push(rows);
    el("game").add(new Option(name));
  }
  if (games.length) {
    el("panel").hidden = false;
    choose();
  }
} catch { el("storage").textContent = "Saved history unavailable. Import files to continue."; }
