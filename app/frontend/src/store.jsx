// Gegevens per klant (alleen in het geheugen). Net als PowerShell altijd actueel: wat al bekend is staat direct op
// het scherm, en is het ouder dan een paar seconden, dan wordt tegelijk live opgehaald en het scherm bijgewerkt.
import { createContext, useContext, useEffect } from 'react';
import { api, getTenant, tenantWissel } from './api.js';

export const AppCtx = createContext(null);
export const useApp = () => useContext(AppCtx);
// Gegevens doorgeven tussen schermen (bijv. nieuwe medewerker -> mapmachtigingen)
export const doorgeven = {};
// Zoekbalk: een scherm openen op een bepaald tabblad. Eén keer gebruikt en maximaal 2 minuten geldig.
export const zetTab = (scherm, tab) => { doorgeven.tab = { scherm, tab, tot: Date.now() + 120000 }; };
export const startTab = (scherm, standaard) => {
  const z = doorgeven.tab;
  if (z && z.scherm === scherm) {
    // v2.170: niet meteen weggooien. Wordt een onderdeel van het scherm nog geladen, dan begint React opnieuw en vraagt het nog een keer;
    // dan kwam je op het standaardtabblad uit (Vorige maand afsluiten opende Facturen).
    clearTimeout(z.klok);
    z.klok = setTimeout(() => { if (doorgeven.tab === z) delete doorgeven.tab; }, 1500);
    if (z.tot > Date.now()) return z.tab;
  }
  return standaard;
};

// M5: gegevens uit een ticket (nieuwe gebruiker / uit dienst) alleen gebruiken bij de klant waarvoor ze bedoeld zijn en kort na het doorgeven.
// weg=false: alleen kijken (het scherm zelf haalt het later op); ongeldig wordt altijd weggegooid.
export const doorgegeven = (sleutel, tenant, weg = true) => {
  const x = doorgeven[sleutel];
  const ok = !!x && x.tenant === tenant && x.tot > Date.now();
  if (weg || !ok) delete doorgeven[sleutel];
  return ok ? x : null;
};

const caches = new Map();   // tenant-ID -> { sleutel: Promise }
const huidig = () => {
  const t = getTenant();
  if (!caches.has(t)) caches.set(t, {});
  return caches.get(t);
};
export const resetCache = () => caches.clear();
export const clearCache = (...keys) => { const c = huidig(); keys.forEach((k) => delete c[k]); };

const LIVE_MS = 10000;
const luisteraars = new Set();
// Een geopend scherm krijgt de live opgehaalde gegevens vanzelf binnen
export function useVers(key, zet) {
  useEffect(() => {
    const f = (k, v, t) => { if (k === key && t === getTenant()) zet(v); };
    luisteraars.add(f);
    return () => luisteraars.delete(f);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
}

async function cached(key, fn, fresh) {
  const c = huidig();
  const t = getTenant();
  const w = tenantWissel();
  const e = c[key];
  // M4: een ophaalactie die nog liep toen je van klant wisselde, komt nooit meer terug (api.js stil): dan opnieuw ophalen
  const verweesd = e && !e.klaar && e.w !== w;
  if (fresh || !e || verweesd) {
    const n = { p: fn(!!fresh, false), at: Date.now(), w };
    n.p.then(() => { n.klaar = true; }, () => { n.klaar = true; });
    c[key] = n;
  } else if (Date.now() - e.at > LIVE_MS && (!e.bezig || e.bezigW !== w)) {
    e.bezig = true;
    e.bezigW = w;
    fn(true, true).then((v) => {
      if (huidig() !== c || c[key] !== e) return;   // ondertussen gewisseld of al vervangen
      c[key] = { p: Promise.resolve(v), at: Date.now(), w, klaar: true };
      luisteraars.forEach((f) => f(key, v, t));
    }).catch(() => { e.bezig = false; });
  }
  const p = c[key].p;
  try { return await p; } catch (err) { if (c[key] && c[key].p === p) delete c[key]; throw err; }
}

export const getUsers = (fresh) => cached('users', (f, q) => api('users', { fresh: f }, { msg: 'Gebruikers ophalen...', quiet: q, achter: q }).then((d) => d.users), fresh);
export const getSkus = (fresh) => cached('skus', (f, q) => api('skus', { fresh: f }, { msg: 'Licenties ophalen...', quiet: q, achter: q }).then((d) => d.skus), fresh);
export const getShared = (fresh) => cached('shared', (f, q) => api('shared.list', { fresh: f }, { msg: 'Gedeelde postvakken ophalen...', quiet: q, achter: q }).then((d) => d.shared), fresh);
export const skuName = (skus, id) => (skus.find((s) => s.id === id) || { name: id }).name;

// Ticketvenster openen (overal in de app): het venster luistert naar 'jd-ticket'
export const openTicket = (id, extra = {}) => { if (id) window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id, ...extra } })); };

export const openBedrijf = (id, tab) => id != null && window.dispatchEvent(new CustomEvent('jd-bedrijf', { detail: { id, tab } }));
// Props voor een link naar een detailpagina: middenklik / Ctrl+klik = in een tweede venster (zie api.js nieuwVenster)
export const naast = (soort, id, extra = '') => (id == null || id === '' ? {} : { 'data-naast': `${soort}:${id}${extra ? `:${extra}` : ''}`, title: 'Klik = openen · middenklik of Ctrl+klik = in een nieuw venster' });
