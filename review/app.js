const el = id => document.getElementById(id);
const games = [];
let index = 0;
const current = () => games[el("game").selectedIndex];
function render() {
  const rows = current().filter(r => r.role === el("side").value);
  const row = rows[index];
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
