// Real-browser inspector for kit:designer: screenshots and layout checks of a rendered page.
//
//   node inspect.mjs <url | file.html> --out <dir> [--widths 390,1440] [--name after] [--dark]
//
// For each width it saves <name>-<w>-first.png (the first screen) and <name>-<w>-full.png, then
// checks, in the rendered page: sideways scroll, elements that stick out of the viewport, tap
// targets under 44px (phone widths), text under 12px, images drawn at a ratio that is not
// theirs, body text contrast under 4.5:1 against its solid background, console errors, and the
// h1 (size, lines, share of the first screen). Prints one line per finding (FAIL or WARN) and
// writes report.json. Exit 1 when any FAIL. Needs Playwright (the project's or a global
// install) and an installed Chrome. It only reads the page; it never sends anything anywhere.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { resolve, join } from 'node:path';
import { mkdirSync, writeFileSync } from 'node:fs';

const args = process.argv.slice(2);
const opt = (name, dflt) => { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : dflt; };
const target = args.find((a, i) => !a.startsWith('--') && !(i > 0 && args[i - 1].startsWith('--') && args[i - 1] !== '--dark'));
if (!target) { console.error('usage: node inspect.mjs <url | file.html> --out <dir> [--widths 390,1440] [--name after] [--dark]'); process.exit(2); }
const url = /^https?:|^file:/.test(target) ? target : pathToFileURL(resolve(target)).href;
const out = resolve(opt('out', '.kit/evidence/inspect'));
const name = opt('name', 'page');
const widths = opt('widths', '390,1440').split(',').map(Number);
mkdirSync(out, { recursive: true });

let chromium;
try { ({ chromium } = createRequire(resolve(process.cwd(), 'package.json'))('playwright')); }
catch { try { ({ chromium } = await import('playwright')); } catch { console.error('Playwright not found: run it from a project that has it, or npm i -g playwright'); process.exit(2); } }

