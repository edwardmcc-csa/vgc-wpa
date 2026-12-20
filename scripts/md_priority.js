// Oracle for tests/test_md_priority.py. Only deterministic observations leave Node.
const {Battle} = require('../pokemon-showdown-md/dist/sim');
const [terrain, reply, targetSpecies='incineroar', guard='none'] = process.argv.slice(2);
const battle = new Battle({formatid: 'gen9championsvgc2026regmd', seed: [1, 2, 3, 4]});
const species = ['Garchomp', 'Kingambit', 'Incineroar', 'Whimsicott'];
const abilities = ['Rough Skin', 'Defiant', 'Blaze', 'Infiltrator'];
if (targetSpecies === 'skarmory') {
    species[2] = 'Skarmory';
    abilities[2] = 'Sturdy';
}
if (guard === 'armortail') {
    species[3] = 'Farigiraf';
    abilities[3] = 'Armor Tail';
}
const moves = ['protect', 'suckerpunch', reply, 'protect'];
for (const side of ['p1', 'p2']) {
    const team = species.map((name, i) => ({
        species: name, ability: abilities[i], level: 50, moves: [moves[i]],
    }));
    battle.setPlayer(side, {name: side, team});
}
battle.makeChoices('team 1234', 'team 3412');
if (terrain) battle.field.setTerrain(terrain, battle.p1.active[0]);
const target = battle.p2.active[0];
const before = target.hp;
battle.makeChoices('move 1, move 1 1', ['knockoff','ironhead'].includes(reply) ? 'move 1 2, move 1' : 'move 1, move 1');
if (battle.turn !== 2 || battle.field.terrain !== terrain ||
    !battle.log.some(line => line.startsWith('|move|p1b: Kingambit|Sucker Punch|'))) {
    throw new Error('Unexpected simulator state: ' + battle.log.slice(-15).join('\n'));
}
const active = [...battle.p1.active, ...battle.p2.active];
console.log(JSON.stringify({
    target: target.species.id,
    guard: battle.p2.active[1].ability === 'armortail' ? 'armortail' : 'none',
    hit: target.hp < before,
    turns: terrain ? battle.field.terrainState.duration : 0,
    slots: active.map(mon => ({
        damaged: mon.hp < mon.maxhp,
        fainted: mon.fainted,
        attack: mon.boosts.atk,
        status: mon.status,
    })),
}));
