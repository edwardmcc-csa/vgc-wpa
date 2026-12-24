// The practice page in a real browser (#16), at a phone's and a desktop's size.
//   node practice/check.cjs [PAGE.html]     a page wpa.exercises made; else the example
"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright-core");

(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME || undefined});
  const page = pathToFileURL(process.argv[2] ? path.resolve(process.argv[2]) : path.join(__dirname, "index.html")).href;
  try {
    for (const [name, options] of [
      ["phone", {viewport: {width: 375, height: 812}, isMobile: true, hasTouch: true}],
      ["small phone", {viewport: {width: 320, height: 568}, isMobile: true, hasTouch: true}],
      ["desktop", {viewport: {width: 1280, height: 900}}],
    ]) {
      const context = await browser.newContext(options);
      const p = await context.newPage();
      const wrong = [];
      p.on("pageerror", e => wrong.push(e.message));
      p.on("request", r => { if (!/^(file|data|blob):/.test(r.url())) wrong.push("fetched " + r.url()); });
      await p.goto(page);
      const fits = async () => assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ": wider than the screen");
      const text = id => p.locator("#" + id).innerText();

      assert.match(await text("count"), /1 of 1 due today/);
      await fits();
      await p.click("#start");
      assert.match(await text("turn"), /Turn 2\. What do you do\?/);
      assert.equal(await p.isVisible("#answer"), false);
      // nothing on the screen says which is right, before an answer
      const before = await p.locator("main").innerText();
      assert.doesNotMatch(before, /\b(right|wrong|best|wins?|points)\b/i);
      assert.doesNotMatch(before, /gen9/);
      await fits();
      for (const b of await p.locator("button:visible").all()) {
        assert((await b.boundingBox()).height >= 44, name + ": too small to touch");
      }

      // a wrong one: said so, the right ones shown, back tomorrow
      const options2 = p.locator(".option");
      const answers = await p.evaluate(() => JSON.parse(document.getElementById("exercises").textContent).exercises[0].answer.choices);
      const names = await options2.allInnerTexts();
      await options2.nth(names.findIndex(n => !answers[n].accepted)).click();
      assert.equal(await text("verdict"), "Not the best here");
      assert.match(await text("when"), /again in 1 day\./);
      assert.match(await text("table"), /your answer/);
      assert.match(await text("table"), /what you did in the game/);
      assert.equal(await options2.first().isDisabled(), true);
      await fits();

      // it is not due again today, and the browser remembers that
      await p.click("#more");
      assert.match(await text("count"), /Nothing is due today/);
      assert.match(await text("next"), /due in 1 day\./);
      await p.waitForTimeout(500);
      await p.reload();
      assert.match(await text("count"), /Nothing is due today/);

      // practising it anyway, with the second right answer
      await p.click("#again");
      const right = (await p.locator(".option").allInnerTexts()).filter(n => answers[n].accepted);
      assert(right.length >= 2, "the example has more than one right answer");
      for (const n of right) {
        await p.locator(".option", {hasText: n}).first().click();
        assert.equal(await text("verdict"), "Right");
        await p.click("#stop");
        await p.click("#again");
      }
      assert.deepEqual(wrong, [], name);
      await context.close();
    }
    console.log("practice page ok");
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
