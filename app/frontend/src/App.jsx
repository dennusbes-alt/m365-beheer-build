import { Suspense, lazy, useCallback, useEffect, useRef, useState, useLayoutEffect } from 'react';
import { KlusDock } from './Klus.jsx';
import { HeartHandshake, Wallpaper, FileSearch, ClipboardCheck, Tag, LockKeyhole, Megaphone, Network, Headset, CalendarCheck, Printer, FileKey2, Blocks, ArrowLeftRight, Building2, CalendarDays, Download, History, KeyRound, LayoutGrid, MonitorSmartphone, ShieldCheck, Sparkles, BarChart3, Bell, Receipt, CalendarClock, BriefcaseBusiness, TrendingUp, UserMinus, UserPlus, Users, UsersRound, X, Fingerprint, Globe, Mail, ShieldAlert, Rocket, AtSign, Wrench, Truck, HeartPulse, Palette, Workflow, MailX, ShieldHalf, Laptop, UserCheck, Bot, Stethoscope, Archive, DatabaseBackup, Ticket, MailCheck, SlidersHorizontal, AppWindow, LogIn, FolderLock, Package, BookOpen, ListTodo, Settings, GraduationCap, MonitorUp, CheckIcon, Presentation, TabletSmartphone } from 'lucide-react';
import logoWit from './assets/logo-wit.png';   // v2.161: inlogscherm in het Justdata-donkerblauw (zoals het tv-aanmeldscherm)
import { act, api, bye, kijkOpen, ping, setTenant, startOpen } from './api.js';
import { Msg, Overlays, ask, busyText, openModal, toast } from './overlays.jsx';
import { AppCtx, doorgeven, openBedrijf, openTicket, resetCache, zetTab } from './store.jsx';
import { MeldingenKnop, useMeldingCentrum } from './Meldingen.jsx';
import Zoeken from './Zoeken.jsx';
import { FUNCTIES } from './functies.js';
import { Btn, Loading } from './ui.jsx';
import { loginFout } from './fouten.js';
import { menselijk } from './fouten.js';
import { AppLayout, Breadcrumbs, Foutgrens } from './Layout.jsx';
import Klanten from './Klanten.jsx';
// Meekijkbalk uitgesteld: Rmm.jsx trekt Datto RMM/EDR-code mee die bij het starten niet nodig is
const MeekijkBalk = lazy(() => import('./Rmm.jsx').then((m) => ({ default: m.MeekijkBalk })));
import { InlogMelding } from './InlogMelding.jsx';
import { AanmeldBalk } from './Aanmelden.jsx';
import { BedrijfVensterHost, TicketVensterHost, vensterVooraf } from './Vensters.jsx';
import { verversen, zetScherm } from './verversen.js';
import Dashboard from './Dashboard.jsx';
import ActiefTicket from './ActiefTicket.jsx';
import SnelTicketKnop from './SnelTicket.jsx';
import { DeclareerKnop } from './DeclareerKnop.jsx';
import { KlokBalk } from './Klok.jsx';
import { QueueKnop } from './QueueKnop.jsx';
import { useMeldingen } from './useMeldingen.js';
import { TicketBalk } from './Autotask.jsx';
import { toegangControleren } from './ToegangCheck.jsx';

// Startscherm-onderdelen: pas laden als je ze opent (snelle start); na het inloggen op de achtergrond alvast (START_IMPORTS)
const START_IMPORTS = {
  servicedesk: () => import('./Servicedesk.jsx'), bedrijven: () => import('./Bedrijven.jsx'), projecten: () => import('./Projecten.jsx'),
  documentatie: () => import('./Documentatie.jsx'), voorraad: () => import('./Voorraad.jsx'), backup: () => import('./Backup.jsx'),
  dmarc: () => import('./Dmarc.jsx'), edr: () => import('./Edr.jsx'), winupdates: () => import('./WinUpdates.jsx'), unifi: () => import('./Unifi.jsx'), siem: () => import('./Siem.jsx'), darkweb: () => import('./DarkWeb.jsx'), bullphish: () => import('./BullPhish.jsx'), sales: () => import('./Sales.jsx'), management: () => import('./Management.jsx'),
  facturatie: () => import('./Facturatie.jsx'), pax8: () => import('./Pax8Inkoop.jsx'), instellingen: () => import('./Instellingen.jsx'), declaraties: () => import('./Declaraties.jsx'), wachtwoord: () => import('./Wachtwoordmanager.jsx'),
  baselines: () => import('./Baselines.jsx'), tevredenheid: () => import('./Klanttevredenheid.jsx'), portaal: () => import('./Portaal.jsx'), controle: () => import('./Controle.jsx'),
  timesheet: () => import('./Timesheet.jsx'), rmm: () => import('./Rmm.jsx').then((m) => ({ default: m.Apparaten })),
};
const [Servicedesk, Bedrijven, Projecten, Documentatie, Voorraad, Backup, Dmarc, Edr, Siem, DarkWeb, BullPhish, Sales, Management, Facturatie, Instellingen, Declaraties, Pax8Inkoop, Unifi, WinUpdates, Wachtwoordmanager] =
  ['servicedesk', 'bedrijven', 'projecten', 'documentatie', 'voorraad', 'backup', 'dmarc', 'edr', 'siem', 'darkweb', 'bullphish', 'sales', 'management', 'facturatie', 'instellingen', 'declaraties', 'pax8', 'unifi', 'winupdates', 'wachtwoord'].map((k) => lazy(START_IMPORTS[k]));
const [TimesheetStart, RmmStart, Baselines, Controle, Klanttevredenheid, Portaal] = ['timesheet', 'rmm', 'baselines', 'controle', 'tevredenheid', 'portaal'].map((k) => lazy(START_IMPORTS[k]));   // v2.157: eigen plek in het menu (was een tabblad van Servicedesk)
// Onderdelen die vroeger een Servicedesk-tabblad waren: oude links (meldingen, zoekfuncties, koppelingen) gaan naar de nieuwe plek
const SD_NAAR_START = { timesheet: 'timesheet', apparaten: 'rmm' };
const ServicedeskIcon = Headset;
const Scherm = lazy(() => import('./Scherm.jsx'));   // dashboard op de tv (v2.129.0)
const SchermLogin = lazy(() => import('./Scherm.jsx').then((m) => ({ default: m.SchermLogin })));
const Mark = lazy(() => import('./Mark.jsx'));   // AI companion (v2.100), pas geladen na het inloggen
export const startVooraf = () => {   // als het rustig is: alles alvast inladen, zodat wisselen direct gaat
  const doe = () => {
    Object.values(START_IMPORTS).forEach((f) => f()); vensterVooraf();
    // Servicedesk en de eigen queue alvast ophalen: openen is dan direct (de server onthoudt het antwoord)
    api('sd.opties', {}, { quiet: true, achter: true }).then((o) => { if (o?.rol?.ingericht) api('sd.queue', { level: o.rol.niveau === 'l2' ? 'l2' : 'l1' }, { quiet: true, achter: true }).catch(() => {}); }).catch(() => {});
  };
  if (window.requestIdleCallback) window.requestIdleCallback(doe, { timeout: 4000 }); else setTimeout(doe, 2500);
};

// Schermen worden apart geladen (snellere start) en direct na het kiezen van een klant op de achtergrond voorgeladen
const VIEW_IMPORTS = [
  () => import('./views/Gebruikers.jsx'), () => import('./views/NieuweGebruiker.jsx'), () => import('./views/UitDienst.jsx'),
  () => import('./views/Licenties.jsx'), () => import('./views/Agenda.jsx'), () => import('./views/Groepen.jsx'),
  () => import('./views/Opruimen.jsx'), () => import('./views/Apparaten.jsx'), () => import('./views/Authenticatie.jsx'),
  () => import('./views/Exchange.jsx'), () => import('./views/Bedreiging.jsx'), () => import('./views/SharePoint.jsx'),
  () => import('./views/Autopilot.jsx'), () => import('./views/Domeinen.jsx'),
  () => import('./views/Migratie.jsx'), () => import('./views/Health.jsx'), () => import('./views/Huisstijl.jsx'),
  () => import('./views/Automatisering.jsx'), () => import('./views/Afwezig.jsx'), () => import('./views/SecureScore.jsx'),
  () => import('./views/ComplianceApparaten.jsx'), () => import('./views/ComplianceGebruikers.jsx'),
  () => import('./views/Copilot.jsx'), () => import('./views/Nen7510.jsx'), () => import('./views/Archief.jsx'),
];
const [Gebruikers, NieuweGebruiker, UitDienst, Licenties, Agenda, Groepen, Opruimen, Apparaten, Authenticatie, ExchangeView, Bedreiging, SharePoint, Autopilot, Domeinen, MigratieView, Health, Huisstijl, Automatisering, Afwezig, SecureScore, ComplianceApparaten, ComplianceGebruikers, CopilotView, Nen7510, ArchiefView] =
  VIEW_IMPORTS.map((f) => lazy(f));
