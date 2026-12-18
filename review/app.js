const el = id => document.getElementById(id);
const games = [];
let index = 0;
const current = () => games[el("game").selectedIndex];
function render() {
  const rows = current().filter(r => r.role === el("side").value);
  const row = rows[index];
  el("save").disabled = false;
  el("point").replaceChildren(...rows.map((r,i) =>
    new Option((i+1) + " · " + (r.kind || "turn") + " " + (r.turn ?? ""), String(i))));
  el("point").selectedIndex = index;
  el("regret").textContent = Number.isFinite(row.vs_best)
    ? "Gap to best likely choice · " + (100 * Math.max(0,-row.vs_best)).toFixed(1) + " pp"
    : "Gap to best likely choice unavailable";
  el("turn").textContent = row.kind === "preview" ? "Preview" : "Turn " + (row.turn ?? "?");
  el("wp").textContent = percent(row.before) + " → " + percent(row.after);
  el("parts").textContent = ["choice","dice","position","theirs"].map(key =>
    key + " " + (Number.isFinite(row[key]) ? (100*row[key]).toFixed(1)+" pp" : "—")).join(" · ");
  el("uncertainty").textContent = row.skipped ? "Unsplit · " + row.skipped :
    "Uncertainty · " + (row.uncertainty == null ? "Not quantified" : JSON.stringify(row.uncertainty));
  el("best").textContent = row.best ? JSON.stringify(row.best,null,2) : "Unavailable";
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
