// The other half of wpa/mechanics_diff.py (issue 3): Showdown's own battle, asked
// one JSON line at a time. It says what is legal, plays the same turn many times
// over from the same position, and reports the exact board each time.
//
//   {"cmd":"new","p1":packed,"p2":packed,"lead":{"p1":"1234","p2":"1234"},"seed":n}
//   {"cmd":"try","actions":{"p1":[...],"p2":[...]},"seeds":[...],"roll":0-15,"crit":false}
//   {"cmd":"go","actions":...,"seed":n,"roll":..,"crit":..}   plays it and moves on
//
// roll and crit (both optional) fix the damage roll and critical hits; every other
// chance stays Showdown's.
'use strict';
const path = require('path');
const root = path.resolve(process.argv[2] || 'pokemon-showdown-md');
const {Battle, PRNG, Teams} = require(path.join(root, 'dist/sim'));
const {State} = require(path.join(root, 'dist/sim/state'));
const format = process.argv[3] || 'gen9championsvgc2026regmd';
const SIDES = ['p1', 'p2'];
let battle = null;
let order = {}; // side -> set name -> place on the sheet

const place = mon => order[mon.side.id][mon.set.name];
const seedOf = n => [n & 0xffff, (n >>> 16) & 0xffff, 0x1234, 0x4321];
// who comes in when a side must pick: a stream of its own. Showdown's generator gives
// nearby seeds nearby draws, so a neighbour's seed would tie the pick to the turn's luck
const pickSeed = n => {
	const words = [];
	for (let i = 1; i <= 4; i++) {
		let x = Math.imul((n + Math.imul(i, 0x9e3779b9)) | 0, 0x85ebca6b);
		x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
		words.push((x ^ (x >>> 16)) & 0xffff);
	}
	return words;
};

function log(b) {
	const out = [];
	for (let i = 0; i < b.log.length; i++) {
		if (b.log[i].startsWith('|split|')) {
			out.push(b.log[i + 1]); // the side's own line: exact hit points
			i += 2;
		} else {
			out.push(b.log[i]);
		}
	}
	return out;
}

function board(b) {
	const sides = {};
	for (const side of b.sides) {
		const mons = [];
		for (const mon of side.pokemon) {
			const v = mon.volatiles;
			const boosts = {};
			for (const s of Object.keys(mon.boosts).sort()) if (mon.boosts[s]) boosts[s] = mon.boosts[s];
			const active = mon.isActive && !mon.fainted;
			mons[place(mon)] = {
				hp: mon.hp,
				maxhp: mon.maxhp,
				fainted: mon.fainted || !mon.hp,
				active,
				// it goes at the end of the turn (Emergency Exit) and has not gone yet
				leaving: !!(active && mon.switchFlag),
				slot: active ? 'ab'[side.active.indexOf(mon)] : '',
				status: mon.fainted ? '' : mon.status,
				boosts: active ? boosts : {},
				item: mon.item,
				mega: !!mon.species.isMega,
				species: mon.species.id,
				ability: active ? mon.ability : '',
				sub: active && v.substitute ? v.substitute.hp : 0,
				volatiles: active ? Object.keys(v).sort() : [],
			};
		}
		for (let i = 0; i < Object.keys(order[side.id]).length; i++) mons[i] = mons[i] || null;
		sides[side.id] = mons;
	}
	const f = b.field;
	const left = id => f.pseudoWeather[id] ? f.pseudoWeather[id].duration : 0;
	const conditions = {};
	for (const side of b.sides) {
		const c = {};
		for (const [id, s] of Object.entries(side.sideConditions)) c[id] = s.layers || s.duration || 1;
		conditions[side.id] = c;
	}
	return {
		sides,
		field: {
			weather: f.weather,
			weather_left: f.weather ? f.weatherState.duration || 0 : 0,
			terrain: f.terrain,
			terrain_left: f.terrain ? f.terrainState.duration || 0 : 0,
			trickroom: left('trickroom'),
			gravity: left('gravity'),
			sides: conditions,
		},
		ended: b.ended,
		winner: b.ended ? (SIDES[b.sides.findIndex(s => s.name === b.winner)] || 'tie') : null,
	};
}

function legal(b) {
	const out = {};
	for (const side of b.sides) {
		const asked = side.activeRequest && side.activeRequest.active;
		out[side.id] = side.active.map((mon, i) => {
			if (!mon || mon.fainted || !asked || !asked[i]) return null;
			if (mon.volatiles.commanding) return null; // inside Dondozo: nothing to choose
			const r = asked[i];
			const lock = mon.volatiles.twoturnmove || mon.volatiles.lockedmove;
			const loc = mon.lastMoveTargetLoc;
			const at = lock && loc && (loc > 0 ? side.foe : side).active[Math.abs(loc) - 1];
			return {
				idx: place(mon),
				locked: lock && r.moves.length === 1 ? {
					move: r.moves[0].id,
					target: at ? [loc > 0 ? 'foe' : 'ally', place(at)] : null,
				} : null,
				moves: r.moves.map(m => ({
					id: m.id,
					target: m.target || (b.dex.moves.get(m.id) || {}).target,
					// Imprison's is hidden from the request, and refused all the same
					disabled: !!m.disabled || mon.moveSlots.some(x => x.id === m.id && x.disabled),
				})),
				trapped: !!(mon.trapped || r.trapped),
				mega: !!(r.canMegaEvo || r.canMegaEvoX || r.canMegaEvoY),
			};
		});
	}
	out.inside = Object.fromEntries(b.sides.map(side => [
		side.id, side.active.filter(m => m && m.volatiles.commanding).map(place),
	]));
	out.bench = Object.fromEntries(b.sides.map(side => [
		side.id, side.pokemon.filter(m => !m.isActive && !m.fainted).map(place).sort(),
	]));
	return out;
}

