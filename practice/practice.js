// The practice page (#16): what is due, answering, and when to try again.
"use strict";

const DAY = 86400000;

// today as a day number, by the clock of this device
const today = (now = new Date()) =>
  Math.round(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / DAY);

// kept: {id: {streak, due}}. New ones first, then the ones waiting longest.
function due(exercises, kept, day) {
  return exercises
    .filter(x => !kept[x.id] || kept[x.id].due <= day)
    .sort((a, b) => (kept[a.id]?.due ?? -1) - (kept[b.id]?.due ?? -1) || (a.id < b.id ? -1 : 1));
}

// right in a row: longer and longer until the next try; wrong: tomorrow, from the start
function after(before, right, days, day) {
  if (!right) return {streak: 0, due: day + days.wrong};
  const streak = before?.streak ?? 0;
  return {streak: streak + 1, due: day + days.right[Math.min(streak, days.right.length - 1)]};
}

const points = x => `${Math.round(100 * x)} point${Math.round(100 * x) === 1 ? "" : "s"}`;
const percent = x => `${Math.round(100 * x)}%`;

// what to say about an answer: [headline, sentence]
function verdict(answer, chosen) {
  const c = answer.choices[chosen];
  const right = Object.values(answer.choices).filter(x => x.accepted).length;
  if (!c.accepted) return ["Not the best here", `Your choice wins ${percent(c.win)} of the time, ${points(c.behind)} less than the best.`];
  if (c.behind === 0) return ["Right", `Your choice is the best one: it wins ${percent(c.win)} of the time.`];
  return ["Right", `Your choice wins ${percent(c.win)} of the time. That is too close to the best to tell apart${right > 2 ? `, like ${right - 2} more below` : ""}.`];
}

if (typeof module !== "undefined") module.exports = {due, after, verdict, today};

if (typeof document !== "undefined") {
  const el = id => document.getElementById(id);
  const make = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const KEY = "vgc-practice-1";
  const {exercises, days, own} = JSON.parse(el("exercises").textContent);
  el("example").hidden = !!own;
  let kept = {};
  let remembers = true;
  try { kept = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { remembers = false; }
  const keep = () => {
    try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch { remembers = false; }
    el("forgets").hidden = remembers;
  };
  let now = null;

  const team = (list, mons) => {
    list.replaceChildren(...mons.map(m => {
      const li = make("li", undefined, m.where === "in play" ? "out" : "");
      const head = make("p");
      head.append(make("b", m.name), ` ${m.where === "in play" ? "" : m.where + ", "}${m.where === "fainted" ? "" : m.hp + "%"}`.replace(/, $/, ""));
      const bar = make("span", undefined, "bar");
      const full = make("span");
      full.style.width = m.hp + "%";
      bar.append(full);
      li.append(head, bar);
      if (m.notes.length) li.append(make("p", m.notes.join(", "), "notes"));
      li.append(make("p", [m.item, m.ability].filter(Boolean).join(", "), "small"));
      li.append(make("p", m.moves.join(", "), "small"));
      return li;
    }));
  };

  const list = () => {
    now = null;
    const ready = due(exercises, kept, today());
    el("ask").hidden = true;
    el("home").hidden = false;
    el("count").textContent = !exercises.length
      ? "No exercises yet. Drag a saved replay onto make_exercises.cmd to make some."
      : ready.length
        ? `${ready.length} of ${exercises.length} due today.`
        : "Nothing is due today.";
    const next = Math.min(...exercises.map(x => kept[x.id]?.due ?? Infinity));
    el("next").textContent = !ready.length && Number.isFinite(next) ? `The next one is due in ${next - today()} day${next - today() === 1 ? "" : "s"}.` : "";
    el("start").hidden = !ready.length;
    el("again").hidden = !!ready.length || !exercises.length;
    el("forgets").hidden = remembers;
  };

  const show = x => {
    now = x;
    const p = x.prompt;
    el("home").hidden = true;
    el("ask").hidden = false;
    el("answer").hidden = true;
    el("turn").textContent = `Turn ${p.turn}. What do you do?`;
    el("field").textContent = p.field.length ? p.field.join(". ") + "." : "No weather, terrain or Trick Room.";
    team(el("you"), p.you);
    team(el("they"), p.they);
    el("before").replaceChildren(...p.before.map(t => make("li", t)));
    el("before-box").hidden = !p.before.length;
    el("options").replaceChildren(...p.options.map(o => {
      const b = make("button", o, "option");
      b.type = "button";
      b.onclick = () => answer(o);
      return b;
    }));
    scrollTo(0, 0);
    el("turn").focus();
  };

  const answer = chosen => {
    const a = now.answer;
    const c = a.choices[chosen];
    kept[now.id] = after(kept[now.id], c.accepted, days, today());
    keep();
    const [head, why] = verdict(a, chosen);
    el("verdict").textContent = head;
    el("verdict").className = c.accepted ? "right" : "wrong";
    el("why").textContent = why;
    for (const b of el("options").children) {
      const x = a.choices[b.textContent];
      b.disabled = true;
      b.classList.add(x.accepted ? "good" : "poor");
      if (b.textContent === chosen) b.setAttribute("aria-current", "true");
    }
    el("table").replaceChildren(...Object.entries(a.choices).sort((x, y) => y[1].win - x[1].win).map(([text, x]) => {
      const tr = make("tr");
      const name = make("th", text);
      name.scope = "row";
      if (text === chosen) name.append(make("em", " your answer"));
      if (text === a.did) name.append(make("em", " what you did in the game"));
      tr.append(name, make("td", percent(x.win)), make("td", x.accepted ? "right" : `${points(x.behind)} less`));
      return tr;
    }));
    el("did").textContent = a.did === null ? "The log does not show all of what you chose in the game." : a.did === chosen ? "You chose the same in the game." : "";
    el("replies").replaceChildren(...a.replies.map(r => make("li", `${r.text} (${percent(r.chance)})`)));
    el("replies-box").hidden = !a.replies.length;
    const left = kept[now.id].due - today();
    el("when").textContent = `You see this one again in ${left} day${left === 1 ? "" : "s"}.`;
    const watch = el("watch");
    watch.href = `https://replay.pokemonshowdown.com/${a.game}`;
    watch.hidden = !/^gen9[a-z0-9-]+-\d+$/.test(a.game);
    el("more").textContent = due(exercises, kept, today()).length ? "Next exercise" : "Done for today";
    el("answer").hidden = false;
    el("verdict").focus();
  };

  el("start").onclick = () => show(due(exercises, kept, today())[0]);
  el("again").onclick = () => show(exercises[Math.floor(Math.random() * exercises.length)]);
  el("more").onclick = () => { const x = due(exercises, kept, today())[0]; if (x) show(x); else list(); };
  el("stop").onclick = list;
  list();
}
