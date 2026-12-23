// Offline #37 benchmark. Showdown resolves legal commands, ties, rolls and field timers.
'use strict';
const {Battle} = require('../pokemon-showdown/dist/sim');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const profiles = {
  balanced: ['Modest', 32, 4, 2],
  fast: ['Timid', 0, 32, 2],
  bulky: ['Modest', 32, 0, 16],
  tie: ['Modest', 20, 12, 2],
};
function setup(profile, seed) {
  const [nature,hp,spe,spd] = profiles[profile];
  const mon = (species,ability,item,moves,nature,evs) =>
    ({species,ability,item,moves:moves.split(' '),nature,evs,level:50});
  const team = [
    mon('Meganium-Mega','Mega Sol','Meganiumite','weatherball dazzlinggleam solarbeam protect','Modest',{hp:32,spa:32,spd:2}),
    mon('Farigiraf','Armor Tail','Mental Herb','psychic hypervoice trickroom protect','Quiet',{hp:32,spa:32,spd:2}),
    mon('Pelipper','Drizzle','Focus Sash','weatherball hurricane tailwind protect','Modest',{spa:32,spe:32,hp:2}),
  ];
  const foe = mon('Archaludon','Stamina','Chople Berry','electroshot flashcannon dragonpulse aurasphere',nature,{hp,spe,spd,spa:66-hp-spe-spd});
  const b = new Battle({formatid:'gen9championsvgc2026regma',seed:[123,345,seed,891]});
  b.setPlayer('p1',{name:'P1',team});
  b.setPlayer('p2',{name:'P2',team:[foe,mon('Sneasler','Unburden','','protect','Jolly',{})]});
  b.makeChoices('team 123','team 12');
  const gone = b.p2.active[1];
  gone.hp = 0;
  gone.fainted = true;
  gone.isActive = false;
  b.p2.pokemonLeft = 1;
  b.p1.pokemon.forEach((p,i)=>{p.hp = Math.ceil(p.maxhp * [.26,.38,.06][i]);});
  b.field.setWeather('raindance', b.p1.pokemon[2], b.dex.abilities.get('drizzle'));
  b.field.weatherState.duration = 3;
  b.turn = 6;
  b.makeRequest('move');
  return b;
}
function play(b, a, r) {
  if (!b.p1.choose(a) || !b.p2.choose(r)) throw Error([a,r,b.p1.choice.error,b.p2.choice.error].join(' / '));
  b.commitChoices();
  if (b.requestState === 'switch') b.makeChoices('default','');
}
module.exports = {setup, play, commands, profiles, trial};

function commands(b) {
  const options = b.p1.activeRequest.active.map(({moves},i) => {
    const list = ['switch 3'];
    for (const m of moves) {
      if (m.disabled) continue;
      // Targeting the empty enemy slot redirects to the only foe.
      for (const suffix of m.target === 'normal' ? [' 1',' -'+(2-i)] : [''])
        list.push('move '+m.id+suffix);
    }
    return list;
  });
  return options[0].flatMap(x=>options[1].filter(y=>x!==y || x!=='switch 3').map(y=>x+', '+y));
}

// Fixed continuation policies, independent of the opponent's pending choice.
// Cut off after T8 and count unresolved positions separately.
function trial(profile,seed,a,r) {
  const b=setup(profile,seed);
  play(b,a,r);
  const damage=100*(1-b.p2.active[0].hp/b.p2.active[0].maxhp);
  const actions=b.log.filter(x=>/^\|move\|p1/.test(x) && !/Protect|Trick Room/.test(x)).length;
  while (!b.ended && b.turn<=8) {
    const active=b.p1.active;
    const moves=active.map(p=>p.fainted?'pass':'move 1 1').join(', ');
    const slot=active.findIndex(p=>!p.fainted && p.ability==='megasol');
    const target=slot<0?active.findIndex(p=>!p.fainted):slot;
    const attack=slot>=0?'flashcannon':b.field.weather?'electroshot':'dragonpulse';
    const turn=b.turn;
    play(b,moves,'move '+attack+' '+(target+1));
    assert(b.ended || b.turn>turn);
  }
  const result={win:Number(b.winner==='P1'),open:Number(!b.ended),damage,actions};
  b.destroy();
  return result;
}

function compare(n) {
  const sample=setup('balanced',1);
  const replies=sample.p2.activeRequest.active[0].moves.flatMap(m=>[1,2].map(i=>'move '+m.id+' '+i));
  return commands(sample).map(action=>{
    const cells=replies.map(reply=>{
      let wins=0,open=0,min=100,max=0,hits=0,total=0;
      const rates={};
      for(const profile of Object.keys(profiles)){
        let w=0;
        for(let i=0;i<n;i++){
          const t=trial(profile,i+1,action,reply);
          wins+=t.win; w+=t.win; open+=t.open; total++;
          min=Math.min(min,t.damage); max=Math.max(max,t.damage);
          hits+=t.actions;
        }
        rates[profile]=w/n;
      }
      return {reply,rate:wins/total,open:open/total,min,max,hits:hits/total,rates};
    });
    const mean=cells.reduce((a,c)=>a+c.rate,0)/cells.length;
    return {action,cells,mean,worst:Math.min(...cells.map(c=>c.rate))};
  }).sort((a,b)=>b.mean-a.mean || b.worst-a.worst);
}
if(require.main===module){
  const n=Number(process.argv[2]||8);
  assert(Number.isInteger(n)&&n>0&&n<65536);
  const rows=compare(n);
  fs.writeFileSync(process.argv[3]||'endgame37.json',JSON.stringify({n,rows}));
}
