/* Optional visual acceptance. Load the actual local report, with networking disabled. */
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const {join}=require("node:path");
const assert=require("node:assert/strict");
const fs=require("node:fs");

(async()=>{
  const browser=await chromium.launch();
  try{
    const page=await browser.newPage({viewport:{width:1440,height:900},deviceScaleFactor:2,offline:true});
    const errors=[];
    page.on("pageerror",err=>errors.push(err.message));
    await page.goto(pathToFileURL(join(__dirname,"output","report","report.html")).href);
    const data=JSON.parse(await page.locator("#data").textContent());
    assert.equal(data.synthetic,true,"Only synthetic reports can be captured");
    assert.equal(data.summary.requests,7200);
    const photos=[];
    async function capture(name){
      await page.evaluate(()=>document.fonts.ready);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      assert.deepEqual(await page.locator("section:not([hidden]) .scroll").evaluateAll(nodes=>
        nodes.filter(n=>n.clientWidth && n.scrollWidth>n.clientWidth+1).map(n=>n.scrollWidth-n.clientWidth)),[]);
      const buf=await page.screenshot({fullPage:true});
      photos.push({name,width:buf.readUInt32BE(16),height:buf.readUInt32BE(20),buf});
    }
    assert.match(await page.locator("#overview").innerText(),/1\.97/);
    await capture("overview.png");
    await page.locator("#inspect").click();
    await page.locator("#detail:visible").waitFor();
    assert.match(await page.locator("#detail").innerText(),/r003275/);
    assert.equal(await page.locator(".event").count(),3);
    await capture("evidence.png");
    await page.locator("#paging button").last().click();
    assert.match(await page.locator("#paging").innerText(),/2 \/ 18/);
    await page.locator("#filter").selectOption("all");
    await page.locator("#search").fill("t000103");
    assert.match(await page.locator("#detail").innerText(),/trace_id 一致/);
    await page.locator("#search").fill("orphan01");
    assert.equal(await page.locator(".event").count(),0);
    await page.locator('[data-tab="quality"]').click();
    await page.locator("#reason").fill("未找到对应入口");
    assert.match(await page.locator("#issues").innerText(),/orphan01/);
    await page.setViewportSize({width:390,height:850});
    for(const tab of ["overview","evidence","quality"]){
      await page.locator('[data-tab="'+tab+'"]').click();
      await page.locator("#"+tab+":visible").waitFor();
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,tab);
    }
    assert.deepEqual(errors,[]);
    const dest=join(__dirname,"portfolio");
    fs.mkdirSync(dest,{recursive:true});
    for(const photo of photos) fs.writeFileSync(join(dest,photo.name),photo.buf);
    console.log(JSON.stringify({chromium:browser.version(),screenshots:photos.map(({name,width,height})=>({name,width,height})),
      checked:["offline","overview","detail","paging","trace_id","unmatched","mobile width 390"]}));
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1});
