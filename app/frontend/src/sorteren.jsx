// Sorteren van ticketlijsten (L1, L2, Mijn tickets, klantdashboard): één keuzelijst, keuze onthouden per lijst.
import { useEffect, useRef, useState } from 'react';
import { ArrowDownUp } from 'lucide-react';
import { api } from './api.js';
import { naast, openTicket } from './store.jsx';

export const SORTERINGEN = [
  ['aandacht', 'Eerst aandacht (te laat, prioriteit)'],
  ['nieuw', 'Nieuwste eerst'],
  ['oud', 'Oudste eerst'],
  ['deadline', 'Deadline (eerst)'],
  ['prioriteit', 'Prioriteit (hoog eerst)'],
  ['klant', 'Klant (A-Z)'],
  ['status', 'Status'],
  ['behandelaar', 'Behandelaar'],
  ['bijgewerkt', 'Laatst bijgewerkt eerst'],
  ['stil', 'Langst niets gebeurd'],
  ['contact', 'Contactpersoon (A-Z)'],
  ['soort', 'Soort (incident, verzoek, change)'],
  ['nummer', 'Ticketnummer'],
  ['onderwerp', 'Onderwerp (A-Z)'],
];

const prio = (t) => { const p = String(t.priority || '').toLowerCase(); return /crit|kritiek|urgent/.test(p) ? 0 : /high|hoog/.test(p) ? 1 : /med|normaal|normal/.test(p) ? 2 : /low|laag/.test(p) ? 3 : 4; };
const dag = (s) => { const m = /^(\d{2})-(\d{2})-(\d{4})/.exec(String(s || '')); return m ? `${m[3]}${m[2]}${m[1]}` : '99999999'; };
const tekst = (a, b) => String(a || '~').localeCompare(String(b || '~'), 'nl');
const tijd = (s, leeg) => { const x = s ? Date.parse(s) : NaN; return Number.isNaN(x) ? leeg : x; };

// omgekeerd: de gekozen volgorde andersom (knop naast de keuzelijst)
export function sorteerTickets(lijst, k, omgekeerd = false) {
  const l = [...lijst];
  const ouderdom = (t) => (t.hours != null ? t.hours : (t.age || 0) * 24);
  const f = {
    aandacht: (a, b) => (b.overdue - a.overdue) || (prio(a) - prio(b)) || (ouderdom(b) - ouderdom(a)),
    nieuw: (a, b) => ouderdom(a) - ouderdom(b),
    oud: (a, b) => ouderdom(b) - ouderdom(a),
    deadline: (a, b) => (a.dueAt || b.dueAt ? tijd(a.dueAt, 9e15) - tijd(b.dueAt, 9e15) : dag(a.due).localeCompare(dag(b.due))) || (prio(a) - prio(b)),
    prioriteit: (a, b) => (prio(a) - prio(b)) || (b.overdue - a.overdue) || (ouderdom(b) - ouderdom(a)),
    klant: (a, b) => tekst(a.company, b.company) || (ouderdom(b) - ouderdom(a)),
    status: (a, b) => tekst(a.status, b.status) || (prio(a) - prio(b)),
    behandelaar: (a, b) => tekst(a.assigned, b.assigned) || (prio(a) - prio(b)),
    bijgewerkt: (a, b) => tijd(b.lastActivity || b.createdAt, 0) - tijd(a.lastActivity || a.createdAt, 0),
    stil: (a, b) => tijd(a.lastActivity || a.createdAt, 9e15) - tijd(b.lastActivity || b.createdAt, 9e15),
    contact: (a, b) => tekst(a.contact, b.contact) || tekst(a.company, b.company),
    soort: (a, b) => tekst(a.type, b.type) || (prio(a) - prio(b)),
    nummer: (a, b) => String(a.number || '').localeCompare(String(b.number || ''), 'nl', { numeric: true }),
    onderwerp: (a, b) => tekst(a.title, b.title),
  }[k];
  if (f) l.sort(f);
  return omgekeerd ? l.reverse() : l;
}

export function useSortering(sleutel, standaard = 'aandacht') {
  const [k, setK] = useState(() => { try { return localStorage.getItem(`sort.${sleutel}`) || standaard; } catch { return standaard; } });
  const [om, setOm] = useState(() => { try { return localStorage.getItem(`sort.${sleutel}.om`) === '1'; } catch { return false; } });
  const zet = (v) => { setK(v); try { localStorage.setItem(`sort.${sleutel}`, v); } catch { /* geen opslag */ } };
  const zetOm = (v) => { setOm(v); try { localStorage.setItem(`sort.${sleutel}.om`, v ? '1' : '0'); } catch { /* geen opslag */ } };
  return [k, zet, om, zetOm];
}

// extra: [[k, label]] vooraan (bijv. de triagevolgorde van de server); omgekeerd/onOmkeren = knop om de volgorde om te draaien
export function SorteerKeuze({ value, onChange, extra = [], omgekeerd, onOmkeren }) {
  return (
    <span className="sort-keuze" title="Sorteren">
      <ArrowDownUp size={14} />
      <select value={value} onChange={(e) => onChange(e.target.value)}>{[...extra, ...SORTERINGEN].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      {onOmkeren && <button type="button" className={`sort-om${omgekeerd ? ' on' : ''}`} onClick={() => onOmkeren(!omgekeerd)} title={omgekeerd ? 'Volgorde terugdraaien' : 'Volgorde omdraaien'}>{omgekeerd ? '↑ omgekeerd' : '↓'}</button>}
    </span>);
}

// Zoeken in heel Autotask (ook afgeronde tickets en die van collega's) als de lijst zelf niets (meer) toont
export function TicketZoekAlles({ q, bekend = [] }) {
  const [res, setRes] = useState(null);
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (String(q || '').trim().length < 3) { setRes(null); return undefined; }
    tm.current = setTimeout(() => api('sd.zoek', { q: q.trim() }, { quiet: true }).then((r) => setRes(r.tickets || [])).catch(() => setRes([])), 400);
    return () => clearTimeout(tm.current);
  }, [q]);
  const extra = (res || []).filter((t) => !bekend.includes(t.id));
  if (!res || !extra.length) return null;
  return (
    <div className="card" style={{ padding: '8px 12px', margin: '8px 0' }}>
      <div className="hint" style={{ margin: '0 0 4px' }}>Ook gevonden in Autotask (andere of afgeronde tickets):</div>
      {extra.map((t) => (
        <div key={t.id} className="db-regel" role="button" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)}>
          <span className="m"><b>{t.title}</b><small>{[t.number, t.company, t.status, t.assigned].filter(Boolean).join(' · ')}</small></span></div>))}
    </div>);
}