const browser = await chromium.launch({ channel: 'chrome' }).catch(() => chromium.launch());
const report = { url, widths: {} };
let fails = 0;
for (const w of widths) {
  const phone = w < 768;
  const ctx = await browser.newContext({ viewport: { width: w, height: phone ? 844 : 900 }, deviceScaleFactor: phone ? 2 : 1,
    colorScheme: args.includes('--dark') ? 'dark' : 'light', hasTouch: phone, isMobile: phone });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
  await page.goto(url, { waitUntil: 'networkidle' }).catch(() => page.goto(url));
  await page.evaluate(async () => { // reveal lazy and scroll-triggered content, then go back up
    for (let y = 0; y < document.body.scrollHeight; y += innerHeight / 2) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); }
    scrollTo(0, 0); await new Promise((r) => setTimeout(r, 400));
  });
  await page.screenshot({ path: join(out, `${name}-${w}-first.png`) });
  await page.screenshot({ path: join(out, `${name}-${w}-full.png`), fullPage: true });
  const found = await page.evaluate((phone) => {
    const res = [];
    const add = (level, rule, el, detail) => res.push({ level, rule, el, detail });
    const label = (el) => (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '')
      + ' "' + (el.innerText || el.alt || el.getAttribute('aria-label') || '').trim().slice(0, 40) + '"');
    const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0; };
    const W = document.documentElement.clientWidth;
    if (document.documentElement.scrollWidth > W + 1) add('FAIL', 'sideways-scroll', 'html', `${document.documentElement.scrollWidth}px wide in ${W}px`);
    const all = [...document.body.querySelectorAll('*')].filter(visible);
    for (const el of all) {
      const r = el.getBoundingClientRect();
      if ((r.right > W + 1 || r.left < -1) && getComputedStyle(el).position !== 'fixed' && !el.closest('[aria-hidden="true"], [data-inspect-ignore]')) {
        let clipped = false; for (let p = el.parentElement; p; p = p.parentElement) { if (/(hidden|clip|auto|scroll)/.test(getComputedStyle(p).overflowX)) { clipped = true; break; } }
        if (!clipped) add('FAIL', 'off-screen', label(el), `x ${Math.round(r.left)}..${Math.round(r.right)}`);
      }
    }
    if (phone) for (const el of all.filter((e) => e.matches('a[href], button, input:not([type=hidden]), select, textarea, [role=button]'))) {
      const r = el.getBoundingClientRect();
      const inline = el.matches('p a, li a') && getComputedStyle(el).display === 'inline';
      if (!inline && (r.height < 44 || r.width < 44)) add('WARN', 'small-target', label(el), `${Math.round(r.width)}x${Math.round(r.height)}px`);
    }
    const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
    const lum = ([r, g, b]) => [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0);
    const bgOf = (el) => { for (let p = el; p; p = p.parentElement) { const s = getComputedStyle(p); if (s.backgroundImage !== 'none') return null; const c = rgb(s.backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] === 1)) return c.slice(0, 3); } return [255, 255, 255]; };
    for (const el of all) {
      const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
      if (!own) continue;
      const s = getComputedStyle(el), size = parseFloat(s.fontSize);
      if (size < 12) add('WARN', 'tiny-text', label(el), `${size}px`);
      const fg = rgb(s.color), box = el.getBoundingClientRect();
      // text drawn over a picture: no single background to measure, so the screenshot decides
      const overlaps = (m) => { const r = m.getBoundingClientRect(); return r.left < box.right && r.right > box.left && r.top < box.bottom && r.bottom > box.top; };
      let onImage = false;
      for (let p = el; p && !onImage; p = p.parentElement) {
        const c = rgb(getComputedStyle(p).backgroundColor);
        if (c.length === 3 || (c.length === 4 && c[3] === 1)) break; // a solid ground ends the search
        onImage = [...p.querySelectorAll('img, video, canvas')].some((m) => !el.contains(m) && visible(m) && overlaps(m));
      }
      if (onImage) {
        add('WARN', 'text-on-image', label(el), 'check its contrast on the screenshot'); continue;
      }
      const bg = bgOf(el);
      if (!bg || (fg.length === 4 && fg[3] < 1)) continue;
      const [a, b] = [lum(fg.slice(0, 3)), lum(bg)].sort((x, y) => y - x), ratio = (a + 0.05) / (b + 0.05);
      const large = size >= 24 || (size >= 18.66 && +s.fontWeight >= 700);
      if (ratio < (large ? 3 : 4.5)) add('FAIL', 'contrast', label(el), `${ratio.toFixed(2)}:1 at ${size}px`);
    }
    for (const img of all.filter((e) => e.tagName === 'IMG' && e.naturalWidth)) {
      const r = img.getBoundingClientRect(), fit = getComputedStyle(img).objectFit;
      const drift = Math.abs(r.width / r.height - img.naturalWidth / img.naturalHeight) / (img.naturalWidth / img.naturalHeight);
      if (drift > 0.03 && !['cover', 'contain'].includes(fit)) add('FAIL', 'image-ratio', label(img), `drawn ${Math.round(r.width)}x${Math.round(r.height)}, file ${img.naturalWidth}x${img.naturalHeight}`);
    }
    const h1 = document.querySelector('h1');
    let heading = null;
    if (h1) { const r = h1.getBoundingClientRect(), s = getComputedStyle(h1); heading = { px: parseFloat(s.fontSize), lines: Math.round(r.height / (parseFloat(s.lineHeight) || parseFloat(s.fontSize) * 1.2)), share: +(r.height / innerHeight).toFixed(2) }; }
    else add('WARN', 'no-h1', 'document', 'no h1');
    const seen = new Set();
    return { findings: res.filter((f) => { const k = f.rule + f.el; if (seen.has(k)) return false; seen.add(k); return true; }), heading };
  }, phone);
  if (errors.length) found.findings.push({ level: 'WARN', rule: 'console-error', el: 'console', detail: errors.slice(0, 3).join(' | ') });
  report.widths[w] = found;
  for (const f of found.findings) { console.log(`${w} ${f.level} ${f.rule}: ${f.el} ${f.detail}`); if (f.level === 'FAIL') fails++; }
  if (found.heading) console.log(`${w} h1: ${found.heading.px}px, ${found.heading.lines} lines, ${Math.round(found.heading.share * 100)}% of the first screen`);
  await ctx.close();
}
await browser.close();
writeFileSync(join(out, `${name}-report.json`), JSON.stringify(report, null, 2));
console.log(`inspect: ${fails} FAIL, screenshots and ${name}-report.json in ${out}`);
process.exit(fails ? 1 : 0);
