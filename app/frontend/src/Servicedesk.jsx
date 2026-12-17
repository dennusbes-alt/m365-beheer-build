// Servicedesk: snel een ticket maken (met een kwartier tijd), je eigen open tickets met oplossingen uit IT Glue,
// en voor de eerste lijn tickets van de tweede lijn die met bestaande kennis zelf op te pakken zijn. Plus de IT Glue-koppeling
// en de tweede lijn instellen (alleen de app-beheerder).
import Offertes from './Offertes.jsx';
import { FUNCTIES, functiesVoorAi, openFunctie } from './functies.js';
import { naarM365 } from './koppelingen.js';
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, ArrowUpFromLine, ChevronDown, ClipboardList, BarChart3, BookOpen, Gauge, Building2, CalendarCheck, CalendarClock, CalendarPlus, CheckCircle2, Clock, Contact as ContactIcoon, ExternalLink, GitMerge, Headset, Hourglass, Inbox, KeyRound, LayoutDashboard, Lightbulb, ListChecks, ListTodo, MonitorDown, MonitorPlay, MonitorSmartphone, PackagePlus, Phone, Plus, Puzzle, Save, Search, Settings, ShieldCheck, Sparkles, StickyNote, Ticket, UserPlus, Users, PartyPopper, PauseCircle } from 'lucide-react';
import { act, api, lees as leesDirect, opWijziging } from './api.js';
import { MON_MIN, klokMinuten, klokGeboekt } from './Klok.jsx';
import { SnelActies } from './SnelActies.jsx';
import { Wanneer } from './TicketInvoer.jsx';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Card, CheckList, Chip, Loading, SearchBox, Kies, naastDoel, Vernieuw, Leeg, MeerMenu } from './ui.jsx';
import { EIND, EindKeuze } from './Autotask.jsx';
import { WijzigingInvoer, wijzigingOk, wijzigingVelden } from './Wijzigingen.jsx';
import { BuitenContract, NiveauKeuze, useNiveau } from './Niveau.jsx';
import { naast, startTab, zetTab } from './store.jsx';
import { Changes, Inrichting, Monitoring, Queue, RmmKoppeling, langlopendZetten } from './ServicedeskL.jsx';
import { productenOpTicket } from './Voorraad.jsx';
import { ContactSnel, MailNaar, contactInfo, useTicketContact } from './Contact.jsx';
import { WachtKnop, laatWachten } from './Wachten.jsx';
import { LopendChips } from './Lopend.jsx';
import { StatusChip } from './TicketStatus.jsx';
import Todos, { nieuweTodo } from './Todo.jsx';
import Licenties, { licentieAanvragen, telefonieAanvragen } from './Licenties.jsx';
import { nieuweGebruiker, useOmgevingen } from './TicketActies.jsx';
import { componentUitvoeren } from './DattoJobs.jsx';
import { doorgeven, openTicket } from './store.jsx';
import TijdGoedkeuring from './TijdGoedkeuring.jsx';
import { SorteerKeuze, TicketZoekAlles, sorteerTickets, useSortering } from './sorteren.jsx';
import KlantDashboards from './KlantDashboard.jsx';
import Capaciteit from './Capaciteit.jsx';
import MailInrichten from './MailInrichten.jsx';
import { AgendaKoppeling, serviceCall } from './Planning.jsx';
import { meekijkenTicket } from './Rmm.jsx';
import { problemMaken, samenvoegen } from './Problem.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { Filterbalk, KpiStrook, WbSchakel } from './Rijk.jsx';
import { TijdErbij, boekErbij, standaardTijd } from './TijdErbij.jsx';

// v2.156: tabbladen van de servicedesk per soort werk (volgorde = belangrijkste eerst).
// v2.157: Timesheet en Apparaten (Datto RMM) staan in het hoofdmenu (Mijn werk / Klanten); oude links gaan daarheen (App.jsx SD_NAAR_START)
const SD_GROEPEN = [
  ['Tickets', ['l1', 'l2', 'mijn', 'todo']],
  ['Aanvragen', ['licenties', 'offertes']],
  ['Planning', ['tijd', 'capaciteit']],
  ['Overzicht', ['klant', 'changes', 'monitor']],
];

// v2.161: tabbladen van de servicedesk in één rij van ca. 40 px. De groepen (Tickets, Aanvragen, Planning, Overzicht) staan als
// scheiding met een kleine naam in de rij. Ctrl+klik / middenklik opent een tabblad in een nieuw venster (data-naast), net als GroepTabs.
const NAAST_TIP = 'Ctrl+klik of middenklik: in een nieuw venster';
function SdTabs({ groepen, value, onChange }) {
  const zicht = groepen.filter(([, l]) => l.length);
  return (
    <div className="sd-tabs" role="tablist" aria-label="Onderdelen van de servicedesk">
      {zicht.map(([g, l]) => (
        <div key={g} className="sd-tabgroep" role="presentation">
          <span className="sd-tabnaam" aria-hidden="true">{g}</span>
          {l.map(([k, lab]) => (
            <button key={k} type="button" role="tab" aria-selected={value === k} className={value === k ? 'on' : ''} onClick={() => onChange(k)}
              data-naast={naastDoel('servicedesk', k)} title={`${g}: ${lab}. ${NAAST_TIP}`}>{lab}</button>))}
        </div>))}
    </div>);
}

const open = (url) => url && act('open.url', { url }, { nobusy: true });
const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };

export default function Servicedesk() {
  const [o, setO] = useState(null);
  const [tab, setTabState] = useState(() => startTab('servicedesk', lees('sd.tab', '')));
  const setTab = (t) => { setTabState(t); try { localStorage.setItem('sd.tab', t); } catch { /* geen opslag */ } };
  const laad = () => leesDirect('sd.opties', {}, setO).catch((e) => setO((x) => x || { error: e.message, configured: false }));   // bekend antwoord direct, vers erachteraan
  useEffect(() => { laad(); }, []);
  const [tg, setTg] = useState(false);   // tabblad Tijd goedkeuren: voor goedkeurders en de directie (inrichten)
  useEffect(() => { api('tg.lijst', { count: true }, { quiet: true }).then((r) => setTg(!!(r.isApprover || r.canSetup) && (r.waitingCount || 0))).catch(() => {}); }, []);
  const [kd, setKd] = useState(false);   // klantdashboards die jij mag zien: false of de naam voor het tabblad
  useEffect(() => { api('kd.lijst', {}, { quiet: true }).then((r) => { const l = r.dashboards || [];   // een dashboard: het tabblad heet zoals de klant (bijv. de organisatie zelf)
    setKd(l.length === 1 ? l[0].name : l.length > 1 ? 'Klantdashboards' : r.canEdit ? 'Klantdashboard' : false); }).catch(() => {}); }, []);   // directie: ook zonder dashboard (om in te richten)
  // Vanuit een melding: naar een tabblad (en eventueel een ticket) springen, ook als de servicedesk al open is
  const [gen, setGen] = useState(0);
  useEffect(() => {
    const naar = (e) => { if (e.detail?.ticket) doorgeven.ticket = e.detail.ticket; if (e.detail?.tab) setTab(e.detail.tab); setGen((g) => g + 1); };
    window.addEventListener('jd-naar', naar);
    return () => window.removeEventListener('jd-naar', naar);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!o?.aiPending) return undefined; const t = setTimeout(laad, 3000); return () => clearTimeout(t); }, [o]); // AI wordt op de achtergrond gecontroleerd
  if (!o) return <div className="klanten breed"><Loading text="Servicedesk openen..." /></div>;
  const rol = o.rol || { niveau: '', monitor: false, changes: false, ingericht: false };
  // Tabbladen per rol: L1 werkt vanuit de servicedeskqueue, L2 vanuit de escalaties; changes en monitoring alleen voor wie dat doet
  const tabs = [['nieuw', 'Nieuw ticket', Plus], ['l1', 'Servicedesk (L1)', Headset],
    ...(rol.niveau === 'l2' || rol.monitor ? [['l2', 'Escalaties (L2)', ArrowUpFromLine]] : []),
    ['mijn', 'Mijn tickets', ListChecks], ['todo', "To-do's", ListTodo], ['licenties', 'Licenties', KeyRound], ['offertes', 'Offertes', ClipboardList], ...(tg !== false ? [['tijd', tg ? `Tijd goedkeuren (${tg})` : 'Tijd goedkeuren', CalendarCheck]] : []), ['capaciteit', 'Capaciteit', Gauge],
    ...(kd ? [['klant', kd, LayoutDashboard]] : []),
    ...(rol.changes ? [['changes', 'Changes', ShieldCheck]] : []),
    ...(rol.monitor ? [['monitor', 'Monitoring', BarChart3]] : [])];
  const standaard = rol.niveau === 'l2' ? 'l2' : rol.ingericht ? 'l1' : 'nieuw';
  const actief = tabs.some(([k]) => k === tab) ? tab : standaard;
  return (
    <div className="klanten breed sd-pagina">
      {/* v2.161: één kopregel van ca. 44 px (titel, stand van de koppelingen, Nieuw ticket) in plaats van de grote kop */}
      <div className="sd-kop">
        <h2>Servicedesk</h2>
        <span className="sd-kop-stand">
          <span title={o.me ? `Ingelogd in Autotask als ${o.me.name}` : 'Autotask'}><i className={o.configured ? 'ok' : 'uit'} />{o.me ? `Autotask: ${o.me.name}` : 'Autotask'}</span>
          <span><i className={o.itglue ? 'ok' : 'uit'} />IT Glue {o.itglue ? 'gekoppeld' : 'niet gekoppeld'}</span>
          {rol.niveau && <span title={`Jij werkt als ${rol.niveau.toUpperCase()}`}>Jij: {rol.niveau.toUpperCase()}</span>}
        </span>
        {o.configured && <Btn v={/* v2.159: een tabblad met een eigen hoofdknop (to-do, capaciteit, klantdashboard) houdt die als enige blauw */ ['nieuw', 'todo', 'capaciteit', 'klant'].includes(actief) ? '' : 'p'} icon={Plus} onClick={() => setTab('nieuw')}>Nieuw ticket</Btn>}
      </div>
      {!o.configured ? <Msg kind="info">Autotask is nog niet gekoppeld. De app-beheerder koppelt dit onder het tabblad Autotask.</Msg> : (
        <>
          {o.error && <Msg kind="warn">{o.error}</Msg>}
          {/* v2.161: één rij tabbladen; de groepsnamen staan als scheiding in de rij zelf. 'Nieuw ticket' is een actie en staat als knop in de kop */}
          <SdTabs value={actief} onChange={setTab}
            groepen={SD_GROEPEN.map(([g, ks]) => [g, ks.map((k) => tabs.find(([x]) => x === k)).filter(Boolean)])} />
          <div className="sd-inhoud">
            {actief === 'l1' ? <Queue key="l1" level="l1" rol={rol} me={o.me} onAfronden={afrondenTickets} />
              : actief === 'l2' ? <Queue key="l2" level="l2" rol={rol} me={o.me} onAfronden={afrondenTickets} />
                : actief === 'mijn' ? <MijnTickets key={gen} itglue={o.itglue} ai={o.ai} queue={rol.niveau === 'l2' ? 'l2' : 'l1'} />
                  : actief === 'todo' ? <Todos key={gen} />
                  : actief === 'licenties' ? <Licenties key={gen} />
                  : actief === 'offertes' ? <Offertes key={gen} />
                  : actief === 'klant' ? <KlantDashboards key={gen} />
                  : actief === 'capaciteit' ? <Capaciteit key={gen} />
                  : actief === 'tijd' ? <TijdGoedkeuring key={gen} />
                    : actief === 'changes' ? <Changes />
                      : actief === 'monitor' ? <Monitoring />
                        : <NieuwTicket o={o} itglue={o.itglue} />}
          </div>
        </>)}
    </div>);
}

