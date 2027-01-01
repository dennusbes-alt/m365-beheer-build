// Tweede behandelaars (Autotask: secondary resources), v2.77. Meewerken aan een ticket zonder het over te nemen: jezelf of een collega
// erbij zetten. Optioneel: een ticket mag ook geen tweede behandelaar hebben. Het tarief volgt het niveau van de medewerker
// (Level 2 standaard Level 2, Level 1 altijd Level 1); dat regelt de backend.
import { useEffect, useRef, useState } from 'react';
import { ChevronDown, Search, Users, X } from 'lucide-react';
import { act, api, lees } from './api.js';
import { toast } from './overlays.jsx';
import { Btn, menuInBeeld } from './ui.jsx';
import { snelOpties, useOpties } from './SnelActies.jsx';

export async function meewerken(ids, m = null) {
  const r = await act('sd.tweede.add', { ids, ...(m ? { resourceId: m.id } : {}) }, { msg: m ? `${m.name} als tweede behandelaar...` : 'Meewerken...' });
  if (!r) return null;
  if (r.failed) toast(`${r.ok} gelukt, ${r.failed} niet: ${(r.results || []).filter((x) => !x.ok).map((x) => x.error).join('; ').slice(0, 300)}`, 'e');
  else if ((r.results || []).every((x) => x.already)) toast(m ? `${m.name} werkt al mee.` : 'Je werkt al mee aan dit ticket.', '');
  else toast(m ? `${m.name} werkt mee (tweede behandelaar).` : 'Je werkt mee aan dit ticket (tweede behandelaar).', 'g');
  return r;
}

// Knop 'Meewerken' met keuze: ikzelf of een collega (L1 / L2)
export function MeewerkenKnop({ t, klaar, compact = false }) {
  const o = useOpties();   // v2.161.7: haalt opnieuw op als het mislukte (was: grijze knop tot een herstart)
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [links, setLinks] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
    document.addEventListener('mousedown', weg); document.addEventListener('keydown', esc, true);
    return () => { document.removeEventListener('mousedown', weg); document.removeEventListener('keydown', esc, true); };
  }, [open]);
  const kies = async (m) => { setOpen(false); const r = await meewerken([t.id], m); if (r && r.ok && klaar) klaar(); };
  const groepen = [['Level 1', o?.l1 || []], ['Level 2', o?.l2 || []]].map(([g, l]) => [g, l.filter((m) => String(m.id).split(':')[0] !== String(o?.me?.id) && (!q || m.name.toLowerCase().includes(q.toLowerCase())))]);
  const mijn = o?.me && String(t.assignedId) === String(o.me.id);
  return (
    <span className="wijs" ref={ref}>
      <Btn s icon={Users} onClick={async () => { const r = ref.current?.getBoundingClientRect(); setLinks(!!r && r.right < 340); if (!o && !await snelOpties(true)) { toast('De lijst met collega\'s kon niet worden opgehaald uit Autotask. Probeer het zo nog eens.', 'e'); return; } setOpen(!open); }} title="Meewerken zonder het ticket over te nemen: jezelf of een collega als tweede behandelaar (secondary resource)">{compact ? 'Meewerken' : 'Meewerken'}<ChevronDown size={12} style={{ marginLeft: 2 }} /></Btn>
      {open && (
        <div ref={menuInBeeld} className={`wijs-menu${links ? ' links' : ''}`} role="menu">
          {!mijn && <><div className="wijs-groep">Ikzelf</div><button type="button" role="menuitem" onClick={() => kies(null)}><b>Ik werk mee</b> <small>· tweede behandelaar</small></button></>}
          <div className="wijs-zoek"><Search size={13} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Collega als tweede behandelaar..." /></div>
          {groepen.map(([g, l]) => l.length > 0 && (
            <div key={g}><div className="wijs-groep">{g}</div>
              {l.map((m) => <button key={`${g}${m.id}`} type="button" role="menuitem" disabled={String(t.assignedId) === String(m.id).split(':')[0]} onClick={() => kies(m)}>{m.name}</button>)}
            </div>))}
        </div>)}
    </span>);
}

// In het ticketvenster: wie werkt er mee, erbij zetten of weghalen
export function TweedeBehandelaars({ ticketId, assignedId, resources = [], me }) {
  const [l, setL] = useState(null);
  const [kiezen, setKiezen] = useState(false);
  const laad = () => lees('sd.tweede', { id: ticketId }, (r) => setL(r.items || [])).catch(() => setL([]));
  useEffect(() => { laad(); }, [ticketId]); // eslint-disable-line react-hooks/exhaustive-deps
  const erbij = async (m) => { const r = await meewerken([ticketId], m); if (r && r.items) setL(r.items); else if (r) laad(); setKiezen(false); };
  const weg = async (x) => { const r = await act('sd.tweede.weg', { id: ticketId, itemId: x.id }, { msg: 'Weghalen...' }); if (r) setL(r.items || []); };
  const ikErbij = (l || []).some((x) => x.resourceId === me);
  const kandidaten = resources.filter((r) => r.id !== assignedId && !(l || []).some((x) => x.resourceId === r.id) && !r.shared);
  return (
    <div className="tv-veld"><label title="Meewerken zonder het ticket over te nemen (optioneel)">Tweede behandelaars <span className="hint tv-veld-x" style={{ margin: 0, fontWeight: 400 }}>(meewerken, optioneel)</span></label>
      {l == null ? <span className="hint" style={{ margin: 0 }}>Ophalen...</span> : (
        <div className="tb-lijst">
          {l.length === 0 && <span className="hint" style={{ margin: 0 }}>Niemand werkt mee.</span>}
          {l.map((x) => (
            <span key={x.id} className="chip tb-chip" title={x.role ? `Rol: ${x.role}` : ''}>{x.name}{x.role ? <small> · {x.role.replace(/ support/i, '')}</small> : null}
              <button type="button" onClick={() => weg(x)} title="Weghalen als tweede behandelaar"><X size={11} /></button></span>))}
        </div>)}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
        {me && me !== assignedId && !ikErbij && <button className="linkknop" onClick={() => erbij(null)}>Ik werk mee</button>}
        {!kiezen ? <button className="linkknop" onClick={() => setKiezen(true)}>Collega erbij</button>
          : <select autoFocus defaultValue="" onChange={(e) => { const m = kandidaten.find((r) => String(r.id) === e.target.value); if (m) erbij(m); }} onBlur={() => setKiezen(false)}>
            <option value="">Kies een collega...</option>{kandidaten.map((r) => <option key={r.key || r.id} value={r.id}>{r.name}</option>)}</select>}
      </div>
    </div>);
}
