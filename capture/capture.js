// The page of the capture check (#46). What it works out is in measure.js.
"use strict";
(() => {
  const M = window.Measure, $ = id => document.getElementById(id);
  const live = $("live"), old = $("old"), WIDE = 480;
  const paper = document.createElement("canvas"), pen = paper.getContext("2d", {willReadFrequently: true});
  let stream = null, chosen = null, crop = null, guard = null, seen = null, result = {}, again = 0, lastCount = 0;

  const clock = () => performance.timeOrigin + performance.now();
  const say = (id, text, how = "") => { $(id).textContent = text; $(id).className = "said " + how; };

  // a grey picture of what a video shows now, `WIDE` across or its own size
  function grey(video, wide = WIDE, part = null) {
    const vw = video.videoWidth, vh = video.videoHeight, p = part || {x: 0, y: 0, w: 1, h: 1};
    const w = Math.max(1, Math.round(wide || vw * p.w)), h = Math.max(1, Math.round(w * (vh * p.h) / (vw * p.w)));
    paper.width = w; paper.height = h;
    pen.drawImage(video, p.x * vw, p.y * vh, p.w * vw, p.h * vh, 0, 0, w, h);
    const d = pen.getImageData(0, 0, w, h).data, g = new Uint8Array(w * h);
    for (let i = 0; i < g.length; i++) g[i] = (d[4 * i] * 77 + d[4 * i + 1] * 150 + d[4 * i + 2] * 29) >> 8;
    return {g, w, h};
  }

  // ---- 1: the device ----

  async function list() {
    const all = await navigator.mediaDevices.enumerateDevices();
    const videos = M.order(all.filter(d => d.kind === "videoinput"));
    $("device").replaceChildren(...videos.map((d, i) => new Option(d.label || `Camera ${i + 1}`, d.deviceId)));
    $("show").disabled = !videos.length;
    trouble(videos.length ? "" : "No capture card or camera was found. Plug the card in; it appears here by itself.");
    return videos;
  }

  function trouble(text) { $("trouble").textContent = text; $("trouble").hidden = !text; }

  const WHY = {
    NotAllowedError: "The browser wasn't allowed to use it. Click the camera sign in the address bar, choose Allow, and press Show it again.",
    NotReadableError: "Another program is using it. Close OBS or the card's own program, or choose OBS Virtual Camera here.",
    NotFoundError: "It isn't plugged in any more.",
  };

  async function open(id) {
    stream?.getTracks().forEach(t => t.stop());
    stream = await navigator.mediaDevices.getUserMedia({audio: false, video: {
      ...(id ? {deviceId: {exact: id}} : {}), width: {ideal: 1920}, height: {ideal: 1080}, frameRate: {ideal: 60}}});
    const track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => { guard?.gone(clock()); });
    live.srcObject = stream;
    await live.play();
    const label = track.label;
    const found = (await list()).find(d => d.label === label);
    chosen = {deviceId: found ? found.deviceId : id, label};
    if (found) $("device").value = found.deviceId;
  }

  async function show() {
    trouble("");
    try { await open($("device").value); } catch (e) { trouble(WHY[e.name] || `It can't be shown (${e.message}).`); return; }
    result = {}; crop = null; seen = null; lastCount = 0;
    guard = M.watch(clock());
    for (const id of ["text", "frames", "delay"]) say(id, "");
    for (const id of ["find", "whole", "measure", "time"]) $(id).disabled = false;
    $("compare").disabled = !old.src;
    $("screen").hidden = false;
    await find();
    if (!looking) { looking = true; live.requestVideoFrameCallback(frame); setInterval(look, 500); }
  }

  // ---- every frame, and whether they still come ----

  let looking = false;
  const hears = new Set();
  function frame(now, about) {
    guard.frame(clock());
    const missed = lastCount && about.presentedFrames > lastCount ? about.presentedFrames - lastCount - 1 : 0;
    lastCount = about.presentedFrames;
    for (const hear of hears) hear(about, missed);
    live.requestVideoFrameCallback(frame);
  }

  async function look() {
    const lost = guard.look(clock()) === "lost";
    $("lost").hidden = !lost;
    if (!lost) return;
    $("lost").textContent = `Nothing comes in from ${chosen.label || "the device"}. Trying again by itself…`;
    if (clock() < again) return;
    again = clock() + 1500;
    const back = M.same(chosen, (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput"));
    if (back) { try { lastCount = 0; await open(back.deviceId); } catch { /* it is tried again */ } }
  }

  // ---- 2: the picture ----

  const pause = ms => new Promise(done => setTimeout(done, ms));

  async function find() {
    const some = [];
    let size = null;
    for (let i = 0; i < 4; i++) { const p = grey(live); some.push(p.g); size = p; await pause(120); }
    const r = M.picture(some, size.w, size.h);
    if (!r) { crop = null; $("frame").hidden = true; say("picture", "The picture is black. Is the console on? A phone app that forbids copying also looks like this.", "poor"); return tell(); }
    use({x: r.x / size.w, y: r.y / size.h, w: r.w / size.w, h: r.h / size.h});
  }

  function use(part) {
    crop = part;
    const w = Math.round(crop.w * live.videoWidth), h = Math.round(crop.h * live.videoHeight);
    Object.assign($("frame").style, {left: 100 * crop.x + "%", top: 100 * crop.y + "%", width: 100 * crop.w + "%", height: 100 * crop.h + "%"});
    $("frame").hidden = false;
    seen = {width: live.videoWidth, height: live.videoHeight, crop};
    result.picture = {w, h, shape: M.shape(w, h)};
    say("picture", `${w} by ${h}: ${M.shape(w, h)}.`);
    tell();
  }

  // ---- 3: the text ----

  const strip = part => ({x: part.x + part.w * 0.1, y: part.y + part.h * 0.66, w: part.w * 0.8, h: part.h * 0.32});

  function compare() {
    const size = M.picture([grey(old).g], WIDE, Math.round(WIDE * old.videoHeight / old.videoWidth));
    if (!size || !crop) { say("text", "One of the two pictures is black here. Move the recording to a message.", "poor"); return; }
    const oh = Math.round(WIDE * old.videoHeight / old.videoWidth);
    const theirs = strip({x: size.x / WIDE, y: size.y / oh, w: size.w / WIDE, h: size.h / oh});
    $("pair").hidden = false;
    const both = [[live, strip(crop), "now"], [old, theirs, "then"]].map(([video, part, id]) => {
      const p = grey(video, 960, part), c = $(id);
      c.width = p.w; c.height = p.h; c.getContext("2d").drawImage(paper, 0, 0);
      return M.sharpness(p.g, p.w, p.h);
    });
    if (!both[1]) { say("text", "There is nothing to read at the bottom of the recording here.", "poor"); return; }
    result.sharp = Math.round(100 * both[0] / both[1]) / 100;
    say("text", `${M.crisp(result.sharp)} Can you read both yourself?`);
    tell();
  }

  // ---- 4: half a minute ----

  async function measure(ms) {
    const times = [];
    let first = null;
    const hear = (about, missed) => {
      const t = about.mediaTime * 1000;
      if (times.length && t <= times.at(-1)) { times.length = 0; first = null; }  // it was plugged in again
      // frames that came while this page was busy were not lost by the card
      if (missed && times.length) { const from = times.at(-1); for (let i = 1; i <= missed; i++) times.push(from + (t - from) * i / (missed + 1)); }
      times.push(t); first ??= t;
    };
    $("measure").disabled = true;
    hears.add(hear);
    for (let left = Math.round(ms / 1000); left > 0; left--) { say("frames", `${left} seconds left`); await pause(1000); }
    hears.delete(hear);
    $("measure").disabled = false;
    result.frames = M.frames(times);
    result.losses = guard.losses();
    const now = crop && {width: live.videoWidth, height: live.videoHeight, crop: seen.crop};
    const f = result.frames;
    say("frames", f ? `${f.fps} frames a second, ${f.missed} missed, longest wait ${f.longest} ms.` : "Too few frames came to say anything.", f ? "" : "poor");
    if (now && M.changed(seen, now)) await find();
    tell();
  }

  // ---- 5: the delay ----

  let phone = null;   // a phone that shows the clock: its page's share of the screen
  async function time(ms) {
    phone = await fetch("phone").then(r => r.json()).then(p => p.size).catch(() => null);
    const got = [], game = {crop, seen, picture: result.picture, said: $("picture").textContent};
    $("time").disabled = true;
    say("delay", "Looking for the clock…");
    await find();
    const hear = () => {
      if (!crop) return;
      const p = grey(live, 480, crop), now = clock();
      const e = M.EDGE, own = M.read(p.g, p.w, p.h, {x: p.w * e, y: p.h * e, w: p.w * (1 - 2 * e), h: p.h * (1 - 2 * e)});
      const shown = own ?? (phone && M.search(p.g, p.w, p.h, phone));
      if (shown !== null) { const d = M.behind(shown, now); if (d < 10000) got.push(d); }
    };
    hears.add(hear);
    await pause(ms);
    hears.delete(hear);
    $("time").disabled = false;
    result.delay = M.delay(got);
    const d = result.delay;
    if (d && game.picture) {  // the clock was measured, not the game: its picture stays
      ({crop, seen} = game); result.picture = game.picture; say("picture", game.said);
    }
    say("delay", d ? `${Math.round(d.typical)} ms, at worst about ${Math.round(d.slow)} ms (${d.readings} readings).` : "The clock can't be read. It must fill the screen that the card shows, with nothing in front of it.", d ? "" : "poor");
    tell();
  }

  // ---- 6: the result ----

  const HOW = {good: ["Good", "good"], poor: ["Not good enough", "poor"], "not measured": ["Not measured yet", "open"]};

  function tell() {
    if (guard && result.frames) result.losses = guard.losses();
    $("result").replaceChildren(...M.judge(result).map(r => {
      const tr = document.createElement("tr");
      [r.name, HOW[r.says][0], r.why].forEach((text, i) => {
        const cell = document.createElement(i ? "td" : "th");
        cell.textContent = text;
        if (i === 1) cell.className = "said " + HOW[r.says][1];
        tr.append(cell);
      });
      return tr;
    }));
    $("keep").disabled = !result.picture;
  }

  function devices(kept) {
    $("others").hidden = !kept.length;
    $("devices").replaceChildren(...kept.map(k => {
      const tr = document.createElement("tr");
      const f = k.frames, d = k.delay, l = k.losses;
      [k.device, k.picture ? `${k.picture.w} by ${k.picture.h}` : "", k.sharp ? `${Math.min(100, Math.round(100 * k.sharp))}% as crisp` : "",
        f ? `${f.fps} a second, ${(100 * f.share).toFixed(1)}% missed` : "", d ? `${Math.round(d.typical)} ms` : "", l ? (l.times === 0 ? "never" : l.times === 1 ? "once" : `${l.times} times`) : ""]
        .forEach((text, i) => { const c = document.createElement(i ? "td" : "th"); c.textContent = text || "not measured"; tr.append(c); });
      return tr;
    }));
  }

  async function keep() {
    const body = JSON.stringify({device: chosen.label || "unnamed", ...result, crop});
    try {
      const got = await fetch("kept", {method: "POST", headers: {"Content-Type": "application/json"}, body});
      if (!got.ok) throw new Error(await got.text());
      devices(await got.json());
      $("kept").textContent = "Kept. Another card or cable can be measured now and compared.";
    } catch (e) { $("kept").textContent = `It couldn't be kept (${e.message}). Was this page opened with check_capture.cmd?`; }
  }

  // ---- the page ----

  $("show").onclick = show;
  $("find").onclick = find;
  $("whole").onclick = () => use({x: 0, y: 0, w: 1, h: 1});
  $("recording").onchange = e => {
    const f = e.target.files[0];
    if (!f) return;
    old.src = URL.createObjectURL(f); old.hidden = false;
    $("compare").disabled = !stream;
  };
  old.onerror = () => say("text", "The browser can't play this recording. MP4 works best.", "poor");
  $("compare").onclick = compare;
  const quick = new URLSearchParams(location.search).get("quick");  // for the automatic check
  $("measure").onclick = () => measure(quick ? 3000 : 30000);
  $("clock").onclick = () => window.open("clock.html", "clock", "popup,width=640,height=400");
  $("time").onclick = () => time(quick ? 1500 : 5000);
  $("keep").onclick = keep;
  tell();
  if (!navigator.mediaDevices) trouble("Open this page with check_capture.cmd, in Chrome or Edge.");
  else {
    navigator.mediaDevices.addEventListener("devicechange", () => { if (!stream) list(); });
    list();
  }
  fetch("phone").then(r => r.json()).then(p => {
    if (p.url) { $("phone").hidden = false; $("address").textContent = p.url; }
  }).catch(() => {});
  fetch("kept").then(r => r.ok ? r.json() : []).then(devices).catch(() => {});
})();