// ---------------------------------------------------------------- Nieuw ticket
function NieuwTicket({ o, itglue }) {
  const [bedrijf, setBedrijf] = useState(null);
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState(null);
  const [contacten, setContacten] = useState(null);
  const [contact, setContact] = useState(undefined);   // undefined = nog niet gekozen, null = geen contactpersoon
  const [titel, setTitel] = useState('');
  const [tekst, setTekst] = useState('');
  const [kennis, setKennis] = useState([]);
  const [klaar, setKlaar] = useState(null);
  const tZoek = useRef(null); const tKennis = useRef(null);
  const gestart = useRef(Date.now() / 1000);   // formulier geopend: begin van de registratie

  const zoeken = (q) => {
    setZoek(q); clearTimeout(tZoek.current);
    if (q.trim().length < 2) { setGevonden(null); return; }
    tZoek.current = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((r) => setGevonden(r.companies)).catch(() => {}), 300);
  };
  const kiesBedrijf = (b) => {
    setBedrijf(b); setGevonden(null); setZoek(''); setContact(undefined); setContacten(null);
    api('at.contacten', { companyId: b.id, companyName: b.name }, { quiet: true }).then((r) => setContacten(r.contacts)).catch(() => setContacten([]));
  };
  useEffect(() => {   // Al bekend in IT Glue? Terwijl je typt zoeken op onderwerp + beschrijving
    clearTimeout(tKennis.current);
    if (!itglue || titel.trim().length < 4) { setKennis([]); return undefined; }
    tKennis.current = setTimeout(() => api('ig.zoek', { q: `${titel} ${titel} ${tekst}`, org: bedrijf?.name || '', n: 3, subject: titel }, { quiet: true })
      .then((r) => setKennis(r.results || [])).catch(() => {}), 500);
    return () => clearTimeout(tKennis.current);
  }, [titel, tekst, bedrijf, itglue]);
  const nieuwContact = async () => {
    const c = await openModal((close) => <><h3>Nieuwe contactpersoon</h3><ContactSnel bedrijf={bedrijf} onKlaar={close} onAnnuleer={() => close(null)} /></>);
    if (c) { setContact(c); setContacten((l) => [c, ...(l || []).filter((x) => x.id !== c.id)]); }
  };
  const [soort, setSoort] = useState('incident');
  const maak = async () => {
    const r = await act('sd.ticket', { companyId: bedrijf.id, companyName: bedrijf.name, contactId: contact?.id || null, title: titel.trim(), description: tekst.trim(), soort, started: gestart.current },
      { msg: 'Ticket aanmaken...' });
    if (r) { setKlaar(r.ticket); setTitel(''); setTekst(''); setContact(undefined); setKennis([]); setSoort('incident'); gestart.current = Date.now() / 1000; openTicket(r.ticket.id); }
  };
  const lijst = gevonden || o.companies || [];
  const kan = bedrijf && contact !== undefined && titel.trim();

  return (
    <div className="sd-twee">
      <div>
        {klaar && <Msg kind="ok"><b>Ticket {klaar.number}</b> is aangemaakt op jouw naam; de tijd loopt in het ticket. <button className="linkknop" onClick={() => openTicket(klaar.id)}>Ticket openen</button>
          {klaar.url && <> <button className="linkknop" onClick={() => open(klaar.url)}>Openen in Autotask</button></>}
          {' '}<button className="linkknop" onClick={() => productenOpTicket(klaar)}>Product toevoegen</button></Msg>}
        <div className="hint" style={{ margin: '0 0 8px' }}>Producten met installatie voor een vaste prijs, eventueel met licenties (bijv. 2 tablets + 2x tabletbeheer + 2 uur installatie)?{' '}
          <button className="linkknop" onClick={() => import('./Contracten.jsx').then((m) => m.vastePrijsTicket(bedrijf ? { id: bedrijf.id, name: bedrijf.name } : undefined))
            .then((x) => { if (x?.ticket) openTicket(x.ticket.id); })}><b>Vaste prijs-ticket maken</b></button></div>
        <Card title="Nieuw ticket" icon={Ticket}>
          <label className="f">Klant</label>
          {bedrijf ? (
            <div className="li on" style={{ cursor: 'default' }}><span className="m"><b>{bedrijf.name}</b></span><Btn s onClick={() => { setBedrijf(null); setContacten(null); setContact(undefined); }}>Wijzigen</Btn></div>
          ) : (
            <>
              <div style={{ position: 'relative' }}>
                <Search size={15} style={{ position: 'absolute', left: 10, top: 11, color: 'var(--mu)' }} />
                <input value={zoek} onChange={(e) => zoeken(e.target.value)} placeholder="Zoek klant in Autotask..." style={{ paddingLeft: 32, width: '100%' }} autoFocus />
              </div>
              <div className="list" style={{ maxHeight: 200 }}>
                {lijst.map((b) => <div key={b.id} className="li" onClick={() => kiesBedrijf(b)}><span className="m"><b>{b.name}</b></span></div>)}
                {!lijst.length && <div className="li empty">{gevonden ? 'Geen klant gevonden. Zoek op een deel van de naam zoals die in Autotask staat.' : 'Typ minstens twee letters van de klantnaam.'}</div>}
              </div>
            </>)}
          {bedrijf && (
            <>
              <label className="f">Contactpersoon</label>
              {!contacten ? <Loading text="Contactpersonen ophalen..." /> : (
                <div className="btns" style={{ alignItems: 'center' }}>
                  <select value={contact === undefined ? '' : contact === null ? 'geen' : String(contact.id)} style={{ width: 'auto', minWidth: 260 }}
                    onChange={(e) => setContact(e.target.value === 'geen' ? null : contacten.find((c) => String(c.id) === e.target.value))}>
                    <option value="" disabled>Kies de contactpersoon</option>
                    <option value="geen">Geen contactpersoon</option>
                    {contacten.map((c) => <option key={c.id} value={String(c.id)}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
                  </select>
                  <Btn s icon={UserPlus} onClick={nieuwContact}>Nieuwe contactpersoon</Btn>
                </div>)}
              <label className="f">Soort ticket</label>
              <div className="btns">{SOORTEN.map(([k, l]) => <Kies key={k} on={soort === k} onClick={() => setSoort(k)}>{l}</Kies>)}</div>
              <label className="f">Onderwerp</label>
              <input value={titel} onChange={(e) => setTitel(e.target.value)} placeholder="Bijv. Outlook start niet op bij de receptie" maxLength={250} style={{ width: '100%' }} />
              <label className="f">Beschrijving</label>
              <textarea rows={6} style={{ width: '100%' }} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Wat is de vraag of het probleem? Wie, wat, sinds wanneer?" />
              <div className="foot" style={{ justifyContent: 'space-between' }}>
                <span className="hint" style={{ margin: 0, display: 'flex', gap: 6, alignItems: 'center' }}><Clock size={14} />Op jouw naam; de timer loopt vanaf nu. De tijd boek je bij afronden (minimaal een kwartier).</span>
                <Btn v="p" icon={Ticket} disabled={!kan} onClick={maak}>Ticket aanmaken</Btn>
              </div>
            </>)}
        </Card>
      </div>
      <div>
        <Card title="Al bekend in IT Glue?" icon={BookOpen}>
          {!itglue ? <div className="hint">IT Glue is nog niet gekoppeld (de app-beheerder doet dit onder IT Glue en instellingen).</div>
            : !kennis.length ? <div className="hint">Typ het onderwerp; passende oplossingen uit IT Glue verschijnen hier.</div>
              : <Kennis lijst={kennis} />}
        </Card>
      </div>
    </div>);
}

// ---------------------------------------------------------------- Kennis (IT Glue)
const SOORTEN = [['incident', 'Incident'], ['service', 'Service Request'], ['change', 'Wijziging']];

export function afvinklijst(t) {
  return openModal((close) => <Afvinklijst t={t} close={close} />, { wide: true });
}

function Afvinklijst({ t, close }) {
  // M7: meerdere medewerkers op een ticket = een afvinklijst per medewerker
  const [d, setD] = useState(null);
  const [welke, setWelke] = useState(0);
  useEffect(() => {
    api('lijst.ticket', { ticketId: t.id }, { quiet: true })
      .then((r) => setD(r.lists?.length ? { lists: r.lists } : r.list ? { lists: [r.list] } : { leeg: true }))
      .catch((e) => setD({ error: e.message }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const l = d?.lists ? d.lists[Math.min(welke, d.lists.length - 1)] : null;
  const vink = async (i, done) => {
    const key = l.key;
    const zet = (lijst) => setD((x) => ({ ...x, lists: x.lists.map((y) => (y.key === key ? lijst(y) : y)) }));
    zet((y) => ({ ...y, items: y.items.map((z, j) => (j === i ? { ...z, done } : z)) }));
    const r = await act('lijst.vink', { ticketId: t.id, index: i, done, key }, { nobusy: true, quiet: true });
    if (r) {
      if (r.lists?.length) setD((x) => ({ ...x, lists: r.lists })); else zet(() => r.list);
      if (r.errors?.length) toast(`Afgevinkt in Autotask; ${r.errors.join('; ')}`, 'e');
    }
  };
  const klaar = l?.items ? l.items.filter((x) => x.done).length : 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ListChecks size={18} />Afvinklijst{l?.medewerker ? `: ${l.soort === 'nieuw' ? 'nieuwe medewerker' : 'uit dienst'} ${l.medewerker}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {t.company}. Afvinken werkt de checklist in Autotask, de lijst in de ticketbeschrijving en IT Glue bij.</div>
      {!d ? <Loading text="Afvinklijst ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : d.leeg ? <div className="hint">Dit ticket heeft geen afvinklijst.</div> : <>
        {d.lists.length > 1 && (
          <div className="btns" style={{ margin: '4px 0 8px' }}>
            {d.lists.map((x, n) => (
              <Kies key={x.key || n} on={x === l} onClick={() => setWelke(n)}>
                {x.soort === 'nieuw' ? 'Nieuw' : 'Uit dienst'}: {x.medewerker} ({x.items.filter((y) => y.done).length}/{x.items.length})</Kies>))}
          </div>)}
        <div className="pr-balk" style={{ margin: '6px 0 10px' }}><i style={{ width: `${Math.round((klaar / l.items.length) * 100)}%` }} /></div>
        <div className="hint" style={{ margin: '0 0 6px' }}>{klaar} van {l.items.length} gedaan</div>
        {l.items.map((x, i) => (
          <label key={i} className="lv-item"><input type="checkbox" checked={x.done} onChange={(e) => vink(i, e.target.checked)} /><span className={x.done ? 'af' : ''}>{x.tekst}</span></label>))}
        {l.igUrl && <div style={{ marginTop: 8 }}><button className="linkknop" onClick={() => open(l.igUrl)}><ExternalLink size={12} /> Afvinklijst in IT Glue</button></div>}
        <div className="btns" style={{ marginTop: 10 }}>
          {l.soort === 'nieuw' ? <Btn s icon={KeyRound} onClick={() => licentieAanvragen(t, 1)}>Licentie aanvragen (Pax8)</Btn>
            : <Btn s icon={KeyRound} onClick={() => licentieAanvragen(t, -1)} title="Vraag de directie om de licentie(s) in Pax8 af te zeggen en het contract te minnen">Licentie -1 aanvragen (Pax8)</Btn>}
          {l.soort === 'nieuw' ? <Btn s icon={Phone} onClick={() => telefonieAanvragen(t, 1)}>Telefonie aanvragen (IPOne)</Btn>
            : <Btn s icon={Phone} onClick={() => telefonieAanvragen(t, -1)} title="Vraag de directie om vaste telefonie of mobiel bij IPOne op te zeggen">Telefonie opzeggen (IPOne)</Btn>}
        </div>
      </>}
      <div className="foot"><button className="btn p" onClick={() => close()}>Klaar</button></div>
    </>);
}

export function SoortKeuze({ t, onGewijzigd }) {
  return (
    <select value={t.kind && t.kind !== 'problem' ? t.kind : ''} title="Soort ticket (service requests en wijzigingen gaan niet naar de kennisbank)"
      onChange={async (e) => { if (await act('sd.soort', { ids: [t.id], soort: e.target.value }, { msg: 'Soort wijzigen...' }) && onGewijzigd) onGewijzigd(); }}
      style={{ width: 'auto', padding: '2px 6px', fontSize: 12, height: 26 }}>
      {!t.kind && <option value="" disabled>{t.type || 'Soort'}</option>}
      {SOORTEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
    </select>);
}

function KennisUitleg({ k, t, close }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('adv.kennis', { docId: k.id, title: t?.title, description: t?.description, company: t?.company }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const ai = d?.ai;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Lightbulb size={18} />Zo los je het op</h3>
      <div className="hint" style={{ marginTop: 0 }}>Bekende oplossing uit IT Glue: <b>{k.title}</b>{k.org ? ` (${k.org})` : ''}{t ? <> · voor ticket {t.number}</> : null}</div>
      {!d ? <Loading text="Oplossing uit IT Glue uitleggen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {ai && !ai.past && <Msg kind="warn">Dit document lijkt niet goed bij dit ticket te passen. Kijk zelf of het klopt.</Msg>}
        {ai ? <>
          <div style={{ fontWeight: 700, margin: '6px 0' }}>{ai.samenvatting}</div>
          <ol style={{ margin: '0 0 8px 18px', padding: 0 }}>{ai.stappen.map((s, i) => <li key={i} style={{ marginBottom: 4 }}>{s.replace(/^\d+[.)]\s*/, '')}</li>)}</ol>
          {ai.controle && <div><b>Controle:</b> {ai.controle}</div>}
          {ai.letOp && <Msg kind="info">{ai.letOp}</Msg>}
        </> : <>
          {d.aiError && <div className="hint">AI niet beschikbaar ({d.aiError}); de tekst uit IT Glue:</div>}
          <div style={{ whiteSpace: 'pre-wrap', fontSize: 13, maxHeight: 360, overflow: 'auto', background: 'var(--bg)', padding: 10, borderRadius: 6 }}>{d.text}</div>
        </>}
      </>}
      <div className="foot">{k.url && <button className="btn" onClick={() => open(k.url)}><ExternalLink size={14} /> Openen in IT Glue</button>}<button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </>);
}

// Servicedesk > Instellingen: contracturen per collega (timesheet)
export function UrenInstellingen() {
  const [d, setD] = useState(null);
  const [v, setV] = useState({ mail: '', hours: '' });
  useEffect(() => { api('ts.uren', {}, { quiet: true }).then(setD).catch(() => setD(null)); }, []);
  if (!d) return null;
  const bewaar = async (x) => { const r = await act('ts.uren.set', x, { msg: 'Opslaan...' }); if (r) { setD(r); setV({ mail: '', hours: '' }); } };
  return (
    <Card title="Contracturen (timesheet)" icon={CalendarClock}>
      <div className="hint" style={{ marginTop: 0 }}>Uren per week per collega. De afgesproken uren staan al ingebouwd; wat je hier invult gaat voor. Zonder uren toont de timesheet geen &quot;nog te boeken&quot;. Weekend telt nooit als verplicht.</div>
      {Object.entries(d.hours).map(([m, u]) => <div key={m} className="mk-rij" style={{ alignItems: 'center' }}><span>{m}</span><span><b>{u} uur</b> <Btn s onClick={() => bewaar({ mail: m, hours: '' })}>Weghalen</Btn></span></div>)}
      <div className="btns" style={{ marginTop: 8 }}><input value={v.mail} onChange={(e) => setV({ ...v, mail: e.target.value })} placeholder="naam@bedrijf.nl" style={{ width: 240 }} />
        <input type="number" min={0} max={60} value={v.hours} onChange={(e) => setV({ ...v, hours: e.target.value })} placeholder="uren" style={{ width: 90 }} />
        <Btn s v="p" disabled={!v.mail || v.hours === ''} onClick={() => bewaar(v)}>Opslaan</Btn></div>
    </Card>);
}

// Servicedesk > Instellingen: e-mail (bestelmeldingen aan sales, kopie/antwoordadres bij berichten aan klanten)
export function MailInstellingen() {
  const [d, setD] = useState(null);
  const [v, setV] = useState({ bestelTo: '', klantCc: '', antwoordBox: '', pakbonBox: '' });
  useEffect(() => { api('mail.instellingen', {}, { quiet: true }).then((r) => { setD(r); setV({ bestelTo: r.bestelTo, klantCc: r.klantCc, antwoordBox: r.antwoordBox || '', pakbonBox: r.pakbonBox || '' }); }).catch((e) => setD({ error: e.message })); }, []);
  if (!d) return null;
  const bewaar = async () => { if (await act('mail.instellingen.set', v, { msg: 'Opslaan...' })) toast('E-mailinstellingen opgeslagen.', 'g'); };
  const proef = async () => { if (await act('mail.test', {}, { msg: 'Proefmail versturen...' })) toast('Proefmail verstuurd naar jezelf.', 'g'); };
  return (
    <Card title="E-mail" icon={StickyNote}>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      <MailInrichten onKlaar={() => setD((x) => ({ ...x, configured: true }))} />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Bestelmeldingen naar (sales)</label><input value={v.bestelTo} onChange={(e) => setV({ ...v, bestelTo: e.target.value })} placeholder="naam@bedrijf.nl" style={{ width: 280 }} /></div>
        <div><label className="f">Servicedeskpostvak (kopie en antwoordadres bij berichten aan klanten)</label><input value={v.klantCc} onChange={(e) => setV({ ...v, klantCc: e.target.value })} placeholder="support@bedrijf.nl" style={{ width: 300 }} /></div>
        <div><label className="f">Antwoordpostvak (antwoorden via e-mail naar Autotask)</label><input value={v.antwoordBox} onChange={(e) => setV({ ...v, antwoordBox: e.target.value })} placeholder="antwoord@bedrijf.nl" style={{ width: 300 }} /></div>
        <div><label className="f">Pakbonnen en facturen (postvak van leveranciers)</label><input value={v.pakbonBox} onChange={(e) => setV({ ...v, pakbonBox: e.target.value })} placeholder="inkoop@bedrijf.nl" style={{ width: 300 }} /></div>
      </div>
      <div className="hint">Pakbonnen en facturen: laat leveranciers hun pakbonnen en facturen hierheen sturen (of stuur ze door). De app leest elke paar minuten de PDF's uit en zet ze in Voorraad onder <b>Te controleren</b>; na jouw controle komen de producten als besteld/onderweg op de bestellijst. Vereist Mail.Read (E-mail en agenda inrichten) en de AI-koppeling.</div>
      <div className="hint">Antwoordpostvak: een gedeeld postvak dat Autotask <b>niet</b> zelf verwerkt (dus niet het servicedeskpostvak). Mails van de app over een ticket (klant reageerde, vraag aan een collega) hebben dit als antwoordadres. Antwoord je daarop vanaf je telefoon, dan zet de app het in Autotask: een antwoord op een klantreactie gaat als e-mail van jou naar de klant (met notitie), een antwoord van een collega komt als notitie in het ticket en het ticket gaat op 'Collega heeft geantwoord'. Vereist het recht Mail.Read (E-mail en agenda inrichten).</div>
      <div className="hint">Mails gaan uit namens de medewerker die de actie doet. Antwoorden van klanten gaan naar het servicedeskpostvak, zodat de Autotask-e-mailverwerking ze bij het ticket zet.</div>
      <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" onClick={bewaar}>Opslaan</Btn><Btn s onClick={proef} disabled={!d.configured}>Proefmail naar mij</Btn></div>
    </Card>);
}

// Servicedesk > Instellingen: wat de automatische kennisopbouw met afgeronde tickets deed (alles gelogd)
export function KennisLog() {
  const [d, setD] = useState(null);
  useEffect(() => { api('kennis.log', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, entries: [] })); }, []);
  if (!d) return null;
  const kleur = { vastgelegd: 'g', 'bestaat al': '', overgeslagen: 'mu' };
  return (
    <Card title={`Kennisopbouw IT Glue (${d.saved || 0} vastgelegd)`} icon={BookOpen}>
      <div className="hint" style={{ marginTop: 0 }}>Wordt een incident via de app afgerond met een oplossing, dan beoordeelt de AI of het een echte, herbruikbare oplossing is. Zo ja, en staat die nog niet in IT Glue, dan komt hij als werkinstructie bij de klant in IT Glue. Service requests en wijzigingen niet.</div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.entries.length ? <div className="hint">Nog niets beoordeeld.</div> : (
        <table style={{ width: '100%' }}><thead><tr><th>Wanneer</th><th>Ticket</th><th>Klant</th><th>Uitkomst</th><th>Reden</th></tr></thead>
          <tbody>{d.entries.map((x) => (
            <tr key={`${x.ticketId}-${x.at}`}><td style={{ whiteSpace: 'nowrap' }}>{x.at.replace('T', ' ').slice(5)}</td><td><b>{x.ticket}</b><div className="hint" style={{ margin: 0 }}>{x.title}</div></td>
              <td>{x.company}</td><td><Chip k={kleur[x.result] ?? 'mu'}>{x.result}</Chip></td>
              <td style={{ fontSize: 12.5 }}>{x.doc ? <b>{x.doc}. </b> : null}{x.reason}{x.url && <> <button className="linkknop" onClick={() => open(x.url)}>Openen</button></>}</td></tr>))}</tbody></table>)}
    </Card>);
}

function Kennis({ lijst, compact, t }) {
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {lijst.map((k) => (
        <div key={k.id} style={{ background: 'var(--bg)', borderRadius: 6, padding: compact ? '7px 10px' : '9px 12px', border: '1px solid var(--bd)' }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'space-between' }}>
            <b style={{ fontSize: 13.5 }}>{k.title}</b>
            <span style={{ display: 'flex', gap: 10, whiteSpace: 'nowrap' }}>
              <button className="linkknop" onClick={() => openModal((close) => <KennisUitleg k={k} t={t} close={close} />, { wide: true })}><Lightbulb size={12} /> Zo los je het op</button>
              {k.url && <button className="linkknop" onClick={() => open(k.url)}><ExternalLink size={12} /> Openen</button>}</span>
          </div>
          <div className="hint" style={{ margin: 0 }}>{[k.org, k.type, k.updated && `bijgewerkt ${k.updated.split('-').reverse().join('-')}`].filter(Boolean).join(' · ')}</div>
          {!compact && k.snippet && <div style={{ fontSize: 12.5, marginTop: 4, color: 'var(--sl)' }}>…{k.snippet}…</div>}
        </div>))}
    </div>);
}

// ---------------------------------------------------------------- Mijn tickets
function TicketKaart({ t, itglue, ai, eersteLijn, onGewijzigd, gekozen, onKies }) {
  const omg = useOmgevingen();
  const omgK = (omg?.detail || {})[String(t.companyId)];
  const [uit, setUit] = useState(false);
  const afronden = async () => { if (await afrondenTickets([t])) onGewijzigd && onGewijzigd(); };
  const [advies, setAdvies] = useState(null);   // null = dicht, 'laden', of het advies
  const vastleggen = async () => {
    const r = await openModal((close) => <Vastleggen t={t} advies={advies && advies !== 'laden' ? advies : null} close={close} />, { wide: true });
    if (!r) return;
    const { min, ...v } = r;
    const x = await act('ig.vastleggen', { ...v, company: t.company, ticket: `${t.number} ${t.title}`, ticketId: t.id }, { msg: 'Vastleggen in IT Glue...' });
    if (x) toast(`Vastgelegd in IT Glue bij ${x.org}.${(await boekErbij(t, min, `Oplossing vastgelegd in IT Glue: ${v.title}`)) || ''}`, 'g');
  };
  const tijd = async () => {
    const r = await openModal((close) => <TijdBoeken t={t} ai={ai} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('sd.tijd', { id: t.id, ...r }, { msg: 'Tijd boeken in Autotask...' });
    if (x) { toast(`${t.number}: ${x.done.join(', ')}.`, 'g'); if (r.status && onGewijzigd) onGewijzigd(); }
  };
  const notitie = async () => {
    const r = await openModal((close) => <Notitie t={t} close={close} />);
    if (!r) return;
    const { min, ...v } = r;
    if (await act('sd.notitie', { id: t.id, ticketNumber: t.number, ...v }, { msg: 'Notitie toevoegen...' })) {
      toast(`Notitie toegevoegd.${(await boekErbij(t, min, v.title !== 'Notitie' ? `${v.title}: ${v.text}` : v.text)) || ''}`, 'g');
    }
  };
  const hoe = async (fresh) => {
    if (advies && !fresh) { setAdvies(null); return; }
    setAdvies('laden');
    try { setAdvies(await api('adv.ticket', { id: t.id, title: t.title, description: t.description, company: t.company, fresh: !!fresh, functions: functiesVoorAi() }, { quiet: true })); } catch (e) { toast(e.message, 'e'); setAdvies(null); }
  };
  const tr = t.triage;
  return (
    <div className={`tk${t.overdue ? ' laat' : (t.knowledge || []).length || tr?.eersteLijn ? ' kennis' : ''}${gekozen ? ' gekozen' : ''}`}>
      <div className="tk-kop">
        {onKies && <input type="checkbox" checked={!!gekozen} onChange={(e) => onKies(e.target.checked)} title="Selecteren om meerdere tickets tegelijk af te ronden" style={{ marginTop: 4 }} />}
        <div style={{ minWidth: 0, flex: 1 }}>
          <button type="button" className="tv-open tk-titel" {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen (alles bekijken, bewerken en alle acties)">{t.title}</button>
          <div className="tk-meta"><span className="tk-nr">{t.number}</span><b>{t.company}</b>{t.contact && <span title={t.contactEmail || ''}>{t.contact}</span>}<span>{t.created}{t.age != null ? ` (${t.age} d)` : ''}</span>
            {eersteLijn && <> · {t.unassigned ? <Chip k="o">nog niemand</Chip> : <>bij <b>{t.assigned}</b></>}</>}</div>
          <div className="tk-chips">
            <StatusChip t={t} />
            <SoortKeuze t={t} onGewijzigd={onGewijzigd} />
            {t.priority && <Chip k={/high|hoog|crit/i.test(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}
            {t.overdue && <Chip k="r">over de deadline</Chip>}
            {t.kind === 'problem' && <Chip k="pu" title="Problem: oorzaak achter meerdere incidenten"><Puzzle size={11} /> problem</Chip>}
            {t.problemId && <button type="button" className="chip pu" style={{ cursor: 'pointer', border: 0 }} onClick={() => openTicket(t.problemId)} title="Hoort bij een problem: openen"><Puzzle size={11} /> bij problem</button>}
            {t.longRunning && <Chip k="mu" title="Langlopend: buiten de SLA, telt niet mee in de cijfers"><Hourglass size={11} /> langlopend</Chip>}
            {t.meewerken && <Chip k="mu" title="Je staat als tweede behandelaar op dit ticket">meewerken</Chip>}
            <LopendChips t={t} />
            {tr &&(tr.eersteLijn ? <Chip k="g" title={tr.reden}>eerste lijn kan dit · ±{tr.minuten} min</Chip> : <Chip k="mu" title={tr.reden}>tweede lijn</Chip>)}
          </div>
          {tr?.reden && <div className="hint" style={{ margin: '3px 0 0' }}>{tr.reden}</div>}
        </div>
      </div>
      {advies && <Advies a={advies} t={t} opnieuw={() => hoe(true)} />}
      {t.description && <div className="tk-oms">{uit ? t.description : t.description.split('\n').slice(0, 3).join('\n').slice(0, 220)}
        {(t.description.length > 220 || t.description.split('\n').length > 3) && (uit
          ? <div><button className="linkknop" onClick={() => setUit(false)}>minder</button></div>
          : <button className="linkknop" onClick={() => setUit(true)}> … meer</button>)}</div>}
      {(t.knowledge || []).length > 0 && (
        <div className="tk-kennis">
          <div className="tk-kennis-kop">
            <Lightbulb size={14} />{eersteLijn ? 'Hiermee kan de eerste lijn dit oppakken:' : 'Zo is dit eerder opgelost (IT Glue):'}</div>
          <Kennis lijst={t.knowledge} compact={eersteLijn} t={t} />
        </div>)}
      <div className="btns tk-acties">
        {/* v2.158: de stappen die je bij je eigen tickets het vaakst doet zijn zichtbaar, de rest staat onder Meer */}
        <Btn s icon={Ticket} {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} title="Ticket openen: alles bekijken, bewerken en alle acties">Openen</Btn>
        {(ai || advies || (t.knowledge || []).length > 0) && <Btn s icon={Lightbulb} onClick={() => hoe(false)}>{advies ? 'Advies sluiten' : 'Hoe los ik dit op?'}</Btn>}
        <Btn s icon={Clock} onClick={tijd}>Tijd boeken</Btn>
        <Btn s icon={StickyNote} onClick={notitie}>Notitie</Btn>
        {t.checklist && <Btn s icon={ListChecks} onClick={() => afvinklijst(t)} title="Afvinklijst nieuwe medewerker / uit dienst (Autotask + IT Glue)">Afvinklijst</Btn>}
        {t.waiting && <WachtKnop t={t} onKlaar={onGewijzigd} />}
        <SnelActies t={t} klaar={onGewijzigd} openen={false} hoofd={false} mee={false} />
        {!eersteLijn && <Btn s icon={CheckCircle2} onClick={afronden} title="Oplossing, tijd en afronden: Afgerond, of Afgerond met een licentie-/telefoniewijziging (Ready to Invoice)">Afronden</Btn>}
        <MeerMenu items={[
          { icon: ContactIcoon, label: 'Contact', onClick: () => contactInfo(t), title: 'Telefoon, mobiel, e-mail en adres van de contactpersoon en klant' },
          { icon: MonitorPlay, label: 'Meekijken', onClick: () => meekijkenTicket(t), title: 'Meekijken op de computer (Datto RMM web remote); de timer van het ticket loopt mee' },
          { icon: ListTodo, label: 'To-do', onClick: () => nieuweTodo({ ticketId: t.id, ticketNumber: t.number, companyId: t.companyId ?? null, companyName: t.company || '' }), title: 'To-do (bijv. terugbelverzoek) voor een collega bij dit ticket' },
          { icon: PauseCircle, label: 'Wachten', hidden: !!t.waiting, onClick: async () => { if (await laatWachten(t) && onGewijzigd) onGewijzigd(); }, title: 'Wachten op leverancier of derde partij (SLA staat stil)' },
          { icon: CalendarPlus, label: 'Service call', onClick: async () => { if (await serviceCall(t) && onGewijzigd) onGewijzigd(); }, title: 'Service call inplannen (ook in de Outlook-agenda)' },
          { icon: UserPlus, label: 'Nieuwe gebruiker', onClick: () => nieuweGebruiker(t, omg).then((ok) => ok && onGewijzigd && onGewijzigd()), title: 'Nieuwe gebruiker: servergebruiker (Datto), Microsoft 365-account en licentie' },
          { icon: MonitorDown, label: omgK?.installLabel || 'Computerinstallatie', hidden: !(omgK && omgK.install?.length > 0), onClick: () => componentUitvoeren(t, [], omgK.install, omgK.installLabel), title: omgK?.install ? `Via Datto RMM: ${omgK.install.join(', ')}` : undefined },
          { icon: KeyRound, label: 'Licentie of abonnement', onClick: () => import('./LicentieRegelen.jsx').then((m) => m.licentieRegelen(t)).then((ok) => ok && onGewijzigd && onGewijzigd()), title: 'Licentie of abonnement regelen: nieuwe medewerker, weg, telefoon of tablet, iets extra' },
          { icon: Phone, label: 'Telefonie', onClick: () => telefonieAanvragen(t, 1).then((ok) => ok && onGewijzigd && onGewijzigd()), title: 'Vaste telefonie of mobiel (IPOne) aanvragen: de directie bestelt; het ticket wacht tot het besteld is' },
          { icon: PackagePlus, label: 'Voorraad / bestellen', onClick: async () => { if (await productenOpTicket(t) && onGewijzigd) onGewijzigd(); }, title: 'Zoek in de voorraad, zet een product op dit ticket of laat het bestellen' },
          { icon: Hourglass, label: t.longRunning ? 'Niet meer langlopend' : 'Langlopend maken', onClick: async () => { if (await langlopendZetten([t], !t.longRunning) && onGewijzigd) onGewijzigd(); }, title: t.longRunning ? 'Telt weer mee in de cijfers' : 'Langlopend (bijv. reparatie): geen incident, buiten de SLA' },
          { icon: BookOpen, label: 'Oplossing vastleggen in IT Glue', hidden: !itglue, onClick: vastleggen },
          { icon: ExternalLink, label: 'Openen in Autotask', hidden: !t.url, onClick: () => open(t.url) },
        ]} />
      </div>
    </div>);
}

// Advies: stappenplan in gewone taal (AI, met IT Glue en Microsoft-documentatie als bron) + passende IT Glue-documenten
const zonderNr = (s) => String(s || '').replace(/^\s*(stap\s*)?\d+\s*[.):-]\s*/i, '');   // de AI zette soms zelf '1.' voor de stap

export function Advies({ a, opnieuw, t }) {
  if (a === 'laden') return <div style={{ marginTop: 10 }}><Loading text="Advies opstellen..." /></div>;
  const ai = a.ai;
  return (
    <div style={{ marginTop: 10, background: 'var(--acl)', borderRadius: 6, padding: '12px 14px', display: 'grid', gap: 10 }}>
      {ai ? (
        <div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 4 }}>
            <b style={{ color: 'var(--navy)' }}>Zo pak je het aan</b>
            {ai.soort && <Chip k={ai.soort === 'storing' ? 'r' : 'b'}>{{ storing: 'storing', wens: 'wens / wijziging', vraag: 'vraag' }[ai.soort]}</Chip>}
            {ai.eersteLijn ? <Chip k="g">eerste lijn kan dit</Chip> : <Chip k="o">liever tweede lijn</Chip>}
            {ai.tijdInschatting ? <Chip k="mu">±{ai.tijdInschatting} min</Chip> : null}
            {a.savedAt && <span className="hint" style={{ margin: '0 0 0 auto' }} title="Het advies wordt per ticket 30 dagen bewaard; 'opnieuw' maakt een nieuw advies.">advies van {a.savedAt}</span>}
            <button className="linkknop" style={{ marginLeft: a.savedAt ? 8 : 'auto' }} onClick={opnieuw}>opnieuw</button>
          </div>
          <div style={{ fontSize: 13.5 }}>{ai.samenvatting}</div>
          {ai.uitleg && <div style={{ fontSize: 13, marginTop: 6, background: 'var(--card)', borderRadius: 6, padding: '8px 10px' }}><b>Waarom dit gebeurt:</b> {ai.uitleg}</div>}
          {ai.vragenAanKlant?.length > 0 && <><div style={{ fontWeight: 700, fontSize: 13, marginTop: 8 }}>Vraag eerst aan de klant</div>
            <ul style={{ margin: '2px 0 0 18px', fontSize: 13 }}>{ai.vragenAanKlant.map((v) => <li key={v}>{v}</li>)}</ul></>}
          {ai.inDeApp?.length > 0 && <div className="adv-app">
            <div className="adv-kop"><Sparkles size={14} /> Doe het direct in Justdata beheer</div>
            <div className="adv-app-knoppen">{ai.inDeApp.filter((x) => FUNCTIES[x.nr]).map((x) => (
              <button key={x.nr} type="button" className="adv-app-knop" onClick={() => openFunctie(x.nr, t, zetTab, naarM365)} title={FUNCTIES[x.nr].h || ''}>
                <b>{FUNCTIES[x.nr].l}</b><small>{x.waarom}</small></button>))}</div>
          </div>}
          {ai.oorzaken?.length > 0 && <>
            <div style={{ fontWeight: 700, fontSize: 13, marginTop: 8 }}>Mogelijke oorzaken (waarschijnlijkste eerst)</div>
            <div className="adv-oorzaken">{ai.oorzaken.map((o, i) => (
              <details key={i} className="adv-oorzaak" open={i === 0}>
                <summary><span className="nr">{i + 1}</span>{o.oorzaak}</summary>
                <div className="adv-controle"><b>Zo controleer je het:</b> {o.controleren}</div>
                {o.oplossen?.length > 0 && <><b className="adv-sub">Zo los je het op:</b>
                  <ol>{o.oplossen.map((s, j) => <li key={j}>{zonderNr(s)}</li>)}</ol></>}
              </details>))}</div>
          </>}
          <div style={{ fontWeight: 700, fontSize: 13, marginTop: 8 }}>{ai.soort === 'storing' ? 'Aanpak stap voor stap' : 'Stappen'}</div>
          <ol style={{ margin: '2px 0 0 20px', fontSize: 13.5, lineHeight: 1.5 }}>{ai.stappen.map((s, i) => <li key={i}>{zonderNr(s)}</li>)}</ol>
          <div style={{ fontSize: 13, marginTop: 8 }}><b>Klaar als:</b> {ai.controle}</div>
          <div style={{ fontSize: 13 }}><b>Doorzetten naar de tweede lijn als:</b> {ai.escalerenAls}</div>
          {!ai.eersteLijn && ai.waarom && <div className="hint" style={{ margin: '4px 0 0' }}>{ai.waarom}</div>}
        </div>
      ) : null}
      {(a.itglue || []).length > 0 && <div><div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>Zo is dit eerder opgelost (IT Glue)</div><Kennis lijst={a.itglue} compact t={t} /></div>}
      {!ai && !(a.itglue || []).length && <div className="hint" style={{ margin: 0 }}>Hier is nog geen bekende oplossing voor.</div>}
    </div>);
}

export function TijdBoeken({ t, ai: aiAan, close, sessie, vrij = false, minuten = null }) {
  const mon = !!t.monitoring;   // monitoring-alert: echte tijd tot op de minuut (geen kwartier)
  const [min, setMin] = useState(minuten || sessie?.minutes || (mon ? 5 : 15));
  const [wanneer, setWanneer] = useState({});   // {eerder, begin}: achteraf boeken op een andere datum/tijd
  const [niveau, setNiveau] = useState(sessie?.niveau || '');
  const [buiten, setBuiten] = useState(false);
  const [tekst, setTekst] = useState('');
  const [notitie, setNotitie] = useState(false);
  const [informeer, setInformeer] = useState(false);   // ticketcontact per e-mail informeren (komt ook als notitie op het ticket)
  const [naar, setNaar] = useTicketContact(t);
  const [bericht, setBericht] = useState('');
  const [status, setStatus] = useState('');
  const [statussen, setStatussen] = useState([]);
  const [eind, setEind] = useState('');   // '' = nog niet afronden; complete / invoice (zelfde keuze als in de timesheet)
  const [oplossing, setOplossing] = useState('');
  const [wijz, setWijz] = useState(null);   // bij Ready to Invoice: welke licentie/telefonie erbij of eraf ging
  const [ai, setAi] = useState(false);
  const [aiNoot, setAiNoot] = useState('');   // opmerking van de AI voor jou (komt nooit in de tijdregel)
  useEffect(() => { api('sd.statussen', {}, { quiet: true }).then((r) => setStatussen(r.statuses)).catch(() => {}); }, []);
  const schrijf = async () => {
    setAi(true);
    try { const r = await api('adv.tijdtekst', { title: t.title, notes: tekst }, { quiet: true }); setTekst(r.text); setAiNoot(r.note || ''); } catch (e) { toast(e.message, 'e'); }
    setAi(false);
  };
  return (
    <>
      <h3>Tijd boeken · {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.title} · {t.company}</div>
      {minuten && <Msg kind="info">Tijd uit de timer: {minuten} min (afgerond op het kwartier). Pas het aan als dat nodig is.</Msg>}
      {sessie && sessie.concept && !minuten && <Msg kind="info">Concept op dit ticket: {sessie.count} handeling(en) sinds {sessie.start}. Die komen in de omschrijving; vul de tijd in die je eraan gewerkt hebt.</Msg>}
      {sessie && !sessie.concept && !minuten && <Msg kind="info">Er loopt al een registratie op dit ticket: sinds {sessie.start}, {sessie.count} actie(s), {sessie.minutes} min. Die wordt hierin opgenomen (één tijdregel, nooit dubbel). Vul de totale tijd in.</Msg>}
      <label className="f">Tijd</label>
      <div className="btns" style={{ alignItems: 'center' }}>
        {(mon ? MON_MIN : [15, 30, 45, 60, 90, 120]).map((m) => <Kies key={m} on={min === m} onClick={() => setMin(m)}>{m < 60 ? `${m} min` : `${m / 60} uur`}</Kies>)}
        <input type="number" min={1} max={960} value={min} onChange={(e) => setMin(+e.target.value)} style={{ width: 90 }} /> <span className="hint" style={{ margin: 0 }}>minuten</span>
      </div>
      {mon && <div className="hint" style={{ margin: '4px 0 0' }}>Monitoring-alert: boek de echte tijd, tot op de minuut (geen afronding op een kwartier).</div>}
      <label className="f">Wanneer</label>
      <div className="btns" style={{ alignItems: 'center' }}><Wanneer x={{ ...wanneer, min }} zet={(k, v) => setWanneer((o) => ({ ...o, [k]: v }))} />
        {wanneer.eerder && sessie && <span className="hint" style={{ margin: 0 }}>De lopende registratie van vandaag blijft apart doorlopen.</span>}</div>
      <div style={{ marginTop: 8 }}><NiveauKeuze value={niveau} onChange={setNiveau} /></div>
      <BuitenContract value={buiten} onChange={setBuiten} />
      <label className="f">Wat heb je gedaan? <span className="hint" style={{ margin: 0, fontWeight: 400 }}>(optioneel: leeg = wat al in het ticket staat, bijv. je laatste notitie of de oplossing)</span></label>
      <><textarea rows={5} style={{ width: '100%' }} value={tekst} onChange={(e) => setTekst(e.target.value)}
        placeholder="Steekwoorden zijn genoeg, bijv.: outlook profiel opnieuw, ost weg, werkt weer" autoFocus /><Schrijfhulp tekst={tekst} soort={'tijd'} titel={t.title} onVervang={setTekst} /></>
      <div className="btns" style={{ marginTop: 6 }}>
        {aiAan && <Btn s icon={Lightbulb} disabled={ai || tekst.trim().length < 3} onClick={schrijf}>{ai ? 'Bezig...' : 'Netjes laten schrijven (AI)'}</Btn>}
      </div>
      {aiNoot && <Msg kind="info">Opmerking van de AI voor jou (staat niet in de tijdregel): {aiNoot}</Msg>}
      <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={notitie} onChange={(e) => setNotitie(e.target.checked)} /><span>Ook als notitie op het ticket zetten</span></label>
      <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={informeer} onChange={(e) => { setInformeer(e.target.checked); if (e.target.checked && !bericht) setBericht(tekst); }} />
        <span>Contactpersoon van het ticket informeren (e-mail; komt ook als notitie op het ticket)</span></label>
      {informeer && <><MailNaar t={t} contact={naar} onChange={setNaar} /><textarea rows={4} style={{ width: '100%', marginTop: 4 }} value={bericht} onChange={(e) => setBericht(e.target.value)}
        placeholder="Bericht aan de klant, bijv.: We hebben uw Outlook-profiel opnieuw ingesteld; Outlook start weer normaal op." /><Schrijfhulp tekst={bericht} soort={'klant'} titel={t.title} onVervang={setBericht} /></>}
      <label className="f">Is het ticket klaar?</label>
      <div className="btns" style={{ margin: 0 }}>
        <button type="button" className={'btn s' + (!eind ? ' p' : '')} onClick={() => setEind('')}>Nog niet</button>
        <EindKeuze value={eind} onChange={setEind} />
      </div>
      {eind ? <>
        <div className="hint" style={{ margin: '4px 0 0' }}>{EIND.find(([k]) => k === eind)?.[2]}</div>
        {eind === 'invoice' && <WijzigingInvoer t={t} value={wijz} onChange={setWijz} />}
        <label className="f">Oplossing (komt in het ticket)</label>
        <><textarea rows={3} style={{ width: '100%' }} value={oplossing} onChange={(e) => setOplossing(e.target.value)} placeholder="Leeg = wat je hierboven schreef" /><Schrijfhulp tekst={oplossing} soort={'oplossing'} titel={t.title} onVervang={setOplossing} /></>
      </> : <>
        <label className="f">Status daarna (optioneel)</label>
        <select value={status} onChange={(e) => setStatus(e.target.value)} style={{ width: 'auto', minWidth: 240 }}>
          <option value="">Niet wijzigen ({t.status || 'huidig'})</option>
          {statussen.filter((s) => !s.done).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {minuten != null && <button className="btn" style={{ marginRight: 'auto' }} onClick={() => close({ skip: true })} title="Geen tijd boeken, bijv. bij een mededeling: de timer gaat weg">Niets boeken</button>}
        <button className="btn p" disabled={!min || (informeer && !naar?.email) || (eind === 'invoice' && !wijzigingOk(wijz))} title={informeer && !naar?.email ? 'Kies eerst naar wie het bericht gaat' : eind === 'invoice' && !wijzigingOk(wijz) ? 'Vul eerst in welke licentie of telefonie erbij of eraf ging' : eind ? 'Boeken en het ticket afronden' : ''} onClick={() => close({ minutes: min, text: tekst.trim().length >= 5 ? tekst.trim() : (tekst.trim() ? `${tekst.trim()} (via Justdata beheer)` : ''), note: notitie, outside: buiten, status: !eind && status ? +status : null, end: eind || null, resolution: eind ? oplossing.trim() : '', changes: eind === 'invoice' ? wijzigingVelden(wijz) : [], notify: informeer && !!bericht.trim(), message: bericht.trim(), niveau: niveau || null, start: wanneer.eerder && wanneer.begin ? wanneer.begin : null })}>{eind ? 'Boeken en afronden' : 'Boeken'}</button></div>
    </>);
}

export function Notitie({ t, close }) {
  const [titel, setTitel] = useState('Notitie');
  const [intern, setIntern] = useState(true);
  const [tekst, setTekst] = useState('');
  const [min, setMin] = useState(() => standaardTijd(t));
  return (
    <>
      <h3>Notitie toevoegen · {t.number}</h3>
      <label className="f">Titel</label><input value={titel} onChange={(e) => setTitel(e.target.value)} style={{ width: '100%' }} />
      <label className="f">Notitie</label><><textarea rows={6} style={{ width: '100%' }} value={tekst} onChange={(e) => setTekst(e.target.value)} autoFocus /><Schrijfhulp tekst={tekst} soort={'notitie'} titel={t.title} onVervang={setTekst} /></>
      <label className="tv-intern"><input type="checkbox" checked={intern} onChange={(e) => setIntern(e.target.checked)} /> Alleen intern <span className="hint" style={{ margin: 0 }}>(Internal Only: de klant ziet deze notitie niet)</span></label>
      <TijdErbij t={t} value={min} onChange={setMin} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!tekst.trim()} onClick={() => close({ title: titel.trim() || 'Notitie', text: tekst.trim(), internal: intern, min })}>{min > 0 ? `Toevoegen + ${min} min` : 'Toevoegen'}</button></div>
    </>);
}

export function Vastleggen({ t, advies, close }) {
  const [v, setV] = useState({ title: t.title, problem: t.description || '', solution: advies?.ai ? advies.ai.stappen.map((s, i) => `${i + 1}. ${s}`).join('\n') : '', keywords: '' });
  const [min, setMin] = useState(() => (t.id ? standaardTijd(t) : 0));
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3>Oplossing vastleggen in IT Glue</h3>
      <div className="hint" style={{ marginTop: 0 }}>Wordt een werkinstructie bij <b>{t.company}</b>. Schrijf het zo dat een collega het de volgende keer zelf kan.</div>
      <label className="f">Titel</label><input value={v.title} onChange={z('title')} />
      <label className="f">Vraag of probleem</label><textarea rows={3} value={v.problem} onChange={z('problem')} />
      <label className="f">Oplossing (stappen)</label>
      <textarea rows={8} value={v.solution} onChange={z('solution')} placeholder={'1. ...\n2. ...\n3. Controleren: ...'} autoFocus />
      <label className="f">Trefwoorden (optioneel)</label><input value={v.keywords} onChange={z('keywords')} placeholder="Bijv. outlook, profiel, ost" />
      {t.id && <TijdErbij t={t} value={min} onChange={setMin} />}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!v.title.trim() || !v.solution.trim()} onClick={() => close({ ...v, min })}>{min > 0 ? `Vastleggen + ${min} min` : 'Vastleggen'}</button></div>
    </>);
}

// Eén of meer tickets afronden: per ticket oplossing, tijd en Afgerond (Complete) of Klaar voor facturatie (Ready to Invoice).
// Licentietickets staan standaard op facturatie. Geeft true als er iets is afgerond.
export async function afrondenTickets(tickets) {
  const r = await openModal((close) => <Afronden tickets={tickets} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('sd.afsluiten', { items: r }, { msg: `${r.length} ticket(s) afronden in Autotask...` });
  if (!x) return false;
  if (x.failed) toast(`${x.ok} afgerond, ${x.failed} niet gelukt: ${x.results.filter((y) => !y.ok).map((y) => y.error).join('; ').slice(0, 300)}`, 'e');
  else toast(`${x.ok} ticket(s) afgerond, met oplossing en tijd.`, 'g');
  x.results.filter((y) => y.ok).forEach((y) => klokGeboekt('ticket', y.id));
  return x.ok > 0;
}

function Afronden({ tickets, close }) {
  const [rijen, setRijen] = useState(() => tickets.map((t) => ({ id: t.id, minutes: klokMinuten('ticket', t.id, !!t.monitoring) || (t.monitoring ? 5 : 15), text: '', end: (t.monthChanges || t.license || /licen|telefon|ipone|simkaart|mobiel abonnement/i.test(`${t.title} ${t.description || ''}`)) ? 'invoice' : 'complete' })));
  const heeftMon = tickets.some((t) => t.monitoring);
  const zet = (i, k, v) => setRijen((l) => l.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const alle = (k, v) => setRijen((l) => l.map((x) => ({ ...x, [k]: v })));
  const ok = rijen.every((x) => x.minutes >= 0 && x.minutes <= 960 && (x.end !== 'invoice' || wijzigingOk(x.wijz)));
  const niv = useNiveau();   // Level 2: per ticket kiezen (standaard Level 2); Level 1: altijd Level 1
  return (
    <>
      <h3>{tickets.length === 1 ? `Ticket afronden · ${tickets[0].number}` : `${tickets.length} tickets afronden`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Per ticket: de oplossing (leeg = wat al in het ticket staat), hoeveel tijd (een mededeling: Geen tijd), en hoe rond je af. Ging er een licentie of telefonie bij of af, kies dan <b>Afgerond + licentie/telefonie gewijzigd</b> en vul in welke: dat komt op het contract en bij de maandwijzigingen voor Exact. Anders <b>Afgerond</b>.</div>
      {tickets.length > 1 && (
        <div className="btns" style={{ alignItems: 'center', margin: '8px 0' }}>
          <span className="hint" style={{ margin: 0 }}>Voor alle tickets:</span>
          {(heeftMon ? [1, 2, 5, 15, 30] : [15, 30, 60]).map((m) => <Btn key={m} s onClick={() => alle('minutes', m)}>{m} min</Btn>)}
          {EIND.map(([k, l]) => <Btn key={k} s onClick={() => alle('end', k)}>{l}</Btn>)}
          {(niv?.l2 || niv?.canL2) && <><Btn s onClick={() => alle('niveau', 'l1')}>Alle Level 1</Btn><Btn s onClick={() => alle('niveau', 'l2')}>Alle Level 2</Btn></>}
        </div>)}
      <div style={{ display: 'grid', gap: 10, maxHeight: '60vh', overflow: 'auto' }}>
        {tickets.map((t, i) => (
          <div key={t.id} className="card" style={{ padding: '10px 12px' }}>
            <div style={{ fontWeight: 700, color: 'var(--navy)' }}>{t.number} · {t.title}</div>
            <div className="hint" style={{ margin: '0 0 6px' }}>{t.company}</div>
            <><textarea rows={2} style={{ width: '100%' }} value={rijen[i].text} onChange={(e) => zet(i, 'text', e.target.value)} autoFocus={i === 0}
              placeholder="Oplossing (optioneel: leeg = wat al in het ticket staat, bijv. je laatste notitie)" /><Schrijfhulp tekst={rijen[i].text} soort={'oplossing'} titel={t.title} onVervang={(w) => zet(i, 'text', w)} /></>
            <div className="btns" style={{ alignItems: 'center', marginTop: 6 }}>
              {(t.monitoring ? MON_MIN : [15, 30, 45, 60]).map((m) => <Kies key={m} on={rijen[i].minutes === m} onClick={() => zet(i, 'minutes', m)}>{m} min</Kies>)}
              <Kies on={rijen[i].minutes === 0} onClick={() => zet(i, 'minutes', 0)} title="Bijv. een mededeling of opzegging die alleen doorgegeven hoeft te worden">Geen tijd</Kies>
              {t.monitoring && <span className="hint" style={{ margin: 0 }}>monitoring: tot op de minuut</span>}
              <input type="number" min={0} max={960} value={rijen[i].minutes} onChange={(e) => zet(i, 'minutes', +e.target.value)} style={{ width: 80 }} />
              <Wanneer x={{ eerder: rijen[i].eerder, begin: rijen[i].begin, min: rijen[i].minutes }} zet={(k, v) => zet(i, k, v)} />
              <span style={{ width: 12 }} />
              <EindKeuze value={rijen[i].end} onChange={(v) => zet(i, 'end', v)} />
            </div>
            <div style={{ marginTop: 6, display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center' }}><NiveauKeuze value={rijen[i].niveau || ''} onChange={(v) => zet(i, 'niveau', v)} />
              <BuitenContract value={!!rijen[i].outside} onChange={(v) => zet(i, 'outside', v)} compact /></div>
            {rijen[i].end === 'invoice' && <WijzigingInvoer t={t} value={rijen[i].wijz} onChange={(v) => zet(i, 'wijz', v)} />}
          </div>))}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close(rijen.map(({ eerder, begin, wijz, ...x }) => ({ ...x, changes: x.end === 'invoice' ? wijzigingVelden(wijz) : [], text: x.text.trim(), niveau: x.niveau || null, start: eerder && begin ? begin : null })))}>
          {tickets.length === 1 ? 'Afronden' : `${tickets.length} tickets afronden`}</button>
        {!ok && <span className="hint" style={{ margin: '0 8px 0 0', color: 'var(--or)' }}>Vul bij elke wijziging in welke licentie of telefonie het is.</span>}</div>
    </>);
}

// Mijn tickets (v2.116.7): werkvoorraad als bord (waar sta ik, wat eerst), filterbalk en een compacte lijst (één regel per ticket,
// klik = openklappen met alle acties). Sorteren via de keuzelijst of door op een kolomkop te klikken.
const UUR = 3600 * 1000;
const MT_BAKKEN = [
  ['laat', 'Te laat', 'over de deadline: eerst doen', AlertTriangle, 'r'],
  ['vandaag', 'Binnen 24 uur', 'deadline nadert: vandaag afronden', CalendarClock, 'o'],
  ['nieuw', 'Nog oppakken', 'status nieuw', Inbox, 'c'],
  ['bezig', 'Mee bezig', 'in behandeling', Ticket, 'b'],
  ['stil', 'Stil', '5+ dagen niets gebeurd', Clock, 'mu'],
  ['geparkeerd', 'Geparkeerd', 'wacht of langlopend', Hourglass, 'pu'],
];
const mtBak = (t, nu) => {
  if (t.overdue) return 'laat';
  if (t.waiting || t.longRunning) return 'geparkeerd';
  const due = t.dueAt ? Date.parse(t.dueAt) : NaN;
  if (!Number.isNaN(due) && due - nu < 24 * UUR) return 'vandaag';
  if (t.isNew) return 'nieuw';
  const act0 = Date.parse(t.lastActivity || t.createdAt || '');
  if (!Number.isNaN(act0) && nu - act0 > 5 * 24 * UUR) return 'stil';
  return 'bezig';
};
const relatief = (iso, nu, toekomst) => {
  const x = Date.parse(iso || '');
  if (Number.isNaN(x)) return '';
  const v = (toekomst ? x - nu : nu - x) / UUR;
  const a = Math.abs(v);
  const s = a < 1 ? `${Math.max(1, Math.round(a * 60))} min` : a < 48 ? `${Math.round(a)} u` : `${Math.round(a / 24)} d`;
  if (toekomst) return v < 0 ? `${s} te laat` : `over ${s}`;
  return `${s} geleden`;
};
const prioK = (p) => (/crit|kritiek|urgent/i.test(p || '') ? 'r' : /high|hoog/i.test(p || '') ? 'o' : /low|laag/i.test(p || '') ? 'mu' : '');
const MT_KOLOMMEN = [   // [label, sorteersleutel, klasse]
  ['Ticket', 'nummer', 'nr'], ['Onderwerp', 'onderwerp', 'ond'], ['Klant', 'klant', 'kl'], ['Status', 'status', 'st'],
  ['Prio', 'prioriteit', 'pr'], ['Deadline', 'deadline', 'dl'], ['Laatst actief', 'stil', 'ac'], ['Leeftijd', 'oud', 'lf'],
];
const MT_GROEP = [['', 'Niet groeperen'], ['bak', 'Groeperen: werkvoorraad'], ['klant', 'Groeperen: klant'], ['prio', 'Groeperen: prioriteit'], ['status', 'Groeperen: status']];

function MijnTickets({ itglue, ai, queue = 'l1' }) {
  const [sortering, setSortering, omgekeerd, setOmgekeerd] = useSortering('mijn', 'aandacht');
  const [zq, setZq] = useState('');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [bak, setBak] = useState('');
  const [klant, setKlant] = useState('');
  const [prio, setPrio] = useState('');
  const [soort, setSoort] = useState('');
  const [status, setStatus] = useState('');
  const [kennis, setKennis] = useState(false);
  const [groep, setGroep0] = useState(() => lees('mijn.groep', ''));
  const setGroep = (v) => { setGroep0(v); try { localStorage.setItem('mijn.groep', v); } catch { /* geen opslag */ } };
  const [sel, setSel] = useState([]);
  const [uit, setUit] = useState([]);   // opengeklapte tickets
  const [focus, setFocus] = useState(() => { const x = doorgeven.ticket; doorgeven.ticket = null; return x || null; });
  const laad = (fresh) => { setFout(''); leesDirect('sd.mijn', { fresh: !!fresh }, (x) => setD(x)).catch((e) => { setFout(e.message); setD({ tickets: [] }); }); };
  useEffect(() => { laad(false); }, []);
  useEffect(() => opWijziging(() => laad(true)), []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text={itglue ? 'Je open tickets ophalen en oplossingen zoeken in IT Glue...' : 'Je open tickets ophalen...'} />;
  const nu = Date.now();
  const alle = d.tickets.map((t) => ({ ...t, bak: mtBak(t, nu) }));
  const telling = (f) => Object.entries(alle.reduce((m, t) => { const k = f(t) || '(leeg)'; m[k] = (m[k] || 0) + 1; return m; }, {}));
  const klanten = telling((t) => t.company).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'nl'));
  const prios = telling((t) => t.priority).sort((a, b) => a[0].localeCompare(b[0]));
  const soorten = telling((t) => t.type).sort((a, b) => a[0].localeCompare(b[0], 'nl'));
  const statussen = telling((t) => t.status).sort((a, b) => a[0].localeCompare(b[0], 'nl'));
  const filters = !!(bak || klant || prio || soort || status || kennis || zq);
  const wis = () => { setBak(''); setKlant(''); setPrio(''); setSoort(''); setStatus(''); setKennis(false); setZq(''); };
  const z = zq.toLowerCase();
  const lijst0 = focus ? alle.filter((t) => t.id === focus) : alle.filter((t) => (!bak || t.bak === bak) && (!klant || (t.company || '(leeg)') === klant)
    && (!prio || (t.priority || '(leeg)') === prio) && (!soort || (t.type || '(leeg)') === soort) && (!status || (t.status || '(leeg)') === status)
    && (!kennis || (t.knowledge || []).length) && (!z || `${t.number} ${t.title} ${t.company} ${t.contact || ''} ${t.contactEmail || ''} ${t.description || ''}`.toLowerCase().includes(z)));
  const lijst = sorteerTickets(lijst0, sortering, omgekeerd);
  const kop = (k) => { if (sortering === k) setOmgekeerd(!omgekeerd); else { setSortering(k); setOmgekeerd(false); } };
  const groepen = !groep ? [['', lijst]] : (() => {
    const sleutel = { bak: (t) => t.bak, klant: (t) => t.company || '(geen klant)', prio: (t) => t.priority || '(geen prioriteit)', status: (t) => t.status || '(geen status)' }[groep];
    const m = new Map();
    lijst.forEach((t) => { const k = sleutel(t); if (!m.has(k)) m.set(k, []); m.get(k).push(t); });
    const volg = groep === 'bak' ? MT_BAKKEN.map((b) => b[0]) : null;
    return [...m.entries()].sort((a, b) => (volg ? volg.indexOf(a[0]) - volg.indexOf(b[0]) : groep === 'prio' ? 0 : b[1].length - a[1].length || a[0].localeCompare(b[0], 'nl')));
  })();
  const bakNaam = (k) => (MT_BAKKEN.find((b) => b[0] === k) || [])[1] || k;
  const gewijzigd = () => { setSel([]); laad(true); };
  const met = alle.filter((t) => (t.knowledge || []).length).length;
  const laat = alle.filter((t) => t.overdue).length;
  const kies = (id, v) => setSel((s) => (v ? [...s, id] : s.filter((x) => x !== id)));
  const keuze = (waarde, zet, leeg, opties, label) => (
    <select className={'mt-f wb-keuze' + (waarde ? ' on' : '')} value={waarde} onChange={(e) => zet(e.target.value)} aria-label={label} title={waarde ? `${label}: ${waarde}` : label}>
      <option value="">{leeg}</option>{opties.map(([k, n]) => <option key={k} value={k}>{k} ({n})</option>)}</select>);
  // v2.161: de zes bakken zijn één tellerstrook (klik = filter, zoals de bakken); het pijltje toont de eerste tickets van die bak
  const KLEUR = { r: 'r', o: 'o', c: 'b', b: 'b', pu: 'pu' };
  const strook = MT_BAKKEN.map(([k, l, s, , kl]) => {
    const inBak = sorteerTickets(alle.filter((t) => t.bak === k), 'aandacht');
    return {
      key: k, l, n: inBak.length, s, k: KLEUR[kl], on: bak === k, stil: !inBak.length, onClick: () => setBak(bak === k ? '' : k),
      title: bak === k ? `${l}: filter opheffen` : `Alleen '${l}' tonen`,
      menu: inBak.length ? [...inBak.slice(0, 5).map((t) => ({ label: t.title, sub: `${t.number} · ${t.company}`, title: 'Ticket openen', onClick: () => openTicket(t.id) })),
        ...(inBak.length > 5 ? [{ label: `Alle ${inBak.length} tonen`, sub: `filter op '${l}'`, onClick: () => setBak(k) }] : [])] : null,
    };
  });
  return (
    <>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {focus && <Msg kind="info">{lijst.length ? 'Het ticket uit de melding.' : 'Dit ticket staat niet (meer) open op jouw naam.'} <button className="linkknop" onClick={() => setFocus(null)}>Al je tickets tonen</button></Msg>}
      {/* v2.157: niets op jouw naam = geen lege tegels en filters, maar een vervolgstap */}
      {!alle.length && !focus && !fout && <>
        <div className="mt-balk">
          <div className="mt-balk-t"><b>Mijn tickets</b> · geen open tickets op jouw naam</div>
          <Vernieuw s onClick={() => laad(true)} />
        </div>
        <Leeg icon={PartyPopper} titel="Je hebt geen open tickets. Lekker bezig!"
          uitleg="Tickets die aan jou worden toegewezen verschijnen hier vanzelf. Tijd over? Pak er een op uit de queue.">
          {/* v2.159: 'Nieuw ticket' staat al blauw in de kop */}
          <Btn s onClick={() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { tab: queue } }))}>Naar de queue</Btn></Leeg></>}
      {(alle.length > 0 || focus) && <>
      {/* Werkvoorraad: elk ticket staat in precies één bak, van links naar rechts in de volgorde waarin je ze oppakt */}
      <KpiStrook className="mt-strook" label="Mijn werkvoorraad" items={strook} rechts={<>
        <span className="mt-telling" title={`${alle.length} open op jouw naam · ${klanten.length} klant(en)`}>{alle.length} open{laat ? <> · <b className="rood">{laat} te laat</b></> : ''} · {klanten.length} {klanten.length === 1 ? 'klant' : 'klanten'}</span>
        <Vernieuw s label="" title="Vernieuwen" onClick={() => laad(true)} />
      </>} />
      {/* Filteren en sorteren: één regel die bovenaan blijft staan bij scrollen */}
      <Filterbalk className="mt-filters mt-werkbalk" label="Mijn tickets filteren en sorteren">
        <SearchBox value={zq} onChange={setZq} placeholder="Zoek nummer, onderwerp, klant..." />
        {keuze(klant, setKlant, 'Klant', klanten, `Klant (${klanten.length})`)}
        {keuze(prio, setPrio, 'Prioriteit', prios, 'Prioriteit')}
        {soorten.length > 1 && keuze(soort, setSoort, 'Soort', soorten, 'Soort')}
        {keuze(status, setStatus, 'Status', statussen, 'Status')}
        {itglue && <WbSchakel on={kennis} onChange={setKennis} icon={Lightbulb} title="Alleen tickets met een eerdere oplossing in IT Glue">Met oplossing ({met})</WbSchakel>}
        <SorteerKeuze value={sortering} onChange={(v) => { setSortering(v); setOmgekeerd(false); }} omgekeerd={omgekeerd} onOmkeren={setOmgekeerd} />
        <select className={'mt-f wb-keuze mt-groepkeuze' + (groep ? ' on' : '')} value={groep} onChange={(e) => setGroep(e.target.value)} aria-label="Groeperen">{MT_GROEP.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </Filterbalk></>}
      {(filters || sel.length > 0) && (
        <div className="mt-selectie">
          {filters && <span className="mt-filter">{lijst.length} van {alle.length} tickets
            {bak && <> · <b>{bakNaam(bak)}</b></>}{klant && <> · <b>{klant}</b></>}{prio && <> · <b>{prio}</b></>}{soort && <> · <b>{soort}</b></>}{status && <> · <b>{status}</b></>}{kennis && <> · <b>met oplossing</b></>}
            {' '}<button className="linkknop" onClick={wis}>filters wissen</button></span>}
        </div>)}
      {sel.length > 0 && (
        <div className="mt-selectie bulkbalk">
          <b>{sel.length} geselecteerd</b>
          <Btn s v="p" icon={CheckCircle2} onClick={async () => { if (await afrondenTickets(alle.filter((t) => sel.includes(t.id)))) gewijzigd(); }}>Afronden</Btn>
          <Btn s icon={GitMerge} onClick={async () => {
            const gekozen = alle.filter((t) => sel.includes(t.id));
            if (await (gekozen.length === 1 ? samenvoegen(gekozen[0]) : samenvoegen(null, gekozen))) gewijzigd();
          }} title="Dubbel ticket? Voeg het samen met het andere ticket: alles gaat naar het ticket dat blijft, het dubbele wordt afgesloten met een verwijzing.">{sel.length === 1 ? 'Dubbel ticket samenvoegen' : 'Samenvoegen (dubbel)'}</Btn>
          <Btn s icon={Puzzle} onClick={async () => { if (await problemMaken(alle.filter((t) => sel.includes(t.id)), false)) gewijzigd(); }} title="Dezelfde oorzaak: problem maken of aan een bestaand problem koppelen">Problem</Btn>
          <Btn s onClick={() => setSel([])} title="Alleen de vinkjes weghalen; er wordt niets in Autotask gewijzigd">Selectie opheffen</Btn>
        </div>)}
      {!itglue && <Msg kind="info">Koppel IT Glue (app-beheerder) om bij elk ticket te zien hoe het eerder is opgelost.</Msg>}
      {itglue && alle.some((t) => t.knowledgeLoading) && <div className="hint" style={{ margin: '0 2px 6px' }}>Oplossingen uit IT Glue worden nog geladen; klik straks op Vernieuwen.</div>}
      {lijst.length > 0 && (
        <div className="mt-tabel">
          <div className="mt-rij mt-kop">
            <span className="vk"><AllesVink ids={lijst.map((t) => t.id)} value={sel} onChange={setSel} label="" /></span>
            {MT_KOLOMMEN.map(([l, k, c]) => (
              <button key={k} type="button" className={`${c}${sortering === k ? ' on' : ''}`} onClick={() => kop(k)} title={`Sorteren op ${l.toLowerCase()}`}>
                {l}{sortering === k ? (omgekeerd ? ' ↑' : ' ↓') : ''}</button>))}
            <span className="ac2" />
          </div>
          {groepen.map(([g, rijen]) => (
            <div key={g || 'alle'}>
              {groep && <div className="mt-groep">{groep === 'bak' ? bakNaam(g) : g} <small>{rijen.length}</small></div>}
              {rijen.map((t) => {
                const open = uit.includes(t.id);
                const zet = () => setUit((u) => (u.includes(t.id) ? u.filter((x) => x !== t.id) : [...u, t.id]));
                return (
                  <div key={t.id} className={`mt-item b-${t.bak}${open ? ' open' : ''}${sel.includes(t.id) ? ' gekozen' : ''}`}>
                    <div className="mt-rij" role="button" tabIndex={0} onClick={zet} onKeyDown={(e) => e.key === 'Enter' && e.target === e.currentTarget && zet()} title={open ? 'Inklappen' : 'Openklappen: beschrijving, advies en alle acties'}>
                      <span className="vk" onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.includes(t.id)} onChange={(e) => kies(t.id, e.target.checked)} /></span>
                      <span className="nr"><button type="button" className="mt-nr" {...naast('ticket', t.id)} onClick={(e) => { e.stopPropagation(); openTicket(t.id); }} title="Ticketvenster openen">{t.number}</button></span>
                      <span className="ond">
                        <span className="mt-titel" title={t.title}>{t.title}</span>
                        <span className="mt-ik">
                          {(t.knowledge || []).length > 0 && <span title="Eerder opgelost (IT Glue)"><Lightbulb size={12} /></span>}
                          {t.checklist && <span title="Afvinklijst"><ListChecks size={12} /></span>}
                          {(t.kind === 'problem' || t.problemId) && <span title="Problem"><Puzzle size={12} /></span>}
                          {t.license && <span title="Licentieaanvraag"><KeyRound size={12} /></span>}
                          <LopendChips t={t} mini />
                          {t.waiting && <span className="mt-mini">wacht: {t.waiting}</span>}
                          {t.longRunning && <span className="mt-mini">langlopend</span>}
                          {t.meewerken && <span className="mt-mini">meewerken</span>}
                        </span>
                      </span>
                      <span className="kl"><b>{t.company}</b>{t.contact && <small>{t.contact}</small>}</span>
                      <span className="st"><StatusChip t={t} kort /></span>
                      <span className="pr">{t.priority && <Chip k={prioK(t.priority) || 'mu'}>{t.priority}</Chip>}</span>
                      <span className={'dl' + (t.overdue ? ' laat' : t.bak === 'vandaag' ? ' bijna' : '')}>{t.dueAt ? relatief(t.dueAt, nu, true) : '—'}</span>
                      <span className="ac">{relatief(t.lastActivity || t.createdAt, nu) || '—'}</span>
                      <span className="lf">{t.age != null ? `${t.age} d` : '—'}</span>
                      <span className="ac2"><button type="button" className="mt-klap" onClick={(e) => { e.stopPropagation(); zet(); }} title={open ? 'Inklappen' : 'Openklappen'} aria-expanded={open}><ChevronDown size={16} className="mt-pijl" /></button></span>
                    </div>
                    {open && <div className="mt-uit"><TicketKaart t={t} itglue={itglue} ai={ai} onGewijzigd={gewijzigd} /><button type="button" className="mt-dicht" onClick={zet}><ChevronDown size={14} /> Inklappen</button></div>}
                  </div>);
              })}
            </div>))}
        </div>)}
      {!lijst.length && alle.length > 0 && <div className="mt-leeg">{'Geen tickets met deze filters.'}{filters && <> <button className="linkknop" onClick={wis}>Filters wissen</button></>}</div>}
      <TicketZoekAlles q={zq} bekend={alle.map((t) => t.id)} />
    </>);
}

// ---------------------------------------------------------------- Eerste lijn
function EersteLijn({ admin, itglue, ai, naarInstellingen }) {
  const [d, setD] = useState(null);
  const timer = useRef(null);
  const laad = (fresh) => {
    clearTimeout(timer.current);
    api('sd.eerstelijn', { fresh: !!fresh }, { quiet: true }).then((x) => {
      setD(x);
      if (x.triageBusy) timer.current = setTimeout(() => laad(false), 4000);   // AI-beoordeling loopt nog: zo opnieuw kijken
    }).catch((e) => setD({ tickets: [], error: e.message }));
  };
  useEffect(() => { laad(false); return () => clearTimeout(timer.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Tickets van de tweede lijn nalopen..." />;
  if (d.needSetup) return <Msg kind="info">Stel eerst in wie bij de tweede lijn hoort. {admin ? 'Dat doet de directie bij Instellingen > IT Glue, AI en tweede lijn.' : 'Dat doet de directie bij Instellingen.'}</Msg>;
  return (
    <>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.triageError && <Msg kind="warn">AI-beoordeling niet gelukt: {d.triageError}</Msg>}
      <div className="headrow" style={{ marginBottom: 10 }}>
        <div className="hint" style={{ margin: 0 }}>{d.tickets.length} van {d.checked} open tickets bij de tweede lijn (of zonder behandelaar) kan de eerste lijn waarschijnlijk zelf oppakken
          {d.ai ? ' (beoordeeld door AI en IT Glue).' : ' (op basis van IT Glue).'} Klik op "Hoe los ik dit op?" voor een stappenplan in gewone taal.
          {d.triageBusy && <b> De AI is de tickets nog aan het beoordelen...</b>}
          {!d.ai && admin && <> AI-advies zet je aan bij Instellingen.</>}</div>
        <Vernieuw s onClick={() => laad(true)} />
      </div>
      <div style={{ display: 'grid', gap: 10 }}>{d.tickets.map((t) => <TicketKaart key={t.id} t={t} itglue={itglue} ai={ai} eersteLijn onGewijzigd={() => laad(true)} />)}</div>
      {!d.tickets.length && !d.triageBusy && <Msg kind="ok">Geen tickets gevonden die de eerste lijn zelf kan oppakken.</Msg>}
    </>);
}

// ---------------------------------------------------------------- Instellingen (alleen app-beheerder)
export function Instellingen({ o, onKlaar }) {
  const [sleutel, setSleutel] = useState('');
  const [ig, setIg] = useState(null);
  const [res, setRes] = useState(null);
  const [tweede, setTweede] = useState((o.secondLine || []).map(String));
  useEffect(() => {
    api('ig.status', {}, { quiet: true }).then(setIg).catch(() => setIg({}));
    api('sd.resources', {}, { quiet: true }).then((r) => setRes(r.resources)).catch(() => setRes([]));
  }, []);
  const koppel = async () => { if (await act('ig.keys.set', { key: sleutel.trim() }, { msg: 'IT Glue-sleutel controleren...' })) { setSleutel(''); onKlaar(); api('ig.status', {}, { quiet: true }).then(setIg); } };
  const ontkoppel = async () => { if (await ask('IT Glue ontkoppelen? Niemand ziet dan nog oplossingen uit IT Glue.', 'Ontkoppelen', true) && await act('ig.keys.delete', {})) { onKlaar(); api('ig.status', {}, { quiet: true }).then(setIg); } };
  const bewaar = async () => { if (await act('sd.tweedelijn.set', { ids: tweede.map(Number) }, { msg: 'Opslaan...' })) onKlaar(); };
  return (
    <div className="sd-twee">
      <Card title="IT Glue-koppeling" icon={KeyRound}>
        {!ig ? <Loading /> : ig.configured ? (
          <>
            <Msg kind="ok">IT Glue is gekoppeld (EU).{ig.docs ? ` ${ig.docs} kennisdocumenten geladen${ig.at ? ` om ${ig.at}` : ''}` : ''}{ig.loading ? ' · bezig met (opnieuw) laden...' : '.'}
              {(ig.types || []).length > 0 && <div className="hint" style={{ margin: '4px 0 0' }}>{ig.types.map((x) => `${x.name}: ${x.count}`).join(' · ')}</div>}</Msg>
            <div className="btns"><Btn s v="dl" onClick={ontkoppel}>Ontkoppelen</Btn></div>
            <label className="f">Andere sleutel</label>
          </>) : <Msg kind="info">Nog niet gekoppeld. Alleen jij (app-beheerder) kunt dit instellen; collega's gebruiken de koppeling daarna automatisch.</Msg>}
        <input type="password" value={sleutel} onChange={(e) => setSleutel(e.target.value)} placeholder="IT Glue API-sleutel (ITG.…)" autoComplete="off" />
        <div className="foot"><Btn v="p" icon={KeyRound} disabled={!sleutel.trim()} onClick={koppel}>Koppelen</Btn></div>
        <div className="hint">
          <b>Zo maak je de sleutel:</b> IT Glue (eu.itglue.com) &gt; <b>Account</b> &gt; <b>Settings</b> &gt; <b>API Keys</b> &gt; <b>Custom API Keys</b> &gt; <b>+ Generate API Key</b>.
          Geef hem een naam (bijv. "M365 beheer"), laat <i>Allow Access to Passwords</i> <b>uit</b>, en kopieer de sleutel direct (je ziet hem maar één keer). Plak hem hierboven.
          De app leest alle Documents en de flexibele assets van het soort werkinstructie, procedure, kennisbank of how-to, en maakt bij het eerste vastleggen het type
          "Werkinstructie (M365 beheer)" aan.
        </div>
      </Card>
      <AiInstelling />
      <Card title="Tweede lijn" icon={Users}>
        <div className="hint" style={{ marginTop: 0 }}>Wie hoort bij de tweede lijn? Tickets op hun naam (en tickets zonder behandelaar) waarvoor IT Glue een oplossing heeft,
          verschijnen bij <b>Eerste lijn</b> als suggestie om over te nemen.</div>
        {!res ? <Loading /> : <CheckList items={res.map((r) => ({ v: String(r.id), l: r.name, s: r.email }))} value={tweede} onChange={setTweede} placeholder="Zoek medewerker..." />}
        <div className="foot"><Btn v="p" icon={Save} onClick={bewaar}>Opslaan</Btn></div>
      </Card>
    </div>);
}

function AiInstelling() {
  const [s, setS] = useState(null);
  const [sleutel, setSleutel] = useState('');
  const laad = (fresh) => api('adv.status', { fresh: !!fresh }, { quiet: true }).then(setS).catch(() => setS({}));
  useEffect(() => { laad(true); }, []);   // bij openen altijd opnieuw testen (net tegoed gekocht of nieuwe sleutel)
  const koppel = async () => { if (await act('adv.keys.set', { key: sleutel.trim() }, { msg: 'Sleutel controleren bij Anthropic...' })) { setSleutel(''); laad(); } };
  const ontkoppel = async () => { if (await ask('AI-advies uitzetten voor iedereen?', 'Uitzetten', true) && await act('adv.keys.delete', {})) laad(); };
  return (
    <Card title="AI-advies (Claude)" icon={Sparkles}>
      {!s ? <Loading /> : s.configured ? (
        <>{s.available ? <Msg kind="ok">AI-advies werkt ({s.model}). Per ticket een stappenplan in gewone taal en de beoordeling bij Eerste lijn.</Msg>
          : <Msg kind="warn">AI-advies is ingesteld maar werkt nu niet, en is daarom voor iedereen verborgen. {s.problem}</Msg>}
          <div className="btns">{!s.available && <Btn s v="p" onClick={() => { setS(null); laad(true); }}>Opnieuw controleren</Btn>}<Btn s v="dl" onClick={ontkoppel}>Uitzetten</Btn></div><label className="f">Andere sleutel</label></>)
        : <Msg kind="info">Staat uit. Zonder AI-advies zien collega's alleen de oplossingen uit IT Glue; AI-knoppen zijn dan verborgen.</Msg>}
      <input type="password" value={sleutel} onChange={(e) => setSleutel(e.target.value)} placeholder="Anthropic API-sleutel (sk-ant-…)" autoComplete="off" />
      <div className="foot"><Btn v="p" icon={KeyRound} disabled={!sleutel.trim()} onClick={koppel}>Koppelen</Btn></div>
      <div className="hint">
        <b>Zo maak je de sleutel:</b> ga naar <b>platform.claude.com</b> en log in met het Justdata-account (of maak een organisatie "Justdata" aan) &gt; <b>Settings</b> &gt; <b>Billing</b>: voeg een betaalmethode toe
        en zet een maandlimiet (bijv. € 25) &gt; <b>API Keys</b> &gt; <b>Create Key</b>, naam "M365 beheer", en kopieer de sleutel direct. Plak hem hierboven.
        Wat er naar Anthropic gaat: onderwerp en beschrijving van het ticket, zonder e-mailadressen en telefoonnummers. Kosten: ongeveer 1 tot 2 cent per advies.
      </div>
    </Card>);
}

export const ServicedeskIcon = Headset;
