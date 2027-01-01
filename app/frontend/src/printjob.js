// Printers via Datto RMM: een job (of veel jobs) volgen en de uitkomst melden. Niet te vaak vragen: elke vraag is een of meer vragen aan Datto.
import { api } from './api.js';
import { toast } from './overlays.jsx';

const wacht = (ms) => new Promise((r) => setTimeout(r, ms));
const vraag = (j) => api('prt.job', { job: j.job, device: j.device }, { quiet: true }).catch(() => null);

// Een job volgen tot hij klaar is; null = na al die rondes nog geen antwoord
export async function volgJob(j, rondes = 60) {
  for (let i = 0; i < rondes; i += 1) {
    await wacht(3000);                 // eslint-disable-line no-await-in-loop
    const x = await vraag(j);          // eslint-disable-line no-await-in-loop
    if (x?.done) return x;
  }
  return null;
}

// Altijd een melding: gelukt (groen), niet gelukt (rood), onbekend of nog geen antwoord (oranje)
export function meldJob(x) {
  if (!x) toast('Nog geen antwoord van de computer; de job loopt mogelijk nog. Kijk later opnieuw of in Datto RMM.', 'o');
  else toast(x.text || (x.unknown ? 'De uitkomst is onbekend; kijk in Datto RMM.' : x.ok ? 'Gelukt.' : 'Niet gelukt.'), x.unknown ? 'o' : x.ok ? 'g' : 'e');
}

// Veel jobs volgen ([{job, device, name}]): hooguit 15 per ronde, om de beurt; op(stand) na elke ronde
export async function volgJobs(jobs, op) {
  let open = [...jobs];
  const goed = []; const fout = [];
  const rondes = 60 + 14 * (Math.ceil(jobs.length / 15) - 1);
  for (let i = 0; i < rondes && open.length; i += 1) {
    await wacht(5000);                 // eslint-disable-line no-await-in-loop
    const nu = open.slice(0, 15);
    const res = await Promise.all(nu.map(vraag));   // eslint-disable-line no-await-in-loop
    const nog = nu.filter((j, n) => {
      const x = res[n];
      if (!x?.done) return true;
      if (x.ok && !x.unknown) goed.push(j.name); else fout.push(`${j.name}: ${x.text || (x.unknown ? 'uitkomst onbekend, kijk in Datto RMM' : 'niet gelukt')}`);
      return false;
    });
    open = [...open.slice(15), ...nog];
    if (op) op({ goed, fout, open });
  }
  return { goed, fout, open };
}

export const MAX_MASSA = 150;
export const uitleesTekst = (r) => `${r.started} computer(s) worden uitgelezen${r.offline ? `; ${r.offline} staan offline` : ''}${r.rest ? `; nog ${r.rest} over, klik daarna nog een keer` : ''}${r.errors?.length ? `; niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}.`;
