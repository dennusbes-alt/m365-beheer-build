// Back-up (servicedesk): status van Datto BCDR, Datto Endpoint Backup, Datto SaaS Protection en Unitrends per klant,
// met een gedeelde afvinklijst (SharePoint Justdata). Vervangt de Excel-lijst.
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { CloudUpload, AlertTriangle, XCircle, Archive, History, Pause, Play, Square, Timer, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, ExternalLink, HelpCircle, KeyRound, RefreshCw, Search, Settings, ShieldCheck, ShieldPlus, Ticket, UserCheck, Undo2 } from 'lucide-react';
import { zetActiefTicket, TicketKiezen } from './ActiefTicket.jsx';
import { pcBackup } from './PcBackup.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, csv, dt, Kies, Vernieuw } from './ui.jsx';
import { Avatar, Hero, TegelKpi } from './Rijk.jsx';
import BcdrExtra from './BcdrExtra.jsx';

const SaasBeheer = lazy(() => import('./SaasBeheer.jsx'));
const ST = { ok: ['Goed', 'g'], warn: ['Waarschuwing', 'o'], err: ['Fout', 'r'], unknown: ['Onbekend', 'mu'], paused: ['Pauze', 'mu'], archived: ['Gearchiveerd', 'mu'], unprotected: ['Niet beschermd', 'mu'] };
const DAGKLEUR = { ok: 'var(--gr)', warn: 'var(--or)', err: 'var(--rd)', '': '#d5dee6' };
// Afgelopen 7 dagen als blokjes (groen = geslaagd, oranje = gedeeltelijk, rood = mislukt, grijs = geen back-up, gestreept = niet bekend)
export const Week = ({ w }) => (!w || !w.length ? <span className="hint" style={{ margin: 0 }}>-</span> : (
  <span className="bk-week">{w.map((d) => <i key={d.d} className={d.s === '?' ? 'onb' : ''} style={d.s === '?' ? undefined : { background: DAGKLEUR[d.s] }} title={`${d.d.split('-').reverse().join('-')}: ${d.s === 'ok' ? 'geslaagd' : d.s === 'warn' ? 'gedeeltelijk' : d.s === 'err' ? 'mislukt' : d.s === '?' ? 'niet bekend (Datto geeft alleen de laatste back-ups door)' : 'geen back-up'}${d.n ? ` (${d.n}x)` : ''}`} />)}</span>));
const openUrl = (url) => act('open.url', { url }, { nobusy: true });

// Restore: terugzetten gebeurt in de Datto-portal (geen API); de app legt het vast op een ticket (actief, bestaand of snel nieuw)
// en de tijd loopt tot 'Klaar: tijd boeken'.
export async function restoreStarten(item) {
  const r = await openModal((close) => <RestoreStart item={item} close={close} />, { wide: true });
  if (!r) return;
  const x = await act('bk.restore.start', { item, ...r }, { msg: 'Restore vastleggen...' });
  if (!x) return;
  if (x.ticket) await zetActiefTicket({ id: x.ticket.id, number: x.ticket.number, title: x.ticket.title, company: x.ticket.company });
  if (x.url) openUrl(x.url);
  if (x.ticket) { const { klokActie } = await import('./Klok.jsx'); klokActie('ticket', x.ticket.id, 'start', { label: `${x.ticket.number || ''} Restore ${item.name}`.trim() }); }
  openModal((close) => <RestoreHulp item={item} x={x} scope={r.scope} close={close} />, { wide: true });
}

const KOPIE = (t) => { navigator.clipboard?.writeText(String(t || '')).then(() => toast('Gekopieerd.', 'g')).catch(() => {}); };
const STAPPEN = {
  saas: (it, scope) => [
    `De restore-pagina van ${it.customer || 'de klant'} in Datto SaaS Protection is geopend in je browser (log in als dat gevraagd wordt).`,
    `Zoek ${it.address || it.name}.`,
    `Kies de dienst: ${it.seatType === 'SharedMailbox' ? 'Exchange (gedeeld postvak)' : it.seatType === 'Site' || it.seatType === 'TeamSite' ? 'SharePoint' : it.seatType === 'Team' ? 'Teams' : scope === 'Hele OneDrive' ? 'OneDrive' : 'Exchange (mail) of OneDrive (bestanden)'}.`,
    'Kies het herstelpunt (datum en tijd van de back-up) en selecteer de mails, mappen of bestanden.',
    "Klik Restore: Datto zet het terug in een nieuwe map met datum ('Restored ...'), er wordt niets overschreven. Of Export om te downloaden.",
    'Controleer bij de gebruiker of alles terug is en boek daarna de tijd (timer loopt in het ticket).'],
  bcdr: (it, scope) => [
    'De Datto-portal is geopend op de apparaatstatus (Device Status) in je browser.',
    `Zoek het toestel${it.serial ? ` met serienummer ${it.serial}` : ''} en open het (Device web UI via de portal).`,
    `Ga naar Restore en kies ${scope === 'Virtuele machine (instant)' ? 'Virtualization (lokaal of in de Datto Cloud)' : scope === 'Bare metal (hele computer)' ? 'Bare Metal Restore (opstart-USB)' : scope === 'Volledig volume' ? 'Volume Restore' : 'File Restore'} voor ${it.name}.`,
    'Kies het herstelpunt en klik Start Restore / Mount.',
    'Bestanden: open ze via de browser of de gedeelde map en zet ze terug. Daarna de restore in de portal weer opruimen (Remove/Unmount).',
    'Boek de tijd (de timer loopt in het ticket).'],
  dtc: (it) => [
    'De Datto-portal is geopend op de status van Endpoint Backup in je browser.',
    `Zoek de computer ${it.name} en kies Restore.`,
    'Kies File Restore (bestanden en mappen) of Bare Metal (hele computer) en daarna het herstelpunt.',
    'Selecteer wat terug moet en start de restore; de bestanden komen terug op de computer of als download.',
    'Boek de tijd (de timer loopt in het ticket).'],
  unitrends: (it) => [
    'Het UniView-dashboard van Justdata is geopend in je browser (hier voer je de restore uit).',
    `Ga naar Assets en zoek ${it.name}.`,
    'Kies Recover > File-level (of Bare Metal / Instant Recovery voor een hele machine) en kies het herstelpunt.',
    'Selecteer de bestanden en kies terugzetten naar de oorspronkelijke plek of een andere map; volg de voortgang bij Recovery Operations.',
    'Boek de tijd (de timer loopt in het ticket).'],
};

