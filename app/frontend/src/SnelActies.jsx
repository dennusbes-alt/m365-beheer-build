// Snelle acties bij elk ticket (v2.72), overal hetzelfde: in het ticketvenster, de L1/L2-queue, het dashboard en de overzichten.
// Oppakken (aan mij + In Progress), Toewijzen (lijst met medewerkers L1 en L2) en Escaleren (alleen Level 1 -> Level 2: status
// Escalated, queue L2, notitie met de reden; zonder gekozen L2-collega staat het bij L2 onder 'Op te pakken').
import { useEffect, useRef, useState } from 'react';
import { ArrowUpFromLine, Check, ChevronDown, Hand, Search, UserPlus, Users } from 'lucide-react';
import { act, api } from './api.js';
import { metOverdracht } from './Overdracht.jsx';
import { openModal, toast } from './overlays.jsx';
import { Btn, menuInBeeld } from './ui.jsx';
import { openTicket } from './store.jsx';
import { MeewerkenKnop, meewerken } from './Tweede.jsx';

let OPT = null;
let OPT_BELOFTE = null;
const OPT_LUISTER = new Set();   // alle knoppen op het scherm krijgen de lijst zodra hij er is
// v2.161.7: een antwoord dat na een klantwissel binnenkomt blijft in api.js bewust eeuwig open (stil). Bleef sd.snel daarin hangen,
// dan bleven Toewijzen (grijs) en Escaleren (weg) tot een herstart. Nu: na 20 s opnieuw, en een mislukte poging wordt herhaald.
export function snelOpties(fresh = false) {
  if (OPT && !fresh) return Promise.resolve(OPT);
  if (!OPT_BELOFTE || fresh) {
    const b = Promise.race([api('sd.snel', {}, { quiet: true, nobusy: true }), new Promise((_, nee) => setTimeout(() => nee(new Error('te traag')), 20000))])
      .then((r) => { OPT = r; OPT_LUISTER.forEach((f) => f(r)); return r; })
      .catch(() => { if (OPT_BELOFTE === b) OPT_BELOFTE = null; return null; });
    OPT_BELOFTE = b;
  }
  return OPT_BELOFTE;
}
export function useOpties() {
  const [o, setO] = useState(OPT);
  useEffect(() => {
    OPT_LUISTER.add(setO);
    let poging = 0;
    let wacht = null;
    const haal = () => snelOpties().then((r) => { if (!r && poging++ < 5) wacht = setTimeout(haal, 4000 * poging); });
    if (!OPT) haal();
    return () => { OPT_LUISTER.delete(setO); clearTimeout(wacht); };
  }, []);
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
  const id = (r?.results?.find((x) => x.ok) || {}).id || ids[0];
  if (ok && typeof openen === 'function') openen(id);   // bijv. eerst het overzichtsvenster sluiten, dan het ticket openen
  else if (ok && openen) openTicket(id);
  return ok;
}
export async function toewijzenTickets(ids, rid, naam = '') {
  if (!rid) return false;
  return uitkomst(await metOverdracht('sd.triage', { ids, resourceId: rid }, { msg: `Toewijzen${naam ? ` aan ${naam}` : ''}...` }), `Toegewezen${naam ? ` aan ${naam}` : ''}`);
}
export async function escalerenTickets(tickets) {
  const r = await openModal((close) => <Escaleren tickets={tickets} close={close} />, { wide: true });
  if (!r) return false;
  return uitkomst(await act('sd.escaleren', { ids: tickets.map((t) => t.id), ...r }, { msg: 'Escaleren naar Level 2...' }), 'Geëscaleerd naar Level 2');
}

// Kan dit ticket nog naar L2? Alleen vanuit Level 1 (niet als het al in de L2-queue staat)
export const kanEscaleren = (t, o) => !!o?.l2Queue && String(t.queueId ?? '') !== String(o.l2Queue) && !t.escalated;

// De drie knoppen. t = ticket {id, assignedId, queueId, escalated, ...}; klaar = na een actie (lijst verversen)
// v2.158: hoofd = Oppakken als hoofdknop (alleen waar het de enige is, bijv. het ticketvenster); in lijsten secundair.
// mee = knop Meewerken (in het ticketvenster staat dat al bij Gegevens > Tweede behandelaars; Toewijzen kent ook 'mee').
// v2.161: kort = de knoptekst staat in een span.sa-lbl die de opmaak kan verbergen (alleen het icoon, bijv. in een smalle rij);
// de naam blijft voor schermlezers (aria-label) en als tooltip.
export function SnelActies({ t, klaar, openen = true, compact = false, escaleren = true, hoofd = true, mee = true, kort = false }) {
  const o = useOpties();
  const mijn = o?.me && String(t.assignedId) === String(o.me.id);
  const na = (ok) => { if (ok && klaar) klaar(); };
  const L = (s, h) => (kort ? <span className={h ? 'sa-lbl sa-hoofd' : 'sa-lbl'}>{s}</span> : s);
  const esc = compact ? 'Escaleren' : 'Escaleren naar L2';
  return (
    <span className={`snelacties${compact ? ' compact' : ''}`} onClick={(e) => e.stopPropagation()}>
      {!mijn && <Btn s v={hoofd ? 'p' : ''} icon={Hand} onClick={async () => na(await oppakkenTickets([t.id], { openen }))} title="Aan mij toewijzen, op In Progress en openen" aria-label={kort ? 'Oppakken' : undefined}>{L('Oppakken', true)}</Btn>}
      <ToewijzenKnop o={o} t={t} onKies={async (m) => na(await toewijzenTickets([t.id], m.id, m.name))} compact={compact || kort} label={L('Toewijzen')} />
      {mee && <MeewerkenKnop t={t} klaar={klaar} compact={compact} />}
      {escaleren && kanEscaleren(t, o) && <Btn s v="esc" icon={ArrowUpFromLine} onClick={async () => na(await escalerenTickets([t]))} title="Naar Level 2, met de reden als notitie (status Escalated)" aria-label={kort ? esc : undefined}>{L(esc)}</Btn>}
    </span>);
}

