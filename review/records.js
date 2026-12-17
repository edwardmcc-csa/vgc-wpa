function readGame(text) {
  const source = text.trim();
  let rows;
  try {
    const data = JSON.parse(source);
    rows = Array.isArray(data) ? data : [data];
  } catch {
    rows = source.split(/\r?\n/).filter(Boolean).map(line => JSON.parse(line));
  }
  if (rows.length === 1 && rows[0]?.schema !== undefined) {
    const doc = rows[0];
    if (doc.schema !== "vgc-review-1" || !Array.isArray(doc.records) ||
        typeof doc.model !== "string" || !doc.model.trim()) throw Error("Invalid export");
    rows = doc.records;
  }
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
