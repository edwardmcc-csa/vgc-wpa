// The practice page's rules (#16), without a browser.
"use strict";
const assert = require("node:assert/strict");
const {due, after, verdict, today} = require("./practice.js");

const days = {wrong: 1, right: [2, 4, 8, 16, 30]};
const all = [{id: "b"}, {id: "a"}, {id: "c"}];

// new ones first, then the one waiting longest; not one whose day has not come
assert.deepEqual(due(all, {}, 100).map(x => x.id), ["a", "b", "c"]);
assert.deepEqual(due(all, {a: {streak: 1, due: 99}, b: {streak: 1, due: 90}, c: {streak: 1, due: 101}}, 100).map(x => x.id), ["b", "a"]);

// right in a row: 2, 4, 8, 16, 30, 30 days; wrong: tomorrow, and from the start again
let one;
const seen = [];
for (let i = 0; i < 6; i++) { one = after(one, true, days, 100); seen.push(one.due - 100); }
assert.deepEqual(seen, [2, 4, 8, 16, 30, 30]);
assert.deepEqual(after(one, false, days, 100), {streak: 0, due: 101});
assert.deepEqual(after(after(one, false, days, 100), true, days, 101), {streak: 1, due: 103});

const answer = {choices: {
  best: {win: 0.6, behind: 0, accepted: true},
  close: {win: 0.58, behind: 0.02, accepted: true},
  bad: {win: 0.4, behind: 0.2, accepted: false},
}};
assert.equal(verdict(answer, "best")[0], "Right");
assert.match(verdict(answer, "close")[1], /too close to the best to tell apart\.$/);
assert.match(verdict(answer, "bad")[1], /40% of the time, 20 points less/);

// a day is the calendar's, also when the clocks change
assert.equal(today(new Date(2026, 2, 9, 0, 30)) - today(new Date(2026, 2, 8, 23, 30)), 1);
console.log("practice rules ok");
