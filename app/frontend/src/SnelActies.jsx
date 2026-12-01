// Snelle acties bij elk ticket (v2.72), overal hetzelfde: in het ticketvenster, de L1/L2-queue, het dashboard en de overzichten.
// Oppakken (aan mij + In Progress), Toewijzen (lijst met medewerkers L1 en L2) en Escaleren (alleen Level 1 -> Level 2: status
// Escalated, queue L2, notitie met de reden; zonder gekozen L2-collega staat het bij L2 onder 'Op te pakken').
import { useEffect, useRef, useState } from 'react';
import { ArrowUpFromLine, ChevronDown, Hand, Search, UserPlus } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';
import { openTicket } from './store.jsx';
import { MeewerkenKnop } from './Tweede.jsx';

let OPT = null;
let OPT_BELOFTE = null;
export function snelOpties(fresh = false) {
  if (OPT && !fresh) return Promise.resolve(OPT);
  if (!OPT_BELOFTE || fresh) OPT_BELOFTE = api('sd.snel', {}, { quiet: true }).then((r) => { OPT = r; return r; }).catch(() => { OPT_BELOFTE = null; return null; });
  return OPT_BELOFTE;
}
function useOpties() {
  const [o, setO] = useState(OPT);
  useEffect(() => { if (!o) snelOpties().then(setO); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return o;
}

const uitkomst = (r, wat) => {
  if (!r) return false;
  if (r.failed) toast(`${r.ok} gelukt, ${r.failed} niet: ${(r.results || []).filter((x) => !x.ok).map((x) => x.error).join('; ').slice(0, 300)}`, 'e');
  else toast(`${wat}: ${r.ok} ticket(s).`, 'g');
  return r.ok > 0;
};

export async function oppakkenTickets(ids, { openen = true } = {}) {
  const o = await snelOpties();
  if (!o?.me) { toast('Je Autotask-medewerker is niet gevonden.', 'e'); return false; }
  const r = await act('sd.triage', { ids, resourceId: o.me.id, ...(o.inProgress != null ? { status: o.inProgress } : {}) }, { msg: 'Oppakken...' });
  const ok = uitkomst(r, 'Opgepakt');
  if (ok && openen) openTicket((r.results.find((x) => x.ok) || {}).id || ids[0]);
  return ok;
}
export async function toewijzenTickets(ids, rid, naam = '') {
  if (!rid) return false;
  return uitkomst(await act('sd.triage', { ids, resourceId: rid }, { msg: `Toewijzen${naam ? ` aan ${naam}` : ''}...` }), `Toegewezen${naam ? ` aan ${naam}` : ''}`);
}
export async function escalerenTickets(tickets) {
  const r = await openModal((close) => <Escaleren tickets={tickets} close={close} />, { wide: true });
  if (!r) return false;
  return uitkomst(await act('sd.escaleren', { ids: tickets.map((t) => t.id), ...r }, { msg: 'Escaleren naar Level 2...' }), 'Geëscaleerd naar Level 2');
}

// Kan dit ticket nog naar L2? Alleen vanuit Level 1 (niet als het al in de L2-queue staat)
export const kanEscaleren = (t, o) => !!o?.l2Queue && String(t.queueId ?? '') !== String(o.l2Queue) && !t.escalated;

// De drie knoppen. t = ticket {id, assignedId, queueId, escalated, ...}; klaar = na een actie (lijst verversen)
export function SnelActies({ t, klaar, openen = true, compact = false, escaleren = true }) {
  const o = useOpties();
  const mijn = o?.me && String(t.assignedId) === String(o.me.id);
  const na = (ok) => { if (ok && klaar) klaar(); };
  return (
    <span className={`snelacties${compact ? ' compact' : ''}`} onClick={(e) => e.stopPropagation()}>
      {!mijn && <Btn s v="p" icon={Hand} onClick={async () => na(await oppakkenTickets([t.id], { openen }))} title="Aan mij toewijzen, op In Progress en openen">Oppakken</Btn>}
      <ToewijzenKnop o={o} t={t} onKies={async (m) => na(await toewijzenTickets([t.id], m.id, m.name))} compact={compact} />
      <MeewerkenKnop t={t} klaar={klaar} compact={compact} />
      {escaleren && kanEscaleren(t, o) && <Btn s v="esc" icon={ArrowUpFromLine} onClick={async () => na(await escalerenTickets([t]))} title="Naar Level 2, met de reden als notitie (status Escalated)">{compact ? 'Escaleren' : 'Escaleren naar L2'}</Btn>}
    </span>);
}

// Toewijzen: knop met een lijst (L1 en L2 apart, zoeken bij veel namen)
export function ToewijzenKnop({ o: o0, t, onKies, compact = false, label = 'Toewijzen' }) {
  const eigen = useOpties();
  const o = o0 || eigen;
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const weg = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') { e.stopPropagation(); setOpen(false); } };
    const dicht = () => setOpen(false);
    document.addEventListener('mousedown', weg);
    document.addEventListener('keydown', esc, true);
    ['jd-ticket', 'jd-taak', 'jd-bedrijf', 'jd-start'].forEach((n) => window.addEventListener(n, dicht));
    return () => { document.removeEventListener('mousedown', weg); document.removeEventListener('keydown', esc, true); ['jd-ticket', 'jd-taak', 'jd-bedrijf', 'jd-start'].forEach((n) => window.removeEventListener(n, dicht)); };
  }, [open]);
  const groepen = [['Level 1', o?.l1 || []], ['Level 2', o?.l2 || []]].map(([g, l]) => [g, l.filter((m) => !q || m.name.toLowerCase().includes(q.toLowerCase()))]);
  const totaal = (o?.l1?.length || 0) + (o?.l2?.length || 0);
  return (
    <span className="wijs" ref={ref}>
      <Btn s icon={UserPlus} onClick={() => setOpen(!open)} title="Toewijzen aan een collega" disabled={!o}>{label}{!compact && <ChevronDown size={12} style={{ marginLeft: 2 }} />}</Btn>
      {open && (
        <div className="wijs-menu" role="menu">
          {totaal > 8 && <div className="wijs-zoek"><Search size={13} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek collega..." /></div>}
          {groepen.map(([g, l]) => l.length > 0 && (
            <div key={g}><div className="wijs-groep">{g}</div>
              {l.map((m) => (
                <button key={`${g}${m.id}`} type="button" role="menuitem" className={String(t?.assignedId) === String(String(m.id).split(':')[0]) ? 'nu' : ''}
                  onClick={() => { setOpen(false); onKies(m); }}>{m.name}{m.lead ? <small> · triage</small> : null}{o?.me && String(m.id).split(':')[0] === String(o.me.id) ? <small> · ik</small> : null}</button>))}
            </div>))}
          {!totaal && <div className="hint" style={{ padding: 8 }}>Geen medewerkers in de inrichting (Servicedesk &gt; Instellingen).</div>}
        </div>)}
    </span>);
}

export function Escaleren({ tickets, close }) {
  const [reden, setReden] = useState('');
  const [wie, setWie] = useState('');
  const o = useOpties();
  const leden = o?.l2 || [];
  return (
    <>
      <h3>{tickets.length === 1 ? `Escaleren naar Level 2 · ${tickets[0].number || ''}` : `${tickets.length} tickets escaleren naar Level 2`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{tickets.slice(0, 4).map((t) => t.title).join(' · ')}{tickets.length > 4 ? ' ...' : ''}</div>
      <div className="hint">Het ticket gaat naar de Level 2-queue met status Escalated. Kies je niemand, dan staat het bij Level 2 onder 'Op te pakken'.</div>
      <label className="f">Waarom Level 2? Wat heb je al geprobeerd? (komt als notitie op het ticket)</label>
      <textarea rows={5} autoFocus value={reden} onChange={(e) => setReden(e.target.value)} placeholder="Bijv.: Intune-inschrijving faalt met fout 0x80180014, apparaat al uit Entra verwijderd en opnieuw geprobeerd." />
      <label className="f">Direct toewijzen aan (optioneel)</label>
      <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto', minWidth: 240 }}>
        <option value="">Nog niemand (Level 2 pakt het op)</option>
        {leden.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={reden.trim().length < 10} onClick={() => close({ reason: reden.trim(), resourceId: wie || null })}>Escaleren</button></div>
    </>);
}
