// The page that records a practice game (#9). What it decides is in watch.js, how it
// measures a picture is in measure.js, and reading happens in wpa.live_capture.
"use strict";
(() => {
  const M = window.Measure, W = window.Watch, $ = id => document.getElementById(id);
  const live = $("live"), EVERY = 90;  // ms between two looks at the message area
  const paper = document.createElement("canvas"), pen = paper.getContext("2d", {willReadFrequently: true});
  const page = document.createElement("canvas"), out = page.getContext("2d");
  let chosen = null, stream = null, crop = null, began = 0, guard = null, running = false, again = 0, away = null;
  const delays = [];

  const now = () => Math.round(performance.now() - began);
  const trouble = text => { $("trouble").textContent = text; $("trouble").hidden = !text; };

  async function post(path, body) {
    const own = body instanceof Blob;
    const got = await fetch(path, {method: "POST", headers: {"Content-Type": own ? "image/png" : "application/json"}, body: own ? body : JSON.stringify(body)});
    if (!got.ok) throw new Error(await got.text());
    return got.json();
  }

  // ---- the message area of a picture (a video, or the speed test's own) ----

  function look(source, width, height, part) {
    const a = W.area(width, height, part), w = Math.max(1, Math.round(a.w)), h = Math.max(1, Math.round(a.h));
    paper.width = w; paper.height = h;
    pen.drawImage(source, a.x, a.y, a.w, a.h, 0, 0, w, h);
    const d = pen.getImageData(0, 0, w, h).data, g = new Uint8Array(w * h);
    for (let i = 0; i < g.length; i++) g[i] = (d[4 * i] * 77 + d[4 * i + 1] * 150 + d[4 * i + 2] * 29) >> 8;
    return {...W.letters(g, w, h), w, h};
  }

  // black letters on white, larger and with a margin, as text readers like it
  function picture(seen) {
    const image = pen.createImageData(seen.w, seen.h);
    for (let i = 0; i < seen.page.length; i++) { image.data[4 * i] = image.data[4 * i + 1] = image.data[4 * i + 2] = seen.page[i]; image.data[4 * i + 3] = 255; }
    pen.putImageData(image, 0, 0);
    const k = 130 / seen.h;
    page.width = Math.round(seen.w * k) + 60; page.height = 190;
    out.fillStyle = "#fff"; out.fillRect(0, 0, page.width, page.height);
    out.drawImage(paper, 30, 30, seen.w * k, 130);
    return new Promise(done => page.toBlob(done, "image/png"));
  }

  // ---- the device ----

  async function list() {
    const all = await navigator.mediaDevices.enumerateDevices();
    const videos = M.order(all.filter(d => d.kind === "videoinput"));
    $("device").replaceChildren(...videos.map((d, i) => new Option(d.label || `Camera ${i + 1}`, d.deviceId)));
    ready();
    if (!videos.length) trouble("No capture card was found. Plug it in; it appears here by itself.");
    return videos;
  }

  const ready = () => { $("start").disabled = !$("practice").checked || !$("device").options.length; };

  async function open(id) {
    stream?.getTracks().forEach(t => t.stop());
    stream = await navigator.mediaDevices.getUserMedia({audio: false, video: {...(id ? {deviceId: {exact: id}} : {}), width: {ideal: 1920}, height: {ideal: 1080}, frameRate: {ideal: 60}}});
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => guard?.gone(performance.now()));
    live.srcObject = stream;
    await live.play();
    const found = (await list()).find(d => d.label === track.label);
    chosen = {deviceId: found ? found.deviceId : id, label: track.label};
  }

  async function edges() {
    const some = [];
    let w = 0, h = 0;
    for (let i = 0; i < 4; i++) {
      w = 480; h = Math.max(1, Math.round(w * live.videoHeight / live.videoWidth));
      paper.width = w; paper.height = h;
      pen.drawImage(live, 0, 0, w, h);
      const d = pen.getImageData(0, 0, w, h).data, g = new Uint8Array(w * h);
      for (let k = 0; k < g.length; k++) g[k] = d[4 * k + 1];
      some.push(g);
      await new Promise(r => setTimeout(r, 100));
    }
    const r = M.picture(some, w, h);
    crop = r ? {x: r.x / w, y: r.y / h, w: r.w / w, h: r.h / h} : {x: 0, y: 0, w: 1, h: 1};
    const a = W.area(live.videoWidth, live.videoHeight, crop), p = (v, of) => 100 * v / of + "%";
    Object.assign($("strip").style, {left: p(a.x, live.videoWidth), top: p(a.y, live.videoHeight), width: p(a.w, live.videoWidth), height: p(a.h, live.videoHeight)});
  }

  // ---- recording ----

  let pace = W.pace();
  const reader = W.queue(async ({blob, at}) => {
    const got = await post(`frame?at=${at}`, blob);
    if (blob.size) { delays.push(now() - at); if (delays.length > 50) delays.shift(); }
    show(got);
  });

  async function start() {
    trouble("");
    try {
      await open($("device").value);
      const got = await post("start", {practice: $("practice").checked, regulation: "regmd"});
      began = performance.now(); guard = M.watch(began); pace = W.pace(); running = true; away = null; delays.length = 0;
      $("before").hidden = $("speed").hidden = true; $("game").hidden = false; $("stop").disabled = $("turn").disabled = $("edges").disabled = false;
      show(got);
      await edges();
      live.requestVideoFrameCallback(frame);
    } catch (e) {
      const why = {NotAllowedError: "The browser wasn't allowed to use the card. Click the camera sign in the address bar, choose Allow, and start again.", NotReadableError: "Another program is using the card. Close it, or choose OBS Virtual Camera."};
      trouble(why[e.name] || `It can't start (${e.message}).`);
    }
  }

  let looked = 0;
  function frame() {
    if (!running) return;
    guard.frame(performance.now());
    if (crop && performance.now() - looked >= EVERY) { looked = performance.now(); glance(now()); }
    live.requestVideoFrameCallback(frame);
  }

  async function glance(at) {
    const seen = look(live, live.videoWidth, live.videoHeight, crop);
    const send = pace.look(seen, at);
    if (send) add(send.blank ? new Blob([]) : await picture(seen), send.at);
  }

  function add(blob, at) {
    reader.add({blob, at}).catch(e => { $("pace").textContent = `A message couldn't be read (${e.message}).`; });
  }

  setInterval(async () => {
    if (!running) return;
    const lost = guard.look(performance.now()) === "lost";
    $("lost").hidden = !lost;
    if (!lost) {
      if (away !== null) {  // the hole is written down, and the list says so
        const from = away; away = null; pace.forget();
        post("lost", {from, to: now()}).then(show).catch(() => {});
      }
      return;
    }
    away ??= Math.max(0, now() - 2000);
    $("lost").textContent = `Nothing comes in from ${chosen.label || "the card"}. Trying again by itself…`;
    if (performance.now() < again) return;
    again = performance.now() + 1500;
    const back = M.same(chosen, (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput"));
    if (back) { try { await open(back.deviceId); live.requestVideoFrameCallback(frame); } catch { /* it is tried again */ } }
  }, 500);

  function stop() {
    running = false;
    stream?.getTracks().forEach(t => t.stop());
    $("lost").hidden = true; $("before").hidden = $("speed").hidden = false; $("practice").checked = false; ready();
    $("stop").disabled = $("turn").disabled = $("edges").disabled = true;
    $("heading").textContent = "What happened in the last game";
  }

  // ---- the list ----

  const clock = ms => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;
  const node = (tag, text, how) => { const e = document.createElement(tag); e.textContent = text; if (how) e.className = how; return e; };

  function show(got) {
    $("empty").hidden = !!got.events.length;
    $("file").textContent = `Saved in ${got.file}`;
    const list = $("list"), below = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
    if (list.querySelector("form")) { later = got; return; }  // somebody is typing a correction
    let n = 0;
    list.replaceChildren(...got.events.map(e => {
      const li = document.createElement("li"), at = Number(e.evidence.ref.slice(3)), d = e.data;
      li.append(node("time", clock(at)));
      if (e.kind === "turn") li.append(node("span", `Turn ${++n}`, "turn"));
      else if (d.lost_ms !== undefined) li.append(node("span", `Nothing came in for ${(d.lost_ms / 1000).toFixed(0)} seconds`, "hole"));
      else {
        const text = node("span", e.kind === "move" ? `${d.actor_text ? d.actor_text + " used " : ""}${d.move}` : d.text);
        if (e.kind === "move") text.append(node("small", "corrected by you"));
        const fix = node("button", "Correct", "fix");
        fix.setAttribute("aria-label", `Correct: ${text.firstChild.textContent}`);
        fix.onclick = () => ask(li, e);
        li.append(text, fix);
      }
      return li;
    }));
    if (below) list.scrollTop = list.scrollHeight;
    if (delays.length) {
      const s = [...delays].sort((a, b) => a - b);
      $("pace").textContent = `Messages are here ${(s[Math.floor(s.length / 2)] / 1000).toFixed(1)} seconds after they appear${reader.waiting() > 3 ? `, and ${reader.waiting()} are waiting` : ""}.`;
    }
  }

  let later = null;
  function ask(li, e) {
    if (li.querySelector("form")) return;
    const form = document.createElement("form"), known = /^(.+?) used (.+?)[!.]*$/.exec(e.data.text || "") || [];
    const box = (name, value) => { const i = document.createElement("input"); i.type = "text"; i.value = value || ""; i.placeholder = name; i.setAttribute("aria-label", name); i.maxLength = 60; return i; };
    const who = box("Who", e.data.actor_text || known[1]), move = box("Move", e.data.move || known[2]);
    const save = node("button", "Save", "go"), no = node("button", "Cancel", "plain");
    no.type = "button";
    const close = got => { form.remove(); const g = got || later; later = null; if (g) show(g); };
    form.append(who, move, save, no);
    no.onclick = () => close();
    form.onsubmit = async v => {
      v.preventDefault();
      if (!move.value.trim()) { move.focus(); return; }
      try { close(await post("correct", {id: e.id, move: move.value, actor: who.value})); } catch (x) { $("pace").textContent = `Not saved (${x.message}).`; }
    };
    li.append(form); move.focus(); move.select();
  }

  // ---- the speed test ----

  const WHO = ["Garchomp", "The opposing Whimsicott", "Incineroar", "The opposing Regidrago", "Primarina", "The opposing Kingambit"];
  const DID = ["used Tailwind!", "used Dragon Energy!", "used Protect!", "fainted!", "used Hyper Voice!", "used Sucker Punch!", "was burned!", "used Earthquake!", "used Moonblast!", "used Fake Out!"];

  async function test(n) {
    $("test").disabled = true;
    const c = document.createElement("canvas"), p = c.getContext("2d"), truth = [], rows = [], start = performance.now(), t = () => Math.round(performance.now() - start);
    c.width = 1280; c.height = 592;
    const own = W.pace(), whole = {x: 0, y: 0, w: 1, h: 1};
    const q = W.queue(async ({blob, at}) => { const {text} = await post("read", blob); if (text) rows.push([at, t(), text]); });
    let text = "", tick = 0;
    // a moving picture behind the letters, as in a game
    const draw = () => {
      tick++;
      for (let i = 0; i < 8; i++) { p.fillStyle = `hsl(${120 + 12 * i} 30% ${22 + 4 * ((tick + i) % 5)}%)`; p.fillRect(i * 160, 0, 160, 592); }
      p.fillStyle = "rgba(20,24,40,.72)"; p.fillRect(240, 390, 800, 70);
      if (text) { p.fillStyle = "#fff"; p.font = "600 27px 'Segoe UI', Arial, sans-serif"; p.textBaseline = "middle"; p.fillText(text, 285, 425); }
      const seen = look(c, 1280, 592, whole), send = own.look(seen, t());
      if (send && !send.blank) picture(seen).then(blob => q.add({blob, at: send.at}).catch(e => { $("wrong").textContent = `Reading failed: ${e.message}`; }));
    };
    const timer = setInterval(draw, EVERY);
    for (let i = 0; i < n; i++) {
      $("result").textContent = `${n - i} messages to go`;
      text = `${WHO[i % WHO.length]} ${DID[(i * 7 + 3) % DID.length]}`;
      truth.push([t(), text]);
      await new Promise(r => setTimeout(r, 1100));
      text = "";
      await new Promise(r => setTimeout(r, 300));
    }
    clearInterval(timer);
    while (q.waiting()) await new Promise(r => setTimeout(r, 50));
    const got = await post("score", {truth, rows});
    $("result").textContent = got.right ? `${got.right} of ${got.shown} read exactly. Typically ${got.typical_ms} ms after they appeared, at worst about ${got.slow_ms} ms.` : `None of ${got.shown} was read.`;
    const exact = new Set(rows.map(r => r[2].replace(/[^a-z0-9]/gi, "").toLowerCase()));
    const bad = truth.map(x => x[1]).filter(x => !exact.has(x.replace(/[^a-z0-9]/gi, "").toLowerCase()));
    $("wrong").textContent = bad.length ? `Not read exactly: ${[...new Set(bad)].join(" ")}` : "";
    $("test").disabled = false;
  }

  // ---- the page ----

  const quick = Number(new URLSearchParams(location.search).get("quick"));  // for the automatic check
  $("practice").onchange = ready;
  $("start").onclick = start;
  $("stop").onclick = stop;
  $("edges").onclick = edges;
  $("turn").onclick = () => post("turn", {at: now()}).then(show).catch(e => { $("pace").textContent = e.message; });
  $("test").onclick = () => test(quick || 20).catch(e => { $("result").textContent = `The test stopped (${e.message}).`; $("test").disabled = false; });
  addEventListener("beforeunload", e => { if (running) e.preventDefault(); });
  if (!navigator.mediaDevices) trouble("Open this page with record_practice.cmd, in Chrome or Edge.");
  else { navigator.mediaDevices.addEventListener("devicechange", () => { if (!stream) { trouble(""); list(); } }); list(); }
})();
