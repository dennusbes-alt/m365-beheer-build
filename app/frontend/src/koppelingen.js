// Koppelingen tussen onderdelen: overal vanuit één plek naar hetzelfde ding in een ander systeem.
// - naarDatto(naam): Servicedesk > Apparaten (Datto RMM) met dit apparaat geopend
// - naarEdr(naam): Bewaking > Datto EDR met dit apparaat geopend (agent, meldingen, isoleren, terug naar Datto RMM)
// - naarM365({companyId | tid, view, zoek}): de Microsoft 365-klant openen op een scherm (users / apparaten / groepen), met zoek
//   {soort: 'user' | 'device' | 'group', q, id?}: bij één exacte treffer opent het item direct
// - openTicket / openBedrijf (store.jsx): ticket- en bedrijfsvenster
import { useEffect, useState } from 'react';
import { api } from './api.js';
import { doorgeven } from './store.jsx';

// Autotask-naam per Microsoft-tenant (klantkoppeling): zoeken op de Autotask-naam vindt ook een tenant die in Microsoft anders heet
let atNamen = { t: 0, n: {}, p: null };
export function vergeetAtNamen() { atNamen = { t: 0, n: {}, p: null }; }
export function useAtNamen() {
  const [n, setN] = useState(atNamen.n);
  useEffect(() => {
    let weg = false;
    if (Date.now() - atNamen.t > 300000) {
      atNamen.p = atNamen.p || api('at.klantnamen', {}, { quiet: true, nobusy: true, tenant: '' })
        .then((r) => { const n = r?.names || {}; atNamen = { t: Object.keys(n).length ? Date.now() : 0, n: Object.keys(n).length ? n : atNamen.n, p: null }; return atNamen.n; })   // leeg (nog niet ingelogd/geladen): niet onthouden
        .catch(() => { atNamen.p = null; return atNamen.n; });
      atNamen.p.then((x) => { if (!weg) setN(x); });
    }
    return () => { weg = true; };
  }, []);
  return n;
}

export const naarDatto = (naam) => {
  doorgeven.rmmZoek = String(naam || '');
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'apparaten' } }));
};

export const naarDattoBeleid = (site) => {   // Datto RMM > Beleid per klant met deze klant ({uid, name}) geopend
  doorgeven.rmmBeleid = site;
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'apparaten' } }));
  setTimeout(() => window.dispatchEvent(new CustomEvent('jd-rmm-beleid')), 0);
};

export const naarNetwerk = (companyId) => {   // Bewaking > Netwerk (UniFi) met deze klant geopend
  doorgeven.unifiKlant = companyId;
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'unifi' } }));
  setTimeout(() => window.dispatchEvent(new CustomEvent('jd-unifi', { detail: { companyId } })), 0);
};
export const naarEdr = (hostname) => {   // Bewaking > Datto EDR met dit apparaat geopend
  doorgeven.edrApparaat = String(hostname || '');
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'edr' } }));
  setTimeout(() => window.dispatchEvent(new CustomEvent('jd-edr', { detail: { hostname: String(hostname || '') } })), 0);
};

export const naarM365 = (x) => window.dispatchEvent(new CustomEvent('jd-m365-open', { detail: x }));

// Kan de app hier naartoe? {companyId?, company?, email?, device?, tid?} -> undefined (nog bezig) of {ok, userOk, deviceOk, name, reason}.
// Voor knoppen: niet beschikbaar = grijs met de reden erbij, in plaats van een foutmelding na het klikken.
const _m365 = new Map();
export function useM365(x) {
  const sl = JSON.stringify([x.companyId ?? null, x.company || '', x.email || '', x.device || '', x.tid || '']);
  const [r, setR] = useState(() => { const i = _m365.get(sl); return i && Date.now() - i.t < 300000 ? i.r : undefined; });
  useEffect(() => {
    const i = _m365.get(sl);
    if (i && Date.now() - i.t < 300000) { setR(i.r); return undefined; }
    if (x.companyId == null && !x.company && !x.tid) { setR({ ok: false, userOk: false, deviceOk: false, name: '', reason: 'Geen bedrijf gekozen.' }); return undefined; }
    setR(undefined);
    let weg = false; let tm = null; let n = 0;
    const vraag = () => api('omg.m365', { companyId: x.companyId ?? null, company: x.company || '', email: x.email || '', device: x.device || '', tid: x.tid || '' }, { quiet: true, achter: true }).then((d) => {
      if (weg) return;
      if (d.loading && n < 12) { n += 1; tm = setTimeout(vraag, 5000); return; }   // klantenoverzicht wordt nog opgehaald
      const u = { ok: !!d.tid && d.access !== false, userOk: !!d.tid && d.access !== false && d.user !== false, deviceOk: !!d.tid && d.access !== false && d.device !== false, name: d.name || '', reason: d.reason || '' };
      _m365.set(sl, { t: Date.now(), r: u }); setR(u);
    }).catch(() => { if (!weg) setR({ ok: true, userOk: true, deviceOk: true, name: '', reason: '' }); });
    vraag();
    return () => { weg = true; clearTimeout(tm); };
  }, [sl]); // eslint-disable-line react-hooks/exhaustive-deps
  return r;
}
