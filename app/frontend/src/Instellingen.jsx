// Startscherm > Instellingen (alleen de directie): alle instellingen en API-koppelingen op één plek, per onderdeel.
import { useEffect, useState } from 'react';
import { consoleVergeten } from './consoleKnop.js';
import { Activity, ShieldCheck, ArrowRightLeft, Bot, Users, FileSignature, Layers, LayoutDashboard, ShieldAlert, CalendarClock, DatabaseBackup, Headset, Mail, MailCheck, MonitorSmartphone, Pencil, Phone, Plus, Save, Search, Server, Smartphone, Ticket, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Loading } from './ui.jsx';
import { EdrControleInstellen } from './EdrDuiding.jsx';
import { Hero } from './Rijk.jsx';
import { Settings as InstIcoon } from 'lucide-react';
import AutotaskInstellingen from './Autotask.jsx';
import { Inrichting, RmmKoppeling } from './ServicedeskL.jsx';
import { AgendaKoppeling } from './Planning.jsx';
import { Instellingen as SdInstellingen, KennisLog, MailInstellingen, UrenInstellingen } from './Servicedesk.jsx';
import { BackupKoppelingen } from './Backup.jsx';
import { KlantDashboardsInstellen } from './KlantDashboard.jsx';
import { DmarcKoppeling } from './Dmarc.jsx';
import { InkyKoppeling } from './Inky.jsx';
import { EdrKoppeling } from './Edr.jsx';
import { UnifiKoppeling } from './Unifi.jsx';
import { SiemKoppeling } from './Siem.jsx';
import { DarkWebKoppeling } from './DarkWeb.jsx';
import { BullPhishKoppeling } from './BullPhish.jsx';
import { IngelezenExports } from './Importeren.jsx';
import { Pax8Diensten, Pax8Koppeling } from './Pax8.jsx';
import { KaseyaKlanten, KaseyaProducten } from './Kaseya.jsx';
import TelefonieInstellingen from './Telefonie.jsx';
import { SignifyKoppeling } from './Signify.jsx';
import { AbonnementenInstellingen } from './Abonnementen.jsx';
import SlaInstellingen from './Sla.jsx';
import Klantkoppelingen from './Koppelingen.jsx';
import WerktAlles from './WerktAlles.jsx';
import { startTab } from './store.jsx';

const DELEN = [
  ['koppelingen', 'Klantkoppelingen', ArrowRightLeft], ['autotask', 'Autotask', Ticket], ['sla', 'SLA (standaard)', ShieldCheck], ['servicedesk', 'Servicedesk', Headset], ['rmm', 'Datto RMM en klantomgevingen', MonitorSmartphone],
  ['kennis', 'IT Glue, AI en tweede lijn', Bot], ['mail', 'E-mail', Mail], ['agenda', 'Agenda (service calls)', CalendarClock],
  ['backup', 'Back-up', DatabaseBackup], ['dmarc', 'E-mailbeveiliging', MailCheck], ['edr', 'Datto EDR', ShieldAlert], ['unifi', 'UniFi (netwerk)', ShieldAlert], ['siem', 'Kaseya SIEM en SaaS Alerts', ShieldAlert], ['darkweb', 'Dark Web ID en BullPhish ID', ShieldAlert], ['pax8', 'Pax8 (licentieprijzen)', ArrowRightLeft], ['signify', 'Signify (ondertekenen)', FileSignature], ['kaseya', 'Kaseya (diensten en factuur)', Layers], ['abonnementen', 'Abonnementen (Intune-beheer, Secudoc)', Smartphone], ['telefonie', 'Telefonie (IPOne)', Phone], ['klantdashboards', 'Klantdashboards', LayoutDashboard],
  ['werkt', 'Werkt alles?', Activity],   // alleen de app-beheerder
];