function RestoreHulp({ item, x, scope, close }) {
  const stappen = (STAPPEN[x.kind] || STAPPEN.bcdr)(item, scope);
  const naarTicket = () => { close(); window.dispatchEvent(new CustomEvent('jd-ticket', { detail: { id: x.ticket.id } })); };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><History size={18} />Restore: {item.name}</h3>
      <Msg kind="info">De Datto/Unitrends-API kan zelf geen restore starten: dat gaat in de portal. De app heeft {x.ticket ? <>het vastgelegd op <b>{x.ticket.number || 'het ticket'}</b> en de timer gestart</> : 'de portal geopend (zonder ticket)'}.</Msg>
      {x.noteError && <Msg kind="warn">{x.noteError}</Msg>}
      <ol className="bk-stappen">{stappen.map((s, i) => <li key={i}>{s}</li>)}</ol>
      <div className="btns" style={{ marginTop: 6 }}>
        <Btn s onClick={() => KOPIE(item.address || item.name)}>Naam kopiëren</Btn>
        {item.serial && <Btn s onClick={() => KOPIE(item.serial)}>Serienummer kopiëren</Btn>}
        {x.url && <Btn s onClick={() => openUrl(x.url)}>Portal opnieuw openen</Btn>}
      </div>
      <div className="foot"><button className="btn" onClick={() => close()}>{x.ticket ? 'Sluiten (timer loopt door)' : 'Sluiten'}</button>
        {x.ticket && <button className="btn" onClick={async () => { const { klokActie } = await import('./Klok.jsx'); await klokActie('ticket', x.ticket.id, 'pauze'); close(); toast('Restore klaar; timer op pauze. De tijd blijft als concept op het ticket staan.', 'g'); }}>Klaar, verder werken</button>}
        {x.ticket && <button className="btn p" onClick={() => { naarTicket(); setTimeout(() => window.dispatchEvent(new CustomEvent('jd-klok-boek', { detail: { key: String(x.ticket.id) } })), 900); }}><Ticket size={14} /> Klaar: nu boeken</button>}</div>
    </>);
}

