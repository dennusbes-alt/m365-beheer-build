// v2.104.3: uitgebreid filteren van ticketlijsten (L1/L2-queue en de overzichten uit het dashboard): per behandelaar (een gedeelde
// servicedesk-resource met een rol per collega staat per rol in de lijst), per rol, klant, prioriteit, status, soort, bron,
// leeftijd en deadline. Elke keuzelijst toont hoeveel tickets erbij horen; actieve filters staan als chips met een kruisje.
// De keuze wordt per lijst onthouden (localStorage).
import { useMemo, useState } from 'react';
import { Filter, X } from 'lucide-react';

export const LEEG = { beh: '', rol: '', klant: '', prio: '', status: '', soort: '', bron: '', leeftijd: '', deadline: '' };

export const behKey = (t) => (t.unassigned || !t.assignedId ? 'niemand' : t.assignedKey || String(t.assignedId));
const uren = (t) => (t.hours != null ? t.hours : (t.age || 0) * 24);
const LEEFTIJD = [['u1', 'Jonger dan 1 uur', 0, 1], ['u4', '1 tot 4 uur', 1, 4], ['d1', '4 tot 24 uur', 4, 24], ['d3', '1 tot 3 dagen', 24, 72],
  ['d7', '3 tot 7 dagen', 72, 168], ['oud', 'Ouder dan een week', 168, 1e9]];
const DEADLINE = [['laat', 'Over de deadline'], ['vandaag', 'Deadline vandaag'], ['week', 'Deadline binnen 7 dagen'], ['geen', 'Geen deadline']];

function deadlineVan(t) {
  if (t.overdue) return 'laat';
  const d = t.dueAt ? new Date(t.dueAt) : null;
  if (!d || Number.isNaN(d.getTime())) return t.due ? 'week' : 'geen';
  const nu = new Date();
  if (d.toDateString() === nu.toDateString()) return 'vandaag';
  return d - nu < 7 * 864e5 ? 'week' : 'later';
}

export function filterTickets(lijst, f) {
  return lijst.filter((t) => (!f.beh || behKey(t) === f.beh)
    && (!f.rol || (t.assignedRole || '') === f.rol)
    && (!f.klant || (t.company || '') === f.klant)
    && (!f.prio || (t.priority || '') === f.prio)
    && (!f.status || (t.waiting ? 'Wacht' : t.status || '') === f.status)
    && (!f.soort || (t.type || '') === f.soort)
    && (!f.bron || (t.source || '') === f.bron)
    && (!f.leeftijd || (() => { const x = LEEFTIJD.find((l) => l[0] === f.leeftijd); return x && uren(t) >= x[2] && uren(t) < x[3]; })())
    && (!f.deadline || deadlineVan(t) === f.deadline));
}

export function useTicketFilter(sleutel) {
  const [f, setF] = useState(() => { try { return { ...LEEG, ...JSON.parse(localStorage.getItem(`filter.${sleutel}`) || '{}') }; } catch { return { ...LEEG }; } });
  const zet = (v) => { setF(v); try { localStorage.setItem(`filter.${sleutel}`, JSON.stringify(v)); } catch { /* geen opslag */ } };
  return [f, zet];
}

const tel = (lijst, fn) => {
  const m = new Map();
  lijst.forEach((t) => { const [k, l] = fn(t); if (k === '' || k == null) return; const x = m.get(k) || { k, l, n: 0 }; x.n += 1; m.set(k, x); });
  return [...m.values()];
};

// lijst = alle tickets (zonder deze filters); f/setF uit useTicketFilter
export function TicketFilterBalk({ lijst, f, setF, mijnKey }) {
  const [open, setOpen] = useState(false);
  const opties = useMemo(() => {
    const beh = tel(lijst, (t) => [behKey(t), t.unassigned || !t.assignedId ? 'Niemand (niet toegewezen)' : t.assigned || 'Collega'])
      .sort((a, b) => (a.k === 'niemand' ? -1 : b.k === 'niemand' ? 1 : a.l.localeCompare(b.l, 'nl')));
    const s = (fn) => tel(lijst, fn).sort((a, b) => String(a.l).localeCompare(String(b.l), 'nl'));
    return {
      beh,
      rol: s((t) => [t.assignedRole || '', t.assignedRole]),
      klant: s((t) => [t.company || '', t.company]),
      prio: s((t) => [t.priority || '', t.priority]),
      status: s((t) => [(t.waiting ? 'Wacht' : t.status) || '', t.waiting ? 'Wacht (leverancier, derde, collega)' : t.status]),
      soort: s((t) => [t.type || '', t.type]),
      bron: s((t) => [t.source || '', t.source]),
      leeftijd: LEEFTIJD.map(([k, l, a, b]) => ({ k, l, n: lijst.filter((t) => uren(t) >= a && uren(t) < b).length })).filter((x) => x.n),
      deadline: DEADLINE.map(([k, l]) => ({ k, l, n: lijst.filter((t) => deadlineVan(t) === k).length })).filter((x) => x.n),
    };
  }, [lijst]);
  const VELDEN = [['beh', 'Behandelaar'], ['rol', 'Rol (resource role)'], ['klant', 'Klant'], ['prio', 'Prioriteit'], ['status', 'Status'], ['soort', 'Soort'],
    ['bron', 'Binnengekomen via'], ['leeftijd', 'Leeftijd'], ['deadline', 'Deadline']].filter(([k]) => opties[k].length > 0 || f[k]);
  const actief = Object.keys(LEEG).filter((k) => f[k]);
  const label = (k) => (opties[k].find((x) => x.k === f[k])?.l) || f[k];
  const zet = (k, v) => setF({ ...f, [k]: v });
  return (
    <div className="tf">
      <div className="tf-rij">
        <button type="button" className={`tf-knop${open || actief.length ? ' on' : ''}`} onClick={() => setOpen(!open)}><Filter size={14} /> Filters{actief.length ? ` (${actief.length})` : ''}</button>
        {mijnKey && <button type="button" className={`tf-snel${f.beh === mijnKey ? ' on' : ''}`} onClick={() => zet('beh', f.beh === mijnKey ? '' : mijnKey)}>Alleen van mij</button>}
        {opties.beh.some((x) => x.k === 'niemand') && <button type="button" className={`tf-snel${f.beh === 'niemand' ? ' on' : ''}`} onClick={() => zet('beh', f.beh === 'niemand' ? '' : 'niemand')}>Niet toegewezen</button>}
        {actief.map((k) => (
          <span key={k} className="tf-chip"><small>{VELDEN.find((v) => v[0] === k)?.[1] || k}:</small> {label(k)}<button type="button" onClick={() => zet(k, '')} title="Filter weghalen"><X size={12} /></button></span>))}
        {actief.length > 0 && <button type="button" className="tf-wis" onClick={() => setF({ ...LEEG })}>Alle filters wissen</button>}
      </div>
      {open && (
        <div className="tf-paneel">
          {VELDEN.map(([k, l]) => (
            <label key={k} className={f[k] ? 'on' : ''}><span>{l}</span>
              <select value={f[k]} onChange={(e) => zet(k, e.target.value)}>
                <option value="">Alle ({lijst.length})</option>
                {opties[k].map((x) => <option key={x.k} value={x.k}>{x.l} ({x.n})</option>)}
                {f[k] && !opties[k].some((x) => x.k === f[k]) && <option value={f[k]}>{f[k]} (0)</option>}
              </select></label>))}
        </div>)}
    </div>);
}