const Auditlog = lazy(() => import('./views/M365Extra.jsx'));
const intune = () => import('./views/Intune.jsx');
VIEW_IMPORTS.push(intune);
const Standaardinrichting = lazy(() => import('./views/Standaard.jsx'));
const MacStandaard = lazy(() => import('./views/MacStandaard.jsx'));
const Kiosk = lazy(() => import('./views/Kiosk.jsx'));
const Achtergrond = lazy(() => import('./views/Achtergrond.jsx'));
const Tablets = lazy(() => import('./views/Tablets.jsx'));
const M365Standaard = lazy(() => import('./views/M365Standaard.jsx'));
const Hardening = lazy(() => import('./views/Hardening.jsx'));
const LabelsView = lazy(() => import('./views/Labels.jsx'));
const PrintersView = lazy(() => import('./views/Printers.jsx'));
const AiBeheerView = lazy(() => import('./views/AiBeheer.jsx'));
const Aankondigingen = lazy(() => import('./Aankondigen.jsx'));
const Profielen = lazy(() => intune().then((m) => ({ default: m.Profielen })));
const IntuneApps = lazy(() => intune().then((m) => ({ default: m.Apps })));
const mappenImport = () => import('./views/Mappen.jsx');
VIEW_IMPORTS.push(mappenImport);
const Mappen = lazy(mappenImport);
const Inschrijving = lazy(() => intune().then((m) => ({ default: m.Inschrijving })));
const caImport = () => import('./views/Voorwaardelijk.jsx');
VIEW_IMPORTS.push(caImport);
const Voorwaardelijk = lazy(caImport);
const printImport = () => import('./views/Printen.jsx');
VIEW_IMPORTS.push(printImport);
const Printen = lazy(printImport);
const appsImport = () => import('./views/Apps.jsx');
VIEW_IMPORTS.push(appsImport);
const AppRegistraties = lazy(() => appsImport().then((m) => ({ default: m.AppRegistraties })));
const EnterpriseApps = lazy(() => appsImport().then((m) => ({ default: m.EnterpriseApps })));

const MENU = [
  ['Gebruikers', [
    ['users', 'Gebruikers beheren', Users, Gebruikers],
    ['nieuw', 'Nieuwe gebruiker', UserPlus, NieuweGebruiker],
    ['uit', 'Medewerker uit dienst', UserMinus, UitDienst],
    ['uitleg', 'Uitleg aan medewerkers', Megaphone, Aankondigingen],
  ]],
  ['Tenant', [
    ['lic', 'Licenties', KeyRound, Licenties],
    ['opruim', 'Inactieve gebruikers', Sparkles, Opruimen],
    ['auth', 'Authenticatiemethoden', Fingerprint, Authenticatie],
    ['ca', 'Voorwaardelijke toegang', ShieldCheck, Voorwaardelijk],
    ['appreg', 'App-registraties', FileKey2, AppRegistraties],
    ['entapps', 'Enterprise-apps', Blocks, EnterpriseApps],
    ['domeinen', 'Domeinen', AtSign, Domeinen],
    ['huisstijl', 'Huisstijl aanmeldpagina', Palette, Huisstijl],
  ]],
  ['Samenwerken', [
    ['agenda', 'Agendarechten', CalendarDays, Agenda],
    ['groepen', 'Groepen en postvakken', UsersRound, Groepen],
    ['sharepoint', 'SharePoint', Globe, SharePoint],
    ['spmappen', 'Mapmachtigingen', FolderLock, Mappen],
  ]],
  ['E-mail', [
    ['exchange', 'Exchange', Mail, ExchangeView],
    ['afwezig', 'Afwezigheid en doorsturen', MailX, Afwezig],
    ['archief', 'Archief en retentie', Archive, ArchiefView],
    ['bedreiging', 'Bedreigingsbeheer', ShieldAlert, Bedreiging],
  ]],
  ['Apparaten', [
    ['istandaard', 'Standaardinrichting', ClipboardCheck, Standaardinrichting],
    ['macstandaard', 'Standaardinrichting Mac', Laptop, MacStandaard],
    ['achtergrond', 'Bureaubladachtergrond', Wallpaper, Achtergrond],
    ['kiosk', 'Kioskcomputers', Presentation, Kiosk],
    ['tablets', 'Android-tablets', TabletSmartphone, Tablets],
    ['apparaten', 'Apparaten (Intune)', MonitorSmartphone, Apparaten],
    ['autopilot', 'Autopilot', Rocket, Autopilot],
    ['iprofielen', 'Configuratieprofielen', SlidersHorizontal, Profielen],
    ['iapps', 'Apps', AppWindow, IntuneApps],
    ['iinschrijving', 'Inschrijving en Windows Hello', LogIn, Inschrijving],
    ['printers', 'Printers: status en uitrol', Printer, PrintersView],
    ['print', 'Universal Print', Printer, Printen],
  ]],
  ['Compliance', [
    ['auditlog', 'Auditlog', FileSearch, Auditlog],
    ['securescore', 'Secure Score', ShieldHalf, SecureScore],
    ['capparaten', 'Apparaten', Laptop, ComplianceApparaten],
    ['cgebruikers', 'Gebruikers en MFA', UserCheck, ComplianceGebruikers],
    ['copilot', 'Copilot-readiness', Bot, CopilotView],
    ['nen7510', 'NEN 7510', Stethoscope, Nen7510],
    ['cstandaard', 'Inrichting NEN 7510 / NIS2', ClipboardCheck, M365Standaard],
    ['hardening', 'Tenanthardening', ShieldCheck, Hardening],
    ['labels', 'Gevoeligheidslabels', Tag, LabelsView],
    ['aibeheer', 'AI buiten Copilot', Bot, AiBeheerView],
  ]],
  ['Migratie', [
    ['migratie', 'Migratie', Truck, MigratieView],
  ]],
  ['Automatisering', [
    ['automatisering', 'Automatisering', Workflow, Automatisering],
  ]],
  ['Health', [
    ['health', 'Servicestatus', HeartPulse, Health],
  ]],
];
// Welke gegevens een scherm direct nodig heeft: die worden opgehaald zodra je het menu-item aanwijst
const VOORAF = {
  users: [['users'], ['skus']], nieuw: [['users'], ['skus'], ['groups.list', { fresh: false }], ['shared.list']], uit: [['users']],
  lic: [['skus'], ['users']], auth: [['auth.methods']], ca: [['ca.list']], print: [['print.overzicht']], appreg: [['apps.list']], entapps: [['apps.list']], domeinen: [['dom.list']], agenda: [['cal.mailboxes']],
  groepen: [['groups.list', { fresh: false }]], sharepoint: [['sp.sites', { fresh: false }]], bedreiging: [['threat.list', { kind: 'spam' }]], opruim: [['skus'], ['inactive', { days: 90 }]],
  istandaard: [['std.stand', { fresh: false }]], macstandaard: [['mstd.stand', { fresh: false }]], kiosk: [['kiosk.stand', { fresh: false }]], tablets: [['tablet.stand', { fresh: false }]], apparaten: [['dev.list', { fresh: false }]], autopilot: [['ap.list', { fresh: false }]], iprofielen: [['in.profiles', { fresh: false }]], iapps: [['in.apps', { fresh: false }]], iinschrijving: [['in.enroll', { fresh: false }]], migratie: [['mig.batches']],
  health: [['health.overview']], huisstijl: [['brand.get']], automatisering: [['auto.blokken'], ['auto.lijst']],
  afwezig: [['users'], ['shared.list']], securescore: [['ss.list']], capparaten: [['cd.devices']], cgebruikers: [['cu.users']], copilot: [['rd.copilot']], archief: [['ret.list']], nen7510: [['rd.nen']], cstandaard: [['cstd.stand', { profile: 'nen', fresh: false }]], hardening: [['th.catalogus'], ['th.stand']], labels: [['lab.stand']], printers: [['prt.status', { fresh: false }]], aibeheer: [['ai.stand']],
};
const vooraf = (k) => (VOORAF[k] || []).forEach(([n, b]) => act(n, b || {}, { nobusy: true, quiet: true }));
const VIEWS = Object.fromEntries(MENU.flatMap(([, items]) => items.map(([k, , , C]) => [k, C])));

