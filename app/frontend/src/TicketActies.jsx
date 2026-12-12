// Acties vanuit een ticket: nieuwe gebruiker (servergebruiker via Datto op de domeincontroller + Microsoft 365-account + licentie)
// en computerinstallatie (Datto-componenten van de klant op een gekozen pc). Instellen per klant: Instellingen > Datto RMM.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Cloud, HardDrive, KeyRound, Loader2, Megaphone, MonitorDown, Package, Play, RefreshCw, Search, Server, UserMinus, UserPlus, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading, genPw } from './ui.jsx';
import { productenOpTicket } from './Voorraad.jsx';
import { LicentieBijKeuze, LicentieOpzegKeuze, LicentieOpzegUitleg, licKlaar, licVelden, opzegKlaar, opzegVelden } from './Licenties.jsx';
import { ApparaatKiezer } from './Apparaatkiezer.jsx';
import { useM365 } from './koppelingen.js';
import { LicentiesNu, useLicentiesNu } from './LicentiesNu.jsx';
import { ZelfInPax8 } from './Pax8Zelf.jsx';
import { TelProcHint, telStart, useTelProc, viaProcedure } from './TelProc.jsx';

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

// Status van Datto-jobs, ververst elke 4 s tot alles klaar is
function JobStatus({ jobs }) {
  const [st, setSt] = useState({});
  const t = useRef(null);
  useEffect(() => {
    const vraag = async () => {
      try {
        const r = await api('omg.job', { jobs: jobs.map((j) => ({ uid: j.uid })) }, { quiet: true });
        const m = Object.fromEntries(r.jobs.map((x) => [x.uid, x]));
        setSt(m);
        if (r.jobs.some((x) => !x.done)) t.current = setTimeout(vraag, 4000);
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

// ================================================================ Medewerker uit dienst
// Andersom hetzelfde als een nieuwe medewerker: licentie opzeggen (de directie doet het in Pax8; het ticket wacht en blijft op jouw naam),
// serveraccount uitschakelen (Datto-job op de domeincontroller) en daarna het Microsoft 365-scherm 'Medewerker uit dienst' (ingevuld).
// Alles wat je doet komt met tijd in de registratie van dit ticket; vanuit Microsoft 365 kom je met 'Terug naar ticket' terug.
// Keuzelijst met de echte AD-gebruikers van de klant (Datto-job 'AD-gebruikers lijst' op de DC). v2.87: gedeeld bewaard en altijd direct;
// ververst op de achtergrond. Alleen de allereerste keer per klant wacht je op de server.
// Typen mag altijd; de lijst filtert mee. naam: bij precies één gebruiker met die naam wordt hij vanzelf gekozen (onAuto).
export function AdKiezer({ companyId, value, onChange, naam = '', email = '', onAuto, onLijst, placeholder = 'Kies of typ de gebruikersnaam', width = 260 }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  const [ou, setOu] = useState('');
  const tm = useRef(null);
  const auto = useRef(false);
  const laad = (fresh = false) => api('omg.adusers', { companyId, fresh }, { quiet: true }).then((r) => {
    setD(r);
    if (r.busy || r.refreshing) tm.current = setTimeout(() => laad(false), r.busy ? 3000 : 6000);
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { if (companyId != null) laad(false); return () => clearTimeout(tm.current); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const users = d?.users || [];
  const ous = [...new Set(users.map((u) => u.ou).filter(Boolean))].sort();
  useEffect(() => {
    if (onLijst && users.length) onLijst(users);
    if (!onAuto || !users.length || !(naam.trim() || email.trim())) return;
    const n = naam.trim().toLowerCase();
    const m = email.trim().toLowerCase();
    let hit = m ? users.filter((u) => u.upn.toLowerCase() === m) : [];   // zelfde adres is zekerder dan zelfde naam
    if (hit.length !== 1) hit = users.filter((u) => u.name.toLowerCase() === n);
    if (hit.length === 1 && (!auto.current || auto.current !== hit[0].sam)) { auto.current = hit[0].sam; onAuto(hit[0]); }
  }, [d, naam, email]); // eslint-disable-line react-hooks/exhaustive-deps
  const zoek = String(value || '').toLowerCase();
  const woorden = naam.toLowerCase().split(/\s+/).filter((w) => w.length > 2);
  const lijkt = (u) => woorden.filter((w) => `${u.name} ${u.sam}`.toLowerCase().includes(w)).length;
  const passend = [...users].sort((a, b) => lijkt(b) - lijkt(a)).filter((u) => (!ou || u.ou === ou) && (!zoek || `${u.name} ${u.sam} ${u.upn} ${u.title}`.toLowerCase().includes(zoek))).slice(0, 80);
  const gekozen = users.find((u) => u.sam.toLowerCase() === zoek);
  return (
    <div style={{ position: 'relative', width }}>
      <input type="text" value={value} onChange={(e) => { onChange(e.target.value.trim(), null); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 180)}
        placeholder={d?.busy ? 'Lijst ophalen van de server...' : placeholder} style={{ width: '100%' }} />
      <div className="hint" style={{ margin: '2px 0 0', fontSize: 11.5 }}>
        {d?.busy ? <><span className="spin" style={{ width: 10, height: 10 }} /> Gebruikers eenmalig ophalen op {d.dc} via Datto (daarna direct beschikbaar, ook voor collega's)</>
          : d?.error ? <span style={{ color: 'var(--rd)' }}>{d.error} Typ de gebruikersnaam zelf.</span>
            : d?.available === false ? `${d.reason} Typ de gebruikersnaam zelf.`
              : users.length ? <>{gekozen ? <b>{gekozen.name}</b> : `${users.length} AD-gebruikers${d.refreshing ? ' · wordt ververst' : ''}`}{gekozen?.ou ? ` · ${gekozen.ou}` : ''} · <a href="#" onMouseDown={(e) => { e.preventDefault(); setD({ ...d, busy: true }); laad(true); }}>vernieuwen</a></> : ''}
      </div>
      {open && users.length > 0 && (
        <div className="ad-lijst">
          {ous.length > 1 && <select value={ou} onMouseDown={(e) => e.stopPropagation()} onChange={(e) => setOu(e.target.value)} style={{ width: '100%', marginBottom: 4 }}>
            <option value="">Alle OU's ({users.length})</option>{ous.map((o) => <option key={o} value={o}>{o} ({users.filter((u) => u.ou === o).length})</option>)}</select>}
          {passend.map((u) => (
            <div key={u.sam} className="ad-rij" onMouseDown={(e) => { e.preventDefault(); onChange(u.sam, u); setOpen(false); }}>
              <b>{u.name}</b> <span className="hint" style={{ margin: 0 }}>{u.sam}</span>
              <small>{[u.title, u.ou, u.last && `laatst aangemeld ${u.last.split('-').reverse().join('-')}`].filter(Boolean).join(' · ')}</small></div>))}
          {!passend.length && <div className="hint" style={{ padding: 6 }}>Geen gebruiker gevonden met "{value}".</div>}
        </div>)}
    </div>);
}

// opts: {runId, vooraf: {given, sur, email}} vanuit de vaste procedure; zonder runId gaat een klant met zo'n procedure eerst daarheen
export const uitDienst = async (t, omg, opts = {}) => {
  const p = opts.runId ? null : await viaProcedure(t, 'uit');
  return p ? p.uit : openModal((close) => <UitDienstVenster t={t} omg={omg} opts={opts} close={close} />, { wide: true });
};

function UitDienstVenster({ t, omg, opts, close }) {
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const heeftServer = !opts.alleenM365 && (omg?.server || []).includes(String(t.companyId));   // alleenM365: in de procedure is de server een eigen stap
  const vo = opts.vooraf || {};
  const [v, setV] = useState({ given: vo.given || '', sur: vo.sur || '', email: vo.email || '' });
  const run = useRef(opts.runId || '');
  const [doen, setDoen] = useState(opts.alleenServer ? { lic: false, server: true, m365: false } : { lic: true, server: heeftServer, m365: true });
  const [lic, setLic] = useState({ row: null, qty: 1 });
  const m365 = useM365({ companyId: t.companyId, company: t.company, email: t.contact?.email });
  const kanM365 = m365 === undefined || m365.ok;
  const tp = useTelProc(t);
  const [srv, setSrv] = useState({ sam: '', hand: false, groups: false, zeker: false });   // nooit zelf een naam bedenken: het account moet echt op de server staan
  const [adLijst, setAdLijst] = useState(null);
  const onbekend = !!adLijst && !!srv.sam && !adLijst.some((u) => u.sam.toLowerCase() === srv.sam.toLowerCase());
  const [bezig, setBezig] = useState(false);
  const [jobs, setJobs] = useState(null);
  const [klaar, setKlaar] = useState(null);
  const z = (k) => (e) => { const n = { ...v, [k]: e.target.value }; setV(n); };
  const naam = `${v.given.trim()} ${v.sur.trim()}`.trim();
  const naarM365 = () => {
    window.dispatchEvent(new CustomEvent('jd-m365-nieuw', { detail: { view: 'uit', companyId: t.companyId, company: t.company, ticket: { id: t.id, number: t.number, title: t.title },
      user: { name: naam, email: v.email.trim(), runId: run.current, company: t.company } } }));
    close(true);
  };
  const kan = naam && !bezig && (doen.lic || doen.server || (doen.m365 && kanM365)) && (!doen.lic || opzegKlaar(lic)) && (!doen.server || (srv.sam && (!onbekend || srv.zeker)));
  // In de procedure: de medewerker staat niet (meer) op de server, dus deze stap meteen afronden
  const geenAccount = async () => {
    const delen = v.sur.toLowerCase().split(/\s+/).filter((w) => w.length > 2);
    const lijkt = adLijst.filter((u) => delen.some((w) => `${u.name} ${u.sam}`.toLowerCase().includes(w)));
    if (lijkt.length && !await ask(`In de lijst ${lijkt.length === 1 ? 'staat' : 'staan'} wel ${lijkt.slice(0, 3).map((u) => `${u.name} (${u.sam})`).join(', ')}.\n\nIs dat iemand anders dan ${naam}? Dan kun je deze stap afronden.`, 'Ja, iemand anders')) return;
    setBezig(true);
    const r = await act('tel.proc.server', { id: opts.runId, ticketId: t.id, hoe: `Geen actief serveraccount gevonden voor ${naam} in de lijst van ${cfg.dc || 'de server'} (${adLijst.length} gebruikers)` }, { msg: 'Stap afronden...' });
    setBezig(false);
    if (r) { toast('Stap Serveraccount is afgerond.', 'g'); close(true); }
  };
  const kanZonder = opts.alleenServer && opts.runId && adLijst && (!srv.sam || onbekend);
  const start = async () => {
    setBezig(true);
    const gedaan = [];
    run.current = opts.runId || await telStart(tp, t, 'uit', naam, v.email);
    try {
      if (doen.server) {
        const r = await act('omg.serveruitschakelen', { companyId: t.companyId, ticketId: t.id, ticketNumber: t.number, sam: srv.sam, zeker: srv.zeker, name: naam, removeGroups: srv.groups, procRun: opts.alleenServer ? opts.runId : '' },
          { msg: 'Datto-job starten op de domeincontroller...' });
        if (r) { setJobs([{ ...r.job, component: `AD-account ${srv.sam} uitschakelen op ${r.device}` }]); gedaan.push('server'); }
        if (opts.alleenServer) { if (r) close(true); return; }   // de procedure laat zien hoe ver de server is en je kunt daar verder
      }
      if (doen.lic) {
        const r = await act('lic.aanvragen', { ...opzegVelden(lic), qty: -(Math.abs(+lic.qty) || 1), wait: true, note: `Uit dienst: ${naam}`, ticketId: t.id,
          ticketNumber: t.number, companyId: t.companyId, companyName: t.company }, { msg: 'Opzegging doorgeven aan de directie...' });
        if (r) gedaan.push('lic');
      }
    } finally { setBezig(false); }
    if (!doen.server && !doen.lic && doen.m365 && kanM365) { naarM365(); return; }
    setKlaar(gedaan);
  };
  if (klaar) return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><UserMinus size={18} />Uit dienst: {naam}</h3>
      {klaar.includes('lic') && <Msg kind="ok">Opzegging doorgegeven ({Math.abs(+lic.qty) || 1}x {lic.row?.product || lic.vrij?.product}{lic.row?.short ? `, ${lic.row.short}` : ''}). De directie zegt het op in Pax8 en past het contract aan;
        dat wordt als tijd op dit ticket geboekt voor de directie. Het ticket wacht zolang op collega en blijft op jouw naam. Zodra het verwerkt is krijg je een melding en kun je het ticket afronden.</Msg>}
      {jobs && <JobStatus jobs={jobs} />}
      {doen.m365 && kanM365 && <Msg kind="info">Nu nog Microsoft 365: postvak omzetten naar gedeeld, aanmelden blokkeren, sessies afmelden, groepen en licenties eraf. Het scherm opent ingevuld; daarna kom je via de timer bovenin weer bij dit ticket.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close(true)}>Terug naar ticket</button>
        {doen.m365 && kanM365 && <Btn v="p" icon={Cloud} onClick={naarM365}>Microsoft 365 uit dienst openen</Btn>}</div>
    </>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><UserMinus size={18} />{opts.alleenServer ? 'Serveraccount uitschakelen' : 'Medewerker uit dienst'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number ? `Ticket ${t.number} · ` : ''}{t.company}. {t.projectTask ? 'Werkticket van een projecttaak: de tijd komt op de projecttaak.' : 'Alles wat je hier en in Microsoft 365 doet, komt met tijd op dit ticket.'}</div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 160 }}><label className="f">Voornaam</label><input type="text" value={v.given} onChange={z('given')} autoFocus style={{ width: '100%' }} /></div>
        <div style={{ flex: 1, minWidth: 160 }}><label className="f">Achternaam</label><input type="text" value={v.sur} onChange={z('sur')} style={{ width: '100%' }} /></div>
        <div style={{ flex: 1.4, minWidth: 220 }}><label className="f">E-mailadres (optioneel)</label><input type="text" value={v.email} onChange={z('email')} placeholder="Om de medewerker in Microsoft 365 direct te kiezen" style={{ width: '100%' }} /></div>
      </div>
      {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 10 }}>
        <Check checked={doen.lic} onChange={(x) => setDoen({ ...doen, lic: x })}><b><KeyRound size={14} /> Licentie opzeggen (Pax8)</b><div className="hint" style={{ margin: 0 }}>De directie zegt op en past het contract aan; het ticket wacht zolang op collega.</div></Check>
        {doen.lic && <div style={{ margin: '6px 0 0' }}>
          <LicentieOpzegKeuze t={t} value={lic} onChange={setLic} />
          {(lic.row || lic.vrij) && <div className="btns" style={{ margin: '6px 0 0', alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Aantal eraf</span>
            <input type="number" min={1} max={lic.row?.qty} value={lic.qty} onChange={(e) => setLic({ ...lic, qty: e.target.value })} style={{ width: 80 }} />{lic.row && <span className="hint" style={{ margin: 0 }}>van {lic.row.qty}: daarna nog {Math.max(0, lic.row.qty - (+lic.qty || 0))}</span>}</div>}
          <LicentieOpzegUitleg v={lic} />
          <div className="btns" style={{ margin: '8px 0 0' }}><ZelfInPax8 t={t} min sluit={() => close()} uitleg="Jij doet de Pax8-inkoop: zeg het meteen zelf op, dan hoeft er niets aangevraagd te worden." /></div>
        </div>}
      </div>}
      {heeftServer && <div className="card" style={{ padding: 10, marginTop: 8 }}>
        <Check checked={doen.server} onChange={(x) => setDoen({ ...doen, server: x })}><b><Server size={14} /> Serveraccount uitschakelen</b><div className="hint" style={{ margin: 0 }}>AD-account op {cfg.dc || 'de domeincontroller'} uitschakelen via Datto RMM (niet verwijderen, dus terug te draaien), met een willekeurig nieuw wachtwoord.</div></Check>
        {doen.server && <div className="row" style={{ gap: 10, flexWrap: 'wrap', margin: '4px 0 0 26px', alignItems: 'flex-end' }}>
          <div style={{ flex: '0 0 auto' }}><label className="f">Gebruiker op de server</label><AdKiezer companyId={t.companyId} value={srv.sam} naam={naam} email={v.email} onLijst={setAdLijst} placeholder="Kies het account uit de lijst"
            onChange={(x, u) => { setSrv({ ...srv, sam: x, hand: true, zeker: false }); if (u && !v.email && u.upn) setV((o) => ({ ...o, email: u.upn })); }}
            onAuto={(u) => { if (!srv.hand) setSrv((o) => ({ ...o, sam: u.sam })); if (u.upn) setV((o) => (o.email ? o : { ...o, email: u.upn })); }} /></div>
          <Check checked={srv.groups} onChange={(x) => setSrv({ ...srv, groups: x })}>Ook uit alle groepen halen</Check>
        </div>}
        {doen.server && adLijst && !srv.sam && <Msg kind="info">Kies het account van {naam || 'de medewerker'} uit de lijst. Staat het er niet in, dan is er geen actief serveraccount{opts.alleenServer ? ', of is het al uitgeschakeld' : ': haal dan het vinkje weg'}.</Msg>}
        {doen.server && onbekend && <><Msg kind="warn"><b>{srv.sam} staat niet in de lijst met actieve gebruikers van de server.</b> Kies het account uit de lijst. Staat de medewerker er niet in, dan is er geen serveraccount of is het al uitgeschakeld.</Msg>
          <Check checked={srv.zeker} onChange={(x) => setSrv({ ...srv, zeker: x })}>Ik heb op de server gekeken: dit account bestaat wel</Check></>}
        {doen.server && kanZonder && <div className="btns" style={{ marginTop: 8 }}><Btn icon={CheckCircle2} disabled={bezig || !naam} onClick={geenAccount}>Staat niet in de lijst: stap afronden</Btn></div>}
      </div>}
      {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8 }}>
        <Check checked={doen.m365 && kanM365} disabled={!kanM365} onChange={(x) => setDoen({ ...doen, m365: x })}><b><Cloud size={14} /> Microsoft 365 uit dienst</b><div className="hint" style={{ margin: 0 }}>{!kanM365 ? m365.reason : <>Daarna opent het scherm 'Medewerker uit dienst' bij deze klant, met de medewerker al gekozen.</>}</div></Check>
      </div>}
      <TelProcHint tp={tp} />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <Btn v="p" icon={UserMinus} disabled={!kan} onClick={start}>{bezig ? 'Bezig...' : doen.lic || doen.server ? 'Uitvoeren' : 'Microsoft 365 openen'}</Btn></div>
    </>);
}

// ================================================================ Nieuwe gebruiker
// Logische volgorde: is er een licentie? Nee = eerst alleen de bestelling doorgeven (en eventueel hardware en het serveraccount);
// na het bestellen komt er een melding en staat in het ticket 'Gebruiker nu aanmaken'. Ja = direct het Microsoft 365-scherm (ingevuld).
// opts: {alleenServer, vooraf: {given, sur, title, mobile}, licId, besteld}
export const nieuweGebruiker = async (t, omg, opts = {}) => {
  const p = opts.runId || opts.alleenServer || opts.besteld ? null : await viaProcedure(t, 'nieuw');
  return p ? p.uit : openModal((close) => <NieuweGebruiker t={t} omg={omg} opts={opts} close={close} />, { wide: true });
};
export const omgevingenVergeten = () => { _omg = null; _omgT = 0; };

function NieuweGebruiker({ t, omg, opts, close }) {
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const heeftServer = !opts.alleenM365 && (omg?.server || []).includes(String(t.companyId));   // alleenM365: in de procedure is de server een eigen stap
  const vo = opts.vooraf || {};
  const [v, setV] = useState({ given: vo.given || '', sur: vo.sur || '', mobile: vo.mobile || '', title: vo.title || '' });
  const [licKeuze, setLicKeuze] = useState(opts.alleenServer ? 'geen' : opts.besteld ? 'vrij' : '');   // '' = nog kiezen, 'vrij' of 'bestellen'
  const [server, setServer] = useState(heeftServer && (opts.alleenServer || !(opts.besteld && vo.server)));
  const [m365W, setM365] = useState(!opts.alleenServer && !(heeftServer && cfg.sync));
  const inProc = !!(opts.alleenM365 || (opts.alleenServer && opts.runId));
  const bestaat = useM365({ companyId: t.companyId, company: t.company, email: t.contact?.email });
  const kanM365 = bestaat === undefined || bestaat.ok;
  const run = useRef(opts.runId || '');
  const tpW = useTelProc(t);
  const tp = opts.alleenServer ? null : tpW;
  const m365 = m365W && kanM365;
  const [srv, setSrv] = useState({ template: cfg.template || '', sam: vo.given ? sam(vo.given, vo.sur || '') : '', samHand: false, pw: genPw() });
  const [lic, setLic] = useState({ product: '', qty: 1 });
  const [vrij, vrijOpnieuw] = useLicentiesNu(t, !opts.alleenServer);   // live uit Microsoft: zo weet de medewerker wat er vrij is
  const [sku, setSku] = useState('');
  const op = !!vrij?.ok && !vrij.vrij;   // zeker weten dat er niets vrij is
  useEffect(() => { if (op && licKeuze === 'vrij' && !opts.besteld) setLicKeuze(''); }, [op]); // eslint-disable-line react-hooks/exhaustive-deps
  const [bezig, setBezig] = useState(false);
  const [jobs, setJobs] = useState(null);
  const [klaar, setKlaar] = useState(null);
  const z = (k) => (e) => { const n = { ...v, [k]: e.target.value }; setV(n); if (!srv.samHand && (k === 'given' || k === 'sur')) setSrv((s) => ({ ...s, sam: sam(n.given, n.sur) })); };
  const naam = v.given.trim() && v.sur.trim();
  const serverOk = !server || (srv.template.trim() && srv.sam && srv.pw.length >= 10);
  const naarM365 = () => {
    window.dispatchEvent(new CustomEvent('jd-m365-nieuw', { detail: { companyId: t.companyId, company: t.company, ticket: { id: t.id, number: t.number, title: t.title }, licId: opts.licId || null,
      user: { given: v.given.trim(), sur: v.sur.trim(), mobile: v.mobile.trim(), title: v.title.trim(), skus: licKeuze === 'vrij' && sku ? [sku] : [], pw: server ? srv.pw : '', runId: run.current, company: t.company } } }));
    close(true);
  };
  const serverStarten = async () => {
    const r = await act('omg.servergebruiker', { companyId: t.companyId, ticketId: t.id, ticketNumber: t.number, template: srv.template.trim(), firstName: v.given.trim(),
      lastName: v.sur.trim(), sam: srv.sam, password: srv.pw, procRun: opts.alleenServer ? opts.runId || '' : '' }, { msg: 'Datto-job starten op de domeincontroller...' });
    if (r) setJobs([{ ...r.job, component: `Servergebruiker ${srv.sam}@${r.domain} op ${r.device}` }]);
    return !!r;
  };
  const uitvoeren = async () => {
    setBezig(true);
    const gedaan = [];
    run.current = opts.runId || await telStart(tp, t, 'nieuw', `${v.given.trim()} ${v.sur.trim()}`);
    if (server && await serverStarten()) gedaan.push('server');
    if (licKeuze === 'bestellen') {
      const r = await act('lic.aanvragen', { ...licVelden(lic), qty: +lic.qty || 1, note: `Nieuwe gebruiker ${v.given.trim()} ${v.sur.trim()}`, ticketId: t.id,
        ticketNumber: t.number, companyId: t.companyId, companyName: t.company, newUser: { ...v, server: gedaan.includes('server'), m365 } }, { msg: 'Bestelling doorgeven...' });
      if (r) gedaan.push('lic');
    }
    setBezig(false);
    if (licKeuze === 'vrij' && m365 && !server) { naarM365(); return; }   // alleen Microsoft 365: meteen het scherm openen
    setKlaar(gedaan);
  };
  const knop = licKeuze === 'bestellen' ? 'Bestelling doorgeven' : licKeuze === 'vrij' && m365 && !server ? 'Microsoft 365-account aanmaken' : server ? 'Serveraccount aanmaken' : 'Verder';
  const kan = naam && serverOk && !bezig && (licKeuze === 'bestellen' ? licKlaar(lic) : licKeuze === 'geen' ? server : licKeuze === 'vrij' ? (server || m365) : false);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><UserPlus size={18} />{opts.alleenServer ? 'Serveraccount aanmaken' : 'Nieuwe gebruiker'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number} · {t.company}. {t.projectTask ? 'Werkticket van een projecttaak: de tijd komt op de projecttaak.' : 'Alles wat je hier doet komt met tijd in het ticket.'}</div>
      {klaar ? <>
        {jobs && <><b>Serveraccount</b><JobStatus jobs={jobs} /></>}
        {klaar.includes('server') && <Msg kind="info">Tijdelijk wachtwoord voor {srv.sam}: <b style={{ userSelect: 'text', fontFamily: 'monospace' }}>{srv.pw}</b> (wijzigen bij de eerste aanmelding).</Msg>}
        {klaar.includes('lic') && <Msg kind="ok">Bestelling doorgegeven ({lic.qty}x {lic.product}{lic.termLabel ? `, ${lic.termLabel}` : ''}). Het ticket wacht op de directie. Zodra de licentie besteld is krijg je een melding;
          open dan het ticket en klik op <b>Gebruiker nu aanmaken</b> (alles staat dan al ingevuld).</Msg>}
        {cfg.sync && klaar.includes('server') && <Msg kind="info">Deze klant synchroniseert met Microsoft 365 (Entra Connect): het Microsoft 365-account verschijnt na de synchronisatie vanzelf. Wijs daarna de licentie toe.</Msg>}
        {!opts.alleenServer && <UitlegNieuw t={t} naam={`${v.given.trim()} ${v.sur.trim()}`} />}
        <div className="foot"><button className={inProc ? 'btn p' : 'btn'} onClick={() => close(true)}>{inProc ? 'Terug naar de procedure' : 'Sluiten'}</button>
          {licKeuze === 'vrij' && m365 && <button className="btn p" onClick={naarM365}><Cloud size={14} /> Verder: Microsoft 365-account</button>}</div>
      </> : <>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Voornaam</label><input type="text" value={v.given} onChange={z('given')} autoFocus style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Achternaam</label><input type="text" value={v.sur} onChange={z('sur')} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Functie (optioneel)</label><input type="text" value={v.title} onChange={z('title')} style={{ width: '100%' }} /></div>
          <div style={{ flex: 1, minWidth: 160 }}><label className="f">Mobiel (optioneel)</label><input type="text" value={v.mobile} onChange={z('mobile')} style={{ width: '100%' }} /></div>
        </div>

        {!opts.alleenServer && !opts.besteld && <>
          <label className="f" style={{ marginTop: 12 }}>1. Is er een Microsoft 365-licentie voor deze medewerker?</label>
          <LicentiesNu d={vrij} opnieuw={vrijOpnieuw} value={sku} onChange={(x) => { setSku(x); if (x) setLicKeuze('vrij'); }} />
          <div className="ng-keuze">
            <button type="button" disabled={op} className={licKeuze === 'vrij' ? 'on' : ''} onClick={() => setLicKeuze('vrij')}><CheckCircle2 size={18} /><span><b>{op ? 'Er is geen licentie vrij' : 'Ja, er is een licentie vrij'}</b><small>{op ? 'Alle licenties van deze klant zijn in gebruik. Vraag er een aan.' : 'Dan maak je het account nu aan. Klik hierboven op de licentie om hem alvast te kiezen.'}</small></span></button>
            <button type="button" className={licKeuze === 'bestellen' ? 'on' : ''} onClick={() => setLicKeuze('bestellen')}><KeyRound size={18} /><span><b>Nee, er moet er een bij (Pax8)</b><small>Lopende licentie ophogen of een nieuwe bestellen; het account maak je daarna.</small></span></button>
          </div>
        </>}
        {opts.besteld && <><Msg kind="ok">De licentie is besteld. Maak nu het account aan.{vo.server ? ' Het serveraccount is eerder al aangemaakt.' : ''}</Msg><LicentiesNu d={vrij} opnieuw={vrijOpnieuw} value={sku} onChange={setSku} /></>}

        {licKeuze && <>
          {!opts.alleenServer && <label className="f" style={{ marginTop: 12 }}>2. Wat moet er gebeuren?</label>}
          {!opts.alleenM365 && <div className="card" style={{ padding: 10, marginTop: 6, opacity: heeftServer ? 1 : 0.7 }}>
            <Check checked={server} onChange={(x) => setServer(x && heeftServer)}><Server size={14} /> <b>Serveraccount (Active Directory)</b>
              {heeftServer ? <> op {cfg.dc}{cfg.domain ? ` (${cfg.domain})` : ''}{cfg.auto ? <span className="hint" style={{ margin: 0 }}> · automatisch herkend in Datto ({cfg.reason})</span> : null}</> : null}</Check>
            {!heeftServer && <div className="hint" style={{ margin: '2px 0 0' }}>Voor deze klant is geen domeincontroller ingesteld (geen serveromgeving, of nog niet ingericht: ticketvenster &gt; Klantomgeving &gt; Nu instellen).</div>}
            {server && <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
              <div style={{ flex: '0 0 auto' }}><label className="f">Kopie van (bestaande collega)</label><AdKiezer companyId={t.companyId} value={srv.template} onChange={(x) => setSrv({ ...srv, template: x })} placeholder="Kies een collega met dezelfde rechten" width={260} /></div>
              <div style={{ flex: '0 0 auto' }}><label className="f">Nieuwe gebruikersnaam</label><input type="text" value={srv.sam} onChange={(e) => setSrv({ ...srv, sam: e.target.value.slice(0, 20), samHand: true })} style={{ width: 180 }} /></div>
              <div style={{ flex: '0 0 auto' }}><label className="f">Tijdelijk wachtwoord</label><div className="btns" style={{ margin: 0 }}><input type="text" value={srv.pw} onChange={(e) => setSrv({ ...srv, pw: e.target.value })} style={{ width: 170, fontFamily: 'monospace' }} />
                <Btn s icon={RefreshCw} onClick={() => setSrv({ ...srv, pw: genPw() })} title="Nieuw wachtwoord" /></div></div>
            </div>}
            {server && <div className="hint">Een kopie zoals in Active Directory: zelfde OU, groepen, afdeling, aanmeldscript en basismap. UPN: {srv.sam || '...'}@{cfg.domain || '(domein van de server)'}.</div>}
          </div>}

          {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8, opacity: licKeuze === 'bestellen' ? 0.6 : 1 }}>
            <Check checked={m365 && licKeuze !== 'bestellen'} disabled={!kanM365} onChange={(x) => licKeuze !== 'bestellen' && setM365(x)}><Cloud size={14} /> <b>Microsoft 365-account</b></Check>
            <div className="hint" style={{ margin: '2px 0 0' }}>{!kanM365 ? bestaat.reason : licKeuze === 'bestellen' ? 'Kan pas als de licentie besteld is. Je krijgt een melding; daarna staat in het ticket de knop "Gebruiker nu aanmaken".'
              : cfg.sync ? 'Let op: deze klant synchroniseert AD met Microsoft 365. Maak hier alleen een account als het een cloud-only gebruiker is.'
                : 'Opent direct het scherm Nieuwe gebruiker van de klant, al ingevuld. Alles wat je daar doet komt met tijd in dit ticket.'}</div>
          </div>}

          {licKeuze === 'bestellen' && <div className="card" style={{ padding: 10, marginTop: 8 }}>
            <b><KeyRound size={14} /> Licentie erbij (Pax8)</b>
            <div className="row" style={{ gap: 10, flexWrap: 'wrap', marginTop: 4 }}>
              <div style={{ flex: 1, minWidth: 240 }}><label className="f">Licentie</label><LicentieBijKeuze t={t} value={lic} onChange={(x) => setLic({ ...x, qty: lic.qty })} /></div>
              <div><label className="f">Aantal</label><input type="number" min={1} value={lic.qty} onChange={(e) => setLic({ ...lic, qty: e.target.value })} style={{ width: 80 }} /></div>
            </div>
            <div className="hint">De directie bestelt in Pax8 en past het contract aan; het ticket wacht zolang op collega. Iedereen ziet in het ticket wie de bestelling oppakt.</div>
            <div className="btns" style={{ margin: '6px 0 0' }}><ZelfInPax8 t={t} sluit={() => close()} uitleg="Jij doet de Pax8-inkoop: regel het meteen zelf, dan hoeft er niets aangevraagd te worden. Daarna maak je het account aan vanuit het ticket." /></div>
          </div>}
          {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}><Megaphone size={14} /><span style={{ flex: 1 }}><b>Uitleg aan de nieuwe medewerker (optioneel)</b> <span className="hint" style={{ margin: 0 }}>Na het aanmaken: één duidelijke welkomstmail met handleidingen stap voor stap (aanmelden, wachtwoord, MFA, Windows Hello, Outlook, Teams, bestanden; naar keuze ook VPN, server, printer). Ook later via de knop Uitleg aan medewerker in het ticket.</span></span></div>}
          {!opts.alleenServer && <div className="card" style={{ padding: 10, marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}><Package size={14} /><span style={{ flex: 1 }}><b>Hardware nodig?</b> <span className="hint" style={{ margin: 0 }}>Bijv. laptop of headset: zoek in de voorraad of laat het bestellen.</span></span>
            <Btn s icon={Package} onClick={() => productenOpTicket(t)}>Voorraad / bestellen</Btn></div>}
        </>}
        <TelProcHint tp={tp} />
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!kan} onClick={uitvoeren}><Play size={14} /> {knop}</button></div>
      </>}
    </>);
}

// Na een nieuwe gebruiker: welkomstmail met handleidingen (optioneel; standaard ingepland op de eerste werkdag kan in het venster)
function UitlegNieuw({ t, naam }) {
  const [mail, setMail] = useState('');
  const [klaar, setKlaar] = useState(false);
  const open = async () => {
    const m = await import('./Aankondigen.jsx');
    const info = await m.productInfo();
    const r = await m.uitlegTicket(t, { products: info.nieuw || [], aan: mail.trim() ? [mail.trim()] : [] });
    if (r) setKlaar(true);
  };
  return <div className="card" style={{ padding: 10, marginTop: 8 }}>
    <b style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Megaphone size={14} /> Uitleg aan {naam || 'de nieuwe medewerker'} (optioneel)</b>
    {klaar ? <Msg kind="ok">Uitleg verstuurd of ingepland; dat staat ook als notitie in het ticket.</Msg> : <>
      <div className="hint" style={{ margin: '2px 0 6px' }}>Eén welkomstmail met per onderwerp een duidelijke uitleg en een handleiding stap voor stap (PDF). Je kiest zelf de onderwerpen (bijv. ook VPN en de server) en kunt hem inplannen op de eerste werkdag.</div>
      <div className="btns" style={{ margin: 0 }}><input type="text" value={mail} onChange={(e) => setMail(e.target.value)} placeholder="E-mailadres van de nieuwe medewerker (als het er al is)" style={{ flex: 1, minWidth: 260 }} />
        <Btn s v="p" icon={Megaphone} onClick={open}>Uitleg kiezen en versturen</Btn></div></>}
  </div>;
}

// ================================================================ Computerinstallatie
export const computerInstallatie = (t, omg) => openModal((close) => <Installatie t={t} omg={omg} close={close} />, { xl: true });

function Installatie({ t, omg, close }) {
  const cfg = (omg?.detail || {})[String(t.companyId)] || {};
  const [dev, setDev] = useState(null);
  const [comps, setComps] = useState(cfg.install || []);
  const [jobs, setJobs] = useState(null);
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
          <ApparaatKiezer companyId={t.companyId} company={t.company} value={null} onChange={setDev} hoogte="40vh" />
        </>}
        <label className="f">Wat installeren</label>
        {(cfg.install || []).map((n) => <Check key={n} checked={comps.includes(n)} onChange={(x) => setComps(x ? [...comps, n] : comps.filter((y) => y !== n))}>{n}</Check>)}
        {dev && !dev.online && <Msg kind="warn">Dit apparaat is offline. De jobs starten zodra het weer online is (Datto bewaart ze een tijd).</Msg>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!dev || !comps.length} onClick={start}><Play size={14} /> Installatie starten</button></div>
      </>}
    </>);
}
