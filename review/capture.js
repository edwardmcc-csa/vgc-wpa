"use strict";
function load(input) {
  const original = input.reviewVersion === 1 ? input.original : input;
  const raw = original.capture || original;
  if (!Array.isArray(raw.events) || !raw.events.length) throw Error("Choose a JSON capture with events.");
  const session = {reviewVersion:1, original, history:[]};
  for (const e of raw.events) {
    if (!e.data || !e.kind || !Number.isFinite(time(e)) || time(e)<0) throw Error("Missing timed evidence.");
  }
  if (input.reviewVersion===1) for (const h of input.history) correct(session,h.index,h.change);
  return session;
}
function time(e) {
  return e.ms ?? Number(/^ms:(\d+)$/.exec(e.evidence?.ref)?.[1]);
}
function events(s) { return (s.original.capture || s.original).events; }
function correct(s,index,change) {
  if (!Number.isInteger(index) || !events(s)[index]) throw Error("Choose an event.");
  if (change.targets != null && !Array.isArray(change.targets)) throw Error("Invalid targets.");
  for (const slot of [change.actor,...(change.targets||[])]) {
    if (slot!=null && !/^p[12]:[1-6]$/.test(slot)) throw Error("Use slots like p1:2 or p2:1.");
  }
  s.history.push({index,change:{...change}});
}
function project(s) {
  const byIndex = new Map();
  for (const h of s.history) byIndex.set(h.index,{...byIndex.get(h.index),...h.change});
  let known={}, turn=0, dirty=false;
  return events(s).map((event,index)=>{
    const e={...event,ms:time(event),data:{...event.data}};
    const patch=byIndex.get(index);
    if (patch) {
      dirty=true;
      if ("actor" in patch) e.actor=patch.actor;
      if ("targets" in patch) e.targets=patch.targets;
      if ("move" in patch) e.data.move=patch.move;
    }
    if (turn && e.turn>turn+1) known={};
    turn=e.turn||turn;
    if (e.actor && /^p[12]:[1-6]$/.test(e.actor)) {
      const mon={...known[e.actor]};
      if (e.kind==="hp") mon.hp=[e.data.lower,e.data.upper];
      if (e.kind==="faint") mon.hp=[0,0];
      if (e.kind==="status") mon.status=e.data.status;
      if (Object.keys(mon).length) known={...known,[e.actor]:mon};
    }
    return {...e,known,dirty};
  });
}
// Who is in each slot, from the team preview: {"p1:3": "Rex (Registeel)"}.
function names(s) {
  const out={};
  for (const e of events(s)) {
    if (e.kind!=="preview" || !e.actor) continue;
    const {name,details}=e.data;
    out[e.actor]=name && details && name!==details ? name+" ("+details+")" : name||details||e.actor;
  }
  return out;
}
const short=(who,slot)=>slot ? (who[slot]||slot).replace(/ \(.*/,"") : "";
// One line for an event that is not a move.
function says(e) {
  const d=e.data;
  if (e.kind==="turn") return "Turn "+e.turn+" begins";
  if (e.kind==="hp") return "HP "+(d.display||Math.round(100*d.lower)+"–"+Math.round(100*d.upper)+"%");
  if (e.kind==="preview") return "team preview";
  return d.text||d.status||d.value||d.effect||d.name||e.kind;
}
if (typeof module!=="undefined") module.exports={load,correct,project,names,says};
if (typeof document!=="undefined") {
  const el=id=>document.getElementById(id);
  const video=document.querySelector("video");
  let session,rows,url,who={};
  const served=location.protocol!=="file:";
  el("how").hidden=served;
  const stamp=ms=>Math.floor(ms/60000)+":"+String(Math.floor(ms/1000)%60).padStart(2,"0");
  function open(input,index=0) {
    session=load(input);
    rows=project(session);
    who=names(session);
    el("moment").replaceChildren(...rows.map((e,i)=>new Option([stamp(e.ms),"T"+(e.turn||"?"),
      short(who,e.actor),e.data.move||(e.kind==="hp"||e.kind==="turn"?says(e):e.kind)].filter(Boolean).join(" · "),i)));
    el("names").textContent=Object.entries(who).map(([slot,name])=>slot+" "+name).join(" · ");
    el("moment").selectedIndex=index;
    el("panel").hidden=false;
    el("msg").textContent=session.history.length+" corrections. Export to keep changes.";
    render();
  }
  function render() {
    const i=el("moment").selectedIndex,e=rows[i],d=e.data;
    el("next").disabled=i===rows.length-1;
    el("jump").disabled=!url;
    el("actor").value=e.actor||"";
    el("move").value=d.move||"";
    el("targets").value=e.targets?.join(", ")||"";
    el("move").disabled=el("targets").disabled=e.kind!=="move";
    const slot=x=>who[x] ? who[x]+" "+x : x;
    const user=e.actor ? slot(e.actor) : (!e.dirty && d.actor_text)||"Unknown";
    const aimed=e.targets ? e.targets.map(slot).join(", ")||"no target" : "Target unknown";
    el("play").textContent=e.kind==="move" ? [d.phase||"Announced",user,d.move||"Unknown move","→",aimed].join(" ") : [e.actor||d.actor_text?user:"",says(e)].filter(Boolean).join(" · ");
    const original=session.original;
    const hints=(original.target_hints||[]).filter(h=>h.ms===e.ms);
    el("hint").textContent=e.dirty?"":hints.map(h=>"Possible target · "+(h.target_text||h.positions.join(", "))).join(" / ");
    const state=Object.entries(e.known).map(([slot,m])=>(short(who,slot)||slot)+" "+(m.hp?[...new Set(m.hp.map(h=>Math.round(100*h)))].join("–")+"%":"")+" "+(m.status||""));
    for (const r of original.opponent_hp||[]) if (Math.abs(e.ms-r.ms)<=2000) state.push("Nearby reading · "+r.position+" "+r.data.percent+"%");
    el("state").textContent=state.join(" · ")||"No confirmed slot readings.";
    const lines=e.dirty?[]:(d.alternatives||[]).filter(a=>a.legal===true);
    el("lines").textContent=lines.map(a=>a.move+" · "+(a.reply||"Opponent reply unknown")).join(" / ")||"No verified alternative supplied.";
    el("uncertain").textContent=(e.dirty?"Earlier analysis invalidated. ":"")+(e.turn_source==="decision_clock"?"Turn estimated from the clock. ":"")+"Win estimate withheld. This view cannot verify mechanics or simulate a corrected play.";
    el("audit").textContent=JSON.stringify({raw:events(session)[i],history:session.history.filter(h=>h.index===i)},null,2);
  }
  el("file").onchange=async ev=>{
    try {open(JSON.parse((await ev.target.files[0].text()).replace(/^\uFEFF/,"")));}
    catch(err){el("msg").textContent=err.message;}
    ev.target.value="";
  };
  el("demo").onclick=()=>open({events:[{ms:3500,turn:1,kind:"move",actor:"p1:1",targets:null,data:{move:"Flamethrower",alternatives:[{legal:true,move:"Protect",reply:"Blocks a direct hit but allows setup"}]}}]});
  el("movie").onchange=ev=>{
    if (!ev.target.files.length) return;
    if(url) URL.revokeObjectURL(url);
    video.src=url=URL.createObjectURL(ev.target.files[0]);
    video.hidden=false;
    el("jump").disabled=false;
    el("read").disabled=!served;
  };
  // The helper behind review_recording.cmd reads the video on this computer.
  const wait=ms=>new Promise(done=>setTimeout(done,ms));
  async function watch() {
    for (;;) {
      const now=await (await fetch("reading")).json();
      if (now.state==="failed") throw Error(now.why);
      if (now.state==="done") return now;
      const at=now.ms||0;
      if (video.duration) el("bar").value=at/1000/video.duration;
      el("msg").textContent="Reading "+stamp(at)+(video.duration?" of "+stamp(video.duration*1000):"")+" …";
      await wait(700);
    }
  }
  el("read").onclick=async()=>{
    const file=el("movie").files[0];
    el("read").disabled=el("movie").disabled=true;
    el("bar").hidden=false; el("bar").value=0;
    el("msg").textContent="Opening the video …";
    try {
      const sent=await fetch("read",{method:"POST",headers:{"X-Name":encodeURIComponent(file.name)},body:file});
      if (!sent.ok) throw Error((await sent.json()).why);
      const got=await watch(), n=got.summary;
      const first=got.record.events.findIndex(e=>e.turn>0);
      open(got.record,Math.max(0,first));
      el("msg").textContent="Read "+n.turns+" turns and "+n.moves+" moves."+
        (n.moves_without_target||n.moves_without_user ? " Look at "+(n.moves_without_target+n.moves_without_user)+" with something unknown." : "")+
        " Saved as "+got.kept;
    } catch(err) {el("msg").textContent="Not read: "+err.message;}
    el("bar").hidden=true;
    el("read").disabled=el("movie").disabled=false;
  };
  video.onerror=()=>el("msg").textContent="Try a browser-compatible H.264 MP4.";
  el("jump").onclick=async()=>{
    const seconds=rows[el("moment").selectedIndex].ms/1000;
    if(seconds>video.duration) {el("msg").textContent="Check the video length.";return;}
    video.currentTime=Math.max(0,seconds-1);
    try {await video.play();} catch {el("msg").textContent="Press play or choose an H.264 MP4.";}
  };
  el("moment").onchange=render;
  el("next").onclick=()=>{el("moment").selectedIndex++;render();};
  el("save").onclick=()=>{
    const i=el("moment").selectedIndex;
    const patch={actor:el("actor").value.trim()||null};
    if(rows[i].kind==="move"){
      patch.move=el("move").value.trim();
      patch.targets=el("targets").value.trim()?el("targets").value.split(",").map(x=>x.trim()):null;
    }
    try{correct(session,i,patch);open(session,i);}catch(err){el("msg").textContent=err.message;}
  };
  el("export").onclick=()=>{
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify(session)],{type:"application/json"}));
    a.download="capture-review.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  };
}
