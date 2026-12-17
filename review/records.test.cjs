const assert = require("node:assert/strict");
const {readGame, percent} = require("./records.js");
const row = {turn:1, role:"p1", before:.7, after:.6};
assert.equal(readGame(JSON.stringify(row))[0].turn,1);
assert.equal(readGame(JSON.stringify([row,row])).length,2);
assert.equal(percent(.7),"70%");
assert.equal(percent(null),"Unknown");
assert.throws(()=>readGame('{"after":2}'));
assert.throws(()=>readGame('[]'));

const exported = {schema:"vgc-review-1",model:"v1",records:[row]};
assert.deepEqual(readGame(JSON.stringify(exported)), [row]);
assert.throws(()=>readGame(JSON.stringify({...exported, schema:"future"})));
