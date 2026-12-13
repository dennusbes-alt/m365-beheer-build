// Timer per ticket en projecttaak (v2.72): telt per seconde, groene startknop (beginnen / hervatten), pauzeknop en Boeken.
// Zichtbaar in het ticketvenster, het taakvenster en bovenin de app (KlokBalk). De stand staat in de backend (h_ticketlog, tl.klok),
// zodat de automatische registratie dezelfde tijd boekt; pauzes tellen niet.
import { useEffect, useState } from 'react';
import { BriefcaseBusiness, CheckCircle2, Link2, Pause, Play, Ticket, X } from 'lucide-react';
import { act, api, HOOFD, TOKEN_HDR } from './api.js';
import { ask, toast } from './overlays.jsx';

const STAND = {};   // sleutel ('123' of 'taak:5') -> {klok, ontvangen}
const luister = new Set();
const meld = () => luister.forEach((f) => f());
const sleutel = (soort, id) => (soort === 'taak' ? `taak:${id}` : String(id));
const zetStand = (k, klok) => { if (klok) STAND[k] = { klok, ontvangen: Date.now() / 1000 }; else delete STAND[k]; meld(); };

export const seconden = (k) => { const x = STAND[k]; if (!x) return null; return x.klok.seconds + (x.klok.running ? Date.now() / 1000 - x.ontvangen : 0); };
// Per kwartier naar boven (min. 15); monitoring-alerts (exact) tot op de minuut naar boven (min. 1)
export const klokMinuten = (soort, id, exact = false) => { const s = seconden(sleutel(soort, id)); if (s == null) return null; return exact ? Math.max(1, Math.ceil(s / 60)) : Math.max(15, Math.ceil(s / 60 / 15) * 15); };
export const MON_MIN = [1, 2, 5, 10, 15, 30];   // snelknoppen bij monitoring-alerts
export const fmtKlok = (s) => { const t = Math.max(0, Math.floor(s)); const p = (n) => String(n).padStart(2, '0'); return `${p(Math.floor(t / 3600))}:${p(Math.floor((t % 3600) / 60))}:${p(t % 60)}`; };

export async function klokActie(soort, id, actie, extra = {}) {
  try {
    const r = await api('tl.klok', { soort, id, actie, ...extra }, { quiet: true });
    zetStand(sleutel(soort, id), r.klok);
    if ('actief' in r) volgActief(r.actief);
    window.dispatchEvent(new CustomEvent('jd-klok'));
    return r;
  } catch (e) { toast(e.message, 'e'); return null; }
}
// Na boeken: timer weg (de backend zet hem zelf ook terug)
export const klokGeboekt = (soort, id) => { zetStand(sleutel(soort, id), null); window.dispatchEvent(new CustomEvent('jd-klok')); window.dispatchEvent(new CustomEvent('jd-klok-geboekt')); };
// Venster dicht: korter dan een minuut = alleen gekeken (weg); anders kiezen: nu boeken, bewaren als concept of weggooien.
// Geeft 'boek' | 'bewaar' | 'weg' | null (annuleren) terug.
export async function klokBijSluiten(soort, id, label = '') {
  const r = await klokActie(soort, id, 'pauze');
  const sec = r?.klok?.seconds ?? null;
  if (sec == null) return 'weg';
  if (sec < 60) return 'bewaar';   // net even open: niets vragen, de timer blijft op pauze staan (bovenin zichtbaar, weggooien met het kruisje)
  const { openModal } = await import('./overlays.jsx');
  return openModal((close) => (<>
    <h3>Tijd op {label || (soort === 'taak' ? 'deze taak' : 'dit ticket')}: {fmtKlok(sec)}</h3>
    <div className="hint" style={{ marginTop: 0 }}>De timer staat op pauze. Boek de tijd nu (afgerond op het kwartier), bewaar hem als concept om later verder te gaan, of gooi hem weg als je er niet echt aan gewerkt hebt.</div>
    <div className="foot"><button className="btn" onClick={() => close(null)}>Terug naar {soort === 'taak' ? 'de taak' : 'het ticket'}</button>
      <button className="btn" onClick={async () => { await klokActie(soort, id, 'reset'); close('weg'); }}>Weggooien</button>
      <button className="btn" onClick={() => close('bewaar')}>Bewaren (later boeken)</button>
      <button className="btn p" onClick={() => close('boek')}><CheckCircle2 size={14} /> Nu boeken</button></div>
  </>));
}

