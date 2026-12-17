function readGame(text) {
  const source = text.trim();
  const rows = source.startsWith("[") ? JSON.parse(source)
    : source.split(/\r?\n/).filter(Boolean).map(line => JSON.parse(line));
  const probability = v => Number.isFinite(v) && v >= 0 && v <= 1;
  if (!rows.length || rows.some(r => !["p1","p2"].includes(r?.role)
      || !probability(r.before) || !probability(r.after))) {
    throw Error("Expected decision records with side and win probabilities");
  }
  return rows;
}
function percent(value) {
  return Number.isFinite(value) ? Math.round(value * 1000) / 10 + "%" : "Unknown";
}
if (typeof module !== "undefined") module.exports = {readGame, percent};
