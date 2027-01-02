// Ticketvenster: één ticket groot en overzichtelijk. Links het ticket zelf (onderwerp, beschrijving, tijdlijn met notities en tijd,
// alles te corrigeren), rechts de gegevens (klant, contactpersoon, behandelaar, status ...) en alle acties per onderwerp met uitleg.
// Openen: openTicket(id) uit store.jsx (tickets aanklikken, na een nieuw ticket, vanuit meldingen).
// Elke actie komt via de backend (h_ticketlog) als tekst + tijd in het ticket: één tijdregel per werksessie, per kwartier.
import { functiesVoorAi } from './functies.js';
import { useEffect, useRef, useState } from 'react';
import { CloudUpload, SquareTerminal, ChevronDown, ChevronUp, Link2, BookOpen, CalendarPlus, CheckCircle2, Clock, Contact as ContactIcoon, ExternalLink, Hourglass, KeyRound, Lightbulb, ListChecks, ListTodo, ClipboardList, Laptop, Mail, Megaphone, MonitorDown, MonitorPlay, PackagePlus, Pencil, RefreshCw, Save, Search, Server, Settings, StickyNote, Trash2, UserMinus, UserPlus, X, Copy, Cloud, User, ShieldAlert, Monitor, Phone, Smartphone, GitMerge, Puzzle, Receipt, Users, AlertTriangle, RotateCcw } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Msg, ask, openModal, toast, vraagTekst } from './overlays.jsx';
import { metOverdracht } from './Overdracht.jsx';
import { afwijkingMelden } from './AfwijkingMelden.jsx';
import { Btn, Card, Chip, Loading, Leeg, MeerMenu } from './ui.jsx';
import { Advies, Notitie, TijdBoeken, Vastleggen, afrondenTickets } from './Servicedesk.jsx';
import { InUitHint, aanvraagInUit, afvinklijst } from './Afvinklijst.jsx';
import { ContactSnel, MailNaar, contactBewerken, contactInfo, useTicketContact } from './Contact.jsx';
import { WachtKnop } from './Wachten.jsx';
import { collegaInschakelen } from './Collega.jsx';
import { nieuweTodo } from './Todo.jsx';
import { licentieAanvragen, telefonieAanvragen } from './Licenties.jsx';
import VrijeLicenties from './VrijeLicenties.jsx';
import { abonnementWijzigen } from './Abonnementen.jsx';
import { zelfOpzeggen } from './Pax8Opzeggen.jsx';
import { ophogen } from './Pax8Ophogen.jsx';
import { nieuweGebruiker, omgevingenVergeten, uitDienst, useOmgevingen } from './TicketActies.jsx';
import { componentUitvoeren } from './DattoJobs.jsx';
import { productenOpTicket } from './Voorraad.jsx';
import { AfnameKaart, AfnameStrip, offerteAanvragen } from './Offertes.jsx';
import { LopendChips } from './Lopend.jsx';
import { serviceCall } from './Planning.jsx';
import { consoleTicket, meekijkenTicket } from './Rmm.jsx';
import { ProblemChip, ProblemKaart, problemMaken, samenvoegen } from './Problem.jsx';
import { useConsole } from './consoleKnop.js';
import { vpnMailen } from './VpnMail.jsx';
import { langlopendZetten } from './ServicedeskL.jsx';
import { doorgeven, naast, openBedrijf, openTicket } from './store.jsx';
import { naarDatto, naarEdr, naarM365, useM365 } from './koppelingen.js';
import { zetActiefTicket } from './ActiefTicket.jsx';
import { Invoer, OpenPunten } from './TicketInvoer.jsx';
import { NiveauKeuze } from './Niveau.jsx';
import { TweedeBehandelaars } from './Tweede.jsx';
import { TijdKlok, klokGeboekt, klokMinuten } from './Klok.jsx';
import { SnelActies } from './SnelActies.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';
import { TelProcKaart } from './TelProc.jsx';
import { TijdErbij, boekErbij, standaardTijd } from './TijdErbij.jsx';
import { usePrefs, zetPrefs } from './Layout.jsx';
import { metOrganisatie } from './OrgKiezen.jsx';
import { ApparaatVeld, Geschiedenis, KlantWaarschuwing, useTicketExtra } from './TicketExtra.jsx';

// Tijd boeken op een ticket (knop, timer of balk bovenin); minuten = vooraf ingevuld (timer)
export async function boekTicketTijd(t, sessie, minuten = null, klaar = null, vanTimer = false) {
  const r = await openModal((close) => <TijdBoeken t={t} ai close={close} sessie={sessie} minuten={minuten} />, { wide: true });
  if (!r) return false;
  if (r.skip) {   // niets boeken (mededeling): timer weg, concept vervalt
    if (!await act('tl.klok', { soort: 'ticket', id: t.id, actie: 'reset' }, { nobusy: true })) return false;
    toast(`${t.number}: niets geboekt, timer weg.`, 'g'); klokGeboekt('ticket', t.id); if (klaar) klaar(); return true;
  }
  // vanuit de timer: de backend zet de timer altijd terug, ook bij boeken op een andere datum via Wanneer (audit B4)
  const x = await act('sd.tijd', { id: t.id, ...r, klok: vanTimer || !!minuten }, { msg: 'Tijd boeken in Autotask...' });
  if (!x) return false;
  toast(`${t.number}: ${x.done.join(', ')}.`, 'g');
  klokGeboekt('ticket', t.id);
  if (klaar) klaar();
  return true;
}