// Timer weggooien zonder te boeken (bijv. per ongeluk gestart)
export async function klokWeg(soort, id, label = '') {
  if (!await ask(`Timer${label ? ` van ${label}` : ''} weggooien zonder te boeken?`, 'Weggooien', true)) return;
  await klokActie(soort, id, 'reset');
}

// De koppeling ('hieraan werk ik') hoort bij de timer: is de timer weg, dan is overal in de app de koppeling los
let vorigActief;
function volgActief(t) {
  const k = t ? `${t.soort || 'ticket'}:${t.id}` : '';
  zetActief(t || null);
  if (vorigActief !== undefined && vorigActief !== k) window.dispatchEvent(new CustomEvent('jd-actief', { detail: t || null }));
  vorigActief = k;
}

let laatsteLijst = 0;
async function ververs(force) {
  if (!force && Date.now() - laatsteLijst < 4000) return;
  laatsteLijst = Date.now();
  try {
    const r = await api('tl.klokken', {}, { quiet: true, achter: true });
    if ('actief' in r) volgActief(r.actief);
    if ((r.idlePaused || []).length) toast(`Timer op pauze gezet: ${r.idleMin} minuten geen activiteit in de app. De tijd telt tot je laatste activiteit; hervat met de groene knop.`, 'e');
    const nu = new Set((r.klokken || []).map((k) => k.key));
    Object.keys(STAND).forEach((k) => { if (!nu.has(k)) delete STAND[k]; });
    const vandaag = new Date(); vandaag.setHours(0, 0, 0, 0);
    const grens = vandaag.getTime() / 1000;
    for (const k of r.klokken || []) {
      const oud = !k.running && (k.last || 0) < grens;
      if (oud && k.seconds < 60) { api('tl.klok', { soort: k.soort, id: k.id, actie: 'reset' }, { quiet: true, achter: true }).catch(() => {}); delete STAND[k.key]; continue; }   // gisteren even geopend: weg
      STAND[k.key] = { klok: { ...k, oud }, ontvangen: Date.now() / 1000 };
    }
    meld();
  } catch { /* geen Justdata-login of even niet bereikbaar */ }
}

function useTik(aan) {
  const [, setN] = useState(0);
  useEffect(() => {
    const f = () => setN((n) => n + 1);
    luister.add(f);
    const x = aan ? setInterval(f, 1000) : null;
    return () => { luister.delete(f); if (x) clearInterval(x); };
  }, [aan]);
}

// In het ticket / de taak: timer + start/pauze + Boeken. sessie = lopende automatische registratie (telt dan al mee).
export function TijdKlok({ soort = 'ticket', id, label = '', extra = {}, sessie = null, onBoek, exact = false }) {
  const k = sleutel(soort, id);
  useEffect(() => { ververs(true); }, [k]);
  const x = STAND[k];
  const loopt = !!x?.klok.running;
  useTik(true);
  const sec = seconden(k);
  const viaRegistratie = sec == null && !!sessie;   // geen timer: niets laten tikken (de registratie staat ernaast, per kwartier)
  return (
    <span className={`klok${loopt ? ' loopt' : x ? ' pauze' : ' uit'}`}>
      <span className="klok-tijd" title={loopt ? 'Timer loopt' : x ? 'Timer staat op pauze' : 'Timer staat uit: klik op de groene knop om te starten'}>{fmtKlok(sec || 0)}</span>
      {loopt
        ? <button type="button" className="klok-knop pauze" onClick={() => klokActie(soort, id, 'pauze')} title="Pauzeren (tijd staat stil, later hervatten)"><Pause size={13} /></button>
        : <button type="button" className="klok-knop start" onClick={() => klokActie(soort, id, 'start', { label, ...extra })} title={x ? 'Hervatten' : 'Tijd registreren starten'}><Play size={13} /></button>}
      {onBoek && (x || viaRegistratie) && <button type="button" className="klok-knop boek" onClick={() => onBoek(klokMinuten(soort, id, exact) || sessie?.minutes || (exact ? 5 : 15))} title={exact ? 'Tijd boeken (monitoring-alert: tot op de minuut)' : 'Tijd boeken (afgerond op het kwartier)'}><CheckCircle2 size={13} /> Boeken</button>}
      {x && <button type="button" className="klok-knop weg" onClick={() => klokWeg(soort, id, label)} title="Timer weggooien (niets boeken)"><X size={12} /></button>}
    </span>);
}