// Zoeken in Instellingen: op de naam van het onderdeel en op wat erin staat (trefwoorden).
const TREFWOORDEN = {
  werkt: 'livetest test testen controleren controle proef werkt fouten collega storing foutmelding',
  koppelingen: 'klant koppelen tenant microsoft 365 autotask pax8 datto site bedrijf gdap',
  autotask: 'api sleutel key gebruiker integratiecode toegang collega ticket status prioriteit queue contactpersoon werksoort billing code medewerkers resource',
  sla: 'reactietijd oplostijd deadline prioriteit service level',
  servicedesk: 'level 1 2 l1 l2 queue wachtrij triage verdelen tarief uurtarief tweede eerste lijn monitoring contracturen uren timesheet week',
  rmm: 'datto rmm apparaten computers domeincontroller server component installatie ad gebruiker kopieren omgeving api platform pinotage',
  kennis: 'it glue documentatie ai anthropic claude advies kennis tweede lijn kennislog',
  mail: 'e-mail mail.send bestelmail bestellingen cc servicedesk postvak proefmail',
  agenda: 'agenda outlook service call calendars planning medewerker',
  backup: 'back-up backup datto bcdr endpoint saas unitrends',
  dmarc: 'easydmarc dmarc spf dkim inky e-mailbeveiliging phishing',
  edr: 'datto edr antivirus infocyte isolatie token',
  unifi: 'unifi ubiquiti netwerk wifi switch router api sleutel',
  siem: 'siem saas alerts rocketcyber soc',
  darkweb: 'dark web id bullphish phishing training export',
  pax8: 'pax8 licenties prijzen microsoft abonnementen inkoop marge diensten bestellen',
  signify: 'ondertekenen handtekening offerte contract',
  kaseya: 'kaseya diensten factuur inkoop rmm edr inky back-up',
  abonnementen: 'abonnementen intune beheer secudoc maandelijks',
  telefonie: 'ipone telefonie bellen telefoon nummers',
  klantdashboards: 'klantdashboard dashboard kijkers organisatie mijn dag blokuren',
};
const normaal = (t) => String(t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

export default function Instellingen({ klanten }) {
  const [deel, setDeel] = useState(() => { let d = 'autotask'; try { d = localStorage.getItem('inst.deel') || d; } catch { /* geen opslag */ } return startTab('instellingen', d); });
  const [beheer, setBeheer] = useState(null);
  useEffect(() => { api('app.rol', {}, { quiet: true }).then((x) => setBeheer(!!x?.admin)).catch(() => setBeheer(false)); }, []);
  const delen = beheer ? DELEN : DELEN.filter(([k]) => k !== 'werkt');
  const kies = (d) => { setDeel(d); try { localStorage.setItem('inst.deel', d); } catch { /* geen opslag */ } };
  const [q, setQ] = useState('');
  const woorden = normaal(q).split(/\s+/).filter(Boolean);
  const zichtbaar = woorden.length ? delen.filter(([k, l]) => { const t = normaal(`${l} ${k} ${TREFWOORDEN[k] || ''}`); return woorden.every((w) => t.includes(w)); }) : delen;
  return (
    <div className="klanten breed">
      <Hero icon={InstIcoon} titel="Instellingen" sub={`Koppelingen en instellingen voor iedereen bij Justdata. Alleen de directie kan dit zien en wijzigen. Nu: ${(DELEN.find(([k]) => k === deel) || [])[1] || ''}`} />
      <div style={{ display: 'grid', gridTemplateColumns: '230px 1fr', gap: 16, alignItems: 'start' }}>
        <div className="card" style={{ padding: 6, position: 'sticky', top: 8 }}>
          <div style={{ position: 'relative', margin: '2px 2px 6px' }}>
            <Search size={14} style={{ position: 'absolute', left: 8, top: 9, color: 'var(--mu2)' }} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoeken in instellingen" style={{ width: '100%', paddingLeft: 28 }}
              onKeyDown={(e) => { if (e.key === 'Enter' && zichtbaar[0]) kies(zichtbaar[0][0]); if (e.key === 'Escape') setQ(''); }} />
          </div>
          {!zichtbaar.length && <div className="hint" style={{ padding: '4px 8px' }}>Niets gevonden voor '{q}'.</div>}
          {zichtbaar.map(([k, l, I]) => (
            <button key={k} type="button" onClick={() => kies(k)} className="li" style={{ width: '100%', border: 0, gap: 8, cursor: 'pointer', borderRadius: 6, justifyContent: 'flex-start', textAlign: 'left',
              background: deel === k ? '#e6f3fa' : 'transparent', color: deel === k ? '#003f6b' : '#323841', fontWeight: deel === k ? 700 : 400 }}>
              <I size={16} />{l}</button>))}
        </div>
        <div style={{ minWidth: 0 }}>
          {deel === 'koppelingen' ? <Klantkoppelingen />
            : deel === 'werkt' ? (beheer ? <WerktAlles /> : beheer === false ? <Msg>Dit onderdeel is alleen voor de app-beheerder.</Msg> : <Loading />)
            : deel === 'autotask' ? <><ToegangCollegas /><div style={{ height: 14 }} /><AutotaskInstellingen klanten={klanten} /></>
            : deel === 'sla' ? <SlaInstellingen />
            : deel === 'servicedesk' ? <><Inrichting /><div style={{ height: 14 }} /><UrenInstellingen /></>
              : deel === 'rmm' ? <><RmmKoppeling /><div style={{ height: 14 }} /><Omgevingen /></>
                : deel === 'kennis' ? <><SdOpties /><div style={{ height: 14 }} /><KennisLog /></>
                  : deel === 'mail' ? <MailInstellingen />
                    : deel === 'agenda' ? <AgendaKoppeling />
                      : deel === 'backup' ? <BackupKoppelingen />
                      : deel === 'klantdashboards' ? <KlantDashboardsInstellen />
                      : deel === 'edr' ? <EdrKoppeling />
                      : deel === 'unifi' ? <UnifiKoppeling />
                      : deel === 'siem' ? <SiemKoppeling />
                      : deel === 'darkweb' ? <><DarkWebKoppeling /><BullPhishKoppeling /><IngelezenExports /></>
                      : deel === 'kaseya' ? <><KaseyaProducten /><div style={{ height: 14 }} /><KaseyaKlanten /></>
                      : deel === 'telefonie' ? <TelefonieInstellingen />
                      : deel === 'abonnementen' ? <AbonnementenInstellingen />
                      : deel === 'signify' ? <SignifyKoppeling />
                      : deel === 'pax8' ? <><Pax8Koppeling /><div style={{ height: 14 }} /><Pax8Diensten /></>
                        : <><DmarcKoppeling /><div style={{ height: 14 }} /><InkyKoppeling /></>}
        </div>
      </div>
    </div>);
}

// Toegang voor collega's: alle Justdata-accounts (ook nieuwe stagiaires) mogen de gedeelde koppelingen lezen en bijwerken
function ToegangCollegas() {
  const [s, setS] = useState(null);
  const laad = () => api('toegang.status', {}, { quiet: true }).then(setS).catch((e) => setS({ error: e.message }));
  useEffect(() => { laad(); }, []);
  const regel = async () => { const r = await act('toegang.regelen', {}, { msg: "Toegang voor collega's regelen..." }); if (r) { setS(r); toast(r.ok ? "Geregeld: alle collega's kunnen de koppelingen gebruiken." : 'Niet helemaal gelukt, zie de melding.', r.ok ? 'g' : 'o'); } };
  return (
    <Card title="Toegang voor collega's" icon={Users}>
      <div className="hint" style={{ marginTop: 0 }}>Autotask, Datto en de andere koppelingen staan gedeeld in verborgen lijsten op de Justdata-site. De app geeft
        <b> iedereen binnen Justdata</b> (geen gasten of externen) toegang tot alleen die lijsten. Nieuwe collega's en stagiaires kunnen daardoor direct aan de slag; wie uit dienst gaat
        en zijn Microsoft-account kwijt is, kan er niet meer bij. De app controleert dit vanzelf als iemand van de directie de app opent.</div>
      {!s ? <Loading text="Controleren..." /> : s.error ? <Msg kind="warn">{s.error}</Msg> : <>
        {s.ok ? <Msg kind="ok">Alle collega's kunnen de gedeelde koppelingen gebruiken.</Msg> : <Msg kind="warn">Collega's kunnen nog niet bij alle gedeelde koppelingen: dan zien ze bijvoorbeeld 'Autotask is nog niet gekoppeld'.</Msg>}
        <div className="btns" style={{ margin: '4px 0' }}>{(s.lists || []).filter((x) => x.exists).map((x) => <Chip key={x.name} k={x.ok ? 'g' : 'o'} title={x.error || ''}>{x.name.replace('M365Beheer', '')}: {x.ok ? 'in orde' : 'geen toegang'}</Chip>)}</div>
        {s.group && <div className="hint">Toegang via de groep <b>{s.group.name}</b> in Entra ID ({s.group.dynamic ? 'vult zichzelf: alle actieve medewerkers, geen gasten'
          : "vaste groep: de app zet alle actieve medewerkers met een licentie erin als iemand van de directie de app opent"}).
          {s.group.added ? ` ${s.group.added} collega('s) toegevoegd.` : ''}{s.group.removed ? ` ${s.group.removed} weggehaald.` : ''}</div>}
        {(() => { const mist = [...new Set((s.lists || []).flatMap((x) => x.missing || []))];
          return mist.length ? <Msg kind="warn">Nog geen toegang: <b>{mist.join(', ')}</b>. Klik op Nu regelen; dan krijgen zij direct persoonlijk toegang.</Msg> : null; })()}
        {(s.errors || []).map((e) => <Msg key={e} kind="warn">{e}</Msg>)}
        <div className="btns">{!s.ok && <Btn v="p" icon={Users} onClick={regel}>Nu regelen</Btn>}<Btn s onClick={laad}>Opnieuw controleren</Btn></div>
      </>}
      <div className="hint">Nieuwe servicedeskmedewerker zonder eigen Autotask-account? Geef de gedeelde servicedeskmedewerker in Autotask een servicedeskrol met de voornaam van die collega
        (zoals in Microsoft 365). De app herkent die vanzelf, ook bij een kleine spelfout. Lukt dat niet, koppel de login dan hieronder bij Medewerkers.</div>
    </Card>);
}

// IT Glue, AI en tweede lijn (bestaand blok uit de servicedesk; heeft de servicedeskopties nodig)
function SdOpties() {
  const [o, setO] = useState(null);
  const laad = () => api('sd.opties', {}, { quiet: true }).then(setO).catch((e) => setO({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!o) return <Loading />;
  if (o.error) return <Msg kind="warn">{o.error}</Msg>;
  return <SdInstellingen o={o} onKlaar={laad} />;
}

// ================================================================ Datto RMM: componenten en klantomgevingen
function Omgevingen() {
  const [d, setD] = useState(null);
  const [comps, setComps] = useState(null);
  const [bewerk, setBewerk] = useState(null);
  const laad = () => api('omg.instellingen', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => {
    laad();
    api('rmm.componenten', {}, { quiet: true }).then((r) => setComps(r.components)).catch((e) => setComps({ error: e.message }));
  }, []);
  if (!d) return <Loading text="Klantomgevingen ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const ad = d.components?.adKopie;
  const zetAd = async (uid) => {
    const k = (comps || []).find((x) => x.uid === uid);
    const r = await act('omg.componenten.set', { adKopie: k ? { uid: k.uid, name: k.name } : null }, { msg: 'Opslaan...' });
    if (r) { setD({ ...d, components: r.components }); toast('Opgeslagen.', 'g'); }
  };
  const lijst = Object.entries(d.customers || {}).sort((a, b) => String(a[1].name).localeCompare(String(b[1].name)));
  return (
    <>
      <Card title="Component voor servergebruikers" icon={Server}>
        <div className="hint" style={{ marginTop: 0 }}>Het Datto-component dat een AD-gebruiker kopieert op de domeincontroller. Maak het één keer aan in Datto RMM
          (Components &gt; New &gt; PowerShell) met het script <b>app\server\datto\AD-gebruiker-kopieren.ps1</b> (ook in Scripts\Datto) en de variabelen TemplateUser, FirstName, LastName,
          SamAccountName, Password, UpnSuffix, DisplayName en ChangeAtLogon.</div>
        {Array.isArray(comps) ? (
          <select value={ad?.uid || ''} onChange={(e) => zetAd(e.target.value)} style={{ minWidth: 320, width: 'auto' }}>
            <option value="">Kies het component...</option>{comps.map((k) => <option key={k.uid} value={k.uid}>{k.name}</option>)}</select>)
          : comps?.error ? <Msg kind="warn">{comps.error}</Msg> : <Loading text="Componenten ophalen uit Datto RMM..." />}
        {ad && Array.isArray(comps) && (() => { const k = comps.find((x) => x.uid === ad.uid); const mis = k ? ['TemplateUser', 'FirstName', 'LastName', 'SamAccountName', 'Password', 'UpnSuffix'].filter((v) => !(k.variables || []).includes(v)) : [];
          return mis.length ? <Msg kind="warn">Dit component mist de variabele(n): {mis.join(', ')}.</Msg> : null; })()}
      </Card>
      <div style={{ height: 14 }} />
      <ConsoleInstellen /><EdrControleInstellen Card={Card} />
      <div style={{ height: 14 }} />
      <Card title="Klantomgevingen" icon={MonitorSmartphone} right={<Btn s v="p" icon={Plus} onClick={() => setBewerk({ nieuw: true })}>Klant toevoegen</Btn>}>
        <div className="hint" style={{ marginTop: 0 }}>Per klant: de domeincontroller voor <b>servergebruikers</b> (knop Nieuwe gebruiker bij een ticket) en de
          onderdelen van de <b>computerinstallatie</b> (bijv. Coligo, Office en een printerscript).</div>
        {bewerk && <KlantBewerken x={bewerk} comps={Array.isArray(comps) ? comps : []} onKlaar={(r) => { setBewerk(null); if (r) setD({ ...d, customers: r.customers }); }} />}
        {!lijst.length && !bewerk && <div className="hint">Nog geen klanten ingesteld.</div>}
        <div className="list" style={{ marginTop: 6 }}>{lijst.map(([cid, x]) => (
          <div key={cid} className="li" style={{ cursor: 'default', alignItems: 'flex-start' }}>
            <span className="m"><b>{x.name}</b>
              <small style={{ display: 'block' }}>{x.server?.deviceUid ? `Servergebruikers: ${x.server.deviceName} · ${x.server.domain}${x.server.template ? ` · kopie van ${x.server.template}` : ''}${x.server.sync ? ' · Entra Connect' : ''}` : 'Geen servergebruikers'}</small>
              <small style={{ display: 'block' }}>{x.install?.components?.length ? `${x.install.label}: ${x.install.components.map((k) => k.name).join(', ')}` : 'Geen computerinstallatie'}</small></span>
            <span className="btns" style={{ margin: 0 }}><Btn s icon={Pencil} onClick={() => setBewerk({ companyId: +cid, ...x })}>Wijzigen</Btn>
              <Btn s icon={Trash2} onClick={async () => { if (await ask(`Instellingen van ${x.name} verwijderen?`, 'Verwijderen', true)) { const r = await act('omg.opslaan', { companyId: +cid, remove: true }); if (r) setD({ ...d, customers: r.customers }); } }} /></span>
          </div>))}</div>
      </Card>
    </>);
}

// Console (PowerShell / CMD op computers): staat het component er, en wie mag het gebruiken
function ConsoleInstellen() {
  const [s, setS] = useState(null);
  const laad = (fresh) => api('con.status', { fresh: !!fresh }, { quiet: true }).then(setS).catch(() => setS({ ready: false, reason: 'Niet te controleren.' }));
  useEffect(() => { laad(true); }, []);
  if (!s) return <Loading text="Console controleren..." />;
  return (
    <Card title="Console (PowerShell en CMD)" icon={MonitorSmartphone}>
      {s.ready ? <Msg kind="ok">Het component Justdata console staat klaar in Datto.</Msg> : <Msg kind="warn">{s.reason} Maak het eenmalig aan in Datto RMM: Automation &gt; Components &gt; Create Component &gt; Scripts &gt; PowerShell, naam precies <b>Justdata console</b>, script
        <b> Justdata-console.ps1</b>, timeout <b>7500</b> seconden en de variabelen (String, standaardwaarde -): <b>ConsoleRelay, ConsoleSession, ConsoleToken, ConsoleBoot, ConsoleKey</b>.</Msg>}
      <label className="f">Wie mag de console gebruiken?</label>
      <div>Iedereen van Justdata (servicedesk en directie), behalve de administratie.</div>
      <div className="hint">De console werkt als SYSTEM: volledige beheerrechten op de computer van de klant. De opdrachten komen als interne notitie op het gekozen ticket. Zonder ticket kan ook; dat staat in het logboek.</div>
      <div className="btns">
        <Btn s v={s.ready ? '' : 'p'} onClick={async () => { const r = await act('con.script', {}); if (r) navigator.clipboard.writeText(r.text).then(() => toast('Script gekopieerd: plak het in het Datto-component.', 'g'), () => toast('Kopiëren is niet gelukt.', 'e')); }}>Script kopiëren</Btn>
        <Btn s onClick={() => laad(true).then(consoleVergeten)}>Opnieuw controleren</Btn></div>
    </Card>);
}

function KlantBewerken({ x, comps, onKlaar }) {
  const [klant, setKlant] = useState(x.nieuw ? null : { id: x.companyId, name: x.name });
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState(null);
  const [apparaten, setApparaten] = useState(null);
  const [s, setS] = useState({ deviceUid: x.server?.deviceUid || '', deviceName: x.server?.deviceName || '', domain: x.server?.domain || '', template: x.server?.template || '', sync: !!x.server?.sync });
  const [inst, setInst] = useState({ label: x.install?.label || 'Computerinstallatie', components: x.install?.components || [] });
  const [filter, setFilter] = useState('');
  useEffect(() => {
    if (zoek.trim().length < 2) { setGevonden(null); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setGevonden(r.companies)).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [zoek]);
  useEffect(() => {
    if (!klant) return;
    setApparaten(null);
    api('rmm.siteapparaten', { companyId: klant.id, companyName: klant.name, servers: true }, { quiet: true }).then((r) => setApparaten(r.devices)).catch(() => setApparaten([]));
  }, [klant]);
  const opslaan = async () => {
    const r = await act('omg.opslaan', { companyId: klant.id, name: klant.name, server: s.deviceUid ? s : {}, install: inst }, { msg: 'Opslaan...' });
    if (r) { toast('Opgeslagen.', 'g'); onKlaar(r); }
  };
  const aan = new Set(inst.components.map((k) => k.uid));
  const zichtComps = comps.filter((k) => !/ad[- ]?gebruiker\s*kopi|computer\s*hernoem/i.test(k.name)).filter((k) => !filter.trim() || k.name.toLowerCase().includes(filter.trim().toLowerCase()));   // serveraccount en hernoemen hebben eigen knoppen
  return (
    <div className="card" style={{ padding: 12, margin: '8px 0', border: '1px solid #cfe3ef' }}>
      <label className="f">Klant (Autotask-bedrijf)</label>
      {klant ? <div className="btns" style={{ alignItems: 'center', margin: 0 }}><b>{klant.name}</b>{x.nieuw && <button className="linkknop" onClick={() => setKlant(null)}>andere klant</button>}</div> : <>
        <div className="ts-zoek"><Search size={14} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek het bedrijf..." /></div>
        {gevonden && <div className="list" style={{ maxHeight: 180 }}>{gevonden.map((b) => <div key={b.id} className="li" onClick={() => { setKlant(b); setGevonden(null); }}><b>{b.name}</b></div>)}</div>}</>}
      {klant && <>
        <h4 style={{ margin: '14px 0 4px' }}><Server size={14} /> Servergebruikers</h4>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <div><label className="f">Domeincontroller (Datto-apparaat)</label>
            {!apparaten ? <Loading text="Apparaten ophalen..." /> : (
              <select value={s.deviceUid} onChange={(e) => { const a = apparaten.find((y) => y.uid === e.target.value); setS({ ...s, deviceUid: e.target.value, deviceName: a?.name || '' }); }} style={{ minWidth: 240 }}>
                <option value="">Geen (geen servergebruikers)</option>
                {apparaten.map((a) => <option key={a.uid} value={a.uid}>{a.name}{a.os ? ` · ${a.os}` : ''}</option>)}</select>)}</div>
          <div><label className="f">AD-domein (optioneel)</label><input value={s.domain} onChange={(e) => setS({ ...s, domain: e.target.value })} placeholder="leeg = zoekt de server zelf" title="Leeg: het script neemt het domein van de server zelf" style={{ width: 200 }} /></div>
          <div><label className="f">Standaard kopie van (optioneel)</label><input value={s.template} onChange={(e) => setS({ ...s, template: e.target.value })} placeholder="bijv. sjabloon.gebruiker" style={{ width: 200 }} /></div>
        </div>
        <Check checked={s.sync} onChange={(v) => setS({ ...s, sync: v })}>Deze klant synchroniseert AD naar Microsoft 365 (Entra Connect): dan geen apart cloudaccount aanmaken</Check>
        <h4 style={{ margin: '14px 0 4px' }}><MonitorSmartphone size={14} /> Computerinstallatie</h4>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div><label className="f">Naam van de knop</label><input value={inst.label} onChange={(e) => setInst({ ...inst, label: e.target.value })} style={{ width: 220 }} /></div>
          <div style={{ flex: 1, minWidth: 200 }}><label className="f">Componenten (in deze volgorde)</label><input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Zoek component..." style={{ width: '100%' }} /></div>
        </div>
        {inst.components.length > 0 && <div className="btns" style={{ margin: '6px 0' }}>{inst.components.map((k, i) => <Chip key={k.uid} k="g">{i + 1}. {k.name}</Chip>)}</div>}
        <div className="list" style={{ maxHeight: 200 }}>{zichtComps.map((k) => (
          <label key={k.uid} className="li" style={{ cursor: 'pointer' }}><input type="checkbox" checked={aan.has(k.uid)}
            onChange={(e) => setInst({ ...inst, components: e.target.checked ? [...inst.components, { uid: k.uid, name: k.name }] : inst.components.filter((y) => y.uid !== k.uid) })} />
            <span className="m"><b>{k.name}</b>{k.description && <small>{k.description}</small>}</span></label>))}
          {!comps.length && <div className="li empty">Geen componenten gevonden (is Datto RMM gekoppeld?).</div>}</div>
      </>}
      <div className="foot"><button className="btn" onClick={() => onKlaar(null)}>Annuleren</button><button className="btn p" disabled={!klant} onClick={opslaan}><Save size={14} /> Opslaan</button></div>
    </div>);
}
