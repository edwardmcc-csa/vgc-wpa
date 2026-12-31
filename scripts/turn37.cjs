"use strict";
const {setup,play,commands,profiles,trial}=require("./endgame37.cjs");
const assert=require("node:assert/strict");

// Use visible weather, typing and move properties only. Showdown resolves actual rolls.
function attack(b,p,foe) {
  if (!p || p.fainted) return "pass";
  const rain=b.field.weather==="raindance" && p.ability!=="megasol";
  const sun=p.ability==="megasol" || b.field.weather==="sunnyday";
  const candidates=p.moveSlots.filter(m=>m.pp && !m.disabled).map(slot=>{
    const m=b.dex.moves.get(slot.id);
    if(m.category==="Status") return null;
    let type=m.type,power=m.basePower,acc=m.accuracy===true?1:m.accuracy/100;
    if(m.id==="weatherball" && (sun||rain)) {type=sun?"Fire":"Water";power*=2;}
    if(m.id==="hurricane") acc=rain?1:sun ? 0.5 : acc;
    if(m.id==="solarbeam" && !sun) power=0;
    const factor=(p.hasType(type)?1.5:1)*((rain&&type==="Water")||(sun&&type==="Fire")?1.5:1);
    const value=b.dex.getImmunity(type,foe)?power*factor*acc*2**b.dex.getEffectiveness(type,foe):0;
    return {value,command:"move "+m.id+(m.target==="normal"?" 1":"")};
  }).filter(Boolean);
  return candidates.sort((a,b)=>b.value-a.value)[0].command;
}

function simulate(profile,seed,action,reply) {
  const b=setup(profile,seed);
  const start=b.log.length;
  try {
    play(b,action,reply);
    const damage=100*(1-b.p2.active[0].hp/b.p2.active[0].maxhp);
    while(!b.ended && b.turn<=8){
      const active=b.p1.active;
      const choice=active.map(p=>attack(b,p,b.p2.active[0])).join(", ");
      // Keep the baseline opponent policy fixed for a paired comparison.
      const slot=active.findIndex(p=>!p.fainted && p.ability==="megasol");
      const target=slot<0?active.findIndex(p=>!p.fainted):slot;
      const move=slot>=0?"flashcannon":b.field.weather?"electroshot":"dragonpulse";
      const turn=b.turn;
      play(b,choice,"move "+move+" "+(target+1));
      assert(b.ended || b.turn>turn);
    }
    const trace=b.log.slice(start).filter(x=>/^\|(turn|move|faint|switch|-boost|-fieldstart|-fieldend)\|/.test(x));
    const attacks=trace.filter(x=>x.startsWith("|move|p1")&&!/Protect|Trick Room/.test(x)).length;
    return {win:Number(b.winner==="P1"),open:Number(!b.ended),damage,attacks,trace};
  } finally {b.destroy();}
}
function score(row,move,first){
  const [a,b]=row.cells.slice(2*move,2*move+2);
  return (a.wins*first+b.wins*(1-first))/a.n;
}
function run(n){
  assert(Number.isInteger(n)&&n>0&&n<=256);
  const start=Date.now(),sample=setup("balanced",1);
  const replies=sample.p2.activeRequest.active[0].moves.flatMap(m=>[1,2].map(i=>"move "+m.id+" "+i));
  const openings=commands(sample);
  sample.destroy();
  const rows=openings.map(action=>{
    const cells=replies.map(reply=>{
      const c={reply,n:0,wins:0,baseline:0,open:0,min:100,max:0,low:Infinity,high:0,profiles:{}};
      for(const profile of Object.keys(profiles)){
        let wins=0;
        for(let i=1;i<=n;i++){
          const t=simulate(profile,i,action,reply);
          c.baseline+=trial(profile,i,action,reply).win;
          if(!c.n)c.trace=t.trace;
          c.n++; c.wins+=t.win; wins+=t.win; c.open+=t.open;
          c.low=Math.min(c.low,t.attacks);c.high=Math.max(c.high,t.attacks);
          c.min=Math.min(c.min,t.damage);c.max=Math.max(c.max,t.damage);
        }
        c.profiles[profile]=wins/n;
      }
      return c;
    });
    return {action,cells};
  });
  return {rows,n,seconds:(Date.now()-start)/1000};
}
module.exports={run,score,simulate};
if(require.main===module){
  const fs=require("node:fs");
  const output=run(Number(process.argv[2]||4));
  if(process.argv.includes("--sample")){
    output.rows=output.rows.filter(r=>/^(move weatherball 1, move (psychic 1|trickroom)|move (dazzlinggleam|protect), move trickroom)$/.test(r.action));
    assert.equal(output.rows.length,4);
  }
  fs.writeFileSync(process.argv[3]||"turn37-data.js","const results="+JSON.stringify(output)+";\n");
  console.log(output.rows.length,output.seconds);
}
