// Servicedesk in twee niveaus: L1 (servicedesk, triage) en L2 (escalaties), change approvals en monitoring.
// Sneller dan Autotask: alles in één lijst, bulkacties, en de belangrijkste stap (oppakken, toewijzen, escaleren) met één klik.
import { useEffect, useRef, useState, Fragment } from 'react';
import { Activity, AlertTriangle, ArrowDownToLine, ArrowUpFromLine, BarChart3, CalendarPlus, Check, CheckCircle2, Clock, Contact as ContactIcoon, ExternalLink, Gauge, Hand, Hourglass, KeyRound, ListChecks, MonitorPlay, PackagePlus, Phone, ShieldCheck, Target, ThumbsDown, ThumbsUp, Ticket as TicketIcoon, UserCheck, Users, X, Filter, PartyPopper, PauseCircle } from 'lucide-react';
import { act, api, lees, opWijziging, rust } from './api.js';
import { metOverdracht } from './Overdracht.jsx';
import { naast, openTicket } from './store.jsx';
import { SorteerKeuze, TicketZoekAlles, sorteerTickets, useSortering } from './sorteren.jsx';
import { LEEG, TicketFilterBalk, behKey, filterTickets, useTicketFilter } from './TicketFilter.jsx';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, csv, Leeg, MeerMenu, Vernieuw } from './ui.jsx';
import { Donut, Kolommen, Lijn, Meter, Staven, nl } from './Grafiek.jsx';
import { productenOpTicket } from './Voorraad.jsx';
import { contactInfo } from './Contact.jsx';
import { WachtChip, WachtKnop, laatWachten } from './Wachten.jsx';
import { LopendChips } from './Lopend.jsx';
import { telefonieAanvragen } from './Licenties.jsx';
import { serviceCall } from './Planning.jsx';
import { meekijkenTicket } from './Rmm.jsx';
import { QueueDashboard, overzicht, strookFilter, strookTitel, useQueueCijfers, useVerborgen } from './QueueDashboard.jsx';
import { Filterbalk, KpiStrook } from './Rijk.jsx';
import { SnelActies, escalerenTickets } from './SnelActies.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const pc = (v) => (v == null ? '-' : `${String(v).replace('.', ',')}%`);
const duur = (h) => {
  if (h == null) return '-';
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 24) return `${nl(h, h < 10 && h % 1 ? 1 : 0)} uur`;
  const d = h / 24;
  return `${nl(d, d < 10 && d % 1 ? 1 : 0)} ${Math.round(d * 10) === 10 ? 'dag' : 'dagen'}`;
};
const openUrl = (u) => u && act('open.url', { url: u }, { nobusy: true, quiet: true });
const hoog = (p) => /crit|high|hoog|urgent|p1|p2/i.test(p || '');

// ================================================================ Queue (L1 of L2)
const LEGE_QUEUE = { tickets: [] };

