// Render guide.html to guide.pdf (A4) with headless Chromium.
// CHROME=<path> to pick the browser; otherwise Playwright's default.
// --ar renders guide-ar.html to how-it-works-ar.pdf.
import { createRequire } from 'module';
import { fileURLToPath, pathToFileURL } from 'url';
import path from 'path';
const here = path.dirname(fileURLToPath(import.meta.url));
let chromium;
try { ({ chromium } = await import('playwright')); }
catch { ({ chromium } = createRequire(process.env.HOME + '/claude-shared/tools/pw/package.json')('playwright')); }
const b = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
const p = await b.newPage();
const lang = process.argv.includes('--ar') ? 'ar' : 'en';
await p.goto(pathToFileURL(path.join(here, lang === 'ar' ? 'guide-ar.html' : 'guide.html')).href);
await p.evaluate(() => document.fonts.ready);
const out = path.join(here, '..', lang === 'ar' ? 'how-it-works-ar.pdf' : 'how-it-works.pdf');
await p.pdf({ path: out, format: 'A4', printBackground: true, preferCSSPageSize: true });
if (process.argv.includes('--png')) {
  await p.setViewportSize({ width: 794, height: 1123 });
  const pages = await p.$$('.page');
  for (let i = 0; i < pages.length; i++) await pages[i].screenshot({ path: path.join(process.argv[process.argv.indexOf('--png') + 1], `page-${i + 1}.png`) });
}
await b.close();
console.log(out);