function RestoreStart({ item, close }) {
  const [wat, setWat] = useState('');
  const [scope, setScope] = useState(item.restore === 'saas' ? 'Bestanden of mails' : 'Bestanden en mappen');
  const [keus, setKeus] = useState('nieuw');
  const [actief, setActief] = useState(null);
  const [gekozen, setGekozen] = useState(null);
  const [kiezen, setKiezen] = useState(false);
  const [bedrijven, setBedrijven] = useState(null);
  const [bedrijf, setBedrijf] = useState(null);
  const saas = item.restore === 'saas';
  const [link, setLink] = useState(null);   // restore-pagina van deze klant (SaaS)
  const [plak, setPlak] = useState('');
  const [linkFout, setLinkFout] = useState('');
  const [wijzig, setWijzig] = useState(false);
  useEffect(() => { if (saas && item.saasId) api('bk.saas.link', { saasId: item.saasId }, { quiet: true }).then((r) => setLink(r.url || '')).catch(() => setLink('')); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const linkBewaren = async () => {
    setLinkFout('');
    try { const r = await api('bk.saas.link', { saasId: item.saasId, url: plak.trim() }, { quiet: true }); setLink(r.url); setPlak(''); setWijzig(false); toast('Restore-pagina van deze klant bewaard (voor iedereen).', 'g'); } catch (e) { setLinkFout(e.message); }
  };
  useEffect(() => {
    api('tl.actief', {}, { quiet: true }).then((r) => { if (r.ticket && r.ticket.soort !== 'taak') { setActief(r.ticket); setKeus('actief'); } }).catch(() => {});
    api('sd.bedrijven', { q: String(item.customer || '').split(/[ .]/)[0] }, { quiet: true }).then((r) => {
      const l = r.companies || []; setBedrijven(l);
      setBedrijf(l.find((b) => b.name.toLowerCase() === String(item.customer || '').toLowerCase()) || (l.length === 1 ? l[0] : null));
    }).catch(() => setBedrijven([]));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (kiezen) return <TicketKiezen titel="Restore koppelen aan ticket" uitleg="Op dit ticket komt een notitie en de tijd van de restore." close={(x) => { if (x) { setGekozen(x); setKeus('ander'); } setKiezen(false); }} />;
  const SC = item.restore === 'unitrends' ? ['Bestanden en mappen', 'Volledig volume', 'Instant Recovery (virtuele machine)', 'Bare metal (hele computer)'] : item.restore === 'saas' ? ['Bestanden of mails', 'Hele mailbox', 'Hele OneDrive', 'SharePoint-site of bibliotheek', 'Teams-gegevens'] : ['Bestanden en mappen', 'Volledig volume', 'Virtuele machine (instant)', 'Bare metal (hele computer)'];
  const ok = ((keus === 'actief' && actief) || (keus === 'ander' && gekozen) || (keus === 'nieuw' && bedrijf) || keus === 'geen') && (!saas || (link && !wijzig));
  const opslaan = () => close({
    what: wat.trim(), scope,
    ...(keus === 'actief' ? { ticketId: actief.id, ticketNumber: actief.number, ticketTitle: actief.title } : {}),
    ...(keus === 'ander' ? { ticketId: gekozen.id, ticketNumber: gekozen.number, ticketTitle: gekozen.title } : {}),
    ...(keus === 'nieuw' ? { new: { companyId: bedrijf.id, companyName: bedrijf.name, title: `Restore: ${item.name}${wat.trim() ? ` (${wat.trim().slice(0, 60)})` : ''}` } } : {}),
  });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><History size={18} />Restore: {item.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{item.source}{item.customer ? ` · ${item.customer}` : ''}. Terugzetten gebeurt in de portal van {item.restore === 'unitrends' ? 'Unitrends (UniView)' : 'Datto'}: de API kan zelf geen restore starten. De app opent de juiste portal, laat stap voor stap zien wat je doet, legt het vast op het ticket en start de timer. Zonder ticket opent alleen de portal.</div>
      <div className="row">
        <div><label className="f">Wat terugzetten</label><select value={scope} onChange={(e) => setScope(e.target.value)}>{SC.map((s) => <option key={s}>{s}</option>)}</select></div>
        <div style={{ flex: 2 }}><label className="f">Omschrijving (optioneel)</label><input value={wat} onChange={(e) => setWat(e.target.value)} placeholder="bijv. map Offertes 2026 van gisteren 17:00" /></div>
      </div>
      <label className="f">Ticket</label>
      <div style={{ display: 'grid', gap: 6 }}>
        {actief && <label className="chk"><input type="radio" checked={keus === 'actief'} onChange={() => setKeus('actief')} /><span>Actief ticket: <b>{actief.number}</b> {actief.title}</span></label>}
        <label className="chk"><input type="radio" checked={keus === 'nieuw'} onChange={() => setKeus('nieuw')} /><span>Nieuw ticket bij
          {bedrijven == null ? ' ...' : <select value={bedrijf?.id || ''} onChange={(e) => setBedrijf(bedrijven.find((b) => String(b.id) === e.target.value) || null)} style={{ width: 'auto', marginLeft: 6 }}>
            <option value="">Kies de klant</option>{bedrijven.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>}</span></label>
        <label className="chk"><input type="radio" checked={keus === 'ander'} onChange={() => setKiezen(true)} /><span>Bestaand ticket{gekozen ? `: ${gekozen.number} ${gekozen.title}` : ' kiezen...'}</span></label>
        <label className="chk"><input type="radio" checked={keus === 'geen'} onChange={() => setKeus('geen')} /><span>Zonder ticket (alleen de portal openen)</span></label>
      </div>
      {saas ? (
        <div style={{ marginTop: 10 }}>
          {link && !wijzig && <div className="hint">Opent de restore-pagina van deze klant: <code>{link}</code> · <button type="button" className="linkknop" onClick={() => { setWijzig(true); setPlak(link); }}>wijzigen</button></div>}
          {link === null && <div className="hint">Restore-pagina van deze klant opzoeken...</div>}
          {(link === '' || wijzig) && <>
            <Msg kind="warn">De restore-pagina van {item.customer || 'deze klant'} is nog niet bekend (Datto geeft die niet via de API; elke klant staat op een eigen server). Eenmalig: open de klant in de Datto SaaS Protection-portal, kopieer het adres uit de adresbalk (zoals <code>https://....backupify.com/{item.saasId || 'nummer'}/o365</code>) en plak het hier. Daarna opent de app voor iedereen direct deze pagina.</Msg>
            <div className="btns"><input value={plak} onChange={(e) => setPlak(e.target.value)} placeholder={`https://....backupify.com/${item.saasId || ''}/o365`} style={{ flex: 1, minWidth: 320 }} />
              <Btn s v="p" disabled={!plak.trim()} onClick={linkBewaren}>Bewaren</Btn>{wijzig && <Btn s onClick={() => { setWijzig(false); setLinkFout(''); }}>Annuleren</Btn>}</div>
            {linkFout && <Msg kind="err">{linkFout}</Msg>}
          </>}
        </div>) : <PortalAdres soort={item.restore || 'bcdr'} />}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={opslaan}><History size={14} /> {keus === 'geen' ? 'Portal openen' : 'Restore starten'}</button></div>
    </>);
}

// Welk portal-adres opent (per soort); de app-beheerder kan het aanpassen naar de exacte pagina ({serial}, {saas}, {naam})
function PortalAdres({ soort }) {
  const [p, setP] = useState(null);
  const [admin, setAdmin] = useState(false);
  const [v, setV] = useState('');
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api('bk.portal', {}, { quiet: true }).then((r) => { setP(r.portal); setV(r.portal[soort] || ''); }).catch(() => {});
    api('bk.keys.status', {}, { quiet: true }).then((x) => setAdmin(!!x.admin)).catch(() => {});
  }, [soort]);
  if (!p) return null;
  const bewaar = async () => { const r = await act('bk.portal', { set: { ...p, [soort]: v.trim() } }, { msg: 'Opslaan...' }); if (r) { setP(r.portal); setOpen(false); toast('Portal-adres opgeslagen voor iedereen.', 'g'); } };
  return (
    <div className="hint" style={{ marginTop: 10 }}>Opent: <code>{p[soort]}</code>{admin && !open && <> · <button type="button" className="linkknop" onClick={() => setOpen(true)}>aanpassen</button></>}
      {open && <div className="btns" style={{ marginTop: 4 }}><input value={v} onChange={(e) => setV(e.target.value)} style={{ flex: 1, minWidth: 320 }} placeholder="https://... ({serial}, {saas} of {naam} worden ingevuld)" />
        <Btn s v="p" disabled={!v.trim().startsWith('https://')} onClick={bewaar}>Opslaan</Btn><Btn s onClick={() => setOpen(false)}>Annuleren</Btn></div>}</div>);
}
// Waar komt deze regel vandaan en hoe controleer je het zelf in de portal?
const BRON = {
  'Datto SaaS Protection': ['Datto SaaS Protection', 'De app leest via de Datto-API de back-upgeschiedenis van de afgelopen 7 dagen van deze dienst (Exchange, OneDrive, SharePoint of Teams). Bij elke back-uprun telt Datto hoeveel onderdelen (gebruikers, postvakken, sites) actief zijn, hoeveel er een back-up hebben en hoeveel een volledige back-up.',
    ['Open de klant in Datto SaaS Protection (knop hieronder).', 'Kies de dienst uit de regel (bijvoorbeeld OneDrive) en zoek in de lijst met gebruikers wie geen recente back-up heeft.', 'Vaak is dat een nieuw account dat zijn eerste back-up nog niet af heeft, of een account zonder licentie of OneDrive. Is het na een dag of twee nog zo, maak dan een ticket.']],
  'Datto BCDR': ['Datto BCDR', 'De app leest via de Datto-API per BCDR-toestel de beschermde servers en hun laatste back-ups (snapshots). Goed = geslaagd binnen 26 uur, waarschuwing = binnen 72 uur, daarna fout.',
    ['Open de Datto-portal (knop hieronder) en zoek het toestel van de klant.', 'Kijk bij de beschermde machine naar de laatste snapshots en eventuele foutmeldingen.']],
  'Datto Endpoint Backup': ['Datto Endpoint Backup', 'De app leest via de Datto-API per computer de laatste 10 back-ups en de screenshotverificatie. Goed = geslaagd binnen 26 uur, waarschuwing = binnen 72 uur, daarna fout.',
    ['Open Endpoint Backup in de Datto-portal (knop hieronder).', 'Zoek de computer en bekijk de back-upgeschiedenis en foutmeldingen.']],
  Unitrends: ['Unitrends (UniView)', 'De app leest via de UniView-API per beschermd systeem de laatste geslaagde back-up. Goed = binnen 26 uur, waarschuwing = binnen 72 uur, daarna fout.',
    ['Open UniView (knop hieronder) en zoek de klant.', 'Bekijk bij het systeem de laatste back-ups en foutmeldingen.']],
};
BRON['UniView Endpoint Backup'] = BRON.Unitrends;
const DATTO_NL = { perfect: 'alles volledig', partial: 'gedeeltelijk', failed: 'mislukt', 'insufficient history': 'nog te weinig historie om te beoordelen' };

function BronUitleg({ item, close }) {
  const [b, uitleg, stappen] = BRON[item.source] || BRON[Object.keys(BRON).find((k) => String(item.source || '').startsWith(k))] || [item.source, 'De app leest dit via de API van de back-upleverancier.', []];
  const [url, setUrl] = useState(null);
  useEffect(() => {
    if (item.restore === 'saas') api('bk.saas.link', { saasId: item.saasId }, { quiet: true }).then((r) => setUrl(r.url || 'https://saasprotection.datto.com/')).catch(() => setUrl('https://saasprotection.datto.com/'));
    else api('bk.portal', {}, { quiet: true }).then((r) => setUrl(r.portal[item.restore || (/uni/i.test(item.source || '') ? 'unitrends' : 'bcdr')] || '')).catch(() => setUrl(''));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const s = item.seats || {};
  const ds = String(item.dattoStatus || '');
  return (<>
    <h3 style={{ marginTop: 0 }}>Waar komt dit vandaan?</h3>
    <div className="hint" style={{ marginTop: 0 }}><b>{item.name}</b>{item.customer ? ` · ${item.customer}` : ''}</div>
    <p><b>Bron: {b}.</b> {uitleg}</p>
    {s.total != null && s.perfect != null && <Msg kind={s.perfect >= s.total ? 'ok' : 'warn'}>Laatste back-uprun{item.last ? ` (${tijd(item.last)})` : ''}: <b>{s.total}</b> actief, <b>{s.withBackup ?? '?'}</b> met back-up, <b>{s.perfect}</b> volledig{s.total - (s.withBackup || 0) > 0 ? `; ${s.total - (s.withBackup || 0)} nog zonder back-up` : ''}.
      {ds && <> Datto zelf geeft als status <b>{ds}</b>{DATTO_NL[ds.toLowerCase()] ? ` (${DATTO_NL[ds.toLowerCase()]})` : ''}; de app beoordeelt op de aantallen.</>}</Msg>}
    <p style={{ marginBottom: 4 }}>De blokjes bij <b>Afgelopen week</b> zijn de dagen: groen = alles geslaagd, oranje = een deel, rood = mislukt, grijs = geen back-up, gestreept = niet bekend.</p>
    {stappen.length > 0 && <><b>Zelf controleren</b><ol style={{ marginTop: 4 }}>{stappen.map((x) => <li key={x}>{x}</li>)}</ol></>}
    {item.restore === 'saas' && <div className="hint">Welk onderdeel het is, zie je ook in de lijst "SaaS Protection per onderdeel" onder deze klant (problemen staan bovenaan).</div>}
    <div className="foot">
      {url && <Btn v="p" icon={ExternalLink} onClick={() => openUrl(url)}>Controleren in {/uni/i.test(item.source || '') ? 'UniView' : 'Datto'}</Btn>}
      <Btn onClick={() => close()}>Sluiten</Btn></div>
  </>);
}
const bronUitleg = (item) => openModal((close) => <BronUitleg item={item} close={close} />);

const UITKOMST = { OK: 'g', 'Actie nodig': 'o', Opgelost: 'g' };
const KLEUR = { ...UITKOMST, 'Ticket aangemaakt': 'o' };   // oudere afvinkingen
const vandaagStr = () => new Date().toDateString();
const sleutel = (n) => String(n || '').trim().toLowerCase();
const Tegel = TegelKpi;
const tijd = (s) => (s ? (/^\d{4}-\d{2}-\d{2}$/.test(s) ? s.split('-').reverse().join('-') : dt(s)) : '-');

// Datto SaaS Protection per gebruiker, gedeeld postvak, SharePoint-site en team; wat misgaat staat bovenaan
function SaasSeats({ id, klant }) {
  const [r, setR] = useState(null);
  const [fout, setFout] = useState('');
  const [soort, setSoort] = useState('');
  const [q, setQ] = useState('');
  const [alles, setAlles] = useState(false);
  const [stat, setStat] = useState('');
  const [kies, setKies] = useState([]);
  const laad = (fresh) => { setFout(''); api('bk.saas.seats', { id, fresh: !!fresh }, { quiet: true, nobusy: true }).then(setR).catch((e) => { setFout(e.message); setR({ seats: [], counts: {}, perType: {}, errors: [] }); }); };
  useEffect(() => { laad(false); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return <div className="hint" style={{ marginTop: 10 }}>SaaS Protection per gebruiker, site en team ophalen...</div>;
  const zoek = q.trim().toLowerCase();
  const lijst = r.seats.filter((s) => (!soort || s.typeLabel === soort) && (!zoek || (s.name + ' ' + s.address).toLowerCase().includes(zoek))
    && (!stat || (stat === 'aandacht' ? ['err', 'warn'].includes(s.status) : stat === 'actief' ? ['ok', 'unknown'].includes(s.status) : s.status === stat)));
  const problemen = lijst.filter((s) => ['err', 'warn'].includes(s.status));
  const sl = (s) => `${s.type}|${s.remoteId}`;
  const gekozen = r.seats.filter((s) => kies.includes(sl(s)));
  const seatActie = async (lijst2, actie) => {
    const per = {};
    lijst2.forEach((s) => { (per[s.type] = per[s.type] || []).push(s.remoteId); });
    const wat = { activeren: 'beschermen (actief; kost per gebruiker een SaaS-licentie)', stoppen: 'uit de back-up halen (geen kosten meer; Datto WIST de bestaande back-ups na 30 dagen)', pauzeren: 'pauzeren (gegevens blijven bewaard, telt nog als licentie)' }[actie];
    const gevolg = actie === 'stoppen' ? '\n\nLET OP: na 30 dagen zijn de bestaande back-ups hiervan definitief weg. Terugzetten kan dan niet meer, ook niet via Datto. Wil je de gegevens bewaren, kies dan Pauzeren.' : '';
    if (!await ask(`${lijst2.length} onderdeel/onderdelen ${wat}?\n\n${lijst2.slice(0, 10).map((s) => s.name).join('\n')}${lijst2.length > 10 ? `\n... en ${lijst2.length - 10} meer` : ''}${gevolg}`, actie === 'stoppen' ? 'Uit back-up halen' : 'Doorgaan', actie === 'stoppen')) return;
    let gelukt = 0;
    const fouten = [];
    for (const [type, ids] of Object.entries(per)) {
      try {
        const x = await api('bk.saas.seat', { id, type, ids, actie }, { msg: 'Wijzigen in Datto SaaS Protection...', quiet: true });
        gelukt += x.ok;
        if (x.error) fouten.push(x.error);
      } catch (e) { fouten.push(e.message || String(e)); }
    }
    if (fouten.length) toast(`${gelukt} van ${lijst2.length} onderdelen bijgewerkt in Datto. Niet gelukt: ${[...new Set(fouten)].join('; ')}`, 'e');
    else toast(`${gelukt} onderdeel/onderdelen bijgewerkt in Datto.`, 'g');
    setKies([]); laad(true);
  };
  const toon = alles || lijst.length <= 30 ? lijst : [...problemen, ...lijst.filter((s) => !problemen.includes(s))].slice(0, Math.max(30, problemen.length));
  const n = r.counts || {};
  return (
    <div style={{ marginTop: 12 }}>
      <div className="btns" style={{ alignItems: 'center', margin: '0 0 6px' }}>
        <b>SaaS Protection per onderdeel</b>
        {(n.err || 0) > 0 && <Chip k="r">{n.err} fout</Chip>}
        {(n.warn || 0) > 0 && <Chip k="o">{n.warn} waarschuwing</Chip>}
        {(n.paused || 0) > 0 && <Chip k="mu">{n.paused} op pauze</Chip>}
        {(n.ok || 0) > 0 && <Chip k="g">{n.ok} goed</Chip>}
        {(n.archived || 0) > 0 && <Chip k="mu">{n.archived} gearchiveerd</Chip>}
        {(n.unprotected || 0) > 0 && <Chip k="mu">{n.unprotected} niet beschermd</Chip>}
        <span className="spacer" />
        <select value={stat} onChange={(e) => setStat(e.target.value)} style={{ width: 'auto' }}>
          <option value="">Alle statussen</option><option value="aandacht">Aandacht nodig</option><option value="actief">Beschermd</option>
          <option value="unprotected">Niet beschermd</option><option value="archived">Gearchiveerd</option><option value="paused">Gepauzeerd</option></select>
        <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}>
          <option value="">Alle soorten ({r.seats.length})</option>
          {Object.entries(r.perType || {}).map(([k, v]) => <option key={k} value={k}>{k} ({v})</option>)}
        </select>
        <input type="text" placeholder="Zoek naam of adres..." value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 200 }} />
        <Vernieuw s onClick={() => laad(true)} />
      </div>
      {fout && <Msg kind="err">{fout}</Msg>}
      {(r.errors || []).map((e) => <Msg key={e} kind="warn">{e}</Msg>)}
      {r.licenseChecked && <div className="hint" style={{ marginTop: 0 }}>Gecontroleerd met de Microsoft 365-licenties van de klant: alleen niet beschermde gebruikers mét licentie zijn een melding. Gearchiveerd is normaal: Datto doet dat zelf als een gebruiker uit Microsoft 365 verwijderd is. Automatisch gelijk houden met de mailboxlicenties: knop 'SaaS per gebruiker' bovenaan. Datto geeft geen resultaat per gebruiker: actieve onderdelen tonen de status en de week van hun dienst (gebruiker = Exchange + OneDrive, gedeeld postvak = Exchange, site = SharePoint, team = Teams).</div>}
      {gekozen.length > 0 && <div className="sdq-bulk"><b>{gekozen.length} gekozen</b>
        <Btn s v="p" icon={ShieldPlus} onClick={() => seatActie(gekozen, 'activeren')}>Beschermen (actief)</Btn>
        <Btn s icon={Archive} onClick={() => seatActie(gekozen, 'stoppen')} title="Niet beschermd: geen kosten, Datto wist de back-ups na 30 dagen">Uit back-up</Btn>
        <Btn s icon={Pause} onClick={() => seatActie(gekozen, 'pauzeren')}>Pauzeren</Btn>
        <Btn s onClick={() => setKies([])}>Selectie opheffen</Btn></div>}
      {!r.statusKnown && r.seats.length > 0 && <div className="hint">Datto geeft voor deze klant geen back-upstatus per onderdeel door; je ziet wel welke onderdelen beschermd, gepauzeerd of niet beschermd zijn. Het totaal hierboven (x van y volledig) komt van Datto zelf.</div>}
      {r.seats.length === 0 && !fout ? <div className="hint">Geen gebruikers, sites of teams gevonden in SaaS Protection.</div> : (
        <table>
          <thead><tr><th style={{ width: 28 }}><input type="checkbox" checked={toon.length > 0 && toon.every((s) => kies.includes(sl(s)))} onChange={(e) => setKies(e.target.checked ? toon.filter((s) => s.remoteId).map(sl) : [])} /></th>
            <th>Soort</th><th>Naam</th><th>Status</th><th>Afgelopen week</th><th>Laatste back-up</th><th>Melding</th><th /></tr></thead>
          <tbody>{toon.map((s, i) => (
            <tr key={i} style={s.status === 'err' ? { background: 'rgba(220,53,69,.06)' } : undefined}>
              <td>{s.remoteId && <input type="checkbox" checked={kies.includes(sl(s))} onChange={(e) => setKies((x) => (e.target.checked ? [...x, sl(s)] : x.filter((y) => y !== sl(s))))} />}</td>
              <td><small>{s.typeLabel}</small></td>
              <td><b>{s.name}</b>{s.address && <><br /><small className="hint">{s.address}</small></>}</td>
              <td><Chip k={ST[s.status]?.[1]}>{s.status === 'unknown' ? (s.state || 'Beschermd') : ST[s.status]?.[0] || s.status}</Chip></td>
              <td title={s.viaService ? `Resultaat van ${s.viaService} (Datto geeft geen resultaat per gebruiker)` : ''}><Week w={s.week} /></td>
              <td><small>{tijd(s.last)}</small></td>
              <td><small>{s.message}</small></td>
              <td style={{ whiteSpace: 'nowrap' }}>
                {(['unprotected', 'archived', 'paused'].includes(s.status) || s.licensed) && s.remoteId && <Btn s icon={ShieldPlus} onClick={() => seatActie([s], 'activeren')} title="Beschermen in Datto SaaS Protection">Beschermen</Btn>}
                {!['unprotected'].includes(s.status) && <Btn s icon={History} onClick={() => restoreStarten({ source: 'Datto SaaS Protection', name: s.name + (s.address ? ` (${s.address})` : ''), customer: klant || '', kind: s.typeLabel, saasId: id, restore: 'saas', seatType: s.type, address: s.address || s.name })} title="Restore starten (in de Datto-portal, met ticket en tijd)">Restore</Btn>}
              </td>
            </tr>))}</tbody>
        </table>)}
      {toon.length < lijst.length && <Btn s onClick={() => setAlles(true)}>Alle {lijst.length} tonen</Btn>}
    </div>
  );
}

export default function Backup() {
  const [keys, setKeys] = useState(null);
  const [d, setD] = useState(null);
  const [checks, setChecks] = useState(null);
  const [opslag, setOpslag] = useState('');
  const [fout, setFout] = useState('');
  const [filter, setFilter] = useState('alle');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState({});
  const [kies, setKies] = useState([]);
  const [kiesItem, setKiesItem] = useState([]);   // onderdelen (sleutels) om aan een klant toe te wijzen
  const [instellen, setInstellen] = useState(false);
  const [sessieTik, setSessieTik] = useState(0);
  const [saas, setSaas] = useState(false);   // v2.149: SaaS Protection per gebruiker

  const [admin, setAdmin] = useState(false);
  const laadKeys = async () => { try { const x = await api('bk.keys.status', {}, { quiet: true }); setKeys(x.sources); setAdmin(!!x.admin); } catch (e) { setFout(e.message); } };
  const timer = useRef(null);
  // Het ophalen loopt op de achtergrond; het scherm vraagt elke 2 s de stand op en vult zich per bron
  const laad = async (fresh) => {
    clearTimeout(timer.current);
    setFout('');
    try {
      const x = await api('bk.overzicht', { fresh: !!fresh }, { quiet: true });
      setD(x);
      if (x.busy) timer.current = setTimeout(() => laad(false), 2000);
    } catch (e) { setFout(e.message || String(e)); setD((o) => o || { customers: [], errors: {}, sources: [], progress: {} }); }
  };
  const laadChecks = async () => { try { const x = await api('bk.controles', {}, { quiet: true }); setChecks(x.checks); setOpslag(x.storage); } catch { setChecks([]); } };
  useEffect(() => { laadKeys(); laad(false); laadChecks(); return () => clearTimeout(timer.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Laatste controle per klant
  const laatste = useMemo(() => {
    const m = {};
    (checks || []).forEach((c) => { const k = sleutel(c.customer); if (!m[k] || c.at > m[k].at) m[k] = c; });
    return m;
  }, [checks]);

  if (!keys || !d) return <div className="klanten"><Loading text="Back-up openen..." /></div>;
  const geenSleutels = !keys.some((k) => k.set);
  if (geenSleutels) return <div className="klanten"><Msg kind="info">Het back-upoverzicht is nog niet gekoppeld aan Datto of Unitrends. De directie koppelt dit bij Instellingen &gt; Back-up.</Msg></div>;
  if (instellen && admin) return <div className="klanten"><Instellen keys={keys} onKlaar={() => { setInstellen(false); laadKeys(); laad(true); }} onTerug={geenSleutels ? null : () => setInstellen(false)} /></div>;

  const klanten = d.customers;
  const vandaagGedaan = (k) => laatste[sleutel(k.name)] && new Date(laatste[sleutel(k.name)].at).toDateString() === vandaagStr();
  const tel = { err: klanten.filter((k) => k.status === 'err').length, warn: klanten.filter((k) => k.status === 'warn').length,
    ok: klanten.filter((k) => k.status === 'ok').length, open: klanten.filter((k) => !vandaagGedaan(k)).length };
  const lijst = klanten.filter((k) => (filter === 'probleem' ? k.status === 'err' || k.status === 'warn' : filter === 'open' ? !vandaagGedaan(k)
    : filter === 'err' ? k.status === 'err' : filter === 'warn' ? k.status === 'warn' : filter === 'ok' ? k.status === 'ok' : true))
    .filter((k) => !q || `${k.name} ${k.items.map((i) => i.name).join(' ')}`.toLowerCase().includes(q.toLowerCase()));

  // Eén klik = OK. Alleen bij een afwijking (actie nodig, opgelost, opmerking) een venster.
  // De Autotask-registratie (intern ticket per medewerker per dag) gebeurt alleen als er een controle is gestart (zie de controlebalk).
  const afvinken = async (namen, afwijking = false) => {
    const r = afwijking ? await openModal((close) => <Afvinken namen={namen} close={close} />) : { result: 'OK', note: '' };
    if (!r) return;
    const nu = new Date().toISOString();
    setChecks((o) => [...namen.map((n) => ({ id: `nieuw-${n}`, customer: n, result: r.result, note: r.note, at: nu, by: 'jij' })), ...(o || [])]);
    setKies([]);
    const x = await act('bk.afvinken', { customers: namen, ...r }, { msg: 'Afvinken...' });
    if (x?.localOnly?.length) toast(`Let op: voor ${x.localOnly.length} klant(en) is de controle alleen op deze computer bewaard, want SharePoint werkte niet mee. Collega's zien die niet.`, 'o');
    laadChecks();
    setSessieTik((n) => n + 1);
  };
  // Onderdelen (bijv. alle apparaten in de Datto-organisatie van Justdata) toewijzen aan de echte klant
  const toewijzen = async (sleutels, naam) => {
    const klant = naam != null ? naam : await openModal((close) => <Toewijzen aantal={sleutels.length} namen={klanten.map((k) => k.name)} close={close} />);
    if (klant == null) return;
    const r = await act('bk.toewijzen', { keys: sleutels, customer: klant }, { msg: klant ? 'Toewijzen...' : 'Toewijzing opheffen...' });
    if (!r) return;
    setKiesItem([]);
    if (klant) {
      const doel = klanten.find((k) => sleutel(k.name) === sleutel(klant))?.name || klant;
      setOpen((o) => ({ ...o, [doel]: true }));
      toast(`${sleutels.length} onderdeel/onderdelen staan nu onder ${doel} (in Datto blijft alles hetzelfde).`, 'g');
    } else toast('Toewijzing opgeheven: weer onder de klant zoals in Datto.', 'g');
    if (r.state && r.state.customers?.length) setD(r.state); else laad(false);
  };
  const export_ = () => csv(`backup-overzicht-${new Date().toISOString().slice(0, 10)}.csv`, [
    ['Klant', 'Bron', 'Onderdeel', 'Soort', 'Status', 'Laatste geslaagde back-up', 'Laatste poging', 'Melding', 'Laatste controle', 'Door', 'Uitkomst'],
    ...klanten.flatMap((k) => k.items.map((i) => {
      const c = laatste[sleutel(k.name)] || {};
      return [k.name, i.source, i.name, i.kind, ST[i.status]?.[0] || i.status, tijd(i.lastOk), tijd(i.last), i.message, c.at ? dt(c.at) : '', c.by || '', c.result || ''];
    }))]);

  if (saas) return <Suspense fallback={<div className="hint">Laden...</div>}><SaasBeheer terug={() => setSaas(false)} /></Suspense>;
  return (
    <div className="klanten breed">
      {kies.length > 0 && <div className="sdq-bulk"><b>{kies.length} klant(en) gekozen</b>
        <Btn s v="p" icon={ClipboardCheck} onClick={() => afvinken(kies)}>Afvinken (OK)</Btn><Btn s onClick={() => afvinken(kies, true)}>Met afwijking...</Btn>
        <Btn s onClick={() => setKies([])}>Selectie opheffen</Btn></div>}
      <Hero icon={ShieldCheck} titel="Back-up" sub={<>{d.busy ? 'Bezig met ophalen...' : `Bijgewerkt om ${d.at}`} · afvinklijst {opslag === 'sharepoint' ? 'gedeeld in SharePoint' : 'op deze computer'}
          <div className="btns" style={{ marginTop: 6 }}>{Object.entries(d.progress || {}).map(([k, v]) => (
            <Chip key={k} k={v.status === 'klaar' ? 'g' : v.status === 'fout' ? 'r' : 'o'}>
              {v.status === 'bezig' ? <span className="spin" style={{ width: 10, height: 10, borderWidth: 2, display: 'inline-block', verticalAlign: -1, marginRight: 5 }} /> : null}
              {k.replace('Datto ', '')}{v.status === 'klaar' ? ` · ${v.count} · ${v.sec}s` : v.status === 'fout' ? ' · fout' : ''}</Chip>))}
            {admin && !keys.find((x) => x.key === 'unitrends')?.set && <Chip k="mu" title="Koppel UniView via Koppelingen">Unitrends: niet gekoppeld</Chip>}</div></>}
        acties={<><Btn icon={CloudUpload} onClick={() => pcBackup()} title="UniView back-up installeren op computers van een klant">Pc-back-up uitrollen</Btn><Btn icon={UserCheck} onClick={() => setSaas(true)} title="Datto SaaS Protection gelijk houden met de mailboxlicenties">SaaS per gebruiker</Btn><Btn onClick={export_}>CSV</Btn>
          <Btn icon={RefreshCw} disabled={d.busy} onClick={() => { laad(true); laadChecks(); }}>{d.busy ? 'Bezig...' : 'Vernieuwen'}</Btn></>}>
        <Tegel icon={ShieldCheck} label="Klanten" n={klanten.length} sub={`${klanten.reduce((s, k) => s + k.items.length, 0)} onderdelen`} on={filter === 'alle'} onClick={() => setFilter('alle')} />
        <Tegel icon={XCircle} label="Met fouten" n={tel.err} kleur={tel.err ? 'rd' : 'gr'} sub="mislukt of te oud" on={filter === 'err'} onClick={() => setFilter(filter === 'err' ? 'alle' : 'err')} />
        <Tegel icon={AlertTriangle} label="Met waarschuwing" n={tel.warn} kleur={tel.warn ? 'or' : 'gr'} sub="1-3 dagen oud of gedeeltelijk" on={filter === 'warn'} onClick={() => setFilter(filter === 'warn' ? 'alle' : 'warn')} />
        <Tegel icon={CheckCircle2} label="Alles goed" n={tel.ok} kleur="gr" on={filter === 'ok'} onClick={() => setFilter(filter === 'ok' ? 'alle' : 'ok')} />
        <Tegel icon={ClipboardCheck} label="Nog niet gecontroleerd" n={tel.open} kleur={tel.open ? 'or' : 'gr'} sub={`vandaag · ${klanten.length - tel.open} van ${klanten.length} afgevinkt`} on={filter === 'open'} onClick={() => setFilter(filter === 'open' ? 'alle' : 'open')} />
      </Hero>
      <ControleBalk tik={sessieTik} />
      {fout && <Msg kind="warn">{fout}</Msg>}
      {Object.entries(d.errors || {}).map(([k, v]) => <Msg key={k} kind="warn"><b>{k}:</b> {v}</Msg>)}

      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant of apparaat..." /></div>
        <label className="bk-alles"><input type="checkbox" checked={lijst.length > 0 && lijst.every((k) => kies.includes(k.name))}
          onChange={(e) => setKies(e.target.checked ? lijst.map((k) => k.name) : [])} />Alles selecteren ({lijst.length})</label>
        <span className="hint" style={{ margin: '0 0 0 auto' }}>Goed = geslaagd in de laatste 26 uur · waarschuwing = 26-72 uur of gedeeltelijk · fout = mislukt, ouder dan 3 dagen of offline</span>
      </div>
      <div className="cd-lijst">
        {!lijst.length && <div className="rk-leeg"><ShieldCheck size={34} /><b>{d.busy && !klanten.length ? 'Back-ups worden opgehaald' : 'Geen klanten in deze selectie'}</b>
          <span>{d.busy && !klanten.length ? 'Klanten verschijnen hier zodra de eerste bron klaar is.' : 'Kies een andere tegel of wis het zoeken.'}</span></div>}
        {lijst.map((k) => {
            const c = laatste[sleutel(k.name)];
            const isOpen = open[k.name];
            const gedaan = vandaagGedaan(k);
            const totaal = Math.max(1, k.items.length);
            const overig = (k.counts.unknown || 0) + (k.counts.paused || 0);
            return (
              <div key={k.name} className={`cd-kaart bk-kaart b-${k.status}${isOpen ? ' open' : ''}${kies.includes(k.name) ? ' gekozen' : ''}`}>
                <div className="cd-rij" onClick={() => setOpen((o) => ({ ...o, [k.name]: !o[k.name] }))}>
                  <input type="checkbox" checked={kies.includes(k.name)} onClick={(e) => e.stopPropagation()} onChange={(e) => setKies((x) => (e.target.checked ? [...x, k.name] : x.filter((y) => y !== k.name)))} />
                  <Avatar t={k.name} />
                  <span className="cd-naam"><b>{k.name}</b><small>{k.sources.map((x) => x.replace('Datto ', '')).join(', ')} · {k.items.length} onderde{k.items.length === 1 ? 'el' : 'len'}</small></span>
                  <span className="bk-status"><Chip k={ST[k.status]?.[1]}>{ST[k.status]?.[0]}</Chip></span>
                  <span className="bk-verdeling" title={`${k.counts.ok} goed · ${k.counts.warn} waarschuwing · ${k.counts.err} fout · ${overig} overig`}>
                    <span className="bk-balk">{[['ok', k.counts.ok], ['warn', k.counts.warn], ['err', k.counts.err], ['mu', overig]].filter(([, n]) => n > 0)
                      .map(([x, n]) => <i key={x} className={`v-${x}`} style={{ width: `${(n / totaal) * 100}%` }} />)}</span>
                    <small>{k.counts.ok > 0 && <em className="v-ok">{k.counts.ok} goed</em>}{k.counts.warn > 0 && <em className="v-warn">{k.counts.warn} waarsch.</em>}
                      {k.counts.err > 0 && <em className="v-err">{k.counts.err} fout</em>}{overig > 0 && <em className="v-mu">{overig} overig</em>}</small>
                  </span>
                  <span className="bk-controle">{c ? <><b className={`bk-uitkomst k-${KLEUR[c.result] || 'mu'}`}>{c.result}</b><small>{dt(c.at)} · {c.by}</small></> : <small>nog nooit gecontroleerd</small>}</span>
                  <span className="bk-acties" onClick={(e) => e.stopPropagation()}>
                    {gedaan ? <span className="bk-gedaan"><CheckCircle2 size={16} />vandaag gedaan</span> : <>
                      <Btn s icon={ClipboardCheck} onClick={() => afvinken([k.name])}>Afvinken</Btn>
                      <Btn s onClick={() => afvinken([k.name], true)} title="Afvinken met afwijking of opmerking">...</Btn></>}
                  </span>
                  {isOpen ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
                </div>
                {isOpen && (
                  <div className="cd-detail">
                    {(() => {
                      const eigen = k.items.map((i) => i.key).filter(Boolean);
                      const gekozen = eigen.filter((x) => kiesItem.includes(x));
                      const terug = k.items.filter((i) => i.origin && kiesItem.includes(i.key)).map((i) => i.key);
                      return (
                        <div className={`btns${gekozen.length || terug.length ? ' sdq-bulk' : ''}`} style={{ margin: '4px 0 8px', alignItems: 'center', minHeight: 32 }}>
                          <small className="hint" style={{ margin: 0 }}>{k.name === 'Nog geen klant gekozen' ? 'Van deze onderdelen kon de app niet zien van welke klant ze zijn. Selecteer ze en wijs ze toe; dat hoeft maar één keer en geldt voor iedereen.' : 'Hoort hier iets bij een andere klant? Selecteer het en wijs het toe; dat geldt daarna voor iedereen.'}{k.items.some((i) => (i.week || []).some((x) => x.s === '?')) && ' Gestreepte dagen zijn niet bekend: Datto geeft alleen de laatste back-ups door. De app onthoudt ze vanaf nu, dus na een week is dit compleet.'}</small>
                          {gekozen.length > 0 && <Btn s v="p" icon={UserCheck} onClick={() => toewijzen(gekozen)}>{gekozen.length} toewijzen aan klant...</Btn>}
                          {terug.length > 0 && <Btn s icon={Undo2} onClick={() => toewijzen(terug, '')}>{terug.length} terugzetten</Btn>}
                        </div>);
                    })()}
                    <table>
                      <thead><tr><th style={{ width: 28 }}><input type="checkbox" title="Alles selecteren" checked={k.items.length > 0 && k.items.every((i) => kiesItem.includes(i.key))}
                        onChange={(e) => setKiesItem((x) => (e.target.checked ? [...new Set([...x, ...k.items.map((i) => i.key)])] : x.filter((y) => !k.items.some((i) => i.key === y))))} /></th>
                        <th>Bron</th><th>Onderdeel</th><th>Status</th><th>Afgelopen week</th><th>Laatste geslaagd</th><th>Laatste poging</th><th>Melding</th><th /></tr></thead>
                      <tbody>{k.items.map((i, n) => (
                        <tr key={n}><td><input type="checkbox" checked={kiesItem.includes(i.key)} onChange={(e) => setKiesItem((x) => (e.target.checked ? [...x, i.key] : x.filter((y) => y !== i.key)))} /></td>
                          <td><small>{i.source}</small></td><td><b>{i.name}</b>{i.device && <><br /><small className="hint">{i.device}</small></>}
                          {i.origin && <><br /><small className="hint">toegewezen (in Datto: {i.origin})</small></>}</td>
                          <td><Chip k={ST[i.status]?.[1]}>{ST[i.status]?.[0] || i.status}</Chip></td><td><Week w={i.week} /></td><td><small>{!i.lastOk && i.lastPartial ? <span title="Laatste back-up waarin een deel van de onderdelen een back-up kreeg">deels: {tijd(i.lastPartial)}</span> : tijd(i.lastOk)}</small></td><td><small>{tijd(i.last)}</small></td>
                          <td><small>{i.message}</small> <button type="button" className="linkknop" onClick={() => bronUitleg({ ...i, customer: k.name })} title="Waar komt dit vandaan en hoe controleer je het?"><HelpCircle size={12} style={{ verticalAlign: '-2px' }} /> Uitleg</button></td>
                          <td>{i.restore && i.kind !== 'Appliance' && <Btn s icon={History} onClick={() => restoreStarten({ ...i, customer: k.name })} title="Restore starten (in de Datto-portal, met ticket en tijd)">Restore</Btn>}</td></tr>))}</tbody>
                    </table>
                    {[...new Set(k.items.filter((i) => i.saasId).map((i) => String(i.saasId)))].map((sid) => <SaasSeats key={sid} id={sid} klant={k.name} />)}
                    {[...new Set(k.items.filter((i) => i.source === 'Datto BCDR' && i.serial).map((i) => i.serial))].map((sn) => <BcdrExtra key={sn} serial={sn} naam={k.items.find((i) => i.serial === sn && i.kind === 'Appliance')?.name || `Datto-toestel ${sn}`} />)}
                    {c && c.note && <div className="hint">Laatste opmerking ({c.by}): {c.note}</div>}
                  </div>
                )}
              </div>
            );
          })}
      </div>
    </div>
  );
}

function Toewijzen({ aantal, namen, close }) {
  const [naam, setNaam] = useState('');
  return (
    <>
      <h3>{aantal === 1 ? 'Onderdeel' : `${aantal} onderdelen`} toewijzen aan klant</h3>
      <div className="hint" style={{ marginTop: 0 }}>Kies een bestaande klant of typ de naam. De toewijzing geldt voor alle collega's; daarna vink je deze klant los af.</div>
      <label className="f">Klant</label>
      <input list="bk-klanten" style={{ width: "100%" }} value={naam} onChange={(e) => setNaam(e.target.value)} placeholder="Naam van de klant" autoFocus
        onKeyDown={(e) => { if (e.key === 'Enter' && naam.trim()) close(naam.trim()); }} />
      <datalist id="bk-klanten">{[...new Set(namen)].sort().map((n) => <option key={n} value={n} />)}</datalist>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!naam.trim()} onClick={() => close(naam.trim())}>Toewijzen</button></div>
    </>);
}

function Afvinken({ namen, close }) {
  const [uitkomst, setUitkomst] = useState('Actie nodig');
  const [note, setNote] = useState('');
  return (
    <>
      <h3>Back-upcontrole afvinken</h3>
      <div className="hint" style={{ marginTop: 0 }}>{namen.length === 1 ? namen[0] : `${namen.length} klanten: ${namen.slice(0, 6).join(', ')}${namen.length > 6 ? ' ...' : ''}`}</div>
      <label className="f">Uitkomst</label>
      <div className="btns">{Object.keys(UITKOMST).map((u) => <Kies key={u} on={uitkomst === u} onClick={() => setUitkomst(u)}>{u}</Kies>)}</div>
      <label className="f">Opmerking (optioneel)</label>
      <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. agent herstart, back-up loopt weer" />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ result: uitkomst, note })}>Afvinken</button></div>
    </>
  );
}

// Instellingen > Back-up: de koppelingen (Datto, Unitrends) los van het overzicht
export function BackupKoppelingen() {
  const [keys, setKeys] = useState(null);
  const laad = () => api('bk.keys.status', {}, { quiet: true }).then((x) => setKeys(x.sources)).catch(() => setKeys([]));
  useEffect(() => { laad(); }, []);
  return keys ? <Instellen keys={keys} onKlaar={laad} onTerug={null} /> : <Loading text="Koppelingen ophalen..." />;
}

function Instellen({ keys, onKlaar, onTerug }) {
  const [waarden, setWaarden] = useState({});
  const zet = (bron, veld, v) => setWaarden((o) => ({ ...o, [bron]: { ...(o[bron] || {}), [veld]: v } }));
  const opslaan = async (bron) => {
    const w = waarden[bron] || {};
    if (!w.a || !w.b) return toast('Vul beide velden in.', 'e');
    if (await act('bk.keys.set', { source: bron, a: w.a, b: w.b }, { msg: 'Verbinding testen en opslaan...' })) { setWaarden((o) => ({ ...o, [bron]: {} })); onKlaar(); }
  };
  const weg = async (bron) => { if (await ask('Sleutels voor deze koppeling verwijderen? Dit geldt voor alle collega\'s: niemand ziet deze back-ups dan nog in de app.', 'Verwijderen', true)) { await act('bk.keys.delete', { source: bron }); onKlaar(); } };
  return (
    <>
      <div className="headrow"><h2 style={{ margin: 0 }}>Back-up: koppelingen</h2>{onTerug && <Btn s onClick={onTerug}>Terug naar overzicht</Btn>}</div>
      <p className="sub">Eén keer koppelen is genoeg: de sleutels worden eerst getest en daarna gedeeld met alle Justdata-collega's via een verborgen lijst op de Justdata-SharePoint. Collega's zien het back-upoverzicht dan direct, zonder zelf iets in te vullen. De sleutels komen nooit in het logboek. Vervangen of verwijderen geldt voor iedereen.</p>
      {keys.map((k) => (
        <Card key={k.key} title={k.name} icon={KeyRound} right={k.set ? <Chip k="g">ingesteld</Chip> : <Chip k="mu">niet ingesteld</Chip>}>
          <div className="hint" style={{ marginTop: 0 }}>{k.help}</div>
          <div className="row">{k.fields.map((f) => (
            <div key={f.key}><label className="f">{f.label}</label>
              <input type="password" autoComplete="off" value={(waarden[k.key] || {})[f.key] || ''} onChange={(e) => zet(k.key, f.key, e.target.value)} placeholder={k.set ? '(ongewijzigd)' : ''} /></div>))}
          </div>
          <div className="btns" style={{ marginTop: 10 }}><Btn v={k.set ? '' : 'p'} onClick={() => opslaan(k.key)}>{k.set ? 'Vervangen' : 'Testen en opslaan'}</Btn>
            {k.set && <Btn v="dl" onClick={() => weg(k.key)}>Verwijderen</Btn>}</div>
        </Card>
      ))}
    </>
  );
}

// Back-upcontrole als werksessie: starten maakt één intern Autotask-ticket; afvinken verzamelt alleen; afronden zet
// alle afgevinkte klanten in één notitie, boekt de totale tijd (start tot afronden, per kwartier naar boven) en sluit het ticket.
function ControleBalk({ tik }) {
  const [s, setS] = useState(undefined);
  const [nu, setNu] = useState(Date.now());
  const laad = async () => { try { const r = await api('at.bk.status', {}, { quiet: true }); setS(r.configured ? (r.session ? { ...r.session, t: Date.now() } : null) : null); } catch { setS(null); } };
  useEffect(() => { laad(); }, [tik]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setInterval(() => setNu(Date.now()), 30000); return () => clearInterval(t); }, []);
  if (s === undefined) return null;
  const start = async () => { const r = await act('at.bk.start', {}, { msg: 'Back-upcontrole starten (ticket aanmaken)...' }); if (r) setS({ ...r.session, t: Date.now() }); };
  const stop = async (cancel) => {
    if (cancel ? !(await ask('Back-upcontrole stoppen zonder tijd te boeken? Het ticket wordt afgesloten.', 'Stoppen', true))
      : !(await ask(`Back-upcontrole afronden? ${s.items.length} klant(en) en ${s.afgerond} min worden geboekt op ticket ${s.ticket}, daarna wordt het ticket afgesloten.`, 'Afronden en boeken'))) return;
    if (await act('at.bk.stop', { cancel: !!cancel }, { msg: cancel ? 'Stoppen...' : 'Boeken in Autotask...' })) laad();
  };
  if (!s) {
    return (
      <div className="ticketbalk" style={{ marginBottom: 10 }}>
        <Timer size={16} /><span className="tb-t" style={{ flex: 1 }}>Geen back-upcontrole gestart. <small className="hint">Start eerst, dan wordt de tijd van alles wat je afvinkt in één intern ticket geboekt.</small></span>
        <Btn s v="p" icon={Play} onClick={start}>Back-upcontrole starten</Btn>
      </div>);
  }
  const min = s.minuten + Math.max(0, Math.floor((nu - s.t) / 60000));
  return (
    <div className="ticketbalk" style={{ marginBottom: 10, borderColor: 'var(--gr)' }}>
      <Timer size={16} style={{ color: 'var(--gr)' }} />
      <span className="tb-t" style={{ flex: 1 }}><b>Back-upcontrole loopt</b> sinds {s.sinds} · ticket {s.ticket} · {s.items.length} klant(en) afgevinkt · {min} min</span>
      <Btn s v="p" icon={Square} onClick={() => stop(false)} disabled={!s.items.length}>Afronden en boeken</Btn>
      <Btn s onClick={() => stop(true)}>Stoppen</Btn>
    </div>);
}
