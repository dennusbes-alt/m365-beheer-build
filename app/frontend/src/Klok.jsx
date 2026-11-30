// Timer per ticket en projecttaak (v2.72): telt per seconde, groene startknop (beginnen / hervatten), pauzeknop en Boeken.
// Zichtbaar in het ticketvenster, het taakvenster en bovenin de app (KlokBalk). De stand staat in de backend (h_ticketlog, tl.klok),
// zodat de automatische registratie dezelfde tijd boekt; pauzes tellen niet.
import { useEffect, useState } from 'react';
import { BriefcaseBusiness, CheckCircle2, Pause, Play, Ticket, X } from 'lucide-react';
import { api } from './api.js';
import { ask, toast } from './overlays.jsx';

const STAND = {};   // sleutel ('123' of 'taak:5') -> {klok, ontvangen}
const luister = new Set();
const meld = () => luister.forEach((f) => f());
const sleutel = (soort, id) => (soort === 'taak' ? `taak:${id}` : String(id));
const zetStand = (k, klok) => { if (klok) STAND[k] = { klok, ontvangen: Date.now() / 1000 }; else delete STAND[k]; meld(); };

export const seconden = (k) => { const x = STAND[k]; if (!x) return null; return x.klok.seconds + (x.klok.running ? Date.now() / 1000 - x.ontvangen : 0); };
export const klokMinuten = (soort, id) => { const s = seconden(sleutel(soort, id)); return s == null ? null : Math.max(15, Math.ceil(s / 60 / 15) * 15); };
export const fmtKlok = (s) => { const t = Math.max(0, Math.floor(s)); const p = (n) => String(n).padStart(2, '0'); return `${p(Math.floor(t / 3600))}:${p(Math.floor((t % 3600) / 60))}:${p(t % 60)}`; };

export async function klokActie(soort, id, actie, extra = {}) {
  try {
    const r = await api('tl.klok', { soort, id, actie, ...extra }, { quiet: true });
    zetStand(sleutel(soort, id), r.klok);
    window.dispatchEvent(new CustomEvent('jd-klok'));
    return r;
  } catch (e) { toast(e.message, 'e'); return null; }
}
// Na boeken: timer weg (de backend zet hem zelf ook terug)
export const klokGeboekt = (soort, id) => { zetStand(sleutel(soort, id), null); window.dispatchEvent(new CustomEvent('jd-klok')); };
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

let laatsteLijst = 0;
async function ververs(force) {
  if (!force && Date.now() - laatsteLijst < 4000) return;
  laatsteLijst = Date.now();
  try {
    const r = await api('tl.klokken', {}, { quiet: true, achter: true });
    const nu = new Set((r.klokken || []).map((k) => k.key));
    Object.keys(STAND).forEach((k) => { if (!nu.has(k)) delete STAND[k]; });
    (r.klokken || []).forEach((k) => { STAND[k.key] = { klok: k, ontvangen: Date.now() / 1000 }; });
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
export function TijdKlok({ soort = 'ticket', id, label = '', extra = {}, sessie = null, onBoek }) {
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
      {onBoek && (x || viaRegistratie) && <button type="button" className="klok-knop boek" onClick={() => onBoek(klokMinuten(soort, id) || sessie?.minutes || 15)} title="Tijd boeken (afgerond op het kwartier)"><CheckCircle2 size={13} /> Boeken</button>}
      {x && <button type="button" className="klok-knop weg" onClick={() => klokWeg(soort, id, label)} title="Timer weggooien (niets boeken)"><X size={12} /></button>}
    </span>);
}

// Bovenin de app: alle timers (lopend en op pauze), klik = ticket of taak openen, Boeken opent het boekvenster daar.
export function KlokBalk() {
  useEffect(() => {
    ververs(true);
    const x = setInterval(() => ververs(false), 20000);
    const op = () => ververs(true);
    window.addEventListener('jd-klok', op);
    return () => { clearInterval(x); window.removeEventListener('jd-klok', op); };
  }, []);
  const lijst = Object.values(STAND).map((x) => x.klok);
  useTik(lijst.some((k) => k.running));
  if (!lijst.length) return null;
  const open = (k, boek) => {
    if (k.soort === 'taak') window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: k.projectId, taskId: k.id, label: k.label } }));
    else window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id: k.id } }));
    if (boek) setTimeout(() => window.dispatchEvent(new CustomEvent('jd-klok-boek', { detail: { key: k.key } })), 700);
  };
  return (
    <span className="klokbalk">
      {lijst.slice(0, 3).map((k) => (
        <span key={k.key} className={`klok kltop${k.running ? ' loopt' : ' pauze'}`}>
          <button type="button" className="klok-label" onClick={() => open(k)} title={`${k.label || (k.soort === 'taak' ? 'Projecttaak' : 'Ticket')} openen`}>
            {k.soort === 'taak' ? <BriefcaseBusiness size={13} /> : <Ticket size={13} />}<span className="lbl">{String(k.label || '').slice(0, 22)}</span></button>
          <span className="klok-tijd">{fmtKlok(seconden(k.key) || 0)}</span>
          {k.running
            ? <button type="button" className="klok-knop pauze" onClick={() => klokActie(k.soort, k.id, 'pauze')} title="Pauzeren"><Pause size={12} /></button>
            : <button type="button" className="klok-knop start" onClick={() => klokActie(k.soort, k.id, 'start')} title="Hervatten"><Play size={12} /></button>}
          <button type="button" className="klok-knop boek" onClick={() => open(k, true)} title="Tijd boeken"><CheckCircle2 size={12} /></button>
          <button type="button" className="klok-knop weg" onClick={() => klokWeg(k.soort, k.id, k.label)} title="Timer weggooien (niets boeken)"><X size={11} /></button>
        </span>))}
      {lijst.length > 3 && <span className="klok kltop meer">+{lijst.length - 3}</span>}
    </span>);
}