// v2.161: het echte startscherm in de Justdata-kleursignatuur (donkerblauw verloop, wit logo, cyaan knop 'Nu aanmelden'),
// met de twee stappen en bij een fout een nette melding in gewone taal (technische tekst inklapbaar voor de app-beheerder).
function Login({ onDone, versie }) {
  const [stap, setStap] = useState(0);
  const [fout, setFout] = useState(null);
  const start = async () => {
    setFout(null); setStap(1);
    try {
      const r = await api('auth.login', {}, { nobusy: true, quiet: true });
      setStap(3);
      onDone(r.user);
    } catch (e) { setFout(loginFout(e?.techniek || e?.message)); setStap(0); }
  };
  const S = ({ n, t, d }) => (
    <li className={'jdl-stap' + (stap > n ? ' klaar' : stap >= n && stap ? ' bezig' : '')}>
      <span className="jdl-nr">{stap > n ? <CheckIcon size={15} /> : n}</span>
      <span className="jdl-st"><b>{t}</b><small>{d}</small></span>
      {stap === n && <span className="jdl-spin" aria-label="Bezig" />}
    </li>
  );
  return (
    <main className="jdlogin">
      <div className="jdl-box">
        <img src={logoWit} alt="Justdata" className="jdl-logo" />
        <h1>Justdata beheer</h1>
        <p className="jdl-sub">Log in met je Justdata-account. Daarna kies je de klant die je wilt beheren.</p>
        <ol className="jdl-stappen">
          <S n={1} t="Inloggen bij Microsoft" d="In je browser, met je Justdata-beheerdersaccount" />
          <S n={2} t="Exchange Online" d="Meestal automatisch, zonder opnieuw je wachtwoord" />
        </ol>
        {stap
          ? <p className="jdl-wacht" role="status">Rond het inloggen af in het browservenster dat nu opent en kom daarna hier terug.</p>
          : <button type="button" className="jdl-knop" autoFocus onClick={start}>Nu aanmelden</button>}
        {fout && (
          <div className="jdl-fout" role="alert">
            <ShieldAlert size={20} />
            <div><b>{fout.titel}</b><span>{fout.uitleg}</span>
              {fout.detail && <details><summary>Details voor de app-beheerder</summary><code>{fout.detail}</code></details>}</div>
          </div>)}
        <p className="jdl-stil">Er wordt niets opgeslagen op deze computer. Als je het programma sluit, ben je automatisch afgemeld.</p>
        {versie && <p className="jdl-stil jdl-versie">Versie {versie}</p>}
      </div>
    </main>
  );
}

