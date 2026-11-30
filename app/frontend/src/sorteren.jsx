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
];

const prio = (t) => { const p = String(t.priority || '').toLowerCase(); return /crit|kritiek|urgent/.test(p) ? 0 : /high|hoog/.test(p) ? 1 : /med|normaal|normal/.test(p) ? 2 : /low|laag/.test(p) ? 3 : 4; };
const dag = (s) => { const m = /^(\d{2})-(\d{2})-(\d{4})/.exec(String(s || '')); return m ? `${m[3]}${m[2]}${m[1]}` : '99999999'; };
const tekst = (a, b) => String(a || '~').localeCompare(String(b || '~'), 'nl');

export function sorteerTickets(lijst, k) {
  const l = [...lijst];
  const ouderdom = (t) => (t.hours != null ? t.hours : (t.age || 0) * 24);
  const f = {
    aandacht: (a, b) => (b.overdue - a.overdue) || (prio(a) - prio(b)) || (ouderdom(b) - ouderdom(a)),
    nieuw: (a, b) => ouderdom(a) - ouderdom(b),
    oud: (a, b) => ouderdom(b) - ouderdom(a),
    deadline: (a, b) => dag(a.due).localeCompare(dag(b.due)) || (prio(a) - prio(b)),
    prioriteit: (a, b) => (prio(a) - prio(b)) || (b.overdue - a.overdue) || (ouderdom(b) - ouderdom(a)),
    klant: (a, b) => tekst(a.company, b.company) || (ouderdom(b) - ouderdom(a)),
    status: (a, b) => tekst(a.status, b.status) || (prio(a) - prio(b)),
    behandelaar: (a, b) => tekst(a.assigned, b.assigned) || (prio(a) - prio(b)),
  }[k];
  return f ? l.sort(f) : l;
}

export function useSortering(sleutel, standaard = 'aandacht') {
  const [k, setK] = useState(() => { try { return localStorage.getItem(`sort.${sleutel}`) || standaard; } catch { return standaard; } });
  const zet = (v) => { setK(v); try { localStorage.setItem(`sort.${sleutel}`, v); } catch { /* geen opslag */ } };
  return [k, zet];
}

export function SorteerKeuze({ value, onChange }) {
  return (
    <label className="sort-keuze" title="Sorteren">
      <ArrowDownUp size={14} />
      <select value={value} onChange={(e) => onChange(e.target.value)}>{SORTERINGEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
    </label>);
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