const openUrl = (url) => url && act('open.url', { url }, { nobusy: true });
const SOORTEN = [['incident', 'Incident'], ['service', 'Service Request'], ['change', 'Wijziging']];
const kort = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)} ${s.slice(11, 16)}` : '');   // 'JJJJ-MM-DD UU:MM' -> 'DD-MM UU:MM'
const WACHT = { leverancier: 'wacht op leverancier', derde: 'wacht op derde partij', collega: 'wacht op collega' };

export default function TicketVenster({ id, vers, onClose, onMin, onInfo }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [gen, setGen] = useState(0);
  const omg = useOmgevingen();
  const extra = useTicketExtra(d?.ticket || {}, gen);   // waarschuwing van de klant en het gekoppelde apparaat
  const laad = () => lees('sd.ticket.detail', { id }, (r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { if (!vers) api('tl.open', { id }, { quiet: true }).catch(() => {}); laad(); }, [gen]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const x = setInterval(() => api('tl.stand', { id }, { quiet: true }).then((r) => setD((o) => (o ? { ...o, session: r.session } : o))).catch(() => {}), 20000); return () => clearInterval(x); }, [id]);
  const ververs = () => setGen((g) => g + 1);
  const klaar = (ok) => { if (ok !== false) setTimeout(ververs, 400); };
  useEffect(() => {   // contactpersoon gewijzigd vanuit een venster dat mailt
    const op = (e) => { if (String(e.detail?.id) === String(id)) setTimeout(ververs, 400); };
    window.addEventListener('jd-ticket-vers', op);
    return () => window.removeEventListener('jd-ticket-vers', op);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // 'Boeken' bij de timer bovenin
    const op = (e) => { if (e.detail?.key === String(id) && d?.ticket) boekTicketTijd(d.ticket, d.session, klokMinuten('ticket', id), ververs, true); };
    window.addEventListener('jd-klok-boek', op);
    return () => window.removeEventListener('jd-klok-boek', op);
  }); // eslint-disable-line react-hooks/exhaustive-deps
  // naam doorgeven aan het venster en de timer (elk venster opnieuw, ook na sluiten en weer openen)
  useEffect(() => { if (onInfo && d?.ticket) onInfo({ number: d.ticket.number, title: d.ticket.title }); }, [d?.ticket?.title]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) {
    return (
      <div className="tv"><div className="tv-balk"><span style={{ flex: 1 }} />{!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten (Esc)" aria-label="Sluiten" />}</div>
        <div className="tv-body">{fout
          ? <Leeg icon={AlertTriangle} titel="Dit ticket kon niet worden geopend" uitleg={fout}>
              {/* v2.159: het kruisje rechtsboven sluit al; 'Terug' alleen als dat kruisje er niet is */}
              <Btn s v="p" icon={RefreshCw} onClick={() => { setFout(''); laad(); }}>Opnieuw proberen</Btn>{onMin && <Btn s onClick={onClose}>Terug</Btn>}</Leeg>
          : <Loading text="Ticket openen..." />}</div></div>);
  }
  const t = d.ticket;
  if (d.readOnly) return <TicketLezen d={d} t={t} extra={extra} ververs={ververs} onClose={onClose} onMin={onMin} />;
  const tk = { ...t };   // vorm die de bestaande acties verwachten
  const wijzig = async (body, msg = 'Opslaan in Autotask...') => {
    const r = await metOverdracht('sd.ticket.wijzig', { id: t.id, ...body }, { msg });
    if (r) { if (r.changed) toast(`Bijgewerkt: ${r.what.join('; ')}.`, 'g'); ververs(); }
    return r;
  };
  const mijn = !!d.me && t.assignedId != null && String(t.assignedId) === String(d.me.id);
  const afgerond = !!(d.statuses || []).find((s) => String(s.value) === String(t.statusId))?.done;
  const heropenen = async () => {
    const r = await vraagTekst('Waarom moet dit ticket weer open? Dat komt als interne notitie op het ticket.', { min: 5, okText: 'Heropenen', title: `Ticket ${t.number} heropenen` });
    if (r && await act('sd.heropenen', { id: t.id, reden: r }, { msg: 'Heropenen...' })) { toast('Het ticket staat weer open.', 'g'); ververs(); }
  };
  return (
    <div className="tv">
      {/* v2.158: bovenbalk in Justdata-blauw (zoals de app): ticketnummer en klant, vernieuwen.
          v2.159: één sluitknop. In een venster (titelbalk met kruisje) geen eigen Terug/Sluiten meer; schermvullend één kruisje rechts.
          Daaronder een witte kop met de titel, de labels en de acties (één hoofdknop: Oppakken of Afronden). */}
      <div className="tv-balk">
        <div className="tv-nr">{t.number} · <button type="button" className="tv-open" {...naast('bedrijf', t.companyId)} onClick={() => openBedrijf(t.companyId)}>{t.company}</button>{t.created ? ` · aangemaakt ${t.created}` : ''}{t.due ? ` · deadline ${t.due}` : ''}</div>
        <span style={{ flex: 1 }} />
        <Btn s icon={RefreshCw} onClick={ververs} title="Vernieuwen" aria-label="Vernieuwen" />
        {!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten (Esc)" aria-label="Sluiten" />}
      </div>
      {/* v2.161: compacte vaste kop (was 224 px van de 768): titel en labels links, acties en de registratie (timer, 'wat is er gedaan?',
          niveau) rechts. Alles blijft altijd in beeld; alleen het werkvlak eronder scrolt. */}
      <div className="tv-kop">
        <div className="tv-kop-l">
          <Titel t={t} wijzig={wijzig} />
          <div className="tv-chips">
            {t.status && <Chip>{t.status}</Chip>}{t.waiting && <Chip k="o"><Hourglass size={11} /> {WACHT[t.waiting]}</Chip>}
            {t.priority && <Chip k={/high|hoog|crit/i.test(t.priority) ? 'r' : 'mu'}>{t.priority}</Chip>}{t.type && <Chip k="mu">{t.type}</Chip>}
            {t.longRunning && <Chip k="mu">langlopend</Chip>}<LicChip l={t.license} /><LopendChips t={t} />
            <Chip k="mu">{t.hours} uur geboekt</Chip><ProblemChip t={t} />
          </div>
        </div>
        <div className="tv-kop-r">
          <div className="btns">
          {/* v2.157: de hoofdknop volgt de stand van het ticket: nog niet van mij = Oppakken (in SnelActies) valt op;
              wel van mij = Meekijken (werken) en Afronden (de laatste stap stond eerst verstopt onder Acties > Status en afronden) */}
          <Btn icon={MonitorPlay} onClick={() => { zetActiefTicket({ id: t.id, number: t.number, title: t.title, company: t.company, companyId: t.companyId }); meekijkenTicket(t).then(ververs); }}
            title="Meekijken op de computer van de klant (Datto RMM web remote); de timer van dit ticket loopt mee">Meekijken</Btn>
          {afgerond && <Btn v="p" icon={RotateCcw} onClick={heropenen} title="Terug naar In Progress, met de reden als interne notitie">Heropenen</Btn>}
          {mijn && !afgerond && <Btn v="p" icon={CheckCircle2} onClick={() => window.dispatchEvent(new CustomEvent('jd-invoer', { detail: { id: t.id, modus: 'afronden' } }))}
            title="Oplossing en tijd, daarna Afgerond (Complete) of Ready to Invoice">Afronden</Btn>}
          {/* v2.158: Meewerken staat bij Gegevens (Tweede behandelaars); 'Hieraan werk ik' en Autotask onder Meer */}
          <SnelActies t={t} klaar={ververs} openen={false} mee={false} />
          <MeerMenu items={[
            { icon: Link2, label: 'Hieraan werk ik', onClick: () => zetActiefTicket({ id: t.id, number: t.number, title: t.title, company: t.company, companyId: t.companyId }), title: 'Koppel je verdere werk in de app aan dit ticket (bovenin zichtbaar, ontkoppelen met het kruisje)' },
            { icon: AlertTriangle, label: 'Afwijking melden', onClick: () => afwijkingMelden({ ticketId: t.id, number: t.number, klant: t.company }), title: 'Klopt er iets niet (uren, contract, levering, factuur)? Leg het vast met wie het oppakt' },
            { icon: ExternalLink, label: 'Openen in Autotask', hidden: !t.url, onClick: () => openUrl(t.url) },
          ]} />
          </div>
          <Registratie s={d.session} t={t} id={t.id} zet={(s) => setD((o) => ({ ...o, session: s }))} boek={(m) => boekTicketTijd(t, d.session, m, ververs)} />
        </div>
      </div>
      <div className="tv-body">
        <div className="tv-links">
          {/* v2.124.8: één regel met wat er aan het ticket hangt (contract, producten, bestelling, licentie, offerte); de kaarten zelf onder Acties.
              v2.161: daarna lopende procedures, dan direct 'Wat wil je doen?' (stond 700 px diep), de beschrijving ingeklapt tot ~4 regels,
              de acties en de rest zoals het was. Er gaat niets weg, alleen de volgorde verandert. */}
          <KlantWaarschuwing x={extra} />{/* waarschuwing van Autotask bij deze klant; alleen als die er is */}
          <AfnameStrip t={tk} gen={gen} />
          <LicentieKaart t={tk} l={t.license} omg={omg} />{/* alleen bij een actie die nu kan (bijv. gebruiker aanmaken): blijft boven */}
          <InUitHint t={tk} klaar={klaar} />
          <TelProcKaart t={tk} gen={gen} klaar={klaar} omg={omg} />{/* alleen bij een klant met een vaste procedure (Microsoft 365 + telefonie) */}
          <Invoer d={d} t={tk} klaar={klaar} />
          <Beschrijving t={t} wijzig={wijzig} />
          <Card title="Acties" icon={ListChecks} className="tv-acties-kaart"><Acties d={d} t={tk} omg={omg} klaar={klaar} onClose={onClose} /></Card>
          <AfnameKaart key={`af-${gen || 0}`} t={tk} onActie={klaar} verbergLeeg />
          <OpenPunten t={t} gen={gen} klaar={klaar} />
          <ProblemKaart t={t} klaar={klaar} />
          <HoeOplossen t={tk} />
          <Tijdlijn d={d} t={t} opnieuw={ververs} />
          <Geschiedenis t={t} gen={gen} />
        </div>
        <div className="tv-rechts">
          <Gegevens d={d} t={t} wijzig={wijzig} extra={extra} opnieuw={ververs} />{/* v2.161: scrolt los van het werkvlak; smal venster: één kolom, Gegevens bovenaan en inklapbaar */}
          <Koppelingen t={t} />
        </div>
      </div>
    </div>);
}

// Alleen lezen: wie geen Autotask-account heeft (de administratie, vanuit Facturatie) ziet wat er gedaan is, zonder knoppen die iets wijzigen
function TicketLezen({ d, t, extra, ververs, onClose, onMin }) {
  const veld = (l, w) => (w ? <div className="tv-veld"><label>{l}</label><div>{w}</div></div> : null);
  return (
    <div className="tv">
      <div className="tv-balk">
        <div className="tv-nr">{t.number} · {t.company}{t.created ? ` · aangemaakt ${t.created}` : ''}</div>
        <span style={{ flex: 1 }} />
        <Btn s icon={RefreshCw} onClick={ververs} title="Vernieuwen" aria-label="Vernieuwen" />
        {!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten (Esc)" aria-label="Sluiten" />}
      </div>
      <div className="tv-kop"><div className="tv-kop-l"><h2 style={{ margin: 0 }}>{t.title}</h2>
        <div className="tv-chips">{t.status && <Chip>{t.status}</Chip>}{t.type && <Chip k="mu">{t.type}</Chip>}<Chip k="mu">{t.hours} uur geboekt</Chip><Chip k="mu">alleen lezen</Chip></div></div></div>
      <div className="tv-body">
        <div className="tv-links"><KlantWaarschuwing x={extra} /><Beschrijving t={t} /><Tijdlijn d={d} t={t} lezen /><Geschiedenis t={t} /></div>
        <div className="tv-rechts"><Card title="Gegevens" icon={Settings}>
          {veld('Klant', t.company)}{veld('Contactpersoon', t.contact?.name)}<ApparaatVeld t={t} x={extra} lezen />{veld('Behandelaar', t.assigned || 'Nog niemand')}
          {veld('Status', t.status)}{veld('Prioriteit', t.priority)}{veld('Queue', t.queue)}{veld('Deadline', t.due)}</Card></div>
      </div>
    </div>);
}

function LicChip({ l }) {
  if (!l) return null;
  if (l.status === 'open') return <Chip k="o" title={`Aangevraagd door ${l.by}`}><KeyRound size={11} /> licentie aangevraagd, nog niet opgepakt</Chip>;
  if (l.status === 'opgepakt') return <Chip k="o" title={l.pickedAt}><KeyRound size={11} /> licentie wordt opgepakt door {l.pickedBy}</Chip>;
  return <Chip k="g" title={l.doneAt}><KeyRound size={11} /> licentie {l.qty > 0 ? 'besteld' : 'afgezegd'} door {l.doneBy}</Chip>;
}

// Lopende registratie: wat er in dit ticket wordt geboekt.
// v2.161: compact rechts in de kop (timer, korte stand, 'wat is er gedaan?' als uitklapper, niveau); de volledige tekst staat in de tooltip.
function Registratie({ s, t, id, zet, boek }) {
  const klok = <TijdKlok soort="ticket" id={id} label={`${t.number} · ${t.title}`.trim()} sessie={s} onBoek={boek} exact={!!t.monitoring} />;
  const [uit, setUit] = useState(false);
  const [keuze, setKeuze] = useState('');
  const wat = useRef(null);
  useEffect(() => {   // uitklapper sluit bij klikken ernaast
    if (!uit) return undefined;
    const op = (e) => { if (wat.current && !wat.current.contains(e.target)) setUit(false); };
    document.addEventListener('mousedown', op);
    return () => document.removeEventListener('mousedown', op);
  }, [uit]);
  const kies = async (v) => {
    const oud = keuze;
    setKeuze(v);
    const r = await act('tl.niveau', { id, niveau: v }, { nobusy: true });
    if (!r) setKeuze(oud);
    if (r) { if (r.session) zet(r.session); toast(`Deze registratie wordt geboekt als ${v === 'l1' ? 'Level 1' : 'Level 2'}.`, 'g'); }
  };
  const niveau = <NiveauKeuze value={(s && s.niveau) || keuze} onChange={kies} compact />;
  if (!s) {
    return (
      <div className="tv-reg tv-reg-kop">{klok}
        <span className="tv-reg-t" title="Start de timer als je aan dit ticket werkt. Meekijken, Datto, EDR en andere activiteiten starten hem vanzelf. Er wordt pas tijd geboekt als jij op Boeken klikt.">Pas geboekt na <b>Boeken</b></span>
        {niveau}</div>);
  }
  const volledig = s.concept
    ? `Concept · ${s.count} handeling(en) sinds ${s.start}${s.timer ? ` · timer: ${s.minutes} min (per kwartier)` : ' · nog geen tijd'} · wordt pas geboekt als je op Boeken klikt`
    : `Registratie sinds ${s.start} · ${s.count} actie(s) · ${s.minutes} min (per kwartier) ${s.error ? `· nog niet in Autotask (${s.error}); wordt opnieuw geprobeerd` : s.saved ? '· staat in Autotask' : '· wordt opgeslagen'}`;
  return (
    <div className={'tv-reg tv-reg-kop aan' + (s.error ? ' fout' : '')}>
      {klok}
      <span className="tv-reg-t" title={volledig + (s.warning ? ` · ${s.warning}` : '')}>
        {s.concept
          ? <><b>Concept</b> · {s.count} handeling(en){s.timer ? ` · ${s.minutes} min` : ''}</>
          : <><b>{s.minutes} min</b> · {s.count} actie(s) · {s.error ? 'nog niet in Autotask' : s.saved ? 'in Autotask' : 'wordt opgeslagen'}</>}
        {s.warning && <span className="tv-reg-let"> · {s.warning}</span>}
      </span>
      <span className="tv-reg-wat" ref={wat}>
        <button type="button" className="linkknop" aria-expanded={uit} onClick={() => setUit(!uit)}>wat is er gedaan?</button>
        {uit && (
          <div className="tv-reg-pop">
            <div className="tv-reg-pop-kop">{volledig}</div>
            {s.warning && <div className="tv-reg-pop-let">{s.warning}</div>}
            {s.items?.length ? <ul>{s.items.map((x, i) => <li key={i}><b>{x.at}</b> {x.text}</li>)}</ul> : <div className="hint" style={{ margin: 0 }}>Nog geen handelingen vastgelegd.</div>}
          </div>)}
      </span>
      {niveau}
    </div>);
}

function Titel({ t, wijzig }) {
  const [e, setE] = useState(null);
  if (e === null) return <h2 className="tv-titel" onClick={() => setE(t.title)} title="Klik om het onderwerp te wijzigen">{t.title} <Pencil size={14} className="tv-pen" /></h2>;
  return (
    <div className="btns" style={{ margin: '4px 0' }}>
      <input value={e} onChange={(x) => setE(x.target.value)} autoFocus style={{ flex: 1, minWidth: 300, fontSize: 16, fontWeight: 700 }}
        onKeyDown={async (x) => { if (x.key === 'Enter' && e.trim() && await wijzig({ title: e.trim() })) setE(null); if (x.key === 'Escape') setE(null); }} />
      <Btn s v="p" icon={Save} disabled={!e.trim()} onClick={async () => { if (await wijzig({ title: e.trim() })) setE(null); }}>Opslaan</Btn>
      <Btn s onClick={() => setE(null)}>Annuleren</Btn>
    </div>);
}

function Beschrijving({ t, wijzig }) {
  const [e, setE] = useState(null);
  return (
    <Card title="Beschrijving" icon={StickyNote} right={e === null && wijzig && <Btn s icon={Pencil} onClick={() => setE(t.description)}>Bewerken</Btn>}>
      {e === null ? (t.description ? <LangeTekst tekst={t.description} kort /> : <div className="tv-tekst"><span className="hint">Geen beschrijving.</span></div>) : <>
        <><textarea rows={10} value={e} onChange={(x) => setE(x.target.value)} autoFocus style={{ width: '100%' }} /><Schrijfhulp tekst={e} soort={'notitie'} titel={''} onVervang={setE} /></>
        <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" icon={Save} onClick={async () => { if (await wijzig({ description: e })) setE(null); }}>Opslaan</Btn>
          <Btn s onClick={() => setE(null)}>Annuleren</Btn></div>
      </>}
      {t.resolution && <div style={{ marginTop: 10 }}><b>Oplossing</b><LangeTekst tekst={t.resolution} /></div>}
    </Card>);
}

// Lange tekst ingekort tot ~8 regels met 'Alles tonen' (een lange mail van de klant duwde alle acties naar beneden).
// v2.161: kort = ingeklapt tot ~4 regels (de beschrijving staat nu onder 'Wat wil je doen?').
function LangeTekst({ tekst, kort = false }) {
  const [uit, setUit] = useState(false);
  const lang = kort ? (tekst.length > 320 || tekst.split('\n').length > 4) : (tekst.length > 600 || tekst.split('\n').length > 9);
  return (
    <div>
      <div className={'tv-tekst' + (lang && !uit ? (kort ? ' tv-kort tv-kort4' : ' tv-kort') : '')}>{tekst}</div>
      {lang && <button className="linkknop" style={{ marginTop: 4 }} onClick={() => setUit(!uit)}>{uit ? 'Minder tonen' : 'Alles tonen'}</button>}
    </div>);
}

function HoeOplossen({ t }) {
  const [a, setA] = useState(null);
  const hoe = async (fresh, stil) => {
    setA('laden');
    try { setA(await api('adv.ticket', { id: t.id, title: t.title, description: t.description, company: t.company, fresh: !!fresh, functions: functiesVoorAi() }, { quiet: true })); } catch (e) { if (!stil) toast(e.message, 'e'); setA(null); }
  };
  // Alleen op een klik: vanzelf openen liet de pagina verspringen terwijl je al aan het typen was (feedback servicedesk)
  return (
    <Card title="Hoe los ik dit op?" icon={Lightbulb} right={a ? <Btn s onClick={() => setA(null)}>Sluiten</Btn> : <Btn s icon={Lightbulb} onClick={() => hoe(false)}>Advies en bekende oplossingen</Btn>}>
      {!a ? <div className="hint" style={{ margin: 0 }}>Zoekt in IT Glue (oplossingen van deze klant en interne kennis) en geeft een stappenplan.</div> : <Advies a={a} t={t} opnieuw={() => hoe(true)} />}
    </Card>);
}

// ---------------------------------------------------------------- tijdlijn: notities en tijdregels, met corrigeren
function Tijdlijn({ d, t, opnieuw, lezen = false }) {
  const [filter, setFilter] = useState('alles');
  const items = [
    ...d.notes.map((n) => ({ ...n, soort: 'notitie' })),
    ...d.times.map((x) => ({ ...x, soort: 'tijd', at: x.start })),
  ].sort((a, b) => String(b.sort).localeCompare(String(a.sort)));
  const zicht = items.filter((x) => filter === 'alles' || x.soort === filter);
  const bewerkNotitie = async (n) => {
    const r = await openModal((close) => <NotitieBewerken n={n} close={close} />, { wide: true });
    if (r && await act('sd.notitie.wijzig', { ticketId: t.id, noteId: n.id, ...r }, { msg: 'Notitie bijwerken...' })) { toast('Notitie bijgewerkt.', 'g'); opnieuw(); }
  };
  const weg = async (n) => {
    if (!await ask(`Notitie '${n.title}' verwijderen?`, 'Verwijderen', true)) return;
    const r = await act('sd.notitie.weg', { ticketId: t.id, noteId: n.id }, { msg: 'Notitie verwijderen...' });
    if (r) { toast(r.deleted ? 'Notitie verwijderd.' : 'Notitie verwijderd (leeggemaakt en verborgen; Autotask staat echt verwijderen niet toe).', 'g'); opnieuw(); }
  };
  const bewerkTijd = async (x) => {
    const r = await openModal((close) => <TijdBewerken x={x} close={close} />, { wide: true });
    if (r && await act('sd.tijd.wijzig', { ticketId: t.id, timeId: x.id, ...r }, { msg: 'Tijdregel bijwerken...' })) { toast('Tijdregel bijgewerkt.', 'g'); opnieuw(); }
  };
  const wegTijd = async (x) => {
    if (!await ask(`Tijdregel van ${x.start} (${x.minutes} min, ${x.by}) verwijderen?`, 'Verwijderen', true)) return;
    if (await act('sd.tijd.weg', { ticketId: t.id, timeId: x.id }, { msg: 'Tijdregel verwijderen...' })) { toast('Tijdregel verwijderd.', 'g'); opnieuw(); }
  };
  return (
    <Card title={`Tijdlijn (${d.notes.length} notities, ${d.times.length} tijdregels)`} icon={ListChecks}
      right={<div className="tv-filter">{[['alles', 'Alles'], ['notitie', 'Notities'], ['tijd', 'Tijd']].map(([k, l]) => <button key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}</div>}>
      {!zicht.length && <div className="hint">{filter === 'alles' ? 'Nog geen notities of tijd op dit ticket. Werk je eraan, dan legt de app de tijd vanzelf vast.' : <>Niets in deze selectie. <button type="button" className="linkknop" onClick={() => setFilter('alles')}>Alles tonen</button></>}</div>}
      {zicht.map((x) => (
        <div key={`${x.soort}${x.id}`} className={'tv-item ' + x.soort + (x.customer ? ' klant' : '')}>
          <div className="tv-item-kop">
            {x.soort === 'tijd' ? <Clock size={14} /> : x.customer ? <Mail size={14} /> : <StickyNote size={14} />}
            <b>{x.soort === 'tijd' ? `${x.minutes} min${x.end ? ` (${x.start.slice(11)}-${x.end})` : ''}` : x.title || 'Notitie'}</b>
            <span className="hint" style={{ margin: 0 }}>{x.internal && <span className="tv-chip-intern" title="Internal Only: de klant ziet deze notitie niet">intern</span>}{x.by}{x.customer ? ' (klant)' : ''} · {x.soort === 'tijd' ? x.start.slice(0, 10) : x.at}</span>
            {x.approved && <Chip k="mu">goedgekeurd</Chip>}
            <span style={{ marginLeft: 'auto', display: 'flex', gap: 4 }}>
              {x.soort === 'notitie' && <Btn s icon={Copy} onClick={() => navigator.clipboard.writeText(x.text || '').then(() => toast('Gekopieerd: plak het in je bericht aan de klant.', 'g'))} title="Tekst kopiëren (bijv. inloggegevens naar de klant)">{/^Inloggegevens/.test(x.title || '') ? 'Kopiëren' : null}</Btn>}
              {x.soort === 'notitie' && !x.customer && !lezen && <><Btn s icon={Pencil} onClick={() => bewerkNotitie(x)} title="Bewerken" /><Btn s icon={Trash2} onClick={() => weg(x)} title="Verwijderen" /></>}
              {x.soort === 'tijd' && x.canEdit && !lezen && <><Btn s icon={Pencil} onClick={() => bewerkTijd(x)} title="Tijd of omschrijving corrigeren" /><Btn s icon={Trash2} onClick={() => wegTijd(x)} title="Verwijderen" /></>}
            </span>
          </div>
          {x.text && <Uitklap tekst={x.text} />}
        </div>))}
    </Card>);
}

function Uitklap({ tekst }) {
  const [uit, setUit] = useState(false);
  const lang = tekst.length > 420 || tekst.split('\n').length > 7;
  return <div className="tv-tekst klein">{uit || !lang ? tekst : `${tekst.split('\n').slice(0, 7).join('\n').slice(0, 420)}…`}
    {lang && (uit   // 'minder' op een eigen regel onder de tekst; 'meer' blijft achter de ingekorte tekst
      ? <div><button className="linkknop" onClick={() => setUit(false)}>minder</button></div>
      : <button className="linkknop" onClick={() => setUit(true)}> meer</button>)}</div>;
}

function NotitieBewerken({ n, close }) {
  const [v, setV] = useState({ title: n.title, text: n.text });
  return (
    <>
      <h3>Notitie bewerken</h3>
      <label className="f">Titel</label><input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} style={{ width: '100%' }} />
      <label className="f">Notitie</label><><textarea rows={10} value={v.text} onChange={(e) => setV({ ...v, text: e.target.value })} style={{ width: '100%' }} autoFocus /><Schrijfhulp tekst={v.text} soort={'notitie'} titel={''} onVervang={(w) => setV({ ...v, text: w })} /></>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={!v.text.trim()} onClick={() => close(v)}>Opslaan</button></div>
    </>);
}

function TijdBewerken({ x, close }) {
  const [v, setV] = useState({ minutes: x.minutes, text: x.text, start: x.startIso });
  return (
    <>
      <h3>Tijdregel corrigeren</h3>
      <div className="hint" style={{ marginTop: 0 }}>{x.by} · {x.start}</div>
      <div className="row" style={{ gap: 10 }}>
        <div><label className="f">Begin</label><input type="datetime-local" value={v.start} onChange={(e) => setV({ ...v, start: e.target.value })} /></div>
        <div><label className="f">Minuten</label><input type="number" min={1} max={1440} value={v.minutes} onChange={(e) => setV({ ...v, minutes: +e.target.value })} style={{ width: 100 }} /></div>
      </div>
      <label className="f">Wat is er gedaan?</label><><textarea rows={8} value={v.text} onChange={(e) => setV({ ...v, text: e.target.value })} style={{ width: '100%' }} /><Schrijfhulp tekst={v.text} soort={'tijd'} titel={''} onVervang={(w) => setV({ ...v, text: w })} /></>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={!v.minutes || v.text.trim().length < 3} onClick={() => close(v)}>Opslaan</button></div>
    </>);
}

// ---------------------------------------------------------------- gegevens (rechts boven)
function Gegevens({ d, t, wijzig, extra, opnieuw }) {
  const [contacten, setContacten] = useState(null);
  const [klantZoek, setKlantZoek] = useState(false);
  // v2.161: in een smal venster (laptop, half scherm) staat Gegevens bovenaan en begint ingeklapt; de knop is alleen daar zichtbaar
  const [dicht, setDicht] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.('(max-width: 900px)').matches);
  useEffect(() => {
    if (t.companyId == null) return;
    api('at.contacten', { companyId: t.companyId, companyName: t.company }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([]));
  }, [t.companyId, t.company]);
  const nieuwContact = async () => {
    const c = await openModal((close) => <><h3>Nieuwe contactpersoon</h3><ContactSnel bedrijf={{ id: t.companyId, name: t.company }} onKlaar={close} onAnnuleer={() => close(null)} /></>);
    if (c) await wijzig({ contactId: c.id });
  };
  // v2.159 (audit T1): een afgeronde status (Complete, Ready to Invoice) gaat via de afrondstap (oplossing, tijd, wijziging)
  const kies = (veld, opties, w) => {
    const o = opties.find((x) => String(x.value) === String(w));
    if (veld === 'status' && o?.done) { window.dispatchEvent(new CustomEvent('jd-invoer', { detail: { id: t.id, modus: 'afronden' } })); return; }
    wijzig({ [veld]: w === '' ? null : +w });
  };
  const sel = (label, waarde, opties, veld, leeg) => (
    <div className="tv-veld"><label>{label}</label>
      <select value={waarde ?? ''} onChange={(e) => kies(veld, opties, e.target.value)}>
        {leeg && <option value="">{leeg}</option>}
        {opties.map((o) => <option key={o.value} value={o.value}>{o.label}{o.done && String(o.value) !== String(waarde) ? ' (via afronden)' : ''}</option>)}
      </select></div>);
  return (
    <Card title="Gegevens" icon={Settings} className={'tv-geg' + (dicht ? ' dicht' : '')}
      right={<button type="button" className="linkknop tv-geg-knop" aria-expanded={!dicht} onClick={() => setDicht(!dicht)}>
        {dicht ? <>{t.status || 'Status'} · {t.assigned || 'nog niemand'} <ChevronDown size={13} /></> : <>Inklappen <ChevronUp size={13} /></>}</button>}>
      <div className="tv-geg-in">
      <div className="tv-veld"><label>Klant</label>
        <div className="btns" style={{ margin: 0 }}><button type="button" className="tv-open" style={{ flex: 1 }} {...naast('bedrijf', t.companyId)} onClick={() => openBedrijf(t.companyId)} title="Bedrijf openen: gegevens, contactpersonen, contracten">{t.company}</button><Btn s onClick={() => setKlantZoek(true)} title="Het ticket staat bij de verkeerde klant">Wijzigen</Btn></div></div>
      {klantZoek && <KlantWijzigen t={t} wijzig={wijzig} sluit={() => setKlantZoek(false)} />}
      <div className="tv-veld"><label>Contactpersoon</label>
        <div className="btns" style={{ margin: 0 }}>
          <select value={t.contactId ?? ''} onChange={(e) => wijzig({ contactId: e.target.value ? +e.target.value : null })} style={{ flex: 1, minWidth: 0 }}>
            <option value="">Geen contactpersoon</option>
            {t.contactId && !(contacten || []).some((c) => c.id === t.contactId) && <option value={t.contactId}>{t.contact?.name || 'Huidige'}</option>}
            {(contacten || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
          </select>
          <Btn s icon={UserPlus} onClick={nieuwContact} title="Nieuwe contactpersoon aanmaken" />
          {t.contactId && <Btn s icon={ContactIcoon} onClick={() => contactInfo(t)} title="Telefoon, mobiel, e-mail en adres" />}
          {t.contactId && <Btn s icon={Pencil} onClick={async () => { if (await contactBewerken(t.companyId, t.contactId)) { setContacten(null); api('at.contacten', { companyId: t.companyId, companyName: t.company, fresh: true }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => {}); wijzig({}, 'Bijwerken...'); } }} title="Gegevens van deze contactpersoon aanpassen (naam, telefoon, e-mail)" />}
        </div>
        {t.contact && (
          <div className="tv-contact">
            {t.contact.mobile && <a href={`tel:${t.contact.mobile.replace(/[^0-9+]/g, '')}`} title="Bellen (mobiel)"><Smartphone size={13} /> {t.contact.mobile}</a>}
            {t.contact.phone && <a href={`tel:${t.contact.phone.replace(/[^0-9+]/g, '')}`} title="Bellen"><Phone size={13} /> {t.contact.phone}</a>}
            {t.contact.email && <a href="#" onClick={(e) => { e.preventDefault(); navigator.clipboard.writeText(t.contact.email).then(() => toast('E-mailadres gekopieerd.', 'g')); }} title="E-mailadres kopiëren"><Mail size={13} /> {t.contact.email}</a>}
            {!t.contact.mobile && !t.contact.phone && !t.contact.email && <span className="hint" style={{ margin: 0 }}>Geen telefoon of e-mail bekend.</span>}
            <button className="linkknop" onClick={() => contactInfo(t)}>adres en meer</button>
          </div>)}</div>
      <ApparaatVeld t={t} x={extra} opnieuw={opnieuw} />
      <div className="tv-veld"><label>Behandelaar</label>
        {(() => {
          // gedeelde resource (bijv. Servicedesk) staat er per rol (collega) in; API-gebruikers en inactieve accounts niet
          const huidig = d.resources.find((r) => r.id === t.assignedId && (!r.shared || r.roleId === t.assignedRoleId)) || d.resources.find((r) => r.id === t.assignedId);
          return (
            <select value={huidig?.key ?? (t.assignedId ? `x${t.assignedId}` : '')} onChange={(e) => { const m = d.resources.find((r) => r.key === e.target.value); if (m) wijzig({ assignedId: m.id, roleId: m.roleId }, 'Ticket toewijzen...'); }}>
              {!t.assignedId && <option value="">Nog niemand</option>}
              {t.assignedId && !huidig && <option value={`x${t.assignedId}`}>{t.assigned}</option>}
              {d.resources.map((r) => <option key={r.key} value={r.key}>{r.name}{r.id === d.me.id && !r.shared ? ' (ik)' : ''}</option>)}
            </select>);
        })()}
        {t.assignedId !== d.me.id && <button className="linkknop" onClick={() => {
          // v2.159 (audit T6): hetzelfde als Oppakken in de queue: op jouw naam én In Progress (anders bleef het 'te verdelen').
          // Een wachtend ticket blijft wachten (de SLA staat dan stil); alleen de behandelaar wisselt.
          const bezig = (d.statuses || []).find((s) => /in progress|in behandeling|bezig/i.test(s.label));
          wijzig({ assignedId: d.me.id, ...(bezig && !t.waiting && String(bezig.value) !== String(t.statusId) ? { status: bezig.value } : {}) }, 'Oppakken...');
        }}>Zelf oppakken</button>}</div>
      <TweedeBehandelaars ticketId={t.id} assignedId={t.assignedId} resources={d.resources} me={d.me.id} />
      {sel('Status', t.statusId, d.statuses, 'status')}
      {sel('Prioriteit', t.priorityId, d.priorities, 'priority')}
      <div className="tv-veld"><label>Soort</label>
        <select value={t.kind && t.kind !== 'problem' ? t.kind : ''} onChange={(e) => wijzig({ soort: e.target.value })}>
          {(!t.kind || t.kind === 'problem') && <option value="" disabled>{t.type || 'Soort'}</option>}
          {SOORTEN.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select></div>
      {sel('Queue', t.queueId, d.queues, 'queueId', 'Geen queue')}
      </div>
    </Card>);
}

function KlantWijzigen({ t, wijzig, sluit }) {
  const [q, setQ] = useState('');
  const [lijst, setLijst] = useState([]);
  const [bedrijf, setBedrijf] = useState(null);
  const [contacten, setContacten] = useState(null);
  const tm = useRef(null);
  const zoek = (v) => {
    setQ(v); clearTimeout(tm.current);
    if (v.trim().length < 2) { setLijst([]); return; }
    tm.current = setTimeout(() => api('sd.bedrijven', { q: v }, { quiet: true }).then((r) => setLijst(r.companies || [])).catch(() => {}), 300);
  };
  const kies = (b) => { setBedrijf(b); setContacten(null); api('at.contacten', { companyId: b.id, companyName: b.name }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([])); };
  return (
    <div className="card" style={{ padding: 10, margin: '0 0 10px', background: 'var(--bg)' }}>
      {!bedrijf ? <>
        <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek de juiste klant..." /></div>
        <div className="list" style={{ maxHeight: 200, marginTop: 6 }}>{lijst.map((b) => <div key={b.id} className="li" onClick={() => kies(b)}><span className="m"><b>{b.name}</b></span></div>)}
          {!lijst.length && <div className="li empty">Typ minstens twee letters.</div>}</div>
      </> : <>
        <div>Nieuwe klant: <b>{bedrijf.name}</b> <button className="linkknop" onClick={() => setBedrijf(null)}>andere</button></div>
        <label className="f">Contactpersoon bij {bedrijf.name}</label>
        {!contacten ? <Loading text="Contactpersonen ophalen..." /> : (
          <div className="list" style={{ maxHeight: 200 }}>
            <div className="li" onClick={async () => { if (await wijzig({ companyId: bedrijf.id, contactId: null }, 'Klant wijzigen...')) sluit(); }}><span className="m"><b>Geen contactpersoon</b></span></div>
            {contacten.map((c) => <div key={c.id} className="li" onClick={async () => { if (await wijzig({ companyId: bedrijf.id, contactId: c.id }, 'Klant wijzigen...')) sluit(); }}>
              <span className="m"><b>{c.name}</b><small>{c.email}</small></span></div>)}
          </div>)}
        <div className="hint">Contract en locatie gaan mee naar de nieuwe klant (standaardcontract).</div>
      </>}
      <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={sluit}>Annuleren</Btn></div>
    </div>);
}

// ---------------------------------------------------------------- acties (rechts), per onderwerp met uitleg
function Actie({ icon: I, titel, uitleg, onClick, v, children, uit = false }) {
  return (
    <button type="button" className={'tv-actie-k' + (v === 'p' ? ' p' : '')} disabled={uit} style={uit ? { opacity: 0.45, cursor: 'not-allowed' } : undefined} onClick={onClick} title={uitleg}>
      <I size={15} /><span>{titel}</span>{children}
    </button>);
}

function Groep({ children }) {
  return <div className="tv-groep-rij">{children}</div>;
}

// Groepen als tabbladen: één regel tabs + één regel knoppen (eerder stonden alle groepen onder elkaar onderaan de invoer)
let laatsteGroep = '';
function ActieTabs({ children }) {
  const groepen = [];
  const plat = (c) => { if (!c) return; if (Array.isArray(c)) c.forEach(plat); else if (c.type === Groep) groepen.push(c); };
  plat(children);
  const [k, setK] = useState(() => (groepen.some((g) => g.props.titel === laatsteGroep) ? laatsteGroep : groepen[0]?.props.titel));
  const kies = (x) => { laatsteGroep = x; setK(x); };
  const g = groepen.find((x) => x.props.titel === k) || groepen[0];
  return (
    <div className="tv-acttabs">
      <div className="tv-groeptabs" role="tablist">{groepen.map((x) => <button key={x.props.titel} type="button" role="tab" aria-selected={x === g} className={x === g ? 'on' : ''} onClick={() => kies(x.props.titel)}>{x.props.titel}</button>)}</div>
      <div className="tv-groep-paneel" role="tabpanel">
        <div className="tv-groep-kop">{g?.props.titel}<span>kies een actie</span></div>
        {g}
      </div>
    </div>);
}

function Acties({ d, t, omg, klaar, onClose }) {
  const con = useConsole();
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const heeftServer = (omg?.server || []).includes(String(t.companyId));
  const heeftInstall = (omg?.install || []).includes(String(t.companyId));
  const [meerLic, setMeerLic] = useState(false);   // v2.144: losse licentieknoppen achter 'Meer'
  // Klant met een domeincontroller: AD-gebruikers alvast op de achtergrond ophalen (Nieuwe gebruiker / Uit dienst zijn dan direct klaar)
  useEffect(() => { if (heeftServer) api('omg.adusers', { companyId: t.companyId, vooraf: true }, { quiet: true, nobusy: true }).catch(() => {}); }, [heeftServer, t.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const tijd = () => boekTicketTijd(t, d.session, null, klaar);
  const notitie = async () => {
    const r = await openModal((close) => <Notitie t={t} close={close} />);
    if (!r) return;
    const { min, ...v } = r;
    if (await act('sd.notitie', { id: t.id, ticketNumber: t.number, ...v }, { msg: 'Notitie toevoegen...' })) {
      toast(`Notitie toegevoegd.${(await boekErbij(t, min, v.title !== 'Notitie' ? `${v.title}: ${v.text}` : v.text, d.session)) || ''}`, 'g'); klaar();
    }
  };
  const informeer = async () => {
    const r = await openModal((close) => <Informeren t={t} close={close} />, { wide: true });
    if (r && await act('sd.contact.mail', { id: t.id, ticketNumber: t.number, message: r.text }, { msg: 'E-mail versturen...' })) {
      toast(`Klant geïnformeerd (ook als notitie op het ticket).${(await boekErbij(t, r.min, `Klant geïnformeerd: ${r.text}`, d.session)) || ''}`, 'g'); klaar();
    }
  };
  const vastleggen = async () => {
    const r = await openModal((close) => <Vastleggen t={t} close={close} />, { wide: true });
    if (!r) return;
    const { min, ...v } = r;
    const x = await metOrganisatie('ig.vastleggen', { ...v, company: t.company, ticket: `${t.number} ${t.title}`, ticketId: t.id }, { msg: 'Vastleggen in IT Glue...' });
    if (x) { toast(`Vastgelegd in IT Glue bij ${x.org}.${(await boekErbij(t, min, `Oplossing vastgelegd in IT Glue: ${v.title}`, d.session)) || ''}`, 'g'); klaar(); }
  };
  return (
    <ActieTabs>
      <Groep titel="Werken aan het ticket">
        {/* v2.156: Meekijken staat al als hoofdknop in de kop van het venster; hier niet nog een keer */}
        <Actie icon={Users} titel="Collega inschakelen" uitleg="Vraag een collega om hulp: hij krijgt een mail en zijn antwoord (ook vanaf zijn telefoon) komt in het ticket; optioneel wacht het ticket op hem"
          onClick={() => collegaInschakelen(t).then((x) => x && klaar())} />
        {con && (con.allowed || con.directie) && <Actie icon={SquareTerminal} titel="PowerShell / CMD / Bestanden / RDP" uitleg={con.ready ? 'PowerShell, CMD of de verkenner (uploaden en downloaden) of extern bureaublad op een computer van de klant, in een venster van de app' : con.reason} uit={!con.ready} onClick={() => consoleTicket(t)} />}
      </Groep>
      <Groep titel="Klantomgeving">
        <Actie icon={ClipboardList} titel={t.checklist ? 'Afvinklijst in of uit dienst' : 'Aanvraag in of uit dienst'} uitleg="Gegevens, datum en verantwoordelijke vastleggen; de app zet de afvinklijst klaar en bewaakt de datum"
          onClick={() => (t.checklist ? afvinklijst(t) : aanvraagInUit(t)).then(klaar)} />
        <Actie icon={UserPlus} titel="Nieuwe gebruiker" uitleg={heeftServer ? `Serveraccount op ${cfg.dc}, Microsoft 365-account en licentie (bestellen of direct aanmaken)` : 'Microsoft 365-account en licentie (bestellen of direct aanmaken)'} v="p"
          onClick={() => nieuweGebruiker(t, omg).then(klaar)} />
        <Actie icon={UserMinus} titel="Medewerker uit dienst" uitleg={heeftServer ? `Licentie opzeggen (Pax8), serveraccount uitschakelen op ${cfg.dc} en Microsoft 365 uit dienst` : 'Licentie opzeggen (Pax8) en Microsoft 365 uit dienst'}
          onClick={() => uitDienst(t, omg).then(klaar)} />
        {heeftServer && <Actie icon={Server} titel="Serveraccount aanmaken" uitleg={`Kopie van een bestaande gebruiker op ${cfg.dc}${cfg.domain ? ` (${cfg.domain})` : ''}, via Datto RMM${cfg.auto ? ' (domeincontroller automatisch herkend)' : ''}`} onClick={() => nieuweGebruiker(t, omg, { alleenServer: true }).then(klaar)} />}
        <Actie icon={Laptop} titel="Thuiswerken (VPN en server)" uitleg="VPN-gebruiker aanmaken of kiezen en de contactpersoon van het ticket het VPN-bestand en de verbinding met de server (.rdp) mailen"
          onClick={() => vpnMailen({ ticket: t }).then(klaar)} />
        <Actie icon={Megaphone} titel="Uitleg aan medewerker" uitleg="Duidelijke mail met per onderwerp een handleiding stap voor stap (PDF): bijv. MFA, Windows Hello, VPN en de server, Outlook, Teams. Meerdere onderwerpen samen in één mail"
          onClick={() => import('./Aankondigen.jsx').then((m) => m.uitlegTicket(t)).then((x) => x && klaar())} />
        <Actie icon={MonitorDown} titel="Datto-component uitvoeren" uitleg={heeftInstall ? `Op gekozen computer(s), bijv. de vaste set ${cfg.installLabel ? `'${cfg.installLabel}' ` : ''}van deze klant: ${cfg.install.join(', ')}` : 'Een of meer componenten (bijv. Office, printer) op gekozen computer(s) via Datto RMM'}
          onClick={() => componentUitvoeren(t, [], heeftInstall ? cfg.install : [], heeftInstall ? cfg.installLabel : '').then(klaar)} />
        {t.companyId != null && <Actie icon={CloudUpload} titel="Pc-back-up uitrollen" uitleg="UniView back-up installeren op een nieuwe of andere computer, onder de juiste organisatie"
          onClick={() => import('./PcBackup.jsx').then((m) => m.pcBackup({ companyId: t.companyId, company: t.company, ticket: { id: t.id, number: t.number } })).then((x) => x && klaar())} />}
        {!heeftServer && <OmgevingInrichten t={t} omg={omg} directie={d.directie} />}
      </Groep>
      {t.kind !== 'change' && <Groep titel="Samenvoegen en problems">
        {t.kind !== 'problem' && <Actie icon={GitMerge} titel="Samenvoegen" uitleg="Dubbele meldingen over hetzelfde onderwerp samenvoegen in één ticket (zoals Merge in Autotask)"
          onClick={() => samenvoegen(t).then((x) => { if (!x) return; if (x.target.id !== t.id) { openTicket(x.target.id); if (onClose) onClose(); } else klaar(); })} />}
        {t.kind !== 'problem' && <Actie icon={Puzzle} titel={t.problem?.id ? 'Ander problem' : 'Problem maken of koppelen'} uitleg="Komt het terug of hebben meer meldingen dezelfde oorzaak? Maak er een problem van (tweede lijn) of koppel aan een bestaand problem"
          onClick={() => problemMaken([t]).then((x) => x && klaar())} />}
        {t.kind === 'problem' && <div className="hint" style={{ margin: '2px 0 6px' }}>Dit is een problem: koppel incidenten en rond af in de kaart 'Incidenten van dit problem'.</div>}
      </Groep>}
      <Groep titel="Klant wil iets afnemen">
        <Actie icon={KeyRound} v="p" titel="Licentie of abonnement regelen" uitleg="Nieuwe medewerker, medewerker weg, telefoon of tablet of iets extra: de app stelt voor wat er moet gebeuren (licentie, pakket, telefonie, abonnement) en regelt het in één keer"
          onClick={() => { api('tl.open', { id: t.id }, { quiet: true }).catch(() => {}); import('./LicentieRegelen.jsx').then((m) => m.licentieRegelen(t)).then((r) => r && klaar()); }} />
        <Actie icon={Receipt} titel="Vaste prijs maken van dit ticket" uitleg="Prijs is al afgesproken met de klant (bijv. installatie of een klus): de app maakt een vaste prijs-contract en zet dit ticket daarop, eventueel met producten"
          onClick={() => import('./Contracten.jsx').then((m) => m.vastePrijsTicket({ id: t.companyId, name: t.company, contactId: t.contactId || '', ticket: { id: t.id, number: t.number, title: t.title } })).then((x) => x && klaar())} />
        <Actie icon={ClipboardList} titel="Offerte aanvragen bij sales" v="p" uitleg="Prijs nog afspreken of een grotere klus (producten, licenties, telefonie, abonnementen, arbeid): sales maakt de offerte en stuurt hem naar de klant, na akkoord van de klant regelt de app bestellen, contract en facturatie"
          onClick={() => offerteAanvragen(t).then((x) => x && klaar())} />
        <Actie icon={meerLic ? ChevronUp : ChevronDown} titel={meerLic ? 'Minder' : 'Meer: losse licentieknoppen'} uitleg="De losse knoppen voor Pax8, IPOne en abonnementen (zoals eerder)" onClick={() => setMeerLic(!meerLic)} />
        {meerLic && <>
        <Actie icon={KeyRound} titel="Vrije licenties bij de klant" uitleg="Eerst kijken: is er in Microsoft 365 nog een licentie vrij (niet toegewezen)? Dan hoeft er niets besteld te worden"
          onClick={() => openModal((close) => <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />Licenties van {t.company}</h3>
            <VrijeLicenties companyId={t.companyId} company={t.company} /><div className="foot"><button className="btn p" onClick={() => close(null)}>Sluiten</button></div></>, { wide: true })} />
        {d.pax8 && <Actie icon={KeyRound} v="p" titel="Zelf ophogen in Pax8" uitleg="De klant heeft de licentie al en er moet er een bij (bijv. van 2 naar 3): op het abonnement dat al loopt. Contract, tijd en notitie gaan vanzelf mee"
          onClick={() => { api('tl.open', { id: t.id }, { quiet: true }).catch(() => {}); ophogen({ companyId: t.companyId, company: t.company, ticketId: t.id, ticketNumber: t.number || '' }).then((r) => r && klaar && klaar()); }} />}
        {d.pax8 && <Actie icon={KeyRound} v="p" titel="Zelf opzeggen of minderen in Pax8" uitleg="De licenties van deze klant in Pax8: kies wat eraf gaat, met advies over de termijn. Het contract in Autotask gaat mee omlaag; tijd en notitie komen in dit ticket"
          onClick={() => { api('tl.open', { id: t.id }, { quiet: true }).catch(() => {}); zelfOpzeggen(t).then((r) => r && klaar && klaar()); }} />}
        {(d.directie || d.pax8) && <Actie icon={KeyRound} v="p" titel="Zelf bestellen in Pax8" uitleg="Direct bestellen of opzeggen in Pax8 voor deze klant; tijd en acties komen vanzelf in dit ticket, daarna terug naar het ticket"
          onClick={() => { api('tl.open', { id: t.id }, { quiet: true }).catch(() => {}); doorgeven.pax8 = { autotaskId: t.companyId, ticketId: t.id, ticketNumber: t.number || '', ticketTitle: t.title || '', what: t.title || '' };
            if (onClose) onClose(); window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'pax8' } })); setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })), 50); }} />}
        <Actie icon={KeyRound} titel={d.directie ? 'Licentie aanvragen (Pax8, via de lijst)' : 'Licentie aanvragen (Pax8)'} uitleg="Lopende licentie ophogen of een nieuwe bestellen. De directie regelt het; het ticket wacht zolang" onClick={() => licentieAanvragen(t, 1).then(klaar)} />
        <Actie icon={KeyRound} titel="Licentie opzeggen (Pax8)" uitleg="Bijv. uit dienst: de directie zegt op en past het contract aan" onClick={() => licentieAanvragen(t, -1).then(klaar)} />
        <Actie icon={Phone} titel="Telefonie aanvragen (IPOne)" uitleg="Vaste telefonie of mobiel; de app stelt voor wat deze klant al heeft" onClick={() => telefonieAanvragen(t, 1).then(klaar)} />
        <Actie icon={Phone} titel="Telefonie opzeggen (IPOne)" uitleg="Bijv. uit dienst: de directie zegt op bij IPOne en past het contract aan" onClick={() => telefonieAanvragen(t, -1).then(klaar)} />
        <Actie icon={Smartphone} titel="Abonnement of pakket +/-" uitleg="Telefoon- en tabletbeheer (Intune), Secudoc of een gebruiker erbij/eraf in het pakket: direct op het standaardcontract en naar Exact"
          onClick={() => abonnementWijzigen({ id: t.id, number: t.number, companyId: t.companyId, company: t.company }).then(klaar)} />
        </>}
        <Actie icon={PackagePlus} titel="Voorraad / bestellen" uitleg="Product van de voorraad op het ticket, of laten bestellen" onClick={() => productenOpTicket(t).then(klaar)} />
        <Actie icon={Receipt} titel="Zelf gekocht (declaratie)" uitleg="Iets voor deze klant gekocht, bijv. een kabel in de winkel? Zet je declaratie als kosten op dit ticket (optioneel)"
          onClick={async () => { const m = await import('./Declaraties.jsx'); if (await m.gekochtVoorTicket({ id: t.id, number: t.number, title: t.title, company: t.company })) klaar(); }} />
      </Groep>
      <Groep titel="Status en afronden">
        <div className="btns" style={{ margin: '2px 0 6px' }}>
          <Btn s v="p" icon={CheckCircle2} onClick={() => window.dispatchEvent(new CustomEvent('jd-invoer', { detail: { id: t.id, modus: 'afronden' } }))} title="Oplossing en tijd, daarna Afgerond (Complete) of Ready to Invoice">Afronden</Btn>
          <WachtKnop t={t} onKlaar={klaar} />
          <Btn s icon={Hourglass} onClick={async () => { if (await langlopendZetten([t], !t.longRunning)) klaar(); }} title="Langlopend (bijv. reparatie): geen incident, buiten de SLA">{t.longRunning ? 'Niet meer langlopend' : 'Langlopend'}</Btn>
          {t.checklist && <Btn s icon={ListChecks} onClick={() => afvinklijst(t)}>Afvinklijst</Btn>}
        </div>
      </Groep>
    </ActieTabs>);
}

function Informeren({ t, close }) {
  const [naar, setNaar] = useTicketContact(t);
  const [v, setV] = useState('');
  const [min, setMin] = useState(() => standaardTijd(t));
  return (
    <>
      <h3>Klant informeren · {t.number}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Antwoorden komen via het servicedeskpostvak in het ticket.</div>
      <MailNaar t={t} contact={naar} onChange={setNaar} />
      <><textarea rows={7} value={v} onChange={(e) => setV(e.target.value)} autoFocus style={{ width: '100%' }} placeholder="Bijv. We hebben uw account aangemaakt; u ontvangt de inloggegevens telefonisch." /><Schrijfhulp tekst={v} soort={'klant'} titel={''} onVervang={setV} /></>
      <TijdErbij t={t} value={min} onChange={setMin} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={v.trim().length < 5 || !naar?.email} onClick={() => close({ text: v.trim(), min })}>{min > 0 ? `Versturen + ${min} min` : 'Versturen'}</button></div>
    </>);
}

// Nog niets ingericht voor deze klant: servers in Datto tonen en (directie) direct de domeincontroller instellen
function OmgevingInrichten({ t, omg, directie }) {
  const [open, setOpen] = useState(false);
  const [servers, setServers] = useState(null);
  const [v, setV] = useState({ uid: '', domain: '', template: '', sync: false });
  useEffect(() => {
    if (!open) return;
    api('rmm.siteapparaten', { companyId: t.companyId, companyName: t.company, servers: true }, { quiet: true })
      .then((r) => { const s = (r.devices || []).filter((x) => /server/i.test(`${x.type} ${x.os}`)); setServers(s); const dc = s.find((x) => /dc|ad\b|domain/i.test(x.name)) || s[0];
        if (dc) setV((o) => ({ ...o, uid: dc.uid })); })
      .catch((e) => { toast(e.message, 'e'); setServers([]); });
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async () => {
    const s = servers.find((x) => x.uid === v.uid);
    if (await act('omg.opslaan', { companyId: t.companyId, name: t.company, server: { deviceUid: s.uid, deviceName: s.name, domain: v.domain.trim(), template: v.template.trim(), sync: v.sync } }, { msg: 'Opslaan...' })) {
      toast(`Serveraccounts voor ${t.company} ingesteld op ${s.name}.`, 'g'); omgevingenVergeten(); setOpen(false);
      window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id: t.id, vers: true } }));
    }
  };
  if (!open) {
    return <div className="hint" style={{ margin: '2px 0 4px' }}>Voor {t.company} zijn nog geen serveraccounts of computerinstallatie ingesteld.
      {directie ? <> <button className="linkknop" onClick={() => setOpen(true)}>Nu instellen</button></> : ' Vraag de directie dit in te stellen (Instellingen > Datto RMM).'}</div>;
  }
  return (
    <div className="card" style={{ padding: 10, background: 'var(--bg)' }}>
      <b>Serveraccounts voor {t.company}</b>
      {!servers ? <Loading text="Servers zoeken in Datto RMM..." /> : !servers.length ? <Msg kind="warn">Geen servers gevonden bij deze klant in Datto RMM (geen serveromgeving, of de site is niet gekoppeld). Computerinstallatie stel je in bij Instellingen &gt; Datto RMM.</Msg> : <>
        <label className="f">Domeincontroller</label>
        <select value={v.uid} onChange={(e) => setV({ ...v, uid: e.target.value })}>{servers.map((s) => <option key={s.uid} value={s.uid}>{s.name} ({s.os}{s.online ? '' : ', offline'})</option>)}</select>
        <div className="row" style={{ gap: 8 }}>
          <div><label className="f">Domein (optioneel)</label><input value={v.domain} onChange={(e) => setV({ ...v, domain: e.target.value })} placeholder="leeg = zoekt de server zelf" title="Leeg: het script neemt het domein van de server zelf" /></div>
          <div><label className="f">Standaard kopie van (optioneel)</label><input value={v.template} onChange={(e) => setV({ ...v, template: e.target.value })} placeholder="bijv. j.jansen" /></div>
        </div>
        <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={v.sync} onChange={(e) => setV({ ...v, sync: e.target.checked })} /><span>Synchroniseert met Microsoft 365 (Entra Connect)</span></label>
        {!omg?.adComponent && <Msg kind="warn">Kies ook eenmalig het Datto-component 'AD-gebruiker kopieren' bij Instellingen &gt; Datto RMM; anders kan de app de job niet starten.</Msg>}
        <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" icon={Save} disabled={!v.uid} onClick={bewaar}>Opslaan</Btn><Btn s onClick={() => setOpen(false)}>Annuleren</Btn></div>
      </>}
    </div>);
}

// Licentie besteld voor een nieuwe medewerker: verder met aanmaken
function LicentieKaart({ t, l, omg }) {
  if (!l) return null;
  const nu = l.newUser;
  if (l.status === 'afgerond' && nu && !l.userCreated && l.qty > 0) {
    return (
      <div className="card tv-lic klaar">
        <KeyRound size={20} />
        <div style={{ flex: 1 }}><b>De licentie is besteld door {l.doneBy} ({kort(l.doneAt)}). Je kunt {nu.given} {nu.sur} nu aanmaken.</b>
          <div className="hint" style={{ margin: 0 }}>{l.qty} x {l.product}. De gegevens van de aanvraag zijn al ingevuld.</div></div>
        <Btn v="p" icon={UserPlus} onClick={() => nieuweGebruiker(t, omg, { vooraf: nu, licId: l.id, besteld: true })}>Gebruiker nu aanmaken</Btn>
      </div>);
  }
  if (l.status === 'afgerond') return null;
  return (
    <div className="card tv-lic">
      <KeyRound size={20} />
      <div style={{ flex: 1 }}>
        <b>{l.status === 'open' ? `Licentie aangevraagd door ${l.by}: wacht op de directie` : `${l.pickedBy} is bezig met de bestelling (opgepakt ${kort(l.pickedAt)})`}</b>
        <div className="hint" style={{ margin: 0 }}>{l.qty > 0 ? '+' : ''}{l.qty} {l.product}{nu ? ` voor ${nu.given} ${nu.sur}` : ''}. {nu ? 'Na de bestelling krijg je een melding en kun je de gebruiker hier aanmaken.' : ''}</div>
      </div>
    </div>);
}

// Vanuit het ticket naar de juiste plek: Microsoft 365 van het bedrijf (tenant via de koppeling Autotask-bedrijf, anders op naam of
// het e-maildomein van de contactpersoon), de contactpersoon in Microsoft 365 (direct de gebruiker) en apparaten uit de tickettekst in
// Datto EDR / Datto RMM. Het ticket wordt eerst je actieve ticket: wat je daar doet komt met tijd op dit ticket.
function Koppelingen({ t }) {
  const tenant = useM365({ companyId: t.companyId, company: t.company, email: t.contact?.email || '' });   // klant en gebruiker bestaan? anders grijze knoppen
  const [edr, setEdr] = useState(null);
  useEffect(() => {
    api('edr.in_tekst', { text: `${t.title}\n${t.description || ''}` }, { quiet: true }).then(setEdr).catch(() => setEdr(null));
  }, [t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const actief = () => zetActiefTicket({ id: t.id, number: t.number, title: t.title, company: t.company, companyId: t.companyId });
  const m365 = async (zoek) => { await actief(); naarM365({ companyId: t.companyId, company: t.company, email: t.contact?.email || '', view: 'users', ...(zoek ? { zoek } : {}) }); };
  const mail = t.contact?.email || '';
  const apparaten = edr?.devices || [];
  // v2.161: standaard ingeklapt tot één regel; open of dicht wordt onthouden (voorkeur tvDirect)
  const open = !!usePrefs().tvDirect;
  const samen = [tenant === undefined ? 'Microsoft 365 controleren...' : tenant?.ok ? `Microsoft 365${tenant.name ? `: ${tenant.name}` : ''}` : 'Microsoft 365 niet gekoppeld',
    mail && tenant?.userOk ? 'gebruiker' : '', apparaten.length ? `${apparaten.length} apparaat${apparaten.length === 1 ? '' : 'en'} in het ticket` : ''].filter(Boolean).join(' · ');
  return (
    <Card title="Direct naar" icon={Link2} className={'tv-direct' + (open ? '' : ' dicht')}
      right={<button type="button" className="linkknop" aria-expanded={open} onClick={() => zetPrefs({ tvDirect: !open })}>{open ? <>Inklappen <ChevronUp size={13} /></> : <>Tonen <ChevronDown size={13} /></>}</button>}>
      {!open && <button type="button" className="tv-direct-samen" onClick={() => zetPrefs({ tvDirect: true })} title="Knoppen naar Microsoft 365, de gebruiker en Datto EDR / RMM tonen">{samen}</button>}
      {open && <div className="tv-koppel">
        <div className="hint" style={{ margin: 0 }}>Microsoft 365{tenant === undefined ? ' · controleren...' : tenant.ok && tenant.name ? <> · <b>{tenant.name}</b></> : ''}</div>
        <div className="btns" style={{ margin: 0 }}>
          <Btn s icon={Cloud} disabled={!tenant?.ok} onClick={() => m365(null)} title={tenant?.ok ? `Microsoft 365 van ${t.company} openen` : tenant?.reason || 'Controleren...'}>{t.company}</Btn>
          {mail && <Btn s icon={User} disabled={!tenant?.userOk} onClick={() => m365({ soort: 'user', q: mail })} title={tenant?.userOk ? `${mail} direct openen in Microsoft 365` : tenant?.reason || 'Controleren...'}>{t.contact?.name || mail}</Btn>}
        </div>
        {tenant && tenant.reason && <div className="hint" style={{ margin: 0 }}>{tenant.reason}</div>}
        {!mail && t.contactId == null && <div className="hint" style={{ margin: 0 }}>Kies een contactpersoon om direct naar de gebruiker in Microsoft 365 te gaan.</div>}
        {apparaten.length > 0 && <>
          <div className="hint" style={{ margin: '6px 0 0' }}>Apparaat in dit ticket</div>
          {apparaten.map((a) => (
            <div key={a.hostname} className="btns" style={{ margin: 0, alignItems: 'center' }}>
              <b style={{ fontSize: 13 }}>{a.hostname}</b>
              {a.isolated && <Chip k="r">geïsoleerd</Chip>}{a.alerts > 0 && <Chip k={a.worst === 'critical' || a.worst === 'high' ? 'r' : 'o'}>{a.alerts} open melding{a.alerts === 1 ? '' : 'en'}</Chip>}
              <Btn s icon={ShieldAlert} onClick={async () => { await actief(); naarEdr(a.hostname); }} title="Meldingen afhandelen en respons-acties (isoleren e.d.) in Datto EDR">Datto EDR</Btn>
              <Btn s icon={Monitor} disabled={a.rmm === false} onClick={async () => { await actief(); naarDatto(a.hostname); }} title={a.rmm === false ? 'Dit apparaat staat niet in Datto RMM' : 'Het apparaat in Datto RMM (meekijken, componenten)'}>Datto RMM</Btn>
            </div>))}
        </>}
        <div className="hint" style={{ margin: '4px 0 0', fontSize: 11.5 }}>De timer van dit ticket loopt door: wat je daar doet komt in dit ticket. Terug via de timer bovenin.</div>
      </div>}
    </Card>);
}

