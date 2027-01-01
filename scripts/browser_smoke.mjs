// Browser smoke test for the four pages. Uses headless Chrome over CDP, no extra packages.
// Run: node scripts/browser_smoke.mjs  (needs the backend on :8000 and the frontend on :3000)
import { spawn } from "node:child_process";

const BASE = process.env.SMOKE_BASE || "http://127.0.0.1:3000";
const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const port = 9600 + Math.floor(Math.random() * 300);
const profile = `C:/Users/ADMIN/AppData/Local/Temp/sir-smoke-${port}`;
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--no-first-run", "--disable-gpu", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (name, ok, extra = "") => { results.push({ name, ok, extra }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${extra ? " — " + extra : ""}`); };

async function waitJson(u, tries = 80) {
  for (let i = 0; i < tries; i++) {
    try { const r = await fetch(u); if (r.ok) return await r.json(); } catch {}
    await sleep(200);
  }
  throw new Error("chrome not ready");
}

try {
  const version = await waitJson(`http://127.0.0.1:${port}/json/version`);
  const ws = new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const pending = new Map(); const consoleErrors = [];
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const p = pending.get(m.id); pending.delete(m.id);
      m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result);
    }
    if (m.method === "Runtime.exceptionThrown") consoleErrors.push(m.params.exceptionDetails.text);
  };
  const send = (method, params = {}, sessionId) => new Promise((res, rej) => {
    const mid = ++id; pending.set(mid, { res, rej });
    ws.send(JSON.stringify({ id: mid, method, params, sessionId }));
  });
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const S = (method, params) => send(method, params, sessionId);
  const js = async (expression, awaitPromise = true) => {
    const r = await S("Runtime.evaluate", { expression, awaitPromise, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + " " + (r.exceptionDetails.exception?.description || ""));
    return r.result.value;
  };
  const waitFor = async (expr, timeout = 30000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      if (await js(expr, false)) return true;
      await sleep(300);
    }
    return false;
  };
  const goto = async (path) => {
    await S("Page.navigate", { url: BASE + path });
    await waitFor("document.readyState === 'complete'");
    await js("document.fonts.ready.then(() => true)");
    await sleep(700);
  };
  const text = () => js("document.body.innerText");

  await S("Page.enable"); await S("Runtime.enable");
  await S("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });

  // 1. Landing
  await goto("/");
  const land = await text();
  check("landing renders", land.length > 500 && /Spend It Right/i.test(land));
  check("landing has no 500 error text", !/Application error|Internal Server Error/i.test(land));

  // 2. Plan: generate
  await goto("/plan");
  check("plan page shows the brief", /₹|budget|Campaign/i.test(await text()));
  const clicked = await js(`(() => { const b=[...document.querySelectorAll('button')].find(x=>/plan campaign/i.test(x.innerText)); if(b){b.click(); return true;} return false; })()`, false);
  check("plan button found", clicked);
  const gotPlan = await waitFor(`/spent|Spent|creators chosen|backed|Left out/i.test(document.body.innerText) && document.body.innerText.length > 1500`, 90000);
  const planText = await text();
  check("plan results render", gotPlan, `len=${planText.length}`);
  check("plan shows money and range", /₹/.test(planText) && /likely|range|views/i.test(planText));

  // 3. Ask: budget change
  const askOpen = await js(`(() => { const b=[...document.querySelectorAll('button')].find(x=>/ask about this plan/i.test(x.innerText)); if(b){b.click(); return true;} return false; })()`, false);
  check("ask drawer opens", askOpen);
  await sleep(600);
  const setQ = await js(`(() => { const i=document.querySelector('input[placeholder*="Ask about"]'); if(!i) return false; const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set; setter.call(i,'Cut the budget to 600000'); i.dispatchEvent(new Event('input',{bubbles:true})); return true; })()`, false);
  check("ask input found", setQ);
  if (setQ) {
    await js(`(() => { const i=document.querySelector('input[placeholder*="Ask about"]'); i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true})); const btn=i.closest('form')?.querySelector('button[type=submit]') || i.parentElement.querySelector('button'); if(btn) btn.click(); })()`, false);
    const answered = await waitFor(`/6,00,000|600,000/.test(document.body.innerText)`, 45000);
    check("ask answers budget change", answered);
  }

  // 4. Analytics and stress test
  await goto("/analytics");
  const anaLoaded = await waitFor(`/Campaign Auditor/i.test(document.body.innerText) && /Budget Planner/i.test(document.body.innerText)`, 30000);
  const ana = await text();
  check("analytics renders tables", anaLoaded && /Trend Scout/i.test(ana) && /Influencer Intel/i.test(ana) && /Campaign Auditor/i.test(ana) && /MAE/i.test(ana));
  await goto("/stress-test");
  const st = await text();
  check("stress test page renders", st.length > 400 && /stress|fault|planted/i.test(st));

  // 5. Mobile viewport: no horizontal overflow on each page
  await S("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  for (const path of ["/", "/plan", "/analytics", "/stress-test"]) {
    await goto(path);
    const overflow = await js("document.documentElement.scrollWidth - window.innerWidth");
    check(`mobile 390px no overflow ${path}`, overflow <= 2, `overflow=${overflow}`);
  }
  check("no uncaught page exceptions", consoleErrors.length === 0, consoleErrors.slice(0, 2).join("; "));
  ws.close();
} catch (err) {
  check("smoke script completed", false, String(err).slice(0, 300));
} finally {
  proc.kill();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} browser checks passed.`);
process.exit(failed.length ? 1 : 0);