function Activiteit({ onClose }) {
  const [items, setItems] = useState(null);
  useEffect(() => { act('activity', {}, { nobusy: true }).then((d) => setItems(d ? d.items : [])); }, []);
  return (
    <div className="drawer" role="dialog">
      <header><History size={18} /><h3>Activiteit in deze sessie</h3><Btn s onClick={onClose} icon={X} title="Sluiten (Esc)" aria-label="Sluiten" /></header>
      <div className="items">
        {!items ? <Loading /> : !items.length ? <p className="hint">Nog geen acties uitgevoerd.</p> : items.map((a, i) => (
          <div key={i} className={'act' + (/^FOUT/.test(a.text) ? ' fout' : '')}>
            <time>{a.t}</time>
            <div><div className="tn">{a.tenant}</div><div>{a.text}</div></div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function App() {
  // Bulkbalken (na aanvinken) plakken onder de vaste tabbladenbalk van het startscherm: hoogte als CSS-variabele --kop-h
  const kopRef = useRef(null);
  useEffect(() => {
    let raf = 0; let vorige = -1; let gevolgd = null;
    const meet = () => {
      raf = 0;
      const el = kopRef.current && kopRef.current.isConnected ? kopRef.current : null;
      if (el && el !== gevolgd) { ro.observe(el); gevolgd = el; }
      const h = el ? el.offsetHeight : 0;
      if (h !== vorige) { vorige = h; document.documentElement.style.setProperty('--kop-h', `${h}px`); }
    };
    const zet = () => { if (!raf) raf = requestAnimationFrame(meet); };   // hooguit één keer per beeld, alleen bij verandering
    const ro = new ResizeObserver(zet);
    const mo = new MutationObserver(zet);
    mo.observe(document.getElementById('root') || document.body, { childList: true });
    const x = setInterval(zet, 1500);   // de tabbladenbalk komt en gaat met het startscherm (licht: alleen meten)
    zet();
    return () => { ro.disconnect(); mo.disconnect(); clearInterval(x); cancelAnimationFrame(raf); };
  }, []);

  const [fase, setFase] = useState('boot');   // boot | login | klanten | app
  const [user, setUser] = useState(null);
  const [klanten, setKlanten] = useState(null);
  const [tv, setTv] = useState(null);   // Linux: aanmelden in dit venster zelf
  // Eerste scherm: technisch beheer (klant kiezen), back-up, e-mailbeveiliging, management of Autotask; keuze onthouden
  const [appBeheer, setAppBeheer] = useState(false);
  const [justdata, setJustdata] = useState(false);   // Back-up, e-mailbeveiliging en Autotask alleen met een Justdata-login
  const [directie, setDirectie] = useState(false);   // Management alleen voor de directie
  const [billing, setBilling] = useState(false);     // Facturatie alleen voor wie facturen goedkeurt
  const [sales, setSales] = useState(false);         // Sales: invoeren (sales) of inzien + project maken (beheerder)
  const [administratie, setAdministratie] = useState(false);   // declaraties afhandelen
  const [pax8Inkoop, setPax8Inkoop] = useState(false);         // Pax8: bestellen, klantenoverzicht, bestelhistorie (vier vaste personen)
  const [alleenAdm, setAlleenAdm] = useState(false);           // de administratie zonder Autotask: alleen Facturatie en Declaraties
  useEffect(() => {
    if (!user || user.scherm) { setAppBeheer(false); setJustdata(false); setDirectie(false); setBilling(false); setSales(false); setPax8Inkoop(false); setAdministratie(false); setAlleenAdm(false); return; }
    // v2.169.3: 'onzeker' = de gedeelde instelling (wie is de administratie) was nog niet te lezen. Dan opnieuw vragen: anders miste de
    // administratie de hele sessie Facturatie.
    let weg = false; let klok = 0; let poging = 0;
    const later = () => {
      if (weg) return;
      poging += 1;
      if (poging === 4) toast('Je rechten zijn nog niet opgehaald (de verbinding hapert). De app probeert het vanzelf opnieuw.', 'warn');
      klok = setTimeout(vraag, [1500, 3000, 6000, 10000][poging - 1] || 20000);
    };
    const vraag = () => api('app.rol', {}, { quiet: true }).then((x) => { if (weg) return; if (!x || x.onzeker) later(); setAppBeheer(!!(x && x.admin)); setJustdata(!!(x && x.justdata)); setDirectie(!!(x && x.directie)); setBilling(!!(x && x.billing)); setSales(!!(x && x.sales)); setPax8Inkoop(!!(x && x.pax8Inkoop));
      setAdministratie(!!(x && x.administratie)); setAlleenAdm(!!(x && x.alleenAdministratie)); if (x && x.alleenAdministratie) setEersteState('declaraties'); })
      .catch(() => { if (weg) return; setAppBeheer(false); setJustdata(false); setDirectie(false); setBilling(false); setSales(false); later(); });
    vraag();
    return () => { weg = true; clearTimeout(klok); };
  }, [user]); // eslint-disable-line react-hooks/exhaustive-deps
  const [projectGen, setProjectGen] = useState(0);   // opnieuw openen van Projecten met een gekozen project (vanuit Sales)
  // Meldingen van nieuwe servicedesktickets (alleen voor de triage-verantwoordelijken; de backend zegt of je dat bent)
  const meldingen = useMeldingen(justdata);
  const [eerste0, setEersteState] = useState('dashboard');   // start altijd op Mijn dag (persoonlijk dashboard)
  const eerste = alleenAdm ? (['facturatie', 'voorraad', 'controle'].includes(eerste0) ? eerste0 : 'declaraties') : eerste0 === 'dashboard' && !justdata ? 'technisch' : eerste0;
  const setEerste = (v) => { setEersteState(v); try { localStorage.setItem('m365-eerste', v); } catch { /* geen opslag */ } };
  const [info, setInfo] = useState(null);
  const [view, setView] = useState('users');
  const [actOpen, setActOpen] = useState(false);
  const [gen, setGen] = useState(0);           // verhoogt bij klantwissel: schermen starten opnieuw
  const [versie, setVersie] = useState('');
  const [update, setUpdate] = useState(null);
  const [ververst, setVerversen] = useState(false);
  // een ander scherm begint altijd bovenaan (anders mis je wat daar staat, zoals een waarschuwing)
  useLayoutEffect(() => { document.querySelectorAll('.shell-inhoud, .body, .main').forEach((e) => { e.scrollTop = 0; }); }, [eerste0, view, fase, gen]);

  useEffect(() => {   // verversen (Ctrl+R / F5): terug naar dit scherm
    zetScherm(fase === 'app' && info?.tenantId ? `m365:${info.tenantId}:${view}` : fase === 'klanten' ? `start:${eerste}` : '');
  }, [fase, info, view, eerste]);
  // Terugknop (v2.124): geschiedenis van geopende schermen (startscherm-tabblad of Microsoft 365-scherm bij een klant), max. 50.
  const geschiedenis = useRef([]);
  const plekNu = fase === 'app' && info?.tenantId ? `m365:${info.tenantId}:${view}` : fase === 'klanten' ? `start:${eerste}` : '';
  useEffect(() => {
    if (!plekNu) return;
    const h = geschiedenis.current;
    // de eerste seconden na het opstarten (rol nog onbekend, scherm wordt hersteld) vervangen in plaats van een stap toevoegen
    if (h.length <= 1 && Date.now() - (geschiedenis.t0 || (geschiedenis.t0 = Date.now())) < 4000) h.splice(0, h.length, plekNu);
    else if (h[h.length - 1] !== plekNu) { h.push(plekNu); if (h.length > 50) h.shift(); }
    window.__jdKanTerug = h.length > 1;
    window.dispatchEvent(new CustomEvent('jd-kan-terug', { detail: h.length > 1 }));
  }, [plekNu]);
  const terugNaar = () => {
    const h = geschiedenis.current;
    if (h.length < 2) return;
    h.pop();
    const doel = h[h.length - 1];
    window.__jdKanTerug = h.length > 1;
    window.dispatchEvent(new CustomEvent('jd-kan-terug', { detail: h.length > 1 }));
    const [soort, a, b] = doel.split(':');
    if (soort === 'start') { setEerste(a); setFase('klanten'); }
    else if (soort === 'm365') {
      if (info && info.tenantId === a) { setView(b); setFase('app'); }
      else window.dispatchEvent(new CustomEvent('jd-m365-open', { detail: { tid: a, view: b } }));
    }
  };
  useEffect(() => {   // Alt+pijl links en de terugknop van de muis (knop 4)
    const toets = (e) => { if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); window.__jdTerug && window.__jdTerug(); } };
    const muis = (e) => { if (e.button === 3) { e.preventDefault(); window.__jdTerug && window.__jdTerug(); } };
    window.addEventListener('keydown', toets);
    window.addEventListener('mouseup', muis);
    return () => { window.removeEventListener('keydown', toets); window.removeEventListener('mouseup', muis); };
  }, []);
  const wachtM365 = useRef(null);   // tweede venster op een Microsoft 365-scherm: openen zodra het klantenoverzicht er is
  const [m365Gen, setM365Gen] = useState(0);
  useEffect(() => {
    if (!wachtM365.current || !klanten) return undefined;
    const x = wachtM365.current; wachtM365.current = null;
    const t = setTimeout(() => window.dispatchEvent(new CustomEvent('jd-m365-open', { detail: x })), 150);
    return () => clearTimeout(t);
  }, [klanten, m365Gen]);
  useEffect(() => {   // tweede venster (middenklik): direct de gevraagde klantkaart / het ticket openen
    if (fase === 'login' || fase === 'boot') return undefined;
    const p = kijkOpen();
    if (!p || (!justdata && !p.startsWith('m365:'))) return undefined;   // Justdata-onderdelen pas als de rol bekend is
    const o = startOpen();
    const [soort, a, b, c] = o.split(':');
    const sub = (x) => { if (!x || !x.includes('.')) return null; const [sch, tab] = x.split('.'); zetTab(sch, tab); if (sch === 'servicedesk') { try { localStorage.setItem('sd.tab', tab); } catch { /* geen opslag */ } } return [sch, tab]; };
    setTimeout(() => {   // niet afbreken als de rol net binnenkomt: het doel is al uitgelezen
      if (soort === 'bedrijf') openBedrijf(+a, b);
      else if (soort === 'ticket') openTicket(+a);
      else if (soort === 'taak') window.dispatchEvent(new CustomEvent('jd-taak', { detail: { projectId: +a, taskId: +b } }));
      else if (soort === 'start') { const s = sub(b); window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: a, sd: s && s[0] === 'servicedesk' ? s[1] : undefined } })); }
      else if (soort === 'm365') { sub(c); wachtM365.current = { tid: a, view: b }; setM365Gen((g) => g + 1); }
    }, 400);
    return undefined;
  }, [justdata, fase]);
  useEffect(() => {
    const t = setInterval(ping, 5000);
    addEventListener('pagehide', bye);
    act('auth.status', {}, { nobusy: true, quiet: true }).then((s) => {
      if (s) setVersie(s.version || '');
      if (s && s.tv) setTv({ bekend: !!s.tvAccount });
      if (s && s.loggedIn) { setUser(s.user); setFase(s.user?.scherm ? 'scherm' : 'klanten'); } else setFase('login');
    });
    // Updatecontrole: loopt op de achtergrond; server onbereikbaar = gewoon doorgaan
    act('update.status', {}, { nobusy: true, quiet: true }).then((u) => {
      if (u && u.available) { setUpdate(u); if (u.required) installeerUpdate(u, true); }
    });
    return () => { clearInterval(t); removeEventListener('pagehide', bye); };
  }, []);

  const laadKlanten = useCallback(async (fresh) => {
    const d = await act('customers', { fresh }, { msg: 'Klanten ophalen uit het partnerportaal...' });
    if (!d) return null;
    setKlanten(d.customers);
    if (d.cached) {
      // Lijst uit de lokale cache staat er al; nu op de achtergrond de actuele lijst ophalen
      setVerversen(true);
      act('customers', { noCache: true }, { nobusy: true, quiet: true }).then((v) => { if (v) setKlanten(v.customers); }).finally(() => setVerversen(false));
    }
    return d.customers;
  }, []);
  useEffect(() => { if (fase === 'klanten' && !klanten) laadKlanten(false); }, [fase, klanten, laadKlanten]);

  // Duidelijke uitleg als een klant (nog) niet geopend kan worden, met de goedkeuringslink voor de klant
  const gdapMelding = (k, e) => {
    const tekst = menselijk(e.message || String(e));
    if (!e.link) { toast(tekst, 'e'); return; }
    const klant = e.gdap === 'approvalPending' || e.gdap === 'consent';
    const toestemming = e.gdap === 'consent';
    openModal((close) => (
      <>
        <h3>{k.name}: {toestemming ? 'toestemming van de beheerder nodig' : klant ? 'wacht op goedkeuring' : 'GDAP-relatie nodig'}</h3>
        <div className="pre">{tekst}</div>
        {klant && <>
          <label className="f">{toestemming ? 'Toestemmingslink (een Global Administrator van deze tenant opent deze)' : 'Goedkeuringslink voor de klant (een Global Administrator van de klant opent deze)'}</label>
          <input type="text" readOnly value={e.link} onFocus={(ev) => ev.target.select()} />
        </>}
        <div className="foot">
          <button className="btn" onClick={() => close()}>Sluiten</button>
          {klant
            ? <button className="btn p" autoFocus onClick={() => { navigator.clipboard?.writeText(e.link).then(() => toast(toestemming ? 'Toestemmingslink gekopieerd.' : 'Goedkeuringslink gekopieerd.', 'g'), () => {}); }}>Link kopiëren</button>
            : <button className="btn p" autoFocus onClick={() => { act('open.url', { url: e.link }, { nobusy: true }); close(); }}>Partnerportaal openen</button>}
        </div>
      </>
    ));
  };

  // Na een wijziging die de klantgegevens raakt (bijv. domeinen): gegevens bovenin en in andere schermen bijwerken
  const herlaadInfo = useCallback(async () => {
    const d = await act('info', {}, { quiet: true });
    if (d) setInfo((oud) => (oud && oud.tenantId === d.tenantId ? { ...oud, ...d } : oud));
  }, []);
  useEffect(() => { const f = () => herlaadInfo(); window.addEventListener('jd-info-verversen', f); return () => window.removeEventListener('jd-info-verversen', f); }, [herlaadInfo]);

  const kies = useCallback(async (k) => {
    if (info && k.id === info.tenantId) {
      setFase('app');
      if (doorgeven.naKlant) { const f = doorgeven.naKlant; delete doorgeven.naKlant; f(); }
      return true;
    }
    if (info && info.tenantId) {
      api('at.boek', { tid: info.tenantId, wissel: true }, { quiet: true, nobusy: true, tenant: info.tenantId })
        .then((r) => { if (r?.wacht) toast(`${r.wacht} actie(s) bij ${r.klant || 'de vorige klant'} wachten nog op een ticket. Kies dat in de ticketbalk van die klant.`, 'o'); })
        .catch((e) => toast(`De acties bij de vorige klant zijn nog niet geboekt (ze blijven bewaard): ${e.message}`, 'e'));
    }
    const eerste = k.access === false;
    const kop = eerste ? `Toegang regelen bij ${k.name}` : `Verbinden met ${k.name}`;
    // Voortgang per stap tonen terwijl de backend de klant opent (GDAP-toewijzing, wachten op Microsoft, koppelen)
    const poll = setInterval(async () => {
      const v = await act('tenant.progress', { id: k.id }, { quiet: true });
      if (v && v.text) busyText(`${kop}
${v.text}
(${v.seconds} s bezig)`);
    }, 2000);
    let d = null;
    try {
      d = await api('tenant.select', { id: k.id }, {
        tenant: k.id, quiet: true,
        msg: eerste
          ? `${kop}
GDAP-toewijzing en koppeling worden automatisch gemaakt. Dit kan 1 tot 3 minuten duren...`
          : `${kop}... (de eerste keer bij een klant wordt de koppeling automatisch gemaakt)`,
      });
    } catch (e) {
      if (e.stale) return false;
      gdapMelding(k, e);
      return false;
    } finally {
      clearInterval(poll);
    }
    if (d.linked) {
      toast(`De app is automatisch gekoppeld aan ${d.tenant}. Vanaf nu gaat openen direct.`, 'g');
      setKlanten((l) => (l ? l.map((x) => (x.id === k.id ? { ...x, access: true } : x)) : l));
    }
    setTenant(d.tenantId);   // de cache per klant blijft bewaard: terugwisselen gaat direct
    setInfo(d);
    setGen((g) => g + 1);
    setFase('app');
    act('prefs.recent', { id: k.id }, { nobusy: true, quiet: true });
    toast(`Je werkt nu bij ${d.tenant}.`, 'g');
    // Gekozen via de zoekbalk ('kies eerst een klant'): nu meteen die functie openen
    if (doorgeven.naKlant) { const f = doorgeven.naKlant; delete doorgeven.naKlant; f(); }
    return true;
  }, [info]);

  // Koppeling: de Microsoft 365-klant openen op een scherm (users/apparaten/groepen), eventueel met een gezocht item
  useEffect(() => {
    const open = async (e) => {
      const x = e.detail || {};
      let tid = x.tid;
      if (!tid) tid = (await api('omg.m365', { companyId: x.companyId ?? null, company: x.company || '', email: x.email || '' }, { quiet: true }).catch(() => ({}))).tid;
      let k = tid && (klanten || []).find((y) => y.id === tid);
      if (!k && x.company) {   // geen koppeling: op naam (alle woorden van de kortste naam in de andere; & = en)
        const w = (t) => new Set(String(t || '').toLowerCase().replace(/&/g, ' en ').match(/[a-z0-9]+/g)?.filter((v) => !['bv', 'b', 'v', 'nv', 'groep', 'group', 'de', 'het'].includes(v)) || []);
        const past = (a, b) => { const p = w(a); const q = w(b); if (!p.size || !q.size) return false; const [kl, gr] = p.size <= q.size ? [p, q] : [q, p]; return [...kl].every((v) => gr.has(v)); };
        const t = (klanten || []).filter((y) => past(x.company, y.name));
        if (t.length === 1) [k] = t;
      }
      if (!k && x.email && x.email.includes('@')) {   // op het e-maildomein van de contactpersoon (standaarddomein van de tenant)
        const dom = x.email.split('@')[1].toLowerCase();
        const t = (klanten || []).filter((y) => !y.own && String(y.domain || '').toLowerCase() === dom);
        if (t.length === 1) [k] = t;
      }
      if (!k) { toast(`${x.company || 'Dit bedrijf'} staat niet in Microsoft 365 beheer, of is nog niet gekoppeld.`); return; }
      if (x.zoek) doorgeven.zoek = x.zoek;
      if (!info || info.tenantId !== k.id) { if (!await kies(k)) return; }
      setView(x.view || 'users'); setGen((g) => g + 1); setFase('app');
    };
    window.addEventListener('jd-m365-open', open);
    return () => window.removeEventListener('jd-m365-open', open);
  }, [klanten, kies, info]); // eslint-disable-line react-hooks/exhaustive-deps

  // Vanuit een ticket (Nieuwe gebruiker): klant openen, de ticketbalk aan het ticket koppelen en Nieuwe gebruiker ingevuld openen
  useEffect(() => {
    const naar = async (e) => {
      const x = e.detail || {};
      const r = await api('omg.m365', { companyId: x.companyId, company: x.company || '', email: x.email || '' }, { quiet: true }).catch(() => ({}));
      const k = r.tid && (klanten || []).find((y) => y.id === r.tid);
      if (!k) { toast(`${x.company || 'Dit bedrijf'} staat niet in Microsoft 365 beheer, of is nog niet gekoppeld.`); return; }
      if (!await kies(k)) return;
      const tot = Date.now() + 120000;   // M5: pas na het openen van de klant, alleen voor deze klant en 2 minuten geldig
      if (x.view === 'uit') doorgeven.uitDienst = { ...x.user, ticket: x.ticket || null, tenant: k.id, tot };
      else doorgeven.nieuweGebruiker = { ...x.user, ticket: x.ticket || null, licId: x.licId || null, tenant: k.id, tot };
      if (x.ticket) act('at.sessie.set', { mode: 'ticket', ticket: x.ticket }, { quiet: true, nobusy: true, tenant: k.id }).then(() => window.dispatchEvent(new CustomEvent('jd-klok')));
      setView(x.view === 'uit' ? 'uit' : 'nieuw'); setGen((g) => g + 1);
      setFase('app');
    };
    window.addEventListener('jd-m365-nieuw', naar);
    return () => window.removeEventListener('jd-m365-nieuw', naar);
  }, [klanten, kies]); // eslint-disable-line react-hooks/exhaustive-deps

  // Exchange wordt na het openen op de achtergrond gecontroleerd: status ophalen zodra die bekend is
  useEffect(() => {
    // Niet verbonden: elke 20 s opnieuw (de backend probeert de verbinding dan zelf te herstellen)
    if (!info || info.exo === true) return undefined;
    const tid = info.tenantId;
    const t = setTimeout(async () => {
      const d = await act('info', {}, { quiet: true });
      if (d && d.tenantId === tid) setInfo((oud) => (oud && oud.tenantId === tid ? { ...oud, exo: d.exo, exoError: d.exoError } : oud));
    }, info.exo === null ? 700 : 20000);
    return () => clearTimeout(t);
  }, [info]);

  // Code van alle schermen alvast laden zodra je bij een klant bent: daarna opent elk menu-item direct
  useEffect(() => {
    if (fase !== 'app') return;
    const laad = () => VIEW_IMPORTS.forEach((f) => f().catch(() => {}));
    if (window.requestIdleCallback) window.requestIdleCallback(laad, { timeout: 1500 });
    else setTimeout(laad, 300);
  }, [fase]);

  // Toegang regelen voor alle klanten zonder toegang (achtergrondklus in de backend, met voortgang)
  const [klus, setKlus] = useState(null);
  const volgKlus = useCallback(async () => {
    for (;;) {
      await new Promise((r) => setTimeout(r, 2500));
      const s = await act('gdap.status', {}, { quiet: true });
      if (!s) continue;
      setKlus(s);
      if (!s.bezig) {
        if (s.customers) setKlanten(s.customers);
        toast(`Toegang geregeld bij ${s.ok.length} klant(en)${s.fouten.length ? `, bij ${s.fouten.length} niet gelukt` : ''}.`, s.fouten.length ? 'e' : 'g');
        return;
      }
    }
  }, []);
  const regelAlles = useCallback(async () => {
    const n = (klanten || []).filter((k) => k.access === false && k.fixable).length;
    if (!await ask(`Bij ${n} klanten toegang regelen?\n\nPer klant maakt de app een GDAP-toegangstoewijzing aan de groep AdminAgents (alle rollen uit de relatie behalve Global Administrator) en koppelt hij zichzelf via Partner Center.\n\nDit loopt op de achtergrond (3 klanten tegelijk, 1 tot 2 minuten per klant).`, 'Toegang regelen')) return;
    const s = await act('gdap.alles', {});
    if (s) { setKlus(s); volgKlus(); }
  }, [klanten, volgKlus]);

  const wissel = useCallback(async () => {
    const lijst = klanten || await laadKlanten(false);
    if (!lijst) return;
    openModal((close) => (
      <Klanten compact klanten={lijst} huidig={info && info.tenantId}
        onPick={async (k) => { close(); await kies(k); }} onClose={() => close()}
        onOverzicht={() => { close(); setFase('klanten'); }} />
    ), { wide: true });
  }, [klanten, info, kies, laadKlanten]);

  useEffect(() => {
    const k = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && fase === 'app') { e.preventDefault(); wissel(); }
    };
    addEventListener('keydown', k);
    return () => removeEventListener('keydown', k);
  }, [fase, wissel]);

  const afmelden = async () => {
    if (!await ask('Afmelden bij Microsoft? Alle tokens worden uit het geheugen gewist.', 'Afmelden')) return;
    await act('auth.logout', {}, { msg: 'Afmelden...' });
    setTenant(''); resetCache(); setInfo(null); setKlanten(null); setUser(null); setFase('login');
  };

  const balk = update && !update.required ? <UpdateBalk u={update} onLater={() => setUpdate(null)} /> : null;

  // Zoekbalk bovenin: schermen van de klant (alleen als er een klant open is), tabbladen van het startscherm, klanten, gegevens, tickets
  const starttabs = [['technisch', 'Microsoft 365 beheer (klantenoverzicht)', Wrench], ...(justdata ? [['servicedesk', 'Servicedesk', ServicedeskIcon], ['backup', 'Back-up', DatabaseBackup], ['dmarc', 'E-mailbeveiliging', MailCheck]] : []),
    ...(justdata ? [['projecten', 'Projecten', BriefcaseBusiness], ['timesheet', 'Timesheet', CalendarClock], ['portaal', 'Klantenportaal', Globe], ['rmm', 'Computers (Datto RMM)', MonitorSmartphone], ['documentatie', 'Documentatie', BookOpen], ['voorraad', 'Voorraad', Package], ['controle', 'Controle (afwijkingen, kwaliteit, logboek)', ClipboardCheck]] : []), ...(justdata && sales ? [['sales', 'Sales', TrendingUp]] : []), ...(justdata && pax8Inkoop ? [['pax8', 'Pax8 (licenties bestellen)', KeyRound]] : []),
    ...(justdata && directie ? [['management', 'Management', BarChart3], ['tevredenheid', 'Klanttevredenheid', HeartHandshake]] : []), ...(justdata && billing ? [['facturatie', 'Facturatie', Receipt]] : []), ...(justdata && appBeheer ? [['instellingen', 'Instellingen', Settings]] : [])];
  // Bel bovenin: nieuwe tickets in de servicedeskqueue die nog niemand heeft opgepakt (triage)
  const naarL1 = () => { zetTab('servicedesk', 'l1'); try { localStorage.setItem('sd.tab', 'l1'); } catch { /* geen opslag */ } setEerste('servicedesk'); setFase('klanten'); };
  // Sales: producten die besteld moeten worden (bestellijst Voorraad)
  const belBestel = justdata && meldingen.orders > 0 ? (
    <button className="topbtn bel" onClick={() => { setEerste('voorraad'); setFase('klanten'); }} title={`${meldingen.orders} product(en) te bestellen (bestellijst Voorraad)`}>
      <Package size={16} /><span className="sdq-teller">{meldingen.orders > 99 ? '99+' : meldingen.orders}</span></button>) : null;
  const belTickets = justdata && meldingen.nieuw > 0 ? <QueueKnop meldingen={meldingen} naarL1={naarL1} /> : null;
  // Meldingencentrum: klik = naar het juiste onderdeel (servicedesk-tabblad, ticket of voorraad)
  // Melding aangeklikt: altijd precies naar het goede onderdeel. Hoort hij bij een ticket, dan opent dat ticket in het ticketvenster
  // (op de achtergrond Servicedesk > Mijn tickets); licenties naar Servicedesk > Licenties (met die aanvraag), to-do's naar To-do's,
  // bestellingen naar Voorraad. Nooit naar Facturatie: licenties lopen via het contract.
  const naarMelding = (x) => {
    setFase('klanten');
    if (x.go === 'voorraad' && !x.ticketId) { setEerste('voorraad'); return; }
    if (x.go === 'siem' || x.go === 'darkweb' || x.go === 'baselines' || x.go === 'tevredenheid') { setEerste(x.go); return; }
    if (x.go === 'afwijkingen' || x.go === 'periodiek') { zetTab('controle', x.go); setEerste('controle'); setTimeout(() => window.dispatchEvent(new CustomEvent('jd-controle', { detail: x.go })), 0); return; }
    if (x.go === 'facturatie') { zetTab('facturatie', 'maand'); setEerste('facturatie'); return; }
    if (x.go === 'draytek' || x.go === 'orbi' || x.go === 'pfsense') { localStorage.setItem('net.soort', x.go); window.dispatchEvent(new CustomEvent('jd-net', { detail: x.go })); setEerste('unifi'); return; }
    if (x.go === 'offertes') { doorgeven.offerte = x.offerId || null; }
    if (x.go === 'bedrijf' && x.companyId != null) { openBedrijf(x.companyId, 'contracten'); return; }
    if (x.go === 'timesheet') { setEerste('timesheet'); if (x.ticketId) setTimeout(() => openTicket(x.ticketId), 50); return; }
    const tab = x.go === 'licenties' || x.go === 'todo' || x.go === 'offertes' ? x.go : x.go === 'tijdgoedkeuring' ? 'tijd' : 'mijn';
    zetTab('servicedesk', tab); try { localStorage.setItem('sd.tab', tab); } catch { /* geen opslag */ }
    if (x.requestId) doorgeven.licentie = x.requestId;
    setEerste('servicedesk');
    setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { tab, ticket: null, licentie: x.requestId || null } })), 0);
    if (x.ticketId) setTimeout(() => openTicket(x.ticketId), 50);
  };
  const centrum = useMeldingCentrum(justdata, naarMelding);
  useEffect(() => { if (justdata) startVooraf(); }, [justdata]);
  // Mijn dag: naar een onderdeel (met eventueel servicedesk-tabblad of project)
  useEffect(() => {
    const ga = (e) => {
      const x = { ...(e.detail || {}) };
      if (x.tab === 'servicedesk' && SD_NAAR_START[x.sd]) { x.tab = SD_NAAR_START[x.sd]; x.sd = undefined; }
      setFase('klanten');
      if (x.sd) { zetTab('servicedesk', x.sd); try { localStorage.setItem('sd.tab', x.sd); } catch { /* geen opslag */ } }
      if (x.project) { doorgeven.project = x.project; setProjectGen((g) => g + 1); }
      if (x.deel) zetTab(x.tab, x.deel);   // bijv. Controle > Tickets zonder uren, Facturatie > Maand afsluiten
      setEerste(x.tab);
      if (x.sd) setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { tab: x.sd } })), 0);
    };
    window.addEventListener('jd-start', ga);
    return () => window.removeEventListener('jd-start', ga);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const belTodo = justdata && !alleenAdm ? <MeldingenKnop centrum={centrum} naar={naarMelding} /> : null;
  const bel = alleenAdm ? <DeclareerKnop /> : justdata || belTickets || belBestel || belTodo
    ? <>{justdata && <SnelTicketKnop />}{justdata && <ActiefTicket />}{justdata && <DeclareerKnop />}{belTodo}{belBestel}{belTickets}</> : null;
  const schermen = [
    ...starttabs.map(([k, l, I]) => ({ key: 'start-' + k, label: l, group: 'Startscherm', icon: I, run: () => { setEerste(k); setFase('klanten'); } })),
    ...(info ? MENU.flatMap(([g, items]) => items.map(([k, l, I]) => ({ key: k, label: l, group: `${g} · ${info.tenant}`, icon: I, run: () => { setView(k); setFase('app'); } }))) : []),
  ];
  // Alle functies uit functies.js: startscherm-onderdelen alleen als je ze mag zien; functies bij een klant vragen eerst om een klant
  const startMag = { timesheet: justdata, rmm: justdata, dashboard: justdata, technisch: true, servicedesk: justdata, bedrijven: justdata, projecten: justdata, documentatie: justdata, voorraad: justdata, sales: justdata && sales, backup: justdata, dmarc: justdata, edr: justdata, unifi: justdata, siem: justdata, darkweb: justdata, bullphish: justdata, baselines: justdata, portaal: justdata, management: justdata && directie, tevredenheid: justdata && directie, facturatie: justdata && billing, instellingen: justdata && directie, controle: justdata, declaraties: justdata && (administratie || directie) };
  const menuIcoon = Object.fromEntries(MENU.flatMap(([, items]) => items.map(([k, , I]) => [k, I])));
  const menuNaam = Object.fromEntries(MENU.flatMap(([g, items]) => items.map(([k, l]) => [k, `${g} › ${l}`])));
  const functies = FUNCTIES.filter((f) => !f.v.startsWith('start:') || startMag[f.v.slice(6)]).map((f, i) => {
    const start = f.v.startsWith('start:') ? f.v.slice(6) : null;
    if (f.v === 'mark') return { key: i, label: f.l, keywords: f.k, icon: LayoutGrid, sub: f.h, run: () => window.dispatchEvent(new CustomEvent('jd-mark', { detail: { on: true } })) };
    const open = () => {
      if (start === 'servicedesk' && SD_NAAR_START[f.t]) { setEerste(SD_NAAR_START[f.t]); setFase('klanten'); return; }
      if (f.t) zetTab(start || f.v, f.t);
      if (f.d) zetTab(f.v === 'apparaten' ? 'dev-detail' : 'users-detail', f.d);
      if (start) { setEerste(start); setFase('klanten'); return; }
      setView(f.v); setGen((g) => g + 1); setFase('app');
    };
    return {
      key: i, label: f.l, keywords: f.k, icon: start ? LayoutGrid : menuIcoon[f.v],
      sub: [start ? 'Startscherm' : menuNaam[f.v], f.h].filter(Boolean).join(' · ') + (!start && !info ? ' · kies eerst een klant' : ''),
      run: start || info ? open : () => { doorgeven.naKlant = open; setEerste('technisch'); setFase('klanten'); toast('Kies de klant; daarna opent de app dit meteen.'); },
    };
  });
  const zoek = (
    <Zoeken schermen={schermen} functies={functies} klanten={klanten} klant={info} justdata={justdata}
      onKlant={(k) => kies(k)}
      onOpen={(v, z) => { doorgeven.zoek = z; setView(v); setGen((g) => g + 1); setFase('app'); }} />
  );

  // Zijbalk: menugroepen met alleen de onderdelen waarvoor je rechten hebt (zelfde voorwaarden als de schermen hieronder)
  const groepen = alleenAdm ? [['Administratie', [['facturatie', 'Facturatie', Receipt], ['voorraad', 'Voorraad', Package], ['declaraties', 'Declaraties', Receipt], ['controle', 'Controle', ClipboardCheck]]]] : [
    // v2.157: ingedeeld naar wat je komt doen (mijn werk, een klant, gezondheid van omgevingen, dreigingen, geld), niet naar koppeling of leverancier
    ['Mijn werk', [...(justdata ? [['dashboard', 'Mijn dag', CalendarCheck], ['servicedesk', 'Servicedesk', ServicedeskIcon], ['projecten', 'Projecten', BriefcaseBusiness], ['timesheet', 'Timesheet', CalendarClock]] : [])]],
    ['Klanten', [...(justdata ? [['bedrijven', 'Bedrijven', Building2], ['portaal', 'Klantenportaal', Globe]] : []), ['technisch', 'Microsoft 365 beheer', Wrench], ...(justdata ? [['rmm', 'Computers (Datto RMM)', MonitorSmartphone], ['documentatie', 'Documentatie', BookOpen], ['wachtwoord', 'Wachtwoordmanager', LockKeyhole]] : [])]],
    ['Bewaking', justdata ? [['backup', 'Back-up', DatabaseBackup], ['winupdates', 'Patchbeheer', MonitorUp], ['unifi', 'Netwerk', Network]] : []],
    ['Beveiliging', justdata ? [['baselines', 'Baselines', ShieldCheck], ['edr', 'Datto EDR', ShieldAlert], ['dmarc', 'E-mailbeveiliging', MailCheck], ['siem', 'Kaseya SIEM', ShieldHalf], ['darkweb', 'Dark Web ID', KeyRound], ['bullphish', 'BullPhish ID', GraduationCap]] : []],
    ['Commercieel', [...(justdata && sales ? [['sales', 'Sales', TrendingUp]] : []), ...(justdata && pax8Inkoop ? [['pax8', 'Pax8', KeyRound]] : []), ...(justdata ? [['voorraad', 'Voorraad', Package]] : []), ...(justdata && billing ? [['facturatie', 'Facturatie', Receipt]] : []), ...(justdata && (administratie || directie) ? [['declaraties', 'Declaraties', Receipt]] : [])]],
    ['Beheer', [...(justdata ? [['controle', 'Controle', ClipboardCheck]] : []), ...(justdata && directie ? [['management', 'Management', BarChart3], ['tevredenheid', 'Klanttevredenheid', HeartHandshake]] : []), ...(justdata && appBeheer ? [['instellingen', 'Instellingen', Settings]] : [])]],
  ];
  const labelVan = Object.fromEntries(groepen.flatMap(([g, t]) => t.map(([k, l]) => [k, [g, l]])));
  const naarStart = (k) => { setEerste(k); setFase('klanten'); };
  const sidebarProps = {
    groepen, actief: fase === 'app' ? 'technisch' : eerste, onKies: naarStart, naast: (k) => `start:${k}`,
    onHome: () => naarStart(alleenAdm ? 'declaraties' : justdata ? 'dashboard' : 'technisch'),
    voet: <><ShieldCheck size={14} style={{ flex: 'none' }} /><span>Bij afsluiten word je automatisch afgemeld.{versie && <><br />Versie {versie}</>}</span></>,
  };
  const klantKnop = info ? (
    <button className="tswitch" onClick={wissel} title="Wissel van klant (Ctrl+K)">
      <Building2 size={18} style={{ flex: 'none' }} />
      <span className="tm"><span className="tn">{info.tenant}</span><span className="td">{info.defaultDomain}</span></span>
      <span className="tb"><ArrowLeftRight size={14} /><kbd>Ctrl K</kbd></span>
    </button>) : null;
  const klantMidden = info ? <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>{klantKnop}
    <button type="button" className="tswitch-toegang" onClick={toegangControleren} title="Toegang bij deze klant controleren: GDAP-rollen, toewijzingen, app-koppeling en Exchange (en herstellen)"><ShieldCheck size={17} /></button></span> : null;
  const topbarProps = { zoek, midden: fase === 'app' ? klantMidden : null, rechts: bel, user, versie, onAct: () => setActOpen(true), onLogout: afmelden, onRefresh: verversen };
  const strips = <>{justdata && !alleenAdm && <KlokBalk strip />}{justdata && <Suspense fallback={null}><MeekijkBalk /></Suspense>}<KlusDock /></>;

  if (typeof window !== 'undefined') window.__jdPlek = fase === 'app' && info ? `m365:${info.tenantId}:${view}` : fase === 'klanten' ? `start:${eerste}` : '';
  if (typeof window !== 'undefined') window.__jdTerug = terugNaar;
  let inhoud;
  if (fase === 'boot') inhoud = <main className="jdlogin"><div className="jdl-box"><img src={logoWit} alt="Justdata" className="jdl-logo" /><p className="jdl-wacht" role="status">Starten...</p></div></main>;
  else if (fase === 'scherm') inhoud = <Suspense fallback={null}><Scherm tv={!!tv} /></Suspense>;
  else if (fase === 'login' && tv) inhoud = <Suspense fallback={null}><SchermLogin bekend={tv.bekend} /></Suspense>;
  else if (fase === 'login') inhoud = <><Login onDone={(u) => { setUser(u); setFase(u?.scherm ? 'scherm' : 'klanten'); }} versie={versie} />{balk && <div className="updfloat">{balk}</div>}</>;
  else if (fase === 'klanten') {
    const [g, l] = labelVan[eerste] || labelVan.technisch || ['', ''];
    inhoud = (
      <AppLayout sidebarProps={sidebarProps} topbarProps={topbarProps} strips={strips}>
        <div className="shell-inhoud" style={{ overflow: 'auto' }}>
          <div className="klanten tabkop breed bc-rij" ref={kopRef}><Breadcrumbs pad={[{ label: g }, { label: l }].filter((x) => x.label)} /></div>
          {balk && <div className="klanten" style={{ paddingBottom: 0 }}>{balk}</div>}
          <Foutgrens sleutel={`start:${eerste}:${ververst}`}>
          <Suspense fallback={<Loading text="Openen..." />}>
          {alleenAdm ? (eerste === 'facturatie' ? <Facturatie zonderProjecten /> : eerste === 'voorraad' ? <Voorraad /> : eerste === 'controle' ? <Controle /> : <Declaraties />)
            : eerste === 'declaraties' && justdata && (administratie || directie) ? <Declaraties />
            : eerste === 'controle' && justdata ? <Controle />
            : !klanten ? <Loading text="Klanten ophalen..." />
            : eerste === 'servicedesk' && justdata ? <Servicedesk />
            : eerste === 'dashboard' && justdata ? <Dashboard />
            : eerste === 'timesheet' && justdata ? <div className="klanten breed"><TimesheetStart /></div>
            : eerste === 'rmm' && justdata ? <div className="klanten breed"><RmmStart /></div>
            : eerste === 'bedrijven' && justdata ? <Bedrijven />
            : eerste === 'backup' && justdata ? <Backup />
            : eerste === 'dmarc' && justdata ? <Dmarc />
      : eerste === 'baselines' && justdata ? <Baselines klanten={klanten} />
      : eerste === 'edr' && justdata ? <Edr />
      : eerste === 'unifi' && justdata ? <Unifi />
      : eerste === 'winupdates' && justdata ? <WinUpdates klanten={klanten} />
      : eerste === 'siem' && justdata ? <Siem />
      : eerste === 'darkweb' && justdata ? <DarkWeb />
      : eerste === 'bullphish' && justdata ? <BullPhish />
            : eerste === 'portaal' && justdata ? <Portaal />
            : eerste === 'tevredenheid' && justdata && directie ? <Klanttevredenheid />
            : eerste === 'management' && justdata && directie ? <Management klanten={klanten} />
            : eerste === 'facturatie' && justdata && billing ? <Facturatie />
            : eerste === 'documentatie' && justdata ? <Documentatie />
            : eerste === 'wachtwoord' && justdata ? <div className="klanten breed"><Wachtwoordmanager /></div>
            : eerste === 'projecten' && justdata ? <Projecten key={projectGen} />
            : eerste === 'voorraad' && justdata ? <Voorraad />
            : eerste === 'pax8' && justdata && pax8Inkoop ? <Pax8Inkoop />
            : eerste === 'sales' && justdata && sales ? <Sales beheerder={appBeheer} onVoorraad={() => setEerste('voorraad')} onProject={(id) => { doorgeven.project = id; setProjectGen((g) => g + 1); setEerste('projecten'); }} />
            : eerste === 'instellingen' && justdata && appBeheer ? <Instellingen klanten={klanten} />
              : <Klanten klanten={klanten} huidig={info && info.tenantId} onPick={kies} onRefresh={() => laadKlanten(true)}
                onTerug={info ? () => setFase('app') : null} user={user} ververst={ververst} onRegelAlles={regelAlles} klus={klus} magOnboarden={justdata && directie} sales={justdata && sales} />}
          </Suspense>
          </Foutgrens>
        </div>
      </AppLayout>
    );
  } else {
    const V = VIEWS[view];
    const mg = MENU.find(([, items]) => items.some(([k]) => k === view));
    const vl = mg && mg[1].find(([k]) => k === view);
    inhoud = (
      <AppLayout sidebarProps={sidebarProps} topbarProps={topbarProps} strips={strips} binnenKlant>
        <div className="body">
          <aside className="nav">
            <div className="nav-klant" title={`${info.tenant} · ${info.defaultDomain || ''}`}><b>{info.tenant}</b><span>{info.defaultDomain}</span></div>
            <button onClick={() => { setEerste('technisch'); setFase('klanten'); }} data-naast="start:technisch" title="Ctrl+klik of middenklik: in een nieuw venster"><LayoutGrid size={18} />Klantenoverzicht</button>
            {MENU.map(([g, items]) => (
              <div key={g}>
                <div className="grp">{g}</div>
                {items.map(([k, l, I]) => (
                  <button key={k} className={view === k ? 'on' : ''} onMouseEnter={() => vooraf(k)} onClick={() => setView(k)} data-naast={`m365:${info.tenantId}:${k}`} title="Ctrl+klik of middenklik: in een nieuw venster"><I size={18} />{l}</button>
                ))}
              </div>
            ))}
          </aside>
          <main className="main">
            <div className="page">
              <Breadcrumbs pad={[{ label: 'Klanten' }, { label: 'Microsoft 365 beheer', onClick: () => { setEerste('technisch'); setFase('klanten'); } },
                { label: info.tenant, onClick: wissel }, ...(mg ? [{ label: mg[0] }] : []), ...(vl ? [{ label: vl[1] }] : [])]} />
              <TicketBalk info={info} />
              {balk}
              {info.exo === false && (
                <div className="tbanner"><Building2 size={17} /><span style={{ flex: 1 }}>Exchange Online is niet verbonden bij deze klant: aliassen, gedeelde postvakken, distributielijsten en agendarechten werken niet.{info.exoError ? ` (${info.exoError})` : ''}</span>
                  <button type="button" className="btn s" onClick={toegangControleren} title="GDAP-rollen, toewijzingen en app-koppeling nakijken en herstellen">Toegang controleren</button></div>
              )}
              <Foutgrens sleutel={`${view}:${gen}`}><Suspense fallback={<Loading />}><V key={view + gen} /></Suspense></Foutgrens>
            </div>
          </main>
        </div>
      </AppLayout>
    );
  }
  return (
    <AppCtx.Provider value={{ info, user, setView, kies, herlaadInfo }}>
      {inhoud}
      {actOpen && <Activiteit onClose={() => setActOpen(false)} />}
      {justdata && fase !== 'login' && fase !== 'boot' && <><TicketVensterHost /><BedrijfVensterHost /><InlogMelding /></>}
      {fase !== 'login' && fase !== 'boot' && fase !== 'scherm' && <AanmeldBalk />}
      {justdata && !alleenAdm && (fase === 'klanten' || fase === 'app') && <Suspense fallback={null}><Mark functies={functies} /></Suspense>}
      <Overlays />
    </AppCtx.Provider>
  );
}

