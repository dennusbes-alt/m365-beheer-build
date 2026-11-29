// Acties vanuit een ticket: nieuwe gebruiker (servergebruiker via Datto op de domeincontroller + Microsoft 365-account + licentie)
// en computerinstallatie (Datto-componenten van de klant op een gekozen pc). Instellen per klant: Instellingen > Datto RMM.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Cloud, HardDrive, KeyRound, Loader2, MonitorDown, Package, Play, RefreshCw, Search, Server, UserPlus, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading, genPw } from './ui.jsx';
import { productenOpTicket } from './Voorraad.jsx';

// Welke klanten hebben servergebruikers / computerinstallatie (1 min onthouden)
let _omg = null; let _omgT = 0;
export function useOmgevingen() {
  const [o, setO] = useState(_omg);
  useEffect(() => {
    if (_omg && Date.now() - _omgT < 60000) return;
    api('omg.lijst', {}, { quiet: true }).then((r) => { _omg = r; _omgT = Date.now(); setO(r); }).catch(() => setO({ server: [], install: [], detail: {} }));
  }, []);
  return o;
}

const sam = (v, a) => `${v}.${a}`.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9.]/g, '').slice(0, 20);

// Status van Datto-jobs, ververst elke 8 s tot alles klaar is
function JobStatus({ jobs }) {
  const [st, setSt] = useState({});
  const t = useRef(null);
  useEffect(() => {
    const vraag = async () => {
      try {
        const r = await api('omg.job', { jobs: jobs.map((j) => ({ uid: j.uid })) }, { quiet: true });
        const m = Object.fromEntries(r.jobs.map((x) => [x.uid, x]));
        setSt(m);
        if (r.jobs.some((x) => !x.done)) t.current = setTimeout(vraag, 8000);
      } catch { t.current = setTimeout(vraag, 15000); }
    };
    vraag();
    return () => clearTimeout(t.current);
  }, [jobs]);
  return (
    <div style={{ display: 'grid', gap: 6, marginTop: 8 }}>
      {jobs.map((j) => {
        const s = st[j.uid];
        const icoon = !s || !s.done ? <Loader2 size={15} className="draai" /> : s.ok === false ? <XCircle size={15} color="#c0392b" /> : <CheckCircle2 size={15} color="#1b8a55" />;
        return (
          <div key={j.uid} className="card" style={{ padding: 8 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{icoon}<b>{j.component || j.name}</b>
              <Chip k={!s || !s.done ? 'mu' : s.ok === false ? 'r' : 'g'}>{!s ? 'gestart' : !s.done ? (s.status || 'bezig') : s.ok === false ? 'mislukt' : 'gelukt'}</Chip></div>
            {s?.output && <details style={{ marginTop: 4 }}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Uitvoer</summary>
              <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11.5, maxHeight: 180, overflow: 'auto', margin: '4px 0 0' }}>{s.output}</pre></details>}
          </div>);
      })}
      <div className="hint" style={{ margin: 0 }}>De uitkomst komt ook als notitie op het ticket. Je kunt dit venster sluiten; de job loopt door in Datto.</div>
    </div>);
}

// ================================================================ Nieuwe gebruiker
// Logische volgorde: is er een licentie? Nee = eerst alleen de bestelling doorgeven (en eventueel hardware en het serveraccount);
// na het bestellen komt er een melding en staat in het ticket 'Gebruiker nu aanmaken'. Ja = direct het Microsoft 365-scherm (ingevuld).
// opts: {alleenServer, vooraf: {given, sur, title, mobile}, licId, besteld}
export const nieuweGebruiker = (t, omg, opts = {}) => openModal((close) => <NieuweGebruiker t={t} omg={omg} opts={opts} close={close} />, { wide: true });
export const omgevingenVergeten = () => { _omg = null; _omgT = 0; };

