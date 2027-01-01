// Builds DEMO.mp4: a silent walkthrough of the live app (live screenshots + captions).
// Steps follow DEMO_SCRIPT.md. Needs backend :8000 and frontend :3000.
// Run: node scripts/record_demo.mjs
import { spawn } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";

const BASE = process.env.DEMO_BASE || "http://127.0.0.1:3000";
const chrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const port = 9800 + Math.floor(Math.random() * 100);
const profile = `C:/Users/ADMIN/AppData/Local/Temp/sir-demo-${port}`;
const root = "C:/Users/ADMIN/AppData/Local/Temp";
const tmp = `${root}/sir-demo-frames-${port}`;
mkdirSync(tmp, { recursive: true });
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--no-first-run", "--disable-gpu", "--hide-scrollbars", "--window-size=1440,900", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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
  let id = 0; const pending = new Map();
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const p = pending.get(m.id); pending.delete(m.id);
      m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result);
    }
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
    if (r.exceptionDetails) return null;
    return r.result.value;
  };
  await S("Page.enable"); await S("Runtime.enable");
  await S("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });

  const goto = async (path) => {
    await S("Page.navigate", { url: BASE + path });
    for (let i = 0; i < 80; i++) {
      if (await js("document.readyState === 'complete'", false)) break;
      await sleep(250);
    }
    await js("document.fonts.ready.then(() => true)");
    await sleep(1200);
  };
  const waitFor = async (expr, timeout = 90000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) {
      if (await js(expr, false)) return true;
      await sleep(400);
    }
    return false;
  };
  const scroll = async (y) => { await js(`window.scrollTo({top:${y},behavior:'instant'})`, false); await sleep(700); };
  const caption = async (text) => {
    await js(`(() => { let d=document.getElementById('demo-cap'); if(!d){ d=document.createElement('div'); d.id='demo-cap'; d.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:2147483647;background:rgba(8,10,14,0.86);color:#F2F4F8;font:500 20px/1.45 system-ui,sans-serif;padding:16px 28px;text-align:center;letter-spacing:-0.01em;'; document.body.appendChild(d);} d.textContent=${JSON.stringify(text)}; return true; })()`, false);
    await sleep(250);
  };

  const frames = [];
  const shot = async (text, seconds) => {
    await caption(text);
    const r = await S("Page.captureScreenshot", { format: "jpeg", quality: 78 });
    const file = `${tmp}/f_${String(frames.length).padStart(3, "0")}.jpg`;
    writeFileSync(file, Buffer.from(r.data, "base64"));
    frames.push({ file, seconds });
    console.log(`shot ${frames.length}: ${text.slice(0, 60)}`);
  };

  // 1. Landing
  await goto("/"); await sleep(1200);
  await shot("Spend It Right turns a campaign brief into a checked creator plan.", 5);
  await scroll(520); await sleep(700);
  await shot("The Money Bar shows how spend splits across creators.", 5);

  // 2. Plan
  await goto("/plan"); await sleep(1200);
  await shot("Brief: daily sunscreen brand, ten lakh rupees. Three agents: Trend, Intel, Auditor.", 5);
  await js(`(() => { const b=[...document.querySelectorAll('button')].find(x=>/plan campaign/i.test(x.innerText)); if(b) b.click(); })()`, false);
  const ok = await waitFor(`/likely|range/i.test(document.body.innerText) && document.body.innerText.length > 2500`, 120000);
  console.log("plan ready:", ok);
  await sleep(800);
  await scroll(700); await sleep(500);
  await shot("This is the mix the planner chose and the likely range.", 5);
  await scroll(1400); await sleep(500);
  await shot("Each creator shows the estimate per post and the total across posts, so the numbers agree.", 6);
  await scroll(3000); await sleep(500);
  await shot("Left out creators have a checked reason. Disagreements show which agent won and why.", 6);
  await scroll(600); await sleep(400);

  // 3. Ask about budget
  await js(`(() => { const b=[...document.querySelectorAll('button')].find(x=>/ask about this plan/i.test(x.innerText)); if(b) b.click(); })()`, false);
  await sleep(900);
  await js(`(() => { const i=document.querySelector('input[placeholder*="Ask about"]'); if(!i) return false; const setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set; setter.call(i,'Cut the budget to 600000'); i.dispatchEvent(new Event('input',{bubbles:true})); i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true})); const btn=i.closest('form')?.querySelector('button[type=submit]') || i.parentElement.querySelector('button'); if(btn) btn.click(); return true; })()`, false);
  const answered = await waitFor(`/6,00,000|600,000/.test(document.body.innerText)`, 60000);
  console.log("ask answered:", answered);
  await sleep(700);
  await shot("Ask about this plan: the answer re-runs the planner and keeps the current brief.", 6);

  // 4. Analytics
  await goto("/analytics");
  await waitFor(`/Campaign Auditor/i.test(document.body.innerText)`, 40000);
  await sleep(500);
  await shot("Analytics: walk-forward backtests and final test metrics for all three agents.", 5);
  await scroll(620); await sleep(500);
  await shot("Planner and Trend backtests compare the system with the baselines.", 5);
  await scroll(1250); await sleep(500);
  await shot("Intel test results, Auditor planted-fault results, and the methodology notes.", 5);

  ws.close();

  let list = "";
  for (const f of frames) list += `file '${f.file}'\nduration ${f.seconds}\n`;
  list += `file '${frames[frames.length - 1].file}'\n`;
  writeFileSync(`${tmp}/list.txt`, list);
  console.log(`frames=${frames.length} seconds=${frames.reduce((a, f) => a + f.seconds, 0)}`);
  await new Promise((res, rej) => {
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", `${tmp}/list.txt`,
      "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=10", "-pix_fmt", "yuv420p",
      "-c:v", "libopenh264", "-b:v", "1800k", "DEMO.mp4"], { stdio: "inherit" });
    ff.on("exit", (c) => (c === 0 ? res() : rej(new Error("ffmpeg exit " + c))));
  });
  console.log("Wrote DEMO.mp4");
} catch (err) {
  console.error("record_demo failed:", err);
  process.exitCode = 1;
} finally {
  proc.kill();
}
process.exit(process.exitCode || 0);