export function Queue({ level, rol, me, onAfronden }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [f, setF] = useState(level === 'l1' ? 'triage' : 'alle');   // snelfilter = keuze in de tellerstrook ('alle' = niets gekozen)
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(null);
  const [pl, setPl] = useState({ priorities: [], statuses: [] });
  const [ander, setAnder] = useState(null);   // de andere queue (L1-dashboard toont ook L2 per persoon en andersom)
  const timer = useRef(null);
  const ronde = useRef(0);
  const laad = (fresh) => {
    clearTimeout(timer.current);
    ronde.current += 1;
    lees('sd.queue', { level, fresh: !!fresh }, (x) => { setD(x); setFout(''); }, { achter: ronde.current > 1 && !fresh })
      .catch((e) => { setFout(e.message); setD((o) => o || { tickets: [] }); })
      .then(() => (ronde.current % 5 !== 1 ? null : api('sd.queue', { level: level === 'l1' ? 'l2' : 'l1' }, { quiet: true, achter: true }).then((x) => setAnder(x.needSetup ? null : x)).catch(() => {})))   // andere queue: alleen af en toe
      .finally(() => { timer.current = setTimeout(() => { laad(false); }, rust(45000)); });   // live: elke 45 s, verborgen of niet in gebruik veel minder vaak
  };
  useEffect(() => {
    laad(false);
    api('sd.statussen', {}, { quiet: true }).then(setPl).catch(() => {});
    return () => clearTimeout(timer.current);
  }, [level]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => opWijziging(() => laad(true)), [level]); // eslint-disable-line react-hooks/exhaustive-deps
  const [sortering, setSortering, omgekeerd, setOmgekeerd] = useSortering(`queue-${level}`, 'aandacht');
  const [tf, setTf] = useTicketFilter(`queue-${level}`);
  const [verborgen, verberg] = useVerborgen(d);
  const c = useQueueCijfers(level, d || LEGE_QUEUE, verborgen, ander);
  if (!d) return <Loading text={level === 'l1' ? 'Servicedeskqueue ophalen...' : 'Escalaties ophalen...'} />;
  if (d.needSetup) return <Msg kind="info">De app vond in Autotask geen queue voor {level === 'l1' ? 'Level 1' : 'Level 2'} (gezocht op 'Level 1/2 Support', 'L1/L2', 'eerste/tweede lijn'). {rol.monitor ? 'Kies de queue onder Beheer > Instellingen > Inrichting servicedesk (bovenaan).' : 'Vraag de app-beheerder dit in te richten.'}</Msg>;
  const mijnId = me && me.id;
  const heeftMon = d.tickets.some((t) => t.monitoring);
  // v2.161: de snelfilters zijn de tellers van de strook (zelfde regels, zonder verborgen bedrijven); 'alle' = alles in de queue
  const F = strookFilter(level, d.triageMin || 15);
  const snel = (t, k) => (F[k] ? c.zichtbaar(t) && F[k](t) : true);
  const zoekTekst = (t) => `${t.number} ${t.title} ${t.company} ${t.contact || ''} ${t.contactEmail || ''} ${t.assigned} ${t.assignedRole || ''} ${t.type || ''} ${t.status || ''}`.toLowerCase();
  const naZoeken = d.tickets.filter((t) => !q || zoekTekst(t).includes(q.toLowerCase()));
  const basis = naZoeken.filter((t) => snel(t, f));   // voor de aantallen in de filterkeuzes
  const gefilterd = filterTickets(basis, tf);
  const gesorteerd = sortering === 'queue' ? (omgekeerd ? [...gefilterd].reverse() : gefilterd) : sorteerTickets(gefilterd, sortering, omgekeerd);   // 'queue' = triagevolgorde van de server
  const mijnKey = mijnId ? (d.tickets.find((t) => t.assignedId === mijnId)?.assignedKey || String(mijnId)) : '';
  const kies = (k) => { setF(f === k ? 'alle' : k); setSel([]); };
  const verborgenWeg = F[f] ? naZoeken.filter((t) => F[f](t) && !c.zichtbaar(t)).length : 0;
  // Echte tickets altijd boven de monitoring-alerts (die hebben minder haast); binnen elke groep de gekozen sortering
  const lijst = [...gesorteerd.filter((t) => !t.monitoring), ...gesorteerd.filter((t) => t.monitoring)];
  const eersteMon = lijst.findIndex((t) => t.monitoring);
  const echtAantal = lijst.filter((t) => !t.monitoring).length;
  const gekozen = d.tickets.filter((t) => sel.includes(t.id));
  const klaar = () => { setSel([]); laad(true); };

  const triage = async (ids, body, wat) => {
    const r = await metOverdracht('sd.triage', { ids, ...body }, { msg: `${wat}...` });
    if (r) { toast(r.failed ? `${r.ok} gelukt, ${r.failed} niet: ${r.results.filter((x) => !x.ok).map((x) => x.error).join('; ')}` : `${wat}: ${r.ok} ticket(s).`, r.failed ? 'e' : 'g'); klaar(); }
    return r;
  };
  // Oppakken = aan mij + In Progress, en het ticket meteen openen zodat je direct alle acties hebt
  const oppakken = async (ids) => {
    if (!mijnId) return;
    const r = await triage(ids, { resourceId: mijnId, status: inProgress(pl) }, 'Opgepakt');
    const goed = r && (r.results || []).filter((x) => x.ok).map((x) => x.id);
    if (r) openTicket((goed && goed[0]) || ids[0]);
  };
  const toewijzen = (ids, rid) => rid && triage(ids, { resourceId: rid }, 'Toegewezen');   // 'resource' of 'resource:rol'
  const prioriteit = (ids, p) => p && triage(ids, { priority: +p }, 'Prioriteit aangepast');
  const escaleren = async (tickets) => { if (await escalerenTickets(tickets)) klaar(); };
  const terug = async (t) => {
    const r = await openModal((close) => <Tekstvenster titel={`Terug naar de servicedesk · ${t.number}`} label="Instructie voor L1 (wat moeten ze doen?)" knop="Terug naar L1" close={close} />);
    if (r && await act('sd.terugnaarl1', { id: t.id, text: r }, { msg: 'Terugzetten naar L1...' })) { toast('Ticket staat weer bij de servicedesk.', 'g'); klaar(); }
  };
  const afronden = async (tickets) => { if (await onAfronden(tickets)) klaar(); };
  const acties = { oppakken: mijnId ? oppakken : null, toewijzen, prioriteit, escaleren: level === 'l1' ? escaleren : null, afronden, members: d.members || [], priorities: pl.priorities, klaar };
  // Volledig overzicht: de grote tabel met dezelfde keuze uit de strook, zoekterm en filters (daar weer los te halen)
  const volledig = () => overzicht({ titel: strookTitel(f, c), lijst: d.tickets.filter((t) => snel(t, f)), level, acties, q0: q, tf0: tf });
  const L = (s) => <span className="sa-lbl">{s}</span>;
  const teller = gefilterd.length === d.tickets.length ? `${d.tickets.length} tickets` : `${gefilterd.length} van ${d.tickets.length} tickets`;

  return (
    <>
      {fout && <Msg kind="warn">{fout}</Msg>}
      <QueueDashboard level={level} c={c} ander={ander} acties={acties} f={f} kies={kies} verborgen={verborgen} verberg={verberg} />
      <h3 className="qd-lijstkop sr-tekst">{level === 'l1' ? 'Tickets van de servicedesk' : 'Alle escalaties'}</h3>
      {/* v2.161: één werkbalk boven de lijst: zoeken, filters, sorteren; rechts het aantal, vernieuwen en het volledige overzicht */}
      <Filterbalk className="qd-werkbalk" label={level === 'l1' ? 'Tickets van de servicedesk filteren' : 'Escalaties filteren'} rechts={<>
        <span className="qd-teller" aria-live="polite">{teller}{f !== 'alle' && <> · <button type="button" className="linkknop" onClick={() => kies(f)} title={`Keuze '${strookTitel(f, c).split(':')[0]}' in de tellerstrook opheffen`}>alles tonen</button></>}</span>
        <Vernieuw s label="" title={`Opnieuw ophalen (live, bijgewerkt ${d.at || ''}); je houdt de huidige lijst in beeld`} onClick={() => laad(true)} />
        <Btn s icon={ListChecks} onClick={volledig} title="Grote tabel met deze tickets: sorteren op elke kolom, CSV, samenvoegen, problem en bulkacties">Volledig overzicht</Btn>
      </>}>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek nummer, onderwerp, klant, contact..." />
        <TicketFilterBalk lijst={basis} f={tf} setF={setTf} mijnKey={mijnKey} />
        <SorteerKeuze value={sortering} onChange={setSortering} extra={[['queue', 'Belangrijkste eerst (nieuw, te laat, prioriteit)']]} omgekeerd={omgekeerd} onOmkeren={setOmgekeerd} />
      </Filterbalk>
      {verborgenWeg > 0 && <div className="hint qd-verborgen">{verborgenWeg} {verborgenWeg === 1 ? 'ticket' : 'tickets'} van verborgen bedrijven niet in deze selectie. <button type="button" className="linkknop" onClick={() => kies(f)}>Alle tickets tonen</button></div>}

      {/* Bulkbalk: alles selecteren staat bij de kop van de lijst; met een selectie blijft de balk in beeld */}
      {lijst.length > 0 && (
        <div className="sdq-bulk qd-bulk">
          {lijst.length > 1 ? <AllesVink ids={lijst.map((t) => t.id)} value={sel} onChange={setSel} label={<span className={sel.length || (heeftMon && echtAantal > 0) ? 'sr-tekst' : undefined}>Alles selecteren ({lijst.length})</span>} /> : null}
          {heeftMon && echtAantal > 0 && !sel.length && <span className="qd-groepnaam"><TicketIcoon size={15} /> Tickets van klanten <b>{echtAantal}</b><span>eerst toewijzen</span></span>}
          {sel.length > 0 && <>
            <b>{sel.length} gekozen</b>
            {mijnId && <Btn s v="p" icon={Hand} onClick={() => oppakken(sel)}>Oppakken</Btn>}
            <select defaultValue="" onChange={(e) => { toewijzen(sel, e.target.value); e.target.value = ''; }} style={{ width: 'auto' }} aria-label="Toewijzen aan">
              <option value="">Toewijzen aan...</option>
              {(d.members || []).map((m) => <option key={m.id} value={m.id}>{m.name}{m.lead ? ' (verdeelt tickets)' : ''}</option>)}
            </select>
            <select defaultValue="" onChange={(e) => { prioriteit(sel, e.target.value); e.target.value = ''; }} style={{ width: 'auto' }} aria-label="Prioriteit">
              <option value="">Prioriteit...</option>
              {pl.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
            {level === 'l1' && <Btn s icon={ArrowUpFromLine} onClick={() => escaleren(gekozen)}>Escaleren naar L2</Btn>}
            <Btn s icon={Hourglass} onClick={async () => { if (await langlopendZetten(gekozen, true)) klaar(); }} title="Langlopend: geen incident, buiten de SLA">Langlopend</Btn>
            <Btn s icon={CheckCircle2} onClick={() => afronden(gekozen)}>Afronden</Btn>
            <Btn s icon={X} onClick={() => setSel([])}>Selectie opheffen</Btn>
          </>}
        </div>)}

      <div className="sdq-lijst qlijst">
        {lijst.map((t, i) => (<Fragment key={t.id}>
          {i === eersteMon && <div className="sdq-groep mon"><Activity size={15} /> Monitoring-alerts <b>{lijst.length - eersteMon}</b><span>automatische meldingen · na de tickets oppakken</span></div>}
          <div className={'sdq-rij' + (t.monitoring ? ' mon' : '') + (t.overdue ? ' laat' : '') + (sel.includes(t.id) ? ' gekozen' : '')}>
            <input type="checkbox" aria-label={`${t.number} selecteren`} checked={sel.includes(t.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, t.id] : s.filter((x) => x !== t.id)))} />
            <div className="sdq-hoofd" onClick={() => setOpen(open === t.id ? null : t.id)}>
              <div className="sdq-titel">{hoog(t.priority) && <AlertTriangle size={14} style={{ color: 'var(--rd)', flex: 'none' }} aria-label="hoge prioriteit" />}<button type="button" className="tv-open" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen">{t.title}</button><span className="sdq-nr">{t.number}</span></div>
              <div className="sdq-meta">
                {/* v2.161: 'ticket' of 'monitoring' staat al in de groepskop boven de rijen; de paarse chip blijft voor alerts */}
                {t.monitoring && <Chip k="pu" title="Uit de monitoring-queue (automatische melding)"><Activity size={11} /> monitoring</Chip>}
                <b>{t.company}</b>
                <span className={(t.isNew || t.unassigned) && t.hours > (d.triageMin || 15) / 60 ? 'rood' : ''}><Clock size={12} /> {duur(t.hours)}</span>
                {t.isNew && <Chip k="o">nieuw</Chip>}{t.escalated && <Chip k="o"><ArrowUpFromLine size={11} /> geëscaleerd</Chip>}
                {t.priority && <Chip k={hoog(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}
                {t.status && !t.isNew && !t.escalated && !t.waiting && <Chip>{t.status}</Chip>}<WachtChip t={t} />
                {t.overdue && <Chip k="r">over de deadline</Chip>}
                {t.longRunning && <Chip k="mu" title="Langlopend: buiten de SLA, telt niet mee in de cijfers"><Hourglass size={11} /> langlopend</Chip>}
                <LopendChips t={t} />
                {t.unassigned ? <Chip k="o">niemand</Chip> : <button type="button" className="sdq-beh" title="Alleen de tickets van deze behandelaar tonen" onClick={(e) => { e.stopPropagation(); setTf({ ...tf, beh: behKey(t) }); }}><UserCheck size={12} /> {t.assigned}</button>}
                {t.contact && <span title={t.contactEmail || ''}><ContactIcoon size={12} /> {t.contact}</span>}
                {t.type && <span className="sdq-soort">{t.type}</span>}
              </div>
              {open === t.id && t.description && <div className="sdq-tekst">{t.description}</div>}
            </div>
            <div className="btns sdq-acties">
              {/* v2.158: per ticket de vaste stappen zichtbaar (oppakken, toewijzen, escaleren, openen, afronden); de rest onder Meer.
                  v2.161: op één regel rechts; in een smalle lijst alleen de iconen (de naam staat in de tooltip en voor schermlezers) */}
              <SnelActies t={t} klaar={klaar} escaleren={level === 'l1'} hoofd={false} mee={false} kort />
              {level === 'l2' && <Btn s icon={ArrowDownToLine} onClick={() => terug(t)} title="Terug naar de servicedesk met instructie" aria-label="Terug naar L1">{L('Terug naar L1')}</Btn>}
              <Btn s icon={TicketIcoon} {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen: alles bekijken, bewerken en alle acties" aria-label="Openen">{L('Openen')}</Btn>
              <Btn s icon={CheckCircle2} onClick={() => afronden([t])} title="Oplossing, tijd en afronden (eventueel als licentie-/telefoniewijziging)" aria-label="Afronden">{L('Afronden')}</Btn>
              {t.waiting && <WachtKnop t={t} onKlaar={klaar} />}
              <MeerMenu label={L('Meer')} items={[
                { icon: ContactIcoon, label: 'Contact', onClick: () => contactInfo(t), title: 'Telefoon, mobiel, e-mail en adres' },
                { icon: MonitorPlay, label: 'Meekijken', onClick: () => meekijkenTicket(t), title: 'Meekijken (Datto RMM web remote)' },
                { icon: PauseCircle, label: 'Wachten', hidden: !!t.waiting, onClick: async () => { if (await laatWachten(t)) klaar(); }, title: 'Wachten op leverancier of derde partij (SLA staat stil)' },
                { icon: CalendarPlus, label: 'Service call', onClick: async () => { if (await serviceCall(t)) klaar(); }, title: 'Service call inplannen (ook in de Outlook-agenda)' },
                { icon: KeyRound, label: 'Licentie of abonnement', onClick: async () => { const m = await import('./LicentieRegelen.jsx'); if (await m.licentieRegelen(t)) klaar(); }, title: 'Licentie of abonnement regelen: nieuwe medewerker, weg, telefoon of tablet, iets extra' },
                { icon: Phone, label: 'Telefonie', onClick: async () => { if (await telefonieAanvragen(t, 1)) klaar(); }, title: 'Vaste telefonie of mobiel (IPOne) aanvragen' },
                { icon: PackagePlus, label: 'Voorraad / bestellen', onClick: () => productenOpTicket(t), title: 'Voorraad zoeken, product op dit ticket of laten bestellen' },
                { icon: Hourglass, label: t.longRunning ? 'Niet meer langlopend' : 'Langlopend maken', onClick: async () => { if (await langlopendZetten([t], !t.longRunning)) klaar(); }, title: t.longRunning ? 'Telt weer mee in de cijfers' : 'Langlopend: geen incident, buiten de SLA' },
                { icon: ExternalLink, label: 'Openen in Autotask', hidden: !t.url, onClick: () => openUrl(t.url) },
              ]} />
            </div>
          </div></Fragment>))}
        {!lijst.length && (d.tickets.length
          ? <Leeg icon={Filter} titel="Geen tickets in deze selectie" uitleg={`Er staan ${d.tickets.length} tickets in de queue, maar de keuze in de strook, het filter of de zoekterm verbergt ze.`}>
              <Btn s onClick={() => { setQ(''); setF('alle'); setTf({ ...LEEG }); }}>Alle tickets tonen</Btn></Leeg>
          : <Leeg icon={PartyPopper} titel="De queue is leeg. Mooi werk!" uitleg="Nieuwe tickets verschijnen hier vanzelf (elke 45 seconden bijgewerkt). Intussen: kijk bij Mijn tickets of To-do's of er nog iets op je wacht." />)}
      </div>
      <TicketZoekAlles q={q} bekend={d.tickets.map((t) => t.id)} />
    </>);
}

// Langlopend (bijv. reparatie van weken): nooit een incident, buiten de SLA, telt niet mee in de cijfers. Iedereen mag dit.
export async function langlopendZetten(tickets, aan) {
  const reden = aan ? await openModal((close) => <Tekstvenster titel={tickets.length === 1 ? `Langlopend ticket · ${tickets[0].number}` : `Langlopend: ${tickets.length} tickets`}
    label="Waarom langlopend? (optioneel, bijv. 'Chromebook op reparatie bij leverancier')" knop="Markeren als langlopend" verplicht={false} close={close} />) : '';
  if (reden === null) return false;
  const x = await act('sd.langlopend', { ids: tickets.map((t) => t.id), on: aan, reason: reden }, { msg: aan ? 'Markeren als langlopend (buiten SLA)...' : 'Terugzetten...' });
  if (x?.errors?.length) toast(`${x.ok} bijgewerkt, ${x.errors.length} niet: ${x.errors.slice(0, 3).join('; ')}`, 'e');
  else if (x) toast(aan ? `Gemarkeerd als langlopend: geen incident, buiten de SLA.` : 'Ticket telt weer mee in de cijfers.', 'g');
  return !!x;
}

const inProgress = (pl) => (pl.statuses.find((s) => /in progress|in behandeling|bezig/i.test(s.label)) || {}).value;

const Tegel = ({ l, n, k, sub, on, onClick }) => (
  <div className={'sdq-tegel' + (on ? ' on' : '') + (onClick ? ' klik' : '')} onClick={onClick}>
    <div className="l">{l}</div>
    <div className="n" style={k ? { color: `var(--${k})` } : undefined}>{nl(n)}</div>
    {sub && <div className="s">{sub}</div>}
  </div>);

function Escaleren({ tickets, close }) {
  const [reden, setReden] = useState('');
  const [wie, setWie] = useState('');
  const [leden, setLeden] = useState([]);
  useEffect(() => { api('sd.queue', { level: 'l2' }, { quiet: true }).then((x) => setLeden(x.members || [])).catch(() => {}); }, []);
  return (
    <>
      <h3>{tickets.length === 1 ? `Escaleren naar L2 · ${tickets[0].number}` : `${tickets.length} tickets escaleren naar L2`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{tickets.slice(0, 4).map((t) => t.title).join(' · ')}{tickets.length > 4 ? ' ...' : ''}</div>
      <label className="f">Waarom L2? Wat heb je al geprobeerd? (komt als notitie op het ticket)</label>
      <><textarea rows={5} autoFocus value={reden} onChange={(e) => setReden(e.target.value)} placeholder="Bijv.: Intune-inschrijving faalt met fout 0x80180014, apparaat al uit Entra verwijderd en opnieuw geprobeerd." /><Schrijfhulp tekst={reden} soort={'notitie'} titel={''} onVervang={setReden} /></>
      <label className="f">Direct toewijzen aan (optioneel)</label>
      <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto', minWidth: 240 }}>
        <option value="">Nog niemand (L2 pakt het op)</option>
        {leden.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={reden.trim().length < 10} onClick={() => close({ reason: reden.trim(), resourceId: wie ? +wie : null })}>Escaleren</button></div>
    </>);
}

function Tekstvenster({ titel, label, knop, close, min = 5, verplicht = true, start = '' }) {
  const [t, setT] = useState(start);
  return (
    <>
      <h3>{titel}</h3>
      <label className="f">{label}</label>
      <><textarea rows={5} autoFocus value={t} onChange={(e) => setT(e.target.value)} /><Schrijfhulp tekst={t} soort={'notitie'} titel={''} onVervang={setT} /></>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={verplicht && t.trim().length < min} onClick={() => close(t.trim())}>{knop}</button></div>
    </>);
}

// ================================================================ Changes
export function Changes() {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(null);
  const [toon, setToon] = useState('');
  const laad = () => api('sd.changes', {}, { quiet: true }).then(setD).catch((e) => setD({ tickets: [], error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Change requests ophalen..." />;
  const wacht = d.tickets.filter((t) => t.myVote == null);
  const stem = async (ids, ja) => {
    const note = await openModal((close) => <Tekstvenster titel={`${ids.length} change(s) ${ja ? 'goedkeuren' : 'afkeuren'}`} knop={ja ? 'Goedkeuren' : 'Afkeuren'}
      label={ja ? 'Opmerking (optioneel)' : 'Waarom afgekeurd? (verplicht, de engineer ziet dit)'} verplicht={!ja} start={ja ? 'Akkoord' : ''} close={close} />);
    if (note == null) return;
    const r = await act('sd.changes.stem', { ids, decision: ja ? 'approve' : 'reject', note }, { msg: ja ? 'Goedkeuren...' : 'Afkeuren...' });
    if (!r) return;
    const mis = r.results.filter((x) => !x.ok);
    if (mis.length) {
      openModal((close) => (<>
        <h3>{r.ok} gelukt, {mis.length} niet</h3>
        <Msg kind="warn">Autotask accepteerde deze stemmen niet via de API. Stem voor deze changes in Autotask zelf:</Msg>
        {mis.map((x) => <div key={x.id} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '6px 0' }}>
          <b>{(d.tickets.find((t) => t.id === x.id) || {}).number || x.id}</b>{x.url && <Btn s icon={ExternalLink} onClick={() => openUrl(x.url)}>Openen</Btn>}</div>)}
        <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div></>));
    } else toast(`${r.ok} change(s) ${ja ? 'goedgekeurd' : 'afgekeurd'}.`, 'g');
    setSel([]); laad();
  };
  // v2.161: tellerstrook (Wacht op jouw besluit / Al beoordeeld) die de lijst filtert; rijen van twee regels met Goed, Af en Autotask rechts
  const klaar = d.tickets.filter((t) => t.myVote != null);
  const lijst = toon === 'wacht' ? wacht : toon === 'klaar' ? klaar : d.tickets;
  const stemmen = (t) => (t.votes || []).map((v, i) => (
    <span key={i} className="chg-stem" title={v.note || undefined}>{v.vote == null ? <Clock size={12} /> : v.vote ? <Check size={12} className="g" /> : <X size={12} className="r" />} {v.name}{v.note ? `: ${v.note}` : ''}</span>));
  return (
    <div className="chg">
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <KpiStrook className="chg-strook" label="Change requests in cijfers" items={[
        { key: 'wacht', l: 'Wacht op jouw besluit', n: wacht.length, k: wacht.length ? 'o' : 'g', stil: !wacht.length, on: toon === 'wacht', onClick: () => setToon(toon === 'wacht' ? '' : 'wacht'), title: 'Klik: alleen de changes waar jij nog over moet beslissen' },
        { key: 'klaar', l: 'Al beoordeeld', n: klaar.length, k: 'g', stil: !klaar.length, on: toon === 'klaar', onClick: () => setToon(toon === 'klaar' ? '' : 'klaar'), title: 'Klik: alleen de changes waar jij al over stemde' },
        { key: 'alle', l: 'Open changes', n: d.tickets.length, on: !toon && !!d.tickets.length, onClick: () => setToon(''), title: 'Klik: alle open change requests' },
      ]} rechts={<Vernieuw s label="" title="Vernieuwen" onClick={() => laad()} />} />
      <div className="sdq-bulk chg-bulk">
        <AllesVink ids={wacht.map((t) => t.id)} value={sel} onChange={setSel} label={`Alle openstaande selecteren (${wacht.length})`} />
        {sel.length > 0 && <>
          <b>{sel.length} gekozen</b>
          <Btn s v="p" icon={ThumbsUp} onClick={() => stem(sel, true)}>Goedkeuren</Btn>
          <Btn s icon={ThumbsDown} onClick={() => stem(sel, false)}>Afkeuren</Btn>
        </>}
      </div>
      <div className="sdq-lijst qlijst chg-lijst">
        {lijst.map((t) => (
          <div key={t.id} className={'sdq-rij' + (sel.includes(t.id) ? ' gekozen' : '') + (t.myVote != null ? ' grijs' : '')}>
            <input type="checkbox" disabled={t.myVote != null} checked={sel.includes(t.id)} aria-label={`${t.number} selecteren`} onChange={(e) => setSel((s) => (e.target.checked ? [...s, t.id] : s.filter((x) => x !== t.id)))} />
            <div className="sdq-hoofd" onClick={() => setOpen(open === t.id ? null : t.id)}>
              <div className="sdq-titel"><span className="sdq-nr">{t.number}</span><button type="button" className="tv-open" {...naast('ticket', t.id)} onClick={(e) => { e.stopPropagation(); openTicket(t.id); }} title="Ticket openen">{t.title}</button></div>
              <div className="sdq-meta">
                <b>{t.company}</b><span>{t.created}</span>
                <Chip k={/partial|gedeelt/i.test(t.approval) ? 'o' : 'mu'}>{t.approval || 'wacht op besluit'}</Chip>
                {t.priority && <Chip k={hoog(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}
                {t.assigned && <span><UserCheck size={12} /> {t.assigned}</span>}
                {t.myVote === true && <Chip k="g">door jou goedgekeurd</Chip>}{t.myVote === false && <Chip k="r">door jou afgekeurd</Chip>}
                {stemmen(t)}
              </div>
              {open === t.id && <div className="sdq-tekst">{[t.description, ...(t.info || [])].filter(Boolean).join('\n') || 'Geen omschrijving.'}</div>}
            </div>
            <div className="btns sdq-acties">
              {t.myVote == null && <><Btn s icon={ThumbsUp} onClick={() => stem([t.id], true)}>Goed</Btn><Btn s icon={ThumbsDown} onClick={() => stem([t.id], false)}>Af</Btn></>}
              {t.url && <Btn s icon={ExternalLink} onClick={() => openUrl(t.url)} title="Openen in Autotask" />}
            </div>
          </div>))}
        {!d.tickets.length && <Leeg klein icon={ShieldCheck} titel="Er wachten geen change requests op een besluit" uitleg="Een change request verschijnt hier zodra een engineer hem in Autotask indient." />}
        {d.tickets.length > 0 && !lijst.length && <Leeg klein icon={ShieldCheck} titel={toon === 'wacht' ? 'Niets wacht op jouw besluit' : 'Je hebt nog niet over een change gestemd'}><Btn s onClick={() => setToon('')}>Alle changes tonen</Btn></Leeg>}
      </div>
    </div>);
}

// Monitoring staat in Monitoring.jsx (servicedeskdoelen en productiviteit)
export { Monitoring } from './Monitoring.jsx';

// ================================================================ Inrichting (alleen app-beheerder)
export function Inrichting() {
  const [d, setD] = useState(null);
  const [s, setS] = useState(null);
  useEffect(() => { api('sd.inrichting', {}, { quiet: true }).then((x) => { setD(x); setS(x.settings); }).catch((e) => setD({ error: e.message })); }, []);
  if (!d) return <Loading text="Inrichting ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const z = (k) => (e) => setS({ ...s, [k]: e.target.value === '' ? null : e.target.value });
  const lijst = (k) => (
    <div className="sdq-kies">{d.resources.map((r) => (
      <label key={r.id} className="chk"><input type="checkbox" checked={(s[k] || []).includes(r.id)}
        onChange={(e) => setS({ ...s, [k]: e.target.checked ? [...(s[k] || []), r.id] : (s[k] || []).filter((x) => x !== r.id) })} /><span>{r.name}</span></label>))}</div>);
  const bewaar = async () => {
    const r = await act('sd.inrichting.set', { settings: { ...s, l1Queue: s.l1Queue ? +s.l1Queue : null, l2Queue: s.l2Queue ? +s.l2Queue : null, monQueue: s.monQueue ? +s.monQueue : null } }, { msg: 'Opslaan...' });
    if (r) { setS(r.settings); toast('Inrichting opgeslagen voor iedereen.', 'g'); }
  };
  return (
    <div className="card" style={{ padding: 18 }}>
      <h3 style={{ marginTop: 0 }}><ShieldCheck size={18} /> Inrichting servicedesk (L1 / L2)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Alle nieuwe tickets uit de app landen in de L1-queue. L1 escaleert naar de L2-queue. Medewerkers en tarieven komen uit Autotask; er staan geen namen in de app zelf.</div>
      {(s.auto || []).length > 0 && <Msg kind="info">Automatisch overgenomen uit Autotask: {s.auto.join(', ')}. Pas het hieronder aan en sla op om het vast te zetten (bijv. wie de nieuwe tickets verdeelt en meldingen krijgt).</Msg>}
      <div className="row" style={{ gap: 16, flexWrap: 'wrap' }}>
        <div><label className="f">Queue L1 (servicedesk)</label><select value={s.l1Queue || ''} onChange={z('l1Queue')}><option value="">Kies...</option>{d.queues.map((q) => <option key={q.value} value={q.value}>{q.label}</option>)}</select></div>
        <div><label className="f">Queue L2 (escalatie)</label><select value={s.l2Queue || ''} onChange={z('l2Queue')}><option value="">Kies...</option>{d.queues.map((q) => <option key={q.value} value={q.value}>{q.label}</option>)}</select></div>
        <div><label className="f">Queue monitoring-alerts (apart getoond bij de servicedesk)</label><select value={s.monQueue || ''} onChange={z('monQueue')}><option value="">Geen</option>{d.queues.map((q) => <option key={q.value} value={q.value}>{q.label}</option>)}</select></div>
      </div>
      <label className="f">L1: wie verdeelt de nieuwe tickets (krijgen er een melding van)</label>{lijst('l1Leads')}
      <label className="f">L1: ondersteuning servicedesk</label>{lijst('l1')}
      <label className="f">L2: specialisten (escalaties) · standaard Level 2-tarief, kunnen wisselen naar Level 1</label>{lijst('l2')}
      <label className="f">Level 1 die ook als Level 2 mag boeken · standaard Level 1-tarief, kunnen wisselen naar Level 2</label>{lijst('l2Keuze')}
      <Msg kind="info">Tarief bij tijd boeken: <b>L2</b> boekt standaard tegen het Level 2-tarief en kan per tijdregel kiezen voor Level 1 (bijv. een wachtwoord resetten). <b>Level 1 die ook als Level 2 mag boeken</b> boekt standaard Level 1 en kan kiezen voor Level 2. Iedereen anders boekt altijd tegen het Level 1-tarief. In Autotask: persoonsrol L2 € 127,50, alle andere € 75, rollen 'Level I Engineer' (€ 75) en 'Level II Engineer' (€ 127,50) voor het wisselen. Dat geldt ook als iemand meewerkt als tweede behandelaar op het ticket van een collega: de rol van de behandelaar telt dan niet. Wie in L2 staat bepaalt dus het tarief; pas het hier aan.</Msg>
      <label className="f">Change-goedkeurders (naast de app-beheerder)</label>{lijst('approvers')}
      <div className="row" style={{ gap: 16, flexWrap: 'wrap' }}>
        <div style={{ flexBasis: '100%' }}><TarievenAutotask /></div>
        <div><label className="f">Tarief L1 per uur (€ ex btw, standaard 75)</label><input type="number" min={0} value={s.tariefL1 ?? ''} onChange={z('tariefL1')} style={{ width: 160 }} /></div>
        <div><label className="f">Tarief L2 per uur (€ ex btw, standaard 127,50)</label><input type="number" min={0} value={s.tariefL2 ?? ''} onChange={z('tariefL2')} style={{ width: 160 }} /></div>
        <div><label className="f">Tarief after hours / emergency (€ ex btw)</label><input type="number" min={0} step="0.5" value={s.tariefAfter ?? ''} onChange={z('tariefAfter')} style={{ width: 160 }} /></div>
        <div><label className="f">Doel: % door L1</label><input type="number" min={50} max={100} value={s.doelL1} onChange={z('doelL1')} style={{ width: 110 }} /></div>
        <div><label className="f">Max. % escalaties</label><input type="number" min={0} max={100} value={s.escalatieMax} onChange={z('escalatieMax')} style={{ width: 110 }} /></div>
        <div><label className="f">Nieuw ticket verdeeld binnen (min)</label><input type="number" min={1} max={480} value={s.triageMin} onChange={z('triageMin')} style={{ width: 110 }} /></div>
        <div><label className="f">Doel: % deadlines gehaald</label><input type="number" min={50} max={100} value={s.doelDeadline ?? 90} onChange={z('doelDeadline')} style={{ width: 110 }} /></div>
        <div><label className="f">Eerste reactie binnen (min)</label><input type="number" min={5} max={1440} value={s.doelReactieMin ?? 60} onChange={z('doelReactieMin')} style={{ width: 110 }} /></div>
      </div>
      <div className="btns" style={{ marginTop: 14 }}><Btn v="p" icon={Check} onClick={bewaar}>Opslaan</Btn></div>
    </div>);
}

// ================================================================ Meldingen voor de triage (L1-verantwoordelijken)
// Vraagt elke minuut op welke tickets nieuw en nog niet opgepakt zijn; nieuwe sinds de vorige keer geven een melding
// (in de app, en als Windows/Mac-melding als dat mag) en een teller.
export { useMeldingen } from './useMeldingen.js';

export const filterTeller = (n) => (n ? <span className="sdq-teller">{n > 99 ? '99+' : n}</span> : null);

// ================================================================ Koppeling Datto RMM (alleen app-beheerder): sites aanmaken vanuit Sales
export function RmmKoppeling() {
  const [s, setS] = useState(null);
  const [v, setV] = useState({ url: 'https://pinotage-api.centrastage.net', key: '', secret: '' });
  const laad = () => api('rmm.status', {}, { quiet: true }).then(setS).catch(() => setS({ configured: false }));
  useEffect(() => { laad(); }, []);
  if (!s) return null;
  const bewaar = async () => { if (await act('rmm.keys.set', v, { msg: 'Datto RMM-koppeling controleren...' })) { toast('Datto RMM gekoppeld.', 'g'); setV({ ...v, key: '', secret: '' }); laad(); } };
  const weg = async () => { if (await act('rmm.keys.delete', {}, { msg: 'Ontkoppelen...' })) laad(); };
  return (
    <div className="card" style={{ padding: 18, marginTop: 14 }}>
      <h3 style={{ marginTop: 0 }}><ShieldCheck size={18} /> Datto RMM</h3>
      <div className="hint" style={{ marginTop: 0 }}>Na een nieuwe klant in Sales maakt de app op verzoek direct de site in Datto RMM aan. API-sleutels: Datto RMM &gt; Setup &gt; Users &gt; gebruiker &gt; Generate API Keys (API-toegang moet aan staan bij Global Settings &gt; Access Control). Daar staat ook de API URL.</div>
      {s.configured ? <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip><span className="hint" style={{ margin: 0 }}>{s.url}</span><Btn s onClick={weg}>Ontkoppelen</Btn></div> : (
        <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div><label className="f">API URL</label><input value={v.url} onChange={(e) => setV({ ...v, url: e.target.value })} style={{ width: 280 }} /></div>
          <div><label className="f">API key</label><input value={v.key} onChange={(e) => setV({ ...v, key: e.target.value })} style={{ width: 220 }} autoComplete="off" /></div>
          <div><label className="f">API secret</label><input type="password" value={v.secret} onChange={(e) => setV({ ...v, secret: e.target.value })} style={{ width: 220 }} autoComplete="off" /></div>
          <Btn v="p" icon={Check} disabled={!v.key || !v.secret} onClick={bewaar}>Koppelen</Btn>
        </div>)}
    </div>);
}

// Uurtarieven van de app naast die van de rollen in Autotask; met één klik gelijkzetten in Autotask
function TarievenAutotask() {
  const [d, setD] = useState(null);
  const laad = () => api('sd.tarieven', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <div className="hint">Tarieven in Autotask controleren...</div>;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const anders = d.rates.filter((r) => !r.same);
  const eur = (v) => (v == null ? '-' : `€ ${Number(v).toFixed(2).replace('.', ',')}`);
  return (
    <div className="card" style={{ padding: 10, margin: '4px 0', boxShadow: 'none' }}>
      <b>Uurtarieven</b> <span className="hint" style={{ margin: 0 }}>(ex btw; gelden voor tijd, facturatie, contracten en management)</span>
      <table style={{ marginTop: 4 }}><tbody>{d.rates.map((r) => (
        <tr key={r.level}><td>{r.label}</td><td><b>{eur(r.app)}</b> in de app</td><td>{r.role ? `${eur(r.autotask)} bij rol '${r.role}' in Autotask` : 'geen rol gevonden in Autotask'}</td>
          <td>{r.same ? <span style={{ color: 'var(--gr)' }}>gelijk</span> : <span style={{ color: 'var(--or)' }}>verschilt</span>}</td></tr>))}</tbody></table>
      {anders.length > 0 && <Btn s v="p" onClick={async () => { if (await act('sd.tarieven', { zetten: true }, { msg: 'Tarieven bijwerken in Autotask...' })) { toast('Uurtarief van de rollen in Autotask bijgewerkt.', 'g'); laad(); } }}>Autotask gelijkzetten aan de app</Btn>}
    </div>);
}

