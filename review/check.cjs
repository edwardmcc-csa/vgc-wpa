const { chromium } = require("playwright");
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
      await p.close();
    }
  } finally { await browser.close(); }
})();