function NieuweGebruiker({ t, omg, opts, close }) {
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const heeftServer = (omg?.server || []).includes(String(t.companyId));
  const vo = opts.vooraf || {};
  const [v, setV] = useState({ given: vo.given || '', sur: vo.sur || '', mobile: vo.mobile || '', title: vo.title || '' });
  const [licKeuze, setLicKeuze] = useState(opts.alleenServer ? 'geen' : opts.besteld ? 'vrij' : '');   // '' = nog kiezen, 'vrij' of 'bestellen'
  const [server, setServer] = useState(heeftServer && (opts.alleenServer || !(opts.besteld && vo.server)));
  const [m365, setM365] = useState(!opts.alleenServer && !(heeftServer && cfg.sync));
  const [srv, setSrv] = useState({ template: cfg.template || '', sam: vo.given ? sam(vo.given, vo.sur || '') : '', samHand: false, pw: genPw() });
  const [lic, setLic] = useState({ product: 'Microsoft 365 Business Premium', qty: 1 });
  const [bezig, setBezig] = useState(false);
  const [jobs, setJobs] = useState(null);
  const [klaar, setKlaar] = useState(null);
  const z = (k) => (e) => { const n = { ...v, [k]: e.target.value }; setV(n); if (!srv.samHand && (k === 'given' || k === 'sur')) setSrv((s) => ({ ...s, sam: sam(n.given, n.sur) })); };
  const naam = v.given.trim() && v.sur.trim();
  const serverOk = !server || (srv.template.trim() && srv.sam && srv.pw.length >= 10);
  const naarM365 = () => {
    window.dispatchEvent(new CustomEvent('jd-m365-nieuw', { detail: { companyId: t.companyId, company: t.company, ticket: { id: t.id, number: t.number, title: t.title }, licId: opts.licId || null,
      user: { given: v.given.trim(), sur: v.sur.trim(), mobile: v.mobile.trim(), title: v.title.trim(), pw: server ? srv.pw : '' } } }));
    close(true);
  };
  const serverStarten = async () => {
    const r = await act('omg.servergebruiker', { companyId: t.companyId, ticketId: t.id, ticketNumber: t.number, template: srv.template.trim(), firstName: v.given.trim(),
      lastName: v.sur.trim(), sam: srv.sam, password: srv.pw }, { msg: 'Datto-job starten op de domeincontroller...' });
    if (r) setJobs([{ ...r.job, component: `Servergebruiker ${srv.sam}@${r.domain} op ${r.device}` }]);
    return !!r;
  };
  const uitvoeren = async () => {
    setBezig(true);
    const gedaan = [];
    if (server && await serverStarten()) gedaan.push('server');
    if (licKeuze === 'bestellen') {
      const r = await act('lic.aanvragen', { product: lic.product.trim(), qty: +lic.qty || 1, note: `Nieuwe gebruiker ${v.given.trim()} ${v.sur.trim()}`, ticketId: t.id,
        ticketNumber: t.number, companyId: t.companyId, companyName: t.company, newUser: { ...v, server: gedaan.includes('server'), m365 } }, { msg: 'Bestelling doorgeven...' });
      if (r) gedaan.push('lic');
    }
    setBezig(false);
    if (licKeuze === 'vrij' && m365 && !server) { naarM365(); return; }   // alleen Microsoft 365: meteen het scherm openen
    setKlaar(gedaan);
  };
  const knop = licKeuze === 'bestellen' ? 'Bestelling doorgeven' : licKeuze === 'vrij' && m365 && !server ? 'Microsoft 365-account aanmaken' : server ? 'Serveraccount aanmaken' : 'Verder';
  const kan = naam && serverOk && !bezig && (licKeuze === 'bestellen' ? lic.product.trim() : licKeuze === 'geen' ? server : licKeuze === 'vrij' ? (server || m365) : false);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><UserPlus size={18} />{opts.alleenServer ? 'Serveraccount aanmaken' : 'Nieuwe gebruiker'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {t.company}. Alles wat je hier doet komt met tijd in het ticket.</div>
      {klaar ? <>
        {jobs && <><b>Serveraccount</b><JobStatus jobs={jobs} /></>}
        {klaar.includes('server') && <Msg kind="info">Tijdelijk wachtwoord voor {srv.sam}: <b style={{ userSelect: 'text', fontFamily: 'monospace' }}>{srv.pw}</b> (wijzigen bij de eerste aanmelding).</Msg>}
        {klaar.includes('lic') && <Msg kind="ok">Bestelling doorgegeven ({lic.qty}x {lic.product}). Het ticket wacht op de directie. Zodra de licentie besteld is krijg je een melding;
          open dan het ticket en klik op <b>Gebruiker nu aanmaken</b> (alles staat dan al ingevuld).</Msg>}
        {cfg.sync && klaar.includes('server') && <Msg kind="info">Deze klant synchroniseert met Microsoft 365 (Entra Connect): het Microsoft 365-account verschijnt na de synchronisatie vanzelf. Wijs daarna de licentie toe.</Msg>}
        <div className="foot"><button className="btn" onClick={() => close(true)}>Sluiten</button>
          {licKeuze === 'vrij' && m365 && <button className="btn p" onClick={naarM365}><Cloud size={14} /> Verder: Microsoft 365-account</button>}</div>
      </> : <>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Voornaam</label><input value={v.given} onChange={z('given')} autoFocus style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Achternaam</label><input value={v.sur} onChange={z('sur')} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Functie (optioneel)</label><input value={v.title} onChange={z('title')} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Mobiel (optioneel)</label><input value={v.mobile} onChange={z('mobile')} style={{ width: '100%' }} /></div>
        </div>

        {!opts.alleenServer && !opts.besteld && <>
          <label className="f" style={{ marginTop: 12 }}>1. Is er een Microsoft 365-licentie voor deze medewerker?</label>
          <div className="ng-keuze">
            <button type="button" className={licKeuze === 'vrij' ? 'on' : ''} onClick={() => setLicKeuze('vrij')}><CheckCircle2 size={18} /><span><b>Ja, er is een licentie vrij</b><small>Dan maak je het account nu aan.</small></span></button>
            <button type="button" className={licKeuze === 'bestellen' ? 'on' : ''} onClick={() => setLicKeuze('bestellen')}><KeyRound size={18} /><span><b>Nee, eerst bestellen (Pax8)</b><small>Nu alleen de bestelling doorgeven; het account maak je na het bestellen.</small></span></button>
          </div>
        </>}
        {opts.besteld && <Msg kind="ok">De licentie is besteld. Maak nu het account aan.{vo.server ? ' Het serveraccount is eerder al aangemaakt.' : ''}</Msg>}

        {licKeuze && <>
          {!opts.alleenServer && <label className="f" style={{ marginTop: 12 }}>2. Wat moet er gebeuren?</label>}
          <div className="card" style={{ padding: 10, marginTop: 6, opacity: heeftServer ? 1 : 0.7 }}>
            <Check checked={server} onChange={(x) => setServer(x && heeftServer)}><Server size={14} /> <b>Serveraccount (Active Directory)</b>
              {heeftServer ? <> op {cfg.dc}{cfg.domain ? ` (${cfg.domain})` : ''}{cfg.auto ? <span className="hint" style={{ margin: 0 }}> · automatisch herkend in Datto ({cfg.reason})</span> : null}</> : null}</Check>
            {!heeftServer && <div className="hint" style={{ margin: '2px 0 0' }}>Voor deze klant is geen domeincontroller ingesteld (geen serveromgeving, of nog niet ingericht: ticketvenster &gt; Klantomgeving &gt; Nu instellen).</div>}
            {server && <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
              <div><label className="f">Kopie van (gebruikersnaam)</label><input value={srv.template} onChange={(e) => setSrv({ ...srv, template: e.target.value })} placeholder="bijv. j.jansen" style={{ width: 180 }} /></div>
              <div><label className="f">Nieuwe gebruikersnaam</label><input value={srv.sam} onChange={(e) => setSrv({ ...srv, sam: e.target.value.slice(0, 20), samHand: true })} style={{ width: 180 }} /></div>
              <div><label className="f">Tijdelijk wachtwoord</label><div className="btns" style={{ margin: 0 }}><input value={srv.pw} onChange={(e) => setSrv({ ...srv, pw: e.target.value })} style={{ width: 170, fontFamily: 'monospace' }} />
                <Btn s icon={RefreshCw} onClick={() => setSrv({ ...srv, pw: genPw() })} title="Nieuw wachtwoord" /></div></div>
            </div>}
            {server && <div className="hint">Een kopie zoals in Active Directory: zelfde OU, groepen, afdeling, aanmeldscript en basismap. UPN: {srv.sam || '...'}@{cfg.domain || '(domein van de server)'}.</div>}
          </div>

          {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8, opacity: licKeuze === 'bestellen' ? 0.6 : 1 }}>
            <Check checked={m365 && licKeuze !== 'bestellen'} onChange={(x) => licKeuze !== 'bestellen' && setM365(x)}><Cloud size={14} /> <b>Microsoft 365-account</b></Check>
            <div className="hint" style={{ margin: '2px 0 0' }}>{licKeuze === 'bestellen' ? 'Kan pas als de licentie besteld is. Je krijgt een melding; daarna staat in het ticket de knop "Gebruiker nu aanmaken".'
              : cfg.sync ? 'Let op: deze klant synchroniseert AD met Microsoft 365. Maak hier alleen een account als het een cloud-only gebruiker is.'
                : 'Opent direct het scherm Nieuwe gebruiker van de klant, al ingevuld. Alles wat je daar doet komt met tijd in dit ticket.'}</div>
          </div>}

          {licKeuze === 'bestellen' && <div className="card" style={{ padding: 10, marginTop: 8 }}>
            <b><KeyRound size={14} /> Licentie bestellen (Pax8)</b>
            <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
              <div style={{ flex: 1, minWidth: 240 }}><label className="f">Licentie</label><input value={lic.product} onChange={(e) => setLic({ ...lic, product: e.target.value })} style={{ width: '100%' }} /></div>
              <div><label className="f">Aantal</label><input type="number" min={1} value={lic.qty} onChange={(e) => setLic({ ...lic, qty: e.target.value })} style={{ width: 80 }} /></div>
            </div>
            <div className="hint">De directie bestelt in Pax8 en past het contract aan; het ticket wacht zolang op collega. Iedereen ziet in het ticket wie de bestelling oppakt.</div>
          </div>}
          {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}><Package size={14} /><span style={{ flex: 1 }}><b>Hardware nodig?</b> <span className="hint" style={{ margin: 0 }}>Bijv. laptop of headset: zoek in de voorraad of laat het bestellen.</span></span>
            <Btn s icon={Package} onClick={() => productenOpTicket(t)}>Voorraad / bestellen</Btn></div>}
        </>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!kan} onClick={uitvoeren}><Play size={14} /> {knop}</button></div>
      </>}
    </>);
}

