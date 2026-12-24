const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try {
    for (const width of [375, 1280]) {
      const p = await browser.newPage({viewport:{width,height:800}});
      await p.goto("file://" + __dirname + "/index.html");
      const rows = [1,2].map(turn => ({turn,role:"p1",before:.7,after:.6,choice:-.05,dice:-.01}));
      await p.setInputFiles("#files", {name:"demo.jsonl",mimeType:"text/plain",
        buffer:Buffer.from(rows.map(r=>JSON.stringify(r)).join("\n"))});
      await p.click("#next");
      assert.equal(await p.textContent("#turn"),"Turn 2");
      assert.equal(await p.textContent("#wp"),"70% → 60%");
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await p.selectOption("#point","0");
      assert.equal(await p.textContent("#turn"),"Turn 1");
      await p.locator("summary").last().click();
      await p.click("#save");
      await p.reload();
      assert.equal(await p.textContent("#turn"),"Turn 1");
      await p.locator("summary").last().click();
      await p.click("#clear");
      await p.reload();
      assert(await p.isHidden("#panel"));
      await p.click("#demo");
      await p.selectOption("#point","1");
      assert.match(await p.textContent("#events"), /Dragon Pulse → p2b: Sneasler/);
      assert.match(await p.textContent("#warning"), /did not reproduce/);
      assert.match(await p.textContent("#best"), /No alternative/);
      await p.selectOption("#side","p2");
      await p.selectOption("#point","1");
      assert.equal(await p.textContent("#wp"),"44.6% → 22.6%");
      await p.click("#next");
      assert.match(await p.textContent("#events"), /Protect/);
      assert.equal(await p.textContent("#warning"), "");
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await p.goto(new URL("./capture.html",p.url()).href);
      assert(await p.isDisabled("#read"));
      assert.match(await p.textContent("#how"),/review_recording\.cmd/);
      await p.click("#demo");
      await p.fill("#targets","p2:2");
      await p.click("#save");
      assert.match(await p.textContent("#play"),/p2:2/);
      const [download]=await Promise.all([p.waitForEvent("download"),p.click("#export")]);
      const buffer=require("node:fs").readFileSync(await download.path());
      await p.reload();
      await p.setInputFiles("#file",{name:"capture.json",mimeType:"application/json",buffer});
      await p.waitForSelector("#panel");
      assert.match(await p.textContent("#play"),/p2:2/);
      assert.match(await p.textContent("#audit"),/"targets": null/);
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      await p.close();
    }
  } finally { await browser.close(); }
})();
