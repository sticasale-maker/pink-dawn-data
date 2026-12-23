// One-off test (23 Dec 2026): can a GitHub runner get the Manly Beach cam's
// clip list and one frame? Prints status lines only. No image is saved to the
// repo or uploaded anywhere. Delete this file and cam-test.yml after the test.
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import { statSync } from 'node:fs';

const CAM = '5d4832a1c4a6ab111a18fdbd';
const PAGE = `https://www.surfline.com/surf-report/manly-south-steyne/584204204e65fad6a77093e3?camId=${CAM}`;
const end = Date.now(), start = end - 864e5;
const API = `https://services.surfline.com/cameras/recording/v2/id/${CAM}?allowPartialMatch=true&startDate=${start}&endDate=${end}`;
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';
const syd = t => new Date(t).toLocaleString('en-CA', { timeZone: 'Australia/Sydney', hour12: false });

// A: plain request with browser-like headers
try {
  const r = await fetch(API, { headers: { 'User-Agent': UA, Origin: 'https://www.surfline.com', Referer: 'https://www.surfline.com/' } });
  const t = await r.text();
  console.log(`A plain fetch: HTTP ${r.status}, ${t.length} bytes`);
} catch (e) { console.log('A plain fetch failed:', e.message); }

// B: from the cam page in headless Chromium
let clips = null;
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ userAgent: UA, viewport: { width: 1280, height: 800 } });
  const resp = await page.goto(PAGE, { waitUntil: 'domcontentloaded', timeout: 60000 });
  console.log(`B page load: HTTP ${resp && resp.status()}, title "${(await page.title()).slice(0, 60)}"`);
  const out = await page.evaluate(async url => {
    try { const r = await fetch(url); const t = await r.text(); return { s: r.status, t }; }
    catch (e) { return { s: 0, t: String(e) }; }
  }, API);
  console.log(`B in-page fetch: HTTP ${out.s}, ${out.t.length} bytes`);
  if (out.s === 200) { try { clips = JSON.parse(out.t); } catch { console.log('B: not JSON'); } }
} catch (e) { console.log('B failed:', e.message); }
await browser.close();

if (!Array.isArray(clips) || !clips.length) { console.log('RESULT: no clip list'); process.exit(0); }
clips.sort((a, b) => b.startDate - a.startDate);
console.log(`Clips in last 24 h: ${clips.length}; newest starts ${syd(clips[0].startDate)} Sydney`);
const url = clips[0].recordingUrl;
console.log(`Clip host: ${new URL(url).host}, type: ${url.split('?')[0].split('.').pop()}`);

// C: download the newest clip and take one frame (kept on the runner only)
try {
  const r = await fetch(url, { headers: { 'User-Agent': UA, Referer: 'https://www.surfline.com/' } });
  console.log(`C clip download: HTTP ${r.status}`);
  if (r.ok) {
    const buf = Buffer.from(await r.arrayBuffer());
    (await import('node:fs')).writeFileSync('/tmp/clip.mp4', buf);
    console.log(`C clip size: ${(buf.length / 1e6).toFixed(1)} MB`);
    execFileSync('ffmpeg', ['-loglevel', 'error', '-y', '-ss', '5', '-i', '/tmp/clip.mp4', '-frames:v', '1', '/tmp/frame.png']);
    const probe = execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', '/tmp/frame.png']).toString().trim();
    console.log(`C frame: ${probe}, ${statSync('/tmp/frame.png').size} bytes`);
    console.log('RESULT: clip list and frame both work from GitHub');
  } else console.log('RESULT: clip list works, clip download refused');
} catch (e) { console.log('C failed:', e.message); }