function choice(b, side, actions) {
	const foe = side.foe;
	return side.active.map(mon => {
		const a = mon && !mon.fainted && actions.find(x => x.idx === place(mon));
		if (!a) return 'pass';
		if (a.kind === 'switch') {
			return 'switch ' + (1 + side.pokemon.findIndex(m => place(m) === a.to));
		}
		let text = 'move ' + a.move;
		if (mon.getLockedMove() && mon.lastMoveTargetLoc) return `${text} ${mon.lastMoveTargetLoc}`;
		if (a.target) {
			const [whose, idx] = a.target;
			const there = (whose === 'foe' ? foe : side).active.findIndex(m => m && place(m) === idx);
			if (there < 0) throw new Error('no such target ' + JSON.stringify(a));
			text += whose === 'foe' ? ` ${there + 1}` : ` -${there + 1}`;
		} else if ((b.dex.moves.get(a.move) || {}).target === 'adjacentAlly') {
			text += ` -${2 - side.active.indexOf(mon)}`; // its partner has fainted
		} else if ((b.dex.moves.get(a.move) || {}).target === 'adjacentAllyOrSelf') {
			text += ` -${1 + side.active.indexOf(mon)}`; // itself (Acupressure)
		}
		return text + (a.mega ? ' mega' : '');
	}).join(', ');
}

function fix(b, roll, crit) {
	if (Number.isInteger(roll)) {
		b.randomizer = function (base) {
			return this.trunc(this.trunc(base * (100 - roll)) / 100);
		};
	}
	if (typeof crit === 'boolean') {
		const real = b.actions.getDamage;
		b.actions.getDamage = function (source, target, move, quiet) {
			if (move && typeof move === 'object' && move.willCrit === undefined) move.willCrit = crit;
			return real.call(this, source, target, move, quiet);
		};
	}
}

function unfix(b) {
	delete b.randomizer;
	delete b.actions.getDamage;
}

const midTurn = b => b.requestState === 'switch' && b.queue.list.some(x => x.choice === 'residual');

function replacements(b, rng) {
	for (const side of b.sides) {
		if (!side.activeRequest || side.activeRequest.wait || side.isChoiceDone()) continue;
		const wanted = side.activeRequest.forceSwitch || [];
		let bench = side.pokemon.map((m, i) => [m, i]).filter(([m]) => !m.isActive && !m.fainted);
		const reviving = side.active.some(m => side.slotConditions[m.position].revivalblessing);
		if (reviving) bench = side.pokemon.map((m, i) => [m, i]).filter(([m]) => m.fainted);
		const picks = wanted.map(need => {
			if (!need || !bench.length) return 'pass';
			const [got] = bench.splice(rng.random(bench.length), 1);
			return 'switch ' + (got[1] + 1);
		});
		if (!side.choose(picks.join(', '))) throw new Error('replacement refused: ' + side.choice.error);
	}
	b.commitChoices();
}

function play(b, actions, rng) {
	for (const side of b.sides) {
		const text = choice(b, side, actions[side.id]);
		if (!side.choose(text)) throw new Error(`refused: ${side.id} ${text}: ${side.choice.error}`);
	}
	b.commitChoices();
	let guard = 0;
	while (!b.ended && midTurn(b) && guard++ < 12) replacements(b, rng);
}

const commands = {
	new(q) {
		battle = new Battle({formatid: format, seed: seedOf(q.seed)});
		order = {};
		for (const s of SIDES) {
			const team = Teams.unpack(q[s]);
			order[s] = Object.fromEntries(team.map((x, i) => [x.name || x.species, i]));
			battle.setPlayer(s, {name: s, team});
		}
		for (const s of battle.sides) {
			if (!s.choose('team ' + q.lead[s.id])) throw new Error('lead refused: ' + s.choice.error);
		}
		battle.commitChoices();
		return {log: log(battle), legal: legal(battle), board: board(battle)};
	},
	try(q) {
		const saved = JSON.stringify(State.serializeBattle(battle));
		const seen = new Map();
		for (const n of q.seeds) {
			const b = State.deserializeBattle(saved);
			b.prng = new PRNG(seedOf(n));
			fix(b, q.roll, q.crit);
			play(b, q.actions, new PRNG(pickSeed(n)));
			const key = JSON.stringify(board(b));
			const got = seen.get(key);
			if (got) got.n++;
			else seen.set(key, {n: 1, seed: n});
		}
		return {boards: [...seen].map(([k, v]) => ({...v, board: JSON.parse(k)}))};
	},
	go(q) {
		battle.prng = new PRNG(seedOf(q.seed));
		fix(battle, q.roll, q.crit);
		const rng = new PRNG(pickSeed(q.seed));
		const from = log(battle).length;
		play(battle, q.actions, rng);
		const end = board(battle);
		let guard = 0;
		while (!battle.ended && battle.requestState === 'switch' && guard++ < 12) replacements(battle, rng);
		unfix(battle);
		return {
			end, turn: log(battle).slice(from), log: log(battle), board: board(battle),
			legal: battle.ended ? null : legal(battle),
		};
	},
};

require('readline').createInterface({input: process.stdin}).on('line', line => {
	let answer;
	try {
		const q = JSON.parse(line);
		answer = commands[q.cmd](q);
	} catch (e) {
		answer = {error: String(e && e.stack || e).slice(0, 1500)};
	}
	process.stdout.write(JSON.stringify(answer) + '\n');
});