// ================================================================ Computerinstallatie
export const computerInstallatie = (t, omg) => openModal((close) => <Installatie t={t} omg={omg} close={close} />, { wide: true });

function Installatie({ t, omg, close }) {
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const [lijst, setLijst] = useState(null);
  const [q, setQ] = useState('');
  const [dev, setDev] = useState(null);
  const [comps, setComps] = useState(cfg.install || []);
  const [jobs, setJobs] = useState(null);
  useEffect(() => { api('rmm.siteapparaten', { companyId: t.companyId, companyName: t.company }, { quiet: true }).then((r) => setLijst(r.devices)).catch((e) => { toast(e.message, 'e'); setLijst([]); }); }, [t.companyId, t.company]);
  const zicht = (lijst || []).filter((d) => !q.trim() || `${d.name} ${d.user} ${d.os}`.toLowerCase().includes(q.trim().toLowerCase()));
  const start = async () => {
    const r = await act('omg.installatie', { companyId: t.companyId, deviceUid: dev.uid, deviceName: dev.name, ticketId: t.id, ticketNumber: t.number,
      componentNames: comps }, { msg: 'Datto-jobs starten...' });
    if (r) { setJobs(r.jobs); if (r.errors.length) toast(`Niet gestart: ${r.errors.join('; ')}`, 'e'); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><MonitorDown size={18} />{cfg.installLabel || 'Computerinstallatie'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {t.company}. Draait via Datto RMM na elkaar: {(cfg.install || []).join(', ')}.</div>
      {jobs ? <><b>Op {dev.name}</b><JobStatus jobs={jobs} /><div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div></> : <>
        <label className="f">Apparaat (uit Datto RMM)</label>
        {dev ? <div className="li on" style={{ cursor: 'default' }}><HardDrive size={15} /><span className="m"><b>{dev.name}</b><small>{[dev.user, dev.os, dev.online ? 'online' : `offline, laatst ${dev.lastSeen}`].filter(Boolean).join(' · ')}</small></span>
          <Btn s onClick={() => setDev(null)}>Ander apparaat</Btn></div> : <>
          <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek op naam of gebruiker..." /></div>
          {!lijst ? <Loading text="Apparaten ophalen uit Datto RMM..." /> : (
            <div className="list" style={{ maxHeight: 280, marginTop: 6 }}>
              {zicht.map((d) => <div key={d.uid} className="li" onClick={() => setDev(d)}><HardDrive size={15} style={{ color: d.online ? '#1b8a55' : '#8a97a5' }} />
                <span className="m"><b>{d.name}</b><small>{[d.user, d.os, d.online ? 'online' : `offline, laatst ${d.lastSeen}`].filter(Boolean).join(' · ')}</small></span></div>)}
              {!zicht.length && <div className="li empty">Geen apparaten gevonden voor deze klant in Datto RMM.</div>}
            </div>)}
        </>}
        <label className="f">Wat installeren</label>
        {(cfg.install || []).map((n) => <Check key={n} checked={comps.includes(n)} onChange={(x) => setComps(x ? [...comps, n] : comps.filter((y) => y !== n))}>{n}</Check>)}
        {dev && !dev.online && <Msg kind="warn">Dit apparaat is offline. De jobs starten zodra het weer online is (Datto bewaart ze een tijd).</Msg>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!dev || !comps.length} onClick={start}><Play size={14} /> Installatie starten</button></div>
      </>}
    </>);
}