// Toewijzen: knop met een lijst (L1 en L2 apart, zoeken bij veel namen). Klik op een naam = direct behandelaar.
// v2.77: per naam ook 'mee' aanvinken = tweede behandelaar (optioneel); dan in één stap behandelaar + meewerkenden toewijzen.
export function ToewijzenKnop({ o: o0, t, onKies, compact = false, label = 'Toewijzen' }) {
  const eigen = useOpties();
  const o = o0 || eigen;
  const [open, setOpen] = useState(false);
  const [laden, setLaden] = useState(false);
  const [q, setQ] = useState('');
  const [links, setLinks] = useState(false);
  const [hoofd, setHoofd] = useState(null);   // gekozen behandelaar (als er ook meewerkenden gekozen worden)
  const [mee, setMee] = useState([]);         // tweede behandelaars
  const ref = useRef(null);
  const kanMee = !!t?.id;
  const rid = (m) => String(m.id).split(':')[0];
  const toggleMee = (m) => { setMee((l) => (l.some((x) => x.id === m.id) ? l.filter((x) => x.id !== m.id) : [...l, m])); if (hoofd && rid(hoofd) === rid(m)) setHoofd(null); };
  const klikNaam = (m) => {
    if (!mee.length) { setOpen(false); onKies(m); return; }   // gewone snelle toewijzing
    setHoofd(hoofd && hoofd.id === m.id ? null : m); setMee((l) => l.filter((x) => rid(x) !== rid(m)));
  };
  const uitvoeren = async () => {
    setOpen(false);
    if (hoofd) await onKies(hoofd);
    for (const m of mee) await meewerken([t.id], m);   // eslint-disable-line no-await-in-loop
    setHoofd(null); setMee([]);
  };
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
      <Btn s icon={UserPlus} onClick={async () => {
        const r = ref.current?.getBoundingClientRect(); setLinks(!!r && r.right < 340);
        if (!o) {   // lijst met collega's nog niet binnen: nu ophalen (nooit een grijze knop die niets doet)
          setLaden(true); const x = await snelOpties(true); setLaden(false);
          if (!x) { toast('De lijst met collega\'s kon niet worden opgehaald uit Autotask. Probeer het zo nog eens.', 'e'); return; }
        }
        setOpen(!open);
      }} title={laden ? 'Collega\'s ophalen...' : 'Toewijzen aan een collega'} disabled={laden}
        aria-haspopup="menu" aria-expanded={open} aria-label={typeof label === 'string' ? undefined : 'Toewijzen'}>{label}{!compact && <ChevronDown size={12} style={{ marginLeft: 2 }} />}</Btn>
      {open && (
        <div ref={menuInBeeld} className={`wijs-menu${links ? ' links' : ''}`} role="menu">
          {totaal > 8 && <div className="wijs-zoek"><Search size={13} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek collega..." /></div>}
          {groepen.map(([g, l]) => l.length > 0 && (
            <div key={g}><div className="wijs-groep">{g}</div>
              {l.map((m) => {
                const isMee = mee.some((x) => x.id === m.id);
                const isHoofd = hoofd && hoofd.id === m.id;
                return (
                  <div key={`${g}${m.id}`} className="wijs-rij">
                    <button type="button" role="menuitem" className={`${String(t?.assignedId) === rid(m) ? 'nu' : ''}${isHoofd ? ' kies' : ''}`}
                      onClick={() => klikNaam(m)} title={mee.length ? 'Als behandelaar kiezen' : 'Direct toewijzen als behandelaar'}>
                      {isHoofd && <Check size={12} style={{ marginRight: 4, verticalAlign: -1 }} />}{m.name}{m.lead ? <small> · verdeelt tickets</small> : null}{o?.me && rid(m) === String(o.me.id) ? <small> · ik</small> : null}</button>
                    {kanMee && <button type="button" className={`wijs-mee${isMee ? ' on' : ''}`} disabled={String(t?.assignedId) === rid(m) && !hoofd} onClick={() => toggleMee(m)}
                      title="Ook (of alleen) als tweede behandelaar: werkt mee aan het ticket (optioneel)"><Users size={12} /> mee</button>}
                  </div>);
              })}
            </div>))}
          {!totaal && <div className="hint" style={{ padding: 8 }}>Geen medewerkers in de inrichting (Servicedesk &gt; Instellingen).</div>}
          {kanMee && mee.length > 0 && (
            <div className="wijs-voet">
              <div className="hint" style={{ margin: 0 }}>Behandelaar: <b>{hoofd ? hoofd.name : 'blijft zoals hij is'}</b>{hoofd ? '' : ' (klik een naam om te kiezen)'}<br />Tweede behandelaar{mee.length > 1 ? 's' : ''}: <b>{mee.map((m) => m.name).join(', ')}</b></div>
              <Btn s v="p" onClick={uitvoeren}>Toewijzen</Btn>
            </div>)}
          {kanMee && !mee.length && <div className="hint" style={{ padding: '4px 10px 6px', margin: 0 }}>Klik een naam = behandelaar. Vink 'mee' aan voor tweede behandelaars (optioneel).</div>}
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
