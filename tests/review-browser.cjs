const {chromium}=require("../web/node_modules/playwright-core")
const assert=require("node:assert/strict")
;(async()=>{
 const browser=await chromium.launch({channel:"chrome",args:["--no-proxy-server"]})
 try{
  const p=await browser.newPage()
  const errors=[]
  p.on("pageerror",e=>errors.push(e.message))
  p.setDefaultTimeout(12000)
  await p.goto(process.env.STRATA_TEST_URL||"http://127.0.0.1:8771/")
  await p.waitForFunction(()=>document.querySelector(".extract img")?.naturalWidth>100)
  assert.ok(await p.getByText("采纳入库").isDisabled())
  const version=p.getByLabel("算法版本",{exact:true})
  if(await version.locator("option").count()>2){
    await version.selectOption({index:2})
    await p.waitForFunction(()=>document.querySelector(".extract img")?.naturalWidth>100)
    await version.selectOption("")
    await p.waitForFunction(()=>document.querySelector(".extract img")?.naturalWidth>100)
  }
  const sample=p.getByLabel("样本",{exact:true})
  await sample.selectOption("CAD01")
  const svg=p.locator("svg.drawing")
  await svg.waitFor()
  const before=await svg.locator(".active").getAttribute("aria-label")
  const other=svg.locator("g").first()
  const target=await other.getAttribute("aria-label")
  assert.notEqual(target,before)
  await other.press("Enter")
  await p.locator(".extract h3").filter({hasText:target}).waitFor()
  await p.locator(".extract textarea").fill("测试，不提交")
  await p.locator(".extract input[type=checkbox]").check()
  assert.ok(await p.getByText("采纳入库").isDisabled())
  await sample.selectOption("TAB02")
  await p.locator(".cells .chosen").waitFor()
  await p.setViewportSize({width:390,height:800})
  for(const [k,selector] of [["DOC01",".extract blockquote, .extract .cells"],["CAD02","svg.drawing"],["IMG01",".extract img"]]){
    await sample.selectOption(k)
    await p.waitForSelector(selector)
    assert.ok(await p.locator("main .page").evaluate(e=>e.scrollWidth<=e.clientWidth+2),k)
  }
  assert.deepEqual(errors,[])
  console.log("Local evidence, CAD selection, conflict gate and mobile layouts OK")
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
