// v2.161: controle bij elke bouw (npm run build): vensters hebben één sluitknop.
// Het venster (overlays.jsx) zet rechtsboven een kruisje en verbergt een 'Sluiten' in de voetregel (.foot); het kruisje voert die knop uit.
// Staat een 'Sluiten' die het venster sluit (close()/sluit()) ergens anders, dan verdwijnt het kruisje en is het venster anders dan de rest.
// Dit script meldt zulke knoppen en laat de bouw mislukken. Een bewuste uitzondering krijgt data-paneel (sluit een paneel in de pagina, geen venster) of staat in UITZONDERING.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const BRON = fileURLToPath(new URL('./src/', import.meta.url));
const UITZONDERING = new Set([]);   // 'Bestand.jsx:regel' als het echt niet anders kan

function bestanden(map) {
  return readdirSync(map).flatMap((n) => {
    const p = join(map, n);
    return statSync(p).isDirectory() ? bestanden(p) : /\.jsx$/.test(n) ? [p] : [];
  });
}

// Leest JSX-tags (accolades en aanhalingstekens tellen mee) en houdt bij welke <div> open staan
function* tags(t) {
  let i = 0;
  while ((i = t.indexOf('<', i)) >= 0) {
    const sluit = t[i + 1] === '/';
    const m = /^<\/?([A-Za-z][\w.]*)/.exec(t.slice(i, i + 60));
    if (!m) { i += 1; continue; }
    let j = i + m[0].length; let d = 0; let q = null;
    for (; j < t.length; j += 1) {
      const c = t[j];
      if (q) { if (c === q) q = null; continue; }
      if (c === '"' || c === "'" || c === '`') q = c;
      else if (c === '{') d += 1;
      else if (c === '}') d -= 1;
      else if (c === '>' && d === 0) break;
    }
    const attrs = t.slice(i + m[0].length, j);
    yield { naam: m[1], sluit, zelf: /\/\s*$/.test(attrs), attrs, start: i, eind: j + 1 };
    i = j + 1;
  }
}

const fouten = [];
for (const f of bestanden(BRON)) {
  const t = readFileSync(f, 'utf8');
  const stapel = [];
  for (const tag of tags(t)) {
    if (tag.naam === 'div' && !tag.zelf) {
      if (tag.sluit) stapel.pop(); else stapel.push(/className=["'{`][^"'}`]*\bfoot\b/.test(tag.attrs));
      continue;
    }
    if (tag.sluit || tag.zelf || !/^(button|Btn)$/.test(tag.naam)) continue;
    const einde = t.indexOf(`</${tag.naam}>`, tag.eind);
    const tekst = einde > 0 ? t.slice(tag.eind, einde).replace(/<[^>]+>/g, '').trim() : '';
    if (tekst !== 'Sluiten') continue;
    if (!/onClick=\{(?:[^}]*\b(?:close|sluit)\w*\(|\s*(?:close|sluit)\w*\s*\})/.test(tag.attrs) || /data-paneel/.test(tag.attrs)) continue;   // geen venster-sluiten of een paneel in de pagina
    if (stapel.some(Boolean)) continue;   // staat in de voetregel: goed
    const regel = t.slice(0, tag.start).split('\n').length;
    const plek = `${relative(BRON, f).replace(/\\/g, '/')}:${regel}`;
    if (!UITZONDERING.has(plek)) fouten.push(plek);
  }
}

if (fouten.length) {
  console.error(`Sluitknoppen: ${fouten.length} venster(s) met een 'Sluiten' buiten de voetregel (zet die knop in <div className="foot">):`);
  fouten.forEach((x) => console.error(`  - ${x}`));
  process.exit(1);
}
console.log('Sluitknoppen: elk venster heeft één sluitknop.');