// Bovenin de app: alle timers (lopend en op pauze), klik = ticket of taak openen, Boeken opent het boekvenster daar.
// Stand van één timer (voor de 'Je werkt aan'-balk): {running, sec} of null; tikt elke seconde mee
export function useKlok(soort, id) {
  const k = id ? sleutel(soort, id) : null;
  const x = k ? STAND[k] : null;
  useTik(!!x?.klok.running);
  useEffect(() => { if (k) ververs(false); }, [k]);
  return x ? { running: x.klok.running, sec: seconden(k) || 0 } : null;
}

// Timers van een eerdere dag: per stuk boeken of weggooien (een nieuwe dag begint leeg)
async function eerderTonen(lijst, open) {
  const { openModal } = await import('./overlays.jsx');
  openModal((close) => (<>
    <h3>Nog te boeken van eerder</h3>
    <div className="hint" style={{ marginTop: 0 }}>Deze timers zijn van een eerdere dag en nog niet geboekt. Boek ze (op de juiste datum via Wanneer) of gooi ze weg als je er niet echt aan gewerkt hebt.</div>
    <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>{lijst.map((k) => (
      <div key={k.key} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <span style={{ flex: 1, minWidth: 0 }}><b>{k.label || (k.soort === 'taak' ? 'Projecttaak' : 'Ticket')}</b>
          <span className="hint" style={{ margin: 0 }}> · {new Date((k.last || 0) * 1000).toLocaleDateString('nl-NL')} · {fmtKlok(k.seconds)}</span></span>
        <button type="button" className="btn s p" onClick={() => { close(); open(k, true); }}>Boeken</button>
        <button type="button" className="btn s" onClick={async () => { await klokActie(k.soort, k.id, 'reset'); close(); }}>Weggooien</button>
      </div>))}</div>
    <div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div>
  </>));
}

// Ticket of taak van een timer openen (boek = daar meteen het boekvenster)
function openKlok(k, boek) {
  if (k.soort === 'taak') window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: k.projectId, taskId: k.id, label: k.label } }));
  else window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id: k.id } }));
  if (boek) setTimeout(() => window.dispatchEvent(new CustomEvent('jd-klok-boek', { detail: { key: k.key } })), 700);
}

