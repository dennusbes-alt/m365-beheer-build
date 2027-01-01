// Ticket: invoervak bovenaan (wisselknoppen: notitie, tijd, klant informeren, to-do, service call, oplossing vastleggen, afronden)
// en 'Nog af te handelen' (open service calls en to-do's van dit ticket). Zo hoef je niet te scrollen naar de acties.
import { useEffect, useRef, useState } from 'react';
import { BookOpen, CalendarClock, CalendarPlus, CheckCircle2, Clock, Lightbulb, ListTodo, Mail, Send, StickyNote } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Card, Chip, Kies, Tijd } from './ui.jsx';
import { WAAR_LEEG, WaarKeuze, serviceCall, waarGegevens } from './Planning.jsx';
import { BuitenContract, NiveauKeuze } from './Niveau.jsx';
import { MON_MIN, klokGeboekt, klokMinuten } from './Klok.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { EindKeuze } from './Autotask.jsx';
import { WijzigingInvoer, wijzigingOk, wijzigingVelden } from './Wijzigingen.jsx';
import { MailNaar, useTicketContact } from './Contact.jsx';
import { TijdErbij, boekErbij, standaardTijd } from './TijdErbij.jsx';
import { metOrganisatie } from './OrgKiezen.jsx';
import { GeenTijdReden, afsluiten, geenTijdOk, metToch } from './Afsluiten.jsx';

const MET_TIJD = ['notitie', 'klant', 'todo', 'call', 'oplossing'];   // acties waar de tijd meteen bij geboekt kan worden

const MODI = [['notitie', 'Notitie', StickyNote], ['tijd', 'Tijd boeken', Clock], ['klant', 'Klant informeren', Mail], ['todo', 'To-do / terugbellen', ListTodo],
  ['call', 'Service call', CalendarPlus], ['oplossing', 'Oplossing vastleggen', BookOpen], ['afronden', 'Afronden', CheckCircle2]];
const pad = (n) => String(n).padStart(2, '0');
const nuLokaal = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
const PLACEHOLDER = {
  notitie: 'Interne notitie, bijv. wat je hebt gecontroleerd of afgesproken...',
  tijd: 'Wat heb je gedaan? Steekwoorden zijn genoeg, bijv.: outlook profiel opnieuw, ost weg, werkt weer',
  klant: 'Bericht aan de klant, bijv.: We hebben uw account aangemaakt; u ontvangt de inloggegevens telefonisch.',
  todo: 'Wat moet de collega doen? Bijv.: graag terugbellen over de nieuwe laptop',
  call: 'Wat gaat er gebeuren bij de afspraak? Bijv.: laptop installeren op locatie',
  oplossing: 'De oplossing in stappen, zodat een collega het de volgende keer zelf kan:\n1. ...\n2. ...\n3. Controleren: ...',
  afronden: 'De oplossing (optioneel: leeg = wat al in het ticket staat, bijv. je laatste notitie)',
};