async function installeerUpdate(u, verplicht) {
  if (!u.canInstall) {
    const ok = await ask(`Versie ${u.latest} staat klaar${verplicht ? ' en is verplicht' : ''}.\n\nDeze installatie kan zichzelf niet bijwerken. Download het installatiebestand en voer dat uit.`, 'Downloadpagina openen');
    if (ok) act('update.download', {}, { nobusy: true });
    return;
  }
  const tekst = [`${verplicht ? 'Er is een verplichte update' : 'Bijwerken naar versie ' + u.latest}?`, '',
    ...(u.notes || []).map((n) => '- ' + n), '', 'De app sluit, installeert de nieuwe versie en start daarna vanzelf opnieuw. Je moet daarna opnieuw inloggen.'].join('\n');
  if (!await ask(tekst, 'Nu bijwerken', false, verplicht ? 'Update vereist' : 'Update installeren')) return;
  const r = await act('update.install', {}, { msg: `Versie ${u.latest} downloaden en controleren...` });
  if (r) {
    document.body.innerHTML = '<div style="font:18px Lato,Segoe UI,sans-serif;color:#003f6b;text-align:center;margin-top:30vh">Bijwerken naar versie ' + u.latest + '...<br><small style="color:#5d6b7a">De app start zo vanzelf opnieuw.</small></div>';
  }
}

function UpdateBalk({ u, onLater }) {
  return (
    <div className="updbalk">
      <Download size={18} style={{ flex: 'none' }} />
      <div style={{ flex: 1 }}><b>Versie {u.latest} staat klaar</b> (je hebt {u.current}).{u.notes && u.notes.length ? ' ' + u.notes.slice(0, 2).join(' · ') : ''}</div>
      <Btn s v="p" icon={Download} onClick={() => installeerUpdate(u, false)}>Nu bijwerken</Btn>
      <Btn s onClick={onLater}>Later</Btn>
    </div>
  );
}