// Afsluiten met open timers (v2.75.3): zelfde keuze als bij een ticket sluiten, per timer boeken of weggooien; daarna sluit de app.
// De app start altijd zonder timers.
const AFS = { open: false, bezig: false, gepauzeerd: [] };
const afsluitenOk = () => fetch('/api/afsluitenok', { method: 'POST', headers: TOKEN_HDR() }).catch(() => {});
function AfsluitLijst({ close }) {
  useTik(true);
  const lijst = Object.values(STAND).map((x) => x.klok).filter((k) => (seconden(k.key) || 0) >= 60);
  useEffect(() => { if (!lijst.length) close('klaar'); }, [lijst.length]);
  const [bezig, setBezig] = useState(false);
  const allesWeg = async () => { setBezig(true); for (const k of lijst) await klokActie(k.soort, k.id, 'reset'); close('klaar'); };
  return (<>
    <h3>App afsluiten: er staat nog tijd open</h3>
    <div className="hint" style={{ marginTop: 0 }}>Wil je deze tijd boeken? Boek per ticket of taak (afgerond op het kwartier, datum en tijd aan te passen via Wanneer), of gooi de timer weg als het ten onrechte was. De timers staan op pauze zolang je hier kiest. Daarna sluit de app; bij het starten begin je weer leeg.</div>
    <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>{lijst.map((k) => (
      <div key={k.key} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        {k.soort === 'taak' ? <BriefcaseBusiness size={14} /> : <Ticket size={14} />}
        <span style={{ flex: 1, minWidth: 0 }}><b>{k.label || (k.soort === 'taak' ? 'Projecttaak' : 'Ticket')}</b>
          <span className="hint" style={{ margin: 0 }}> · {fmtKlok(seconden(k.key) || 0)} · {klokMinuten(k.soort, k.id)} min</span></span>
        <button type="button" className="btn s p" disabled={bezig} onClick={() => close({ boek: k })}><CheckCircle2 size={13} /> Boeken</button>
        <button type="button" className="btn s" disabled={bezig} onClick={() => klokActie(k.soort, k.id, 'reset')}>Weggooien</button>
      </div>))}</div>
    <div className="foot">
      <button className="btn" disabled={bezig} onClick={() => close(null)}>Niet afsluiten, terug naar de app</button>
      <button className="btn" disabled={bezig} onClick={allesWeg}>Alles weggooien en afsluiten</button>
    </div>
  </>);
}
async function afsluitVraag() {
  if (AFS.open) return;
  AFS.open = true; AFS.bezig = true;
  await ververs(true);
  const { openModal } = await import('./overlays.jsx');
  const keus = await openModal((close) => <AfsluitLijst close={close} />);
  AFS.open = false;
  if (keus === 'klaar') { afsluitenOk(); return; }
  if (keus && keus.boek) { openKlok(keus.boek, true); return; }   // na het boeken komt de vraag vanzelf terug (jd-klok-geboekt)
  AFS.bezig = false;   // terug naar de app: wat liep, loopt weer
  for (const key of AFS.gepauzeerd) { const x = STAND[key]?.klok; if (x) await klokActie(x.soort, x.id, 'start'); }
  AFS.gepauzeerd = [];
}
if (typeof window !== 'undefined') {
  window.addEventListener('jd-klok-geboekt', () => { if (AFS.bezig && !AFS.open) setTimeout(afsluitVraag, 900); });
  window.__jdAfsluitVraag = afsluitVraag;   // testen in de testmodus (browser heeft geen venster om te sluiten)
}

// Gekoppeld ticket of taak ('Hieraan werk ik' / Koppel aan ticket): sleutel zoals bij de timers
let ACTIEF = null;
export const actiefSleutel = () => ACTIEF;
export const heeftKlok = (k) => !!(k && STAND[k]);
const zetActief = (t) => { ACTIEF = t ? (t.soort === 'taak' ? `taak:${t.id}` : String(t.id)) : null; meld(); };
export function useActiefKlok() {   // voor de blauwe balk: verbergen als het gekoppelde ticket al als timer bovenin staat
  const [, setN] = useState(0);
  useEffect(() => { const f = () => setN((n) => n + 1); luister.add(f); return () => luister.delete(f); }, []);
  return heeftKlok(ACTIEF);
}

// Tijd boeken of afronden vanaf een timer of de ticketbalk, zonder eerst het ticketvenster te openen
export async function boekTimer(t, klaar) {
  const { boekTicketTijd } = await import('./TicketVenster.jsx');
  const s = await api('tl.stand', { id: t.id }, { quiet: true }).then((r) => r.session).catch(() => null);
  const m = klokMinuten('ticket', t.id);
  return boekTicketTijd(t, s, m, klaar, m != null);   // er loopt een timer: die gaat na boeken altijd terug (audit B4)
}