export function Invoer({ d, t, klaar, acties }) {
  const [modus, setModus] = useState('notitie');
  const [tekst, setTekst] = useState('');
  const [x, setX] = useState({});
  const [opties, setOpties] = useState({});
  const [bezig, setBezig] = useState(false);
  const zet = (k, v) => setX((o) => ({ ...o, [k]: v }));
  const kies = (m) => {
    setModus(m);
    if (m === 'tijd' || m === 'afronden') setX((o) => ({ min: o.min || klokMinuten('ticket', t.id, !!t.monitoring) || d.session?.minutes || (t.monitoring ? 5 : 15), end: o.end || ((t.monthChanges || t.license || /licen|telefon|ipone|simkaart|mobiel abonnement/i.test(`${t.title} ${t.description || ''}`)) ? 'invoice' : 'complete'), ...o }));
    if (m === 'tijd' && !opties.statussen) api('sd.statussen', {}, { quiet: true }).then((r) => setOpties((o) => ({ ...o, statussen: r.statuses }))).catch(() => {});
    if (m === 'todo' && !opties.todo) {
      api('sd.todo.opties', {}, { quiet: true }).then((r) => setOpties((o) => ({ ...o, todo: r }))).catch((e) => setOpties((o) => ({ ...o, todo: { error: e.message } })));
      setX((o) => ({ kind: 'bellen', when: nuLokaal(), ...o }));
    }
    if (m === 'call' && !opties.call) {
      api('sc.opties', {}, { quiet: true }).then((r) => { setOpties((o) => ({ ...o, call: r })); setX((o) => ({ ...o, who: o.who || r.me || '' })); })
        .catch((e) => setOpties((o) => ({ ...o, call: { error: e.message, people: [] } })));
      const m2 = new Date(); m2.setDate(m2.getDate() + 1);
      setX((o) => ({ datum: `${m2.getFullYear()}-${pad(m2.getMonth() + 1)}-${pad(m2.getDate())}`, van: '09:00', tot: '10:00', ...o }));
    }
    if (m === 'oplossing') setX((o) => ({ titel: o.titel || t.title, ...o }));
  };
  // v2.142.1: knop 'Afronden' bij Status en afronden (Acties) zet dit vak op Afronden en scrollt erheen
  const vak = useRef(null);
  const kiesRef = useRef(kies);
  kiesRef.current = kies;
  useEffect(() => {
    const h = (e) => {
      if (e.detail?.id !== t.id) return;
      kiesRef.current(e.detail.modus || 'afronden');
      setTimeout(() => { vak.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }); vak.current?.querySelector('textarea')?.focus(); }, 60);
    };
    window.addEventListener('jd-invoer', h);
    return () => window.removeEventListener('jd-invoer', h);
  }, [t.id]);
  // Ready to Invoice = afgerond met een licentie-/telefoniewijziging: dan moet ingevuld zijn welke (of het ticket heeft er al een)
  const wijzigingNodig = (modus === 'afronden' || (modus === 'tijd' && x.afrond)) && x.end === 'invoice';
  const leeg = tekst.trim().length < (modus === 'afronden' || modus === 'tijd' ? 0 : 3);
  const [naar, setNaar] = useTicketContact(t);
  const kan = !bezig && !leeg && (modus !== 'klant' || naar?.email) && (modus !== 'todo' || x.for) && (modus !== 'call' || (x.who && x.datum && x.van && x.tot > x.van && waarGegevens(x.waar || WAAR_LEEG).ok))
    && (modus !== 'tijd' || x.min > 0) && (modus !== 'afronden' || (x.min >= 0 && geenTijdOk(x.min, x.reden))) && !(wijzigingNodig && !wijzigingOk(x.wijz));
  const tmin = MET_TIJD.includes(modus) ? (x.tmin ?? standaardTijd(t, d.session)) : 0;
  const verstuur = async () => {
    setBezig(true);
    let r = null;
    let geboekt = '';
    const tk = tekst.trim();
    try {
      if (modus === 'notitie') r = await act('sd.notitie', { id: t.id, ticketNumber: t.number, title: (x.titel || '').trim() || 'Notitie', text: tk, internal: x.intern !== false }, { msg: x.intern !== false ? 'Interne notitie toevoegen...' : 'Notitie toevoegen...' });
      if (modus === 'tijd') {
        r = await metToch('sd.tijd', { id: t.id, minutes: +x.min, text: tk.length >= 5 ? tk : (tk ? `${tk} (via Justdata beheer)` : ''), note: !!x.note, status: !x.afrond && x.status ? +x.status : null, end: x.afrond ? (x.end || 'complete') : null, resolution: x.afrond ? tk : '', changes: wijzigingNodig ? wijzigingVelden(x.wijz) : [], niveau: x.niveau || d.session?.niveau || null, outside: !!x.outside, start: x.eerder && x.begin ? x.begin : null }, { msg: 'Tijd boeken in Autotask...' });
        if (r) { toast(`${t.number}: ${r.done.join(', ')}.`, 'g'); if (!(x.eerder && x.begin)) klokGeboekt('ticket', t.id); }
      }
      if (modus === 'klant') r = await act('sd.contact.mail', { id: t.id, ticketNumber: t.number, message: tk }, { msg: 'E-mail versturen...' });
      if (modus === 'todo') {
        r = await act('sd.todo.nieuw', { for: Number(x.for), kind: x.kind || 'bellen', text: tk, caller: t.contact?.name || '', phone: t.contact?.mobile || t.contact?.phone || '',
          when: new Date(x.when).toISOString(), started: opties.todo?.started, companyId: t.companyId ?? null, companyName: t.company || '', contactId: t.contactId || null,
          ticketId: t.id, ticketNumber: t.number }, { msg: 'To-do aanmaken en doorgeven...' });
      }
      if (modus === 'call') {
        const wg = waarGegevens(x.waar || WAAR_LEEG);
        r = await act('sc.nieuw', { ticketId: t.id, who: x.who, start: `${x.datum}T${x.van}`, end: `${x.datum}T${x.tot}`, description: tk, invite: wg.invite, teams: wg.teams, address: wg.address }, { msg: wg.invite.length ? 'Service call inplannen en de klant uitnodigen...' : 'Service call inplannen...' });
        if (r?.invited) toast(`${r.invited} genodigde(n) krijgen een Outlook-uitnodiging.`, 'g');
        if (r?.calendarError) toast(`Niet in de agenda: ${r.calendarError}`, 'e');
      }
      if (modus === 'oplossing') {
        r = await metOrganisatie('ig.vastleggen', { title: (x.titel || t.title).trim(), problem: t.description || '', solution: tk, keywords: (x.trefwoorden || '').trim(), company: t.company,
          ticket: `${t.number} ${t.title}`, ticketId: t.id }, { msg: 'Nalezen en vastleggen in IT Glue...' });
        if (r) toast(`Vastgelegd in IT Glue bij ${r.org}.`, 'g');
      }
      if (modus === 'afronden') {
        r = await afsluiten([{ id: t.id, reden: x.reden || '', number: t.number, minutes: +x.min, text: tk, end: x.end || 'complete', changes: wijzigingNodig ? wijzigingVelden(x.wijz) : [], niveau: x.niveau || d.session?.niveau || null, outside: !!x.outside, start: x.eerder && x.begin ? x.begin : null }], 'Ticket afronden in Autotask...');
        if (r && (!r.failed || r.results.some((y) => y.booked))) klokGeboekt('ticket', t.id);
        if (r && r.failed) { toast(r.results.filter((y) => !y.ok).map((y) => y.error).join('; ').slice(0, 600), 'e'); r = null; } else if (r) toast(`${t.number} afgerond.`, 'g');
      }
      if (r && tmin > 0) {   // tijd hoort bij de actie: meteen boeken, met de actie als omschrijving
        const wie = (opties.todo?.resources || []).find((p) => String(p.id) === String(x.for))?.name || 'collega';
        const oms = { notitie: `${(x.titel || '').trim() && x.titel.trim() !== 'Notitie' ? `${x.titel.trim()}: ` : ''}${tk}`, klant: `Klant geïnformeerd: ${tk}`,
          todo: `To-do voor ${wie}: ${tk}`, call: `Service call ingepland (${x.datum} ${x.van}-${x.tot}): ${tk}`,
          oplossing: `Oplossing vastgelegd in IT Glue: ${(x.titel || t.title).trim()}` }[modus];
        geboekt = await boekErbij(t, tmin, oms, d.session);
        if (geboekt === null) { toast('De actie is gelukt, maar de tijd is niet geboekt. Boek hem via Tijd boeken.', 'e'); geboekt = ''; }
      }
    } finally { setBezig(false); }
    if (!r) return;
    if (['notitie', 'klant', 'todo', 'call'].includes(modus)) toast({ notitie: 'Notitie toegevoegd.', klant: 'Klant geïnformeerd (ook als notitie op het ticket).', todo: "To-do aangemaakt en doorgegeven.", call: 'Service call ingepland.' }[modus] + geboekt, 'g');
    else if (modus === 'oplossing' && geboekt) toast(geboekt.trim(), 'g');
    setTekst('');
    setX((o) => ({ ...o, waar: WAAR_LEEG, titel: '', note: false, status: '', afrond: false, trefwoorden: '', eerder: false, outside: false, wijz: null, tmin: undefined }));
    klaar();
  };
  const knop = { notitie: 'Notitie toevoegen', tijd: x.afrond ? 'Tijd boeken en afronden' : 'Tijd boeken', klant: 'Versturen', todo: 'To-do aanmaken', call: 'Inplannen', oplossing: 'Vastleggen in IT Glue', afronden: 'Afronden' }[modus]
    + (tmin > 0 ? ` + ${tmin} min` : '');
  return (
    <div ref={vak}><Card title="Wat wil je doen?" icon={CheckCircle2}>
      <div className="tv-modi">{MODI.map(([k, l, I]) => <button key={k} type="button" className={modus === k ? 'on' : ''} onClick={() => kies(k)}><I size={14} />{l}</button>)}</div>
      {modus === 'notitie' && <input value={x.titel || ''} onChange={(e) => zet('titel', e.target.value)} placeholder="Titel (optioneel)" style={{ width: '100%', marginBottom: 6 }} />}
      {modus === 'oplossing' && <input value={x.titel || ''} onChange={(e) => zet('titel', e.target.value)} placeholder="Titel van de werkinstructie" style={{ width: '100%', marginBottom: 6 }} />}
      {modus === 'klant' && <div className="hint" style={{ margin: '0 0 6px' }}>Komt ook als notitie op het ticket. Antwoorden komen via het servicedeskpostvak in het ticket.</div>}
      {modus === 'klant' && <MailNaar t={t} contact={naar} onChange={setNaar} />}
      <><textarea rows={modus === 'oplossing' ? 6 : 4} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder={PLACEHOLDER[modus] + (modus === 'tijd' ? ' (optioneel)' : '')} style={{ width: '100%' }} /><Schrijfhulp tekst={tekst} soort={{ notitie: 'notitie', tijd: 'tijd', klant: 'klant', todo: 'notitie', call: 'notitie', oplossing: 'oplossing', afronden: 'oplossing' }[modus]} titel={t.title} onVervang={setTekst} /></>
      <div className="tv-invoer-opties">
        {modus === 'notitie' && <label className="tv-intern" title="Internal Only: alleen zichtbaar voor Justdata, niet voor de klant">
          <input type="checkbox" checked={x.intern !== false} onChange={(e) => zet('intern', e.target.checked)} /> Alleen intern</label>}
        {(modus === 'tijd' || modus === 'afronden') && <>
          <span className="hint" style={{ margin: 0 }}>Tijd</span>
          {(t.monitoring ? MON_MIN : [15, 30, 45, 60, 90, 120]).map((m) => <Kies key={m} on={+x.min === m} onClick={() => zet('min', m)}>{m < 60 ? `${m} min` : `${m / 60} uur`}</Kies>)}
          {modus === 'afronden' && <Kies on={x.min === 0} onClick={() => zet('min', 0)} title="Bijv. een mededeling of opzegging: alleen afronden, geen tijd">Geen tijd</Kies>}
          {t.monitoring && <span className="hint" style={{ margin: 0 }}>monitoring: tot op de minuut</span>}
          <input type="number" min={0} max={960} value={x.min ?? ''} onChange={(e) => zet('min', +e.target.value)} style={{ width: 70 }} />
          {modus === 'afronden' && <GeenTijdReden min={x.min} value={x.reden} onChange={(v) => zet('reden', v)} />}
          <Wanneer x={x} zet={zet} />
          {d.session && !x.eerder && <span className="hint" style={{ margin: 0 }}>registratie loopt: {d.session.minutes} min (wordt meegenomen)</span>}
          <NiveauKeuze value={x.niveau || d.session?.niveau || ''} onChange={(v) => zet('niveau', v)} compact />
          <BuitenContract value={!!x.outside} onChange={(v) => zet('outside', v)} compact />
        </>}
        {modus === 'tijd' && <>
          <label className="chk" style={{ margin: 0 }}><input type="checkbox" checked={!!x.note} onChange={(e) => zet('note', e.target.checked)} /><span>ook als notitie</span></label>
          <label className="chk" style={{ margin: 0 }} title="Zelfde keuze als bij Snel ticket in de timesheet"><input type="checkbox" checked={!!x.afrond} onChange={(e) => zet('afrond', e.target.checked)} /><span>ticket ook afronden</span></label>
          {x.afrond ? <EindKeuze value={x.end || 'complete'} onChange={(v) => zet('end', v)} />
            : <select value={x.status || ''} onChange={(e) => zet('status', e.target.value)} style={{ width: 'auto' }}>
              <option value="">Status niet wijzigen</option>{(opties.statussen || []).filter((s) => !s.done).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select>}
        </>}
        {modus === 'afronden' && <EindKeuze value={x.end || 'complete'} onChange={(v) => zet('end', v)} />}
        {modus === 'todo' && (opties.todo?.error ? <Msg kind="warn">{opties.todo.error}</Msg> : <>
          <select value={x.for || ''} onChange={(e) => zet('for', e.target.value)} style={{ width: 'auto', minWidth: 180 }}>
            <option value="" disabled>Voor wie?</option>{(opties.todo?.resources || []).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
          <select value={x.kind || 'bellen'} onChange={(e) => zet('kind', e.target.value)} style={{ width: 'auto' }}><option value="bellen">Terugbellen</option><option value="vraag">Vraag / taak</option></select>
          <input type="datetime-local" value={x.when || ''} onChange={(e) => zet('when', e.target.value)} style={{ width: 'auto' }} />
        </>)}
        {modus === 'call' && (opties.call?.error ? <Msg kind="warn">{opties.call.error}</Msg> : <>
          <select value={x.who || ''} onChange={(e) => zet('who', e.target.value)} style={{ width: 'auto', minWidth: 170 }}>
            <option value="" disabled>Wie?</option>{(opties.call?.people || []).map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select>
          <input type="date" value={x.datum || ''} onChange={(e) => zet('datum', e.target.value)} style={{ width: 'auto' }} />
          <Tijd value={x.van || ''} onChange={(e) => zet('van', e.target.value)} style={{ width: 'auto' }} /><span className="hint" style={{ margin: 0 }}>tot</span>
          <Tijd value={x.tot || ''} onChange={(e) => zet('tot', e.target.value)} style={{ width: 'auto' }} />
          <Btn s onClick={() => serviceCall(t).then(klaar)} title="Bestaande service calls van dit ticket bekijken of verplaatsen">Alle service calls</Btn>
        </>)}
        {modus === 'call' && !opties.call?.error && <div style={{ flexBasis: '100%' }}><span className="hint" style={{ margin: '0 0 4px', display: 'block' }}>Waar</span><WaarKeuze t={t} value={x.waar || WAAR_LEEG} onChange={(w) => zet('waar', w)} /></div>}
        {modus === 'oplossing' && <input value={x.trefwoorden || ''} onChange={(e) => zet('trefwoorden', e.target.value)} placeholder="Trefwoorden (optioneel)" style={{ width: 220 }} />}
        {MET_TIJD.includes(modus) && <TijdErbij t={t} value={tmin} onChange={(v) => zet('tmin', v)} label="Tijd" />}
        <span style={{ marginLeft: 'auto' }} />
        <Btn v="p" icon={modus === 'klant' ? Send : modus === 'oplossing' ? Lightbulb : CheckCircle2} disabled={!kan} onClick={verstuur}>{bezig ? 'Bezig...' : knop}</Btn>
      </div>
      {wijzigingNodig && <WijzigingInvoer t={t} value={x.wijz} onChange={(v) => zet('wijz', v)} />}
      {modus === 'oplossing' && <div className="hint" style={{ margin: '4px 0 0' }}>Wordt een werkinstructie bij {t.company}; eerst nagelezen op inhoud en spelling.</div>}
      {acties && <div className="tv-meer">{acties}</div>}
    </Card></div>);
}

// Wanneer was het? Standaard 'tot nu'; 'Andere datum/tijd' = achteraf boeken met datum en begintijd (bijv. 9-11 13:00).
export function Wanneer({ x, zet }) {
  const vandaag = nuLokaal().slice(0, 10);
  return (
    <span className="tv-wanneer">
      <select value={x.eerder ? 'ja' : ''} onChange={(e) => { const ja = e.target.value === 'ja'; zet('eerder', ja); if (ja && !x.begin) zet('begin', `${vandaag}T09:00`); }} style={{ width: 'auto' }} title="Wanneer heb je dit gedaan?">
        <option value="">Tot nu</option><option value="ja">Andere datum / tijd</option></select>
      {x.eerder && <>
        <input type="date" value={(x.begin || '').slice(0, 10)} max={vandaag} onChange={(e) => zet('begin', `${e.target.value}T${(x.begin || 'T09:00').slice(11, 16) || '09:00'}`)} style={{ width: 'auto' }} aria-label="Datum" />
        <Tijd value={(x.begin || '').slice(11, 16)} onChange={(e) => zet('begin', `${(x.begin || vandaag).slice(0, 10)}T${e.target.value}`)} style={{ width: 'auto' }} aria-label="Begintijd" />
        {x.begin && x.min > 0 && <span className="hint" style={{ margin: 0 }}>tot {eindTijd(x.begin, x.min)}</span>}
      </>}
    </span>);
}
const eindTijd = (begin, min) => { const d = new Date(begin); d.setMinutes(d.getMinutes() + +min); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };

// Open service calls en to-do's van dit ticket: wat er nog moet gebeuren
export function OpenPunten({ t, gen, klaar }) {
  const [d, setD] = useState(null);
  useEffect(() => { lees('sd.ticket.open', { ticketId: t.id }, (x) => setD(x)).catch(() => setD(null)); }, [t.id, gen]);
  if (!d || (!d.calls.length && !d.todos.length)) return null;
  const todoKlaar = async (x) => { if (await act('sd.todo.klaar', { id: x.id, note: '' }, { msg: 'To-do afhandelen...' })) { toast('To-do afgehandeld.', 'g'); klaar(); } };
  return (
    <Card title={`Nog af te handelen (${d.calls.length + d.todos.length})`} icon={CalendarClock} className="tv-open-punten">
      {d.calls.map((c) => (
        <div key={`c${c.id}`} className="tv-punt">
          <CalendarPlus size={15} /><div style={{ flex: 1, minWidth: 0 }}><b>Service call {c.start}{c.end ? ` - ${String(c.end).slice(-5)}` : ''}</b>{c.who && <Chip k="b">{c.who}</Chip>}
            <div className="hint" style={{ margin: 0 }}>{c.description}</div></div>
          <Btn s onClick={() => serviceCall(t).then(klaar)}>Bekijken / verplaatsen</Btn>
        </div>))}
      {d.todos.map((x) => (
        <div key={`t${x.id}`} className="tv-punt">
          <ListTodo size={15} /><div style={{ flex: 1, minWidth: 0 }}><b>To-do voor {x.forName || 'collega'}</b>{x.start && <span className="hint" style={{ margin: 0 }}> · {String(x.start).slice(0, 16).replace('T', ' ')}</span>}
            <div className="hint" style={{ margin: 0 }}>{x.text.split('\n')[0]}</div></div>
          <Btn s icon={CheckCircle2} onClick={() => todoKlaar(x)}>Afgehandeld</Btn>
        </div>))}
    </Card>);
}