export function KlokBalk({ strip = false }) {
  const [alle, setAlle] = useState(false);
  useEffect(() => {
    ververs(true);
    const actief = () => api('tl.actief', {}, { quiet: true, achter: true }).then((r) => zetActief(r.ticket)).catch(() => {});
    actief();
    const x = setInterval(() => ververs(false), 20000);
    // Hoofdvenster: elke seconde vragen of de gebruiker de app wil sluiten (het venster houdt dat tegen zolang er tijd open staat)
    const y = HOOFD ? setInterval(() => {
      fetch('/api/afsluitvraag', { method: 'POST', headers: TOKEN_HDR() }).then((r) => r.json()).then((r) => {
        if (r.vraag) { AFS.gepauzeerd = r.gepauzeerd || []; afsluitVraag(); }
      }).catch(() => {});
    }, 1000) : null;
    const op = () => ververs(true);
    const opActief = (e) => zetActief(e.detail || null);
    window.addEventListener('jd-klok', op);
    window.addEventListener('jd-actief', opActief);
    return () => { clearInterval(x); if (y) clearInterval(y); window.removeEventListener('jd-klok', op); window.removeEventListener('jd-actief', opActief); };
  }, []);
  const alleKlokken = Object.values(STAND).map((x) => x.klok);
  const eerder = alleKlokken.filter((k) => k.oud);   // van een eerdere dag en nog niet geboekt
  const lijst = alleKlokken.filter((k) => !k.oud).sort((a, b) => (b.key === ACTIEF) - (a.key === ACTIEF));
  const ontkoppel = async () => { const r = await act('tl.actief.set', { ticket: null }, { quiet: true, nobusy: true }); if (r) window.dispatchEvent(new CustomEvent('jd-actief', { detail: null })); };
  useTik(lijst.some((k) => k.running));
  if (!lijst.length && !eerder.length) return null;
  const toon = alle ? lijst : lijst.slice(0, 3);
  const open = openKlok;
  return (
    <span className={`klokbalk${strip ? ' strip' : ''}`}>
      {strip && <span className="klokstrip-kop">Timers</span>}
      {(strip ? lijst : toon).map((k) => (
        <span key={k.key} className={`klok kltop${k.running ? ' loopt' : ' pauze'}${k.key === ACTIEF ? ' gekoppeld' : ''}`}>
          {k.key === ACTIEF && <button type="button" className="klok-knop koppel" onClick={ontkoppel} title="Hieraan werk je: acties in de app zonder eigen ticket komen hierop. Klik om te ontkoppelen."><Link2 size={12} /></button>}
          <button type="button" className="klok-label" onClick={() => open(k)} title={`${k.label || (k.soort === 'taak' ? 'Projecttaak' : 'Ticket')} openen`}>
            {k.soort === 'taak' ? <BriefcaseBusiness size={13} /> : <Ticket size={13} />}<span className="lbl">{String(k.label || (k.soort === 'taak' ? 'Projecttaak' : 'Ticket')).slice(0, 34)}</span></button>
          <span className="klok-tijd">{fmtKlok(seconden(k.key) || 0)}</span>
          {k.running
            ? <button type="button" className="klok-knop pauze" onClick={() => klokActie(k.soort, k.id, 'pauze')} title="Pauzeren"><Pause size={12} /></button>
            : <button type="button" className="klok-knop start" onClick={() => klokActie(k.soort, k.id, 'start')} title="Hervatten"><Play size={12} /></button>}
          <button type="button" className="klok-knop boek" onClick={() => open(k, true)} title="Tijd boeken"><CheckCircle2 size={12} /></button>
          <button type="button" className="klok-knop weg" onClick={() => klokWeg(k.soort, k.id, k.label)} title="Timer weggooien (niets boeken)"><X size={11} /></button>
        </span>))}
      {!strip && lijst.length > 3 && <button type="button" className="klok kltop meer" onClick={() => setAlle(!alle)}>{alle ? 'minder' : `+${lijst.length - 3}`}</button>}
      {eerder.length > 0 && <button type="button" className="klok kltop meer eerder" onClick={() => eerderTonen(eerder, open)} title="Timers van een eerdere dag die nog niet geboekt zijn">Nog te boeken van eerder ({eerder.length})</button>}
    </span>);
}
