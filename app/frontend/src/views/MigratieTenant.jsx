// Cross-tenant mailboxmigratie (v2.89): van Microsoft 365 naar Microsoft 365, als stappenplan. Backend: h_crosstenant.py.
// Werkt vanuit de doelklant. Bron = andere klant (GDAP: de app doet alles) of een vreemde tenant (toestemmingslink en script om op te sturen).
import { Suspense, lazy, useEffect, useMemo, useState } from 'react';
import { ArrowRight, Building2, CheckCircle2, Circle, ClipboardCopy, Copy, ExternalLink, FileUp, Mail, Play, RefreshCw, Send, ShieldCheck, Truck, Users, XCircle } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, toast } from '../overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox } from '../ui.jsx';

const PostvakKopie = lazy(() => import('./MigratiePostvakKopie.jsx'));
const kopieer = (t, wat) => navigator.clipboard.writeText(t).then(() => toast(`${wat} gekopieerd.`, 'g'));

export default function MigratieTenant({ naarMigraties }) {
  const [bron, setBron] = useState(() => { try { return JSON.parse(sessionStorage.getItem('ct.bron') || 'null'); } catch { return null; } });
  const kies = (b) => { setBron(b); try { sessionStorage.setItem('ct.bron', JSON.stringify(b)); } catch { /* geen opslag */ } };
  return bron ? <Stappen bron={bron} wissel={() => kies(null)} naarMigraties={naarMigraties} /> : <BronKiezen onKies={kies} />;
}

function BronKiezen({ onKies }) {
  const [k, setK] = useState(null);
  const [q, setQ] = useState('');
  const [dom, setDom] = useState('');
  useEffect(() => { api('customers', {}, { quiet: true }).then((r) => setK(r.customers.filter((x) => !x.own))).catch(() => setK([])); }, []);
  const l = (k || []).filter((x) => !q || `${x.name} ${x.domain}`.toLowerCase().includes(q.toLowerCase()));
  return <>
    <div className="ct-uitleg">
      <div className="ct-stroom"><span><Building2 size={18} /> Bron (oude omgeving)</span><ArrowRight size={18} /><span className="doel"><Building2 size={18} /> Deze klant (nieuwe omgeving)</span></div>
      <p>Postvakken van de ene Microsoft 365-omgeving naar de andere: mail met alle mappen, agenda's en contactpersonen, zonder PST-bestanden. Twee manieren: <b>kopiëren</b> (geen licentie nodig, synchroniseren tot de overstap) of de <b>verhuizing door Microsoft</b> (het hele postvak, vraagt een licentie per gebruiker).</p>
      <p className="hint" style={{ margin: 0 }}>Je opent deze pagina bij de <b>doelklant</b>. Ook een organisatie zonder GDAP kan bron zijn: hun globale beheerder geeft via een link toestemming.</p>
    </div>
    <h3 style={{ marginTop: 14 }}>Waar komen de postvakken vandaan?</h3>
    <div className="ct-twee">
      <div className="ap-blok"><b>Een klant van Justdata (GDAP)</b><span className="hint" style={{ margin: 0 }}>De app regelt dan alles in beide omgevingen.</span>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." />
        {!k ? <Loading /> : <div className="list" style={{ maxHeight: 280 }}>{l.map((x) => <div key={x.id} className="li" onClick={() => onKies({ id: x.id, name: x.name, domain: x.domain })}>
          <Building2 size={15} /><span className="m"><b>{x.name}</b><small>{x.domain}{x.access === false ? ' · geen toegang' : ''}</small></span></div>)}</div>}
      </div>
      <div className="ap-blok"><b>Een andere organisatie</b><span className="hint" style={{ margin: 0 }}>Je krijgt een toestemmingslink en een script om naar hun beheerder te sturen.</span>
        <label className="f">Domein of tenant-ID van de bron<input value={dom} onChange={(e) => setDom(e.target.value)} placeholder="bedrijf.onmicrosoft.com" /></label>
        <div><Btn v="p" icon={ArrowRight} disabled={dom.trim().length < 4} onClick={() => onKies({ domain: dom.trim().toLowerCase(), name: dom.trim().toLowerCase() })}>Verder</Btn></div>
      </div>
    </div>
  </>;
}

const STAPPEN = [
  ['app', 'Migratie-app in deze klant', 'Een app met het recht Mailbox.Migration, met toestemming. Hij verhuist de postvakken.'],
  ['bron', 'Bron voorbereiden', 'Toestemming voor de app, een groep met de postvakken die mogen verhuizen en een organisatierelatie.'],
  ['doel', 'Doel voorbereiden', 'Organisatierelatie en het migratie-eindpunt naar de bron.'],
];

function Stappen({ bron, wissel, naarMigraties }) {
  const [s, setS] = useState(null);
  const [fout, setFout] = useState('');
  const [fase, setFase] = useState('voorbereiden');
  const [methode, setMethode] = useState(() => sessionStorage.getItem('ct.methode') || '');
  const kiesMethode = (m) => { setMethode(m); try { sessionStorage.setItem('ct.methode', m); } catch { /* geen opslag */ } };
  const laad = () => { setFout(''); return api('ct.status', { source: bron }, { quiet: true }).then(setS).catch((e) => setFout(e.message)); };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const doe = async (stap) => { const r = await act('ct.prepare', { source: bron, step: stap }, { msg: 'Bezig (dit kan een minuut duren)...' }); if (r) { toast(r.done.join(', ') + '.', 'g'); laad(); } };
  if (fout && !s) return <><Kop bron={bron} wissel={wissel} /><Msg kind="err">{fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw</Btn></>;
  if (!s) return <><Kop bron={bron} wissel={wissel} /><Loading text="Beide omgevingen controleren..." /></>;
  const st = s.steps;
  const klaar = { app: st.app && st.doelToestemming, bron: st.bronToestemming && st.bronRelatie, doel: st.doelRelatie && st.eindpunt };
  const allesKlaar = klaar.app && klaar.doel && (klaar.bron || (!s.source.access && st.eindpunt));
  const geenLic = s.license.target === false && s.license.source !== true;
  const m = methode || (geenLic ? 'kopie' : 'microsoft');
  return <>
    <Kop bron={bron} s={s} wissel={wissel} laad={laad} />
    <div className="up-wie ct-methode">
      <button type="button" className={m === 'kopie' ? 'on' : ''} onClick={() => kiesMethode('kopie')}><Mail size={16} /><b>Kopiëren (zonder licentie)</b>
        <small>Mail met alle mappen, agenda's en contactpersonen via Microsoft Graph. Synchroniseren tot de overstap. Geen extra kosten.</small></button>
      <button type="button" className={m === 'microsoft' ? 'on' : ''} onClick={() => kiesMethode('microsoft')}><Truck size={16} /><b>Verhuizing door Microsoft</b>
        <small>Het hele postvak inclusief archief en alle instellingen. Vraagt per gebruiker de licentie Cross-Tenant User Data Migration.{geenLic ? ' Niet gevonden in bron of doel.' : ''}</small></button>
    </div>
    {m === 'kopie' && <Suspense fallback={<Loading />}><PostvakKopie bron={bron} /></Suspense>}
    {m === 'microsoft' && geenLic && <Msg kind="warn">De licentie Cross-Tenant User Data Migration is in geen van beide omgevingen gevonden; Microsoft weigert de verhuizing zonder. Bestel hem per gebruiker (bron of doel) of kies <b>Kopiëren (zonder licentie)</b>.</Msg>}
    {m === 'microsoft' && <>
    <div className="ct-fases">
      <button type="button" className={fase === 'voorbereiden' ? 'on' : ''} onClick={() => setFase('voorbereiden')}><span>1</span>Voorbereiden{allesKlaar && <CheckCircle2 size={14} />}</button>
      <button type="button" className={fase === 'postvakken' ? 'on' : ''} disabled={!allesKlaar} onClick={() => setFase('postvakken')}><span>2</span>Postvakken klaarzetten</button>
      <button type="button" className={fase === 'migreren' ? 'on' : ''} disabled={!allesKlaar} onClick={() => setFase('migreren')}><span>3</span>Migreren</button>
    </div>
    {fase === 'voorbereiden' && <div className="ct-stappen">
      {STAPPEN.map(([k, t, u], i) => {
        const handmatig = k === 'bron' && !s.source.access;
        const ok = k === 'bron' && handmatig ? st.eindpunt : klaar[k];
        const kan = i === 0 || klaar.app;
        return <div key={k} className={`ct-stap${ok ? ' klaar' : ''}`}>
          <span className="ct-nr">{ok ? <CheckCircle2 size={20} /> : i + 1}</span>
          <div className="ct-inhoud"><b>{t}</b><span className="hint" style={{ margin: 0 }}>{u}</span>
            <div className="ct-checks">
              {k === 'app' && <><Vink ok={st.app} t="App-registratie" /><Vink ok={st.doelToestemming} t="Toestemming in deze klant" /></>}
              {k === 'bron' && !handmatig && <><Vink ok={st.bronToestemming} t="Toestemming in de bron" /><Vink ok={st.bronRelatie} t={`Organisatierelatie met scopegroep '${s.scopeGroup}'`} /></>}
              {k === 'doel' && <><Vink ok={st.doelRelatie} t="Organisatierelatie (inkomend)" /><Vink ok={st.eindpunt} t={st.eindpunt ? `Eindpunt ${s.endpoint}` : 'Migratie-eindpunt'} /></>}
            </div>
            {handmatig && s.appId && <Handmatig s={s} />}
            {s.errors && Object.keys(s.errors).length > 0 && k === 'doel' && <div className="hint">Niet alles kon worden gecontroleerd: {Object.values(s.errors)[0]}</div>}
          </div>
          {!handmatig && <Btn v={ok ? '' : 'p'} icon={Play} disabled={!kan} onClick={() => doe(k)}>{ok ? 'Opnieuw' : 'Uitvoeren'}</Btn>}
        </div>;
      })}
      {allesKlaar && <div className="btns"><Btn v="p" icon={ArrowRight} onClick={() => setFase('postvakken')}>Verder: postvakken klaarzetten</Btn></div>}
    </div>}
    {fase === 'postvakken' && <Postvakken bron={bron} s={s} verder={() => setFase('migreren')} />}
    {fase === 'migreren' && <Migreren bron={bron} s={s} naarMigraties={naarMigraties} />}
    </>}
  </>;
}

function Kop({ bron, s, wissel, laad }) {
  return <div className="ct-kop">
    <span className="ct-tenant"><small>Van</small><b>{s?.source.name || bron.name || bron.domain}</b><small>{s?.source.domain}{s && !s.source.access ? ' · geen GDAP (handmatig)' : ''}</small></span>
    <ArrowRight size={20} />
    <span className="ct-tenant doel"><small>Naar</small><b>{s?.target.name || 'deze klant'}</b><small>{s?.target.domain}</small></span>
    <span style={{ flex: 1 }} />{laad && <Btn s icon={RefreshCw} onClick={laad}>Controleren</Btn>}<Btn s onClick={wissel}>Andere bron</Btn>
  </div>;
}
const Vink = ({ ok, t }) => <span className={`ct-vink${ok ? ' ok' : ''}`}>{ok ? <CheckCircle2 size={14} /> : ok === false ? <XCircle size={14} /> : <Circle size={14} />}{t}</span>;

function Handmatig({ s }) {
  const tekst = `Beste beheerder,\n\nVoor de verhuizing van de postvakken naar ${s.target.name} hebben we twee dingen van u nodig:\n\n1. Toestemming voor onze migratie-app (inloggen als globale beheerder en accepteren):\n${s.consentUrl}\n\n2. Het bijgevoegde PowerShell-script uitvoeren (Exchange Online) en het bestand mailboxen.csv terugsturen.\n\nMet vriendelijke groet,\nJustdata`;
  return <div className="ct-handmatig">
    <Msg kind="info">Geen GDAP-toegang tot de bron. Stuur de beheerder van de bron de toestemmingslink en het script. Daarna maak je hier stap 3 (eindpunt) aan.</Msg>
    <div className="ap-ids"><div className="ap-id"><span>Toestemmingslink</span><code>{s.consentUrl}</code><button type="button" onClick={() => kopieer(s.consentUrl, 'Link')}><Copy size={13} /></button></div></div>
    <div className="ct-script"><div className="ap-bkop"><b>Script voor de bron</b><Btn s icon={ClipboardCopy} onClick={() => kopieer(s.script, 'Script')}>Kopiëren</Btn></div><pre>{s.script}</pre></div>
    <div className="btns"><Btn s icon={Mail} onClick={() => kopieer(tekst, 'Begeleidende tekst')}>Begeleidende mail kopiëren</Btn></div>
  </div>;
}

function Postvakken({ bron, s, verder }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [dom, setDom] = useState(s.target.domain);
  const [doel, setDoel] = useState({});
  const [vink, setVink] = useState([]);
  const [q, setQ] = useState('');
  const [res, setRes] = useState({});
  const laad = (csvTekst) => { setFout(''); api('ct.mailboxes', { source: bron, csv: csvTekst }, { quiet: true }).then((r) => { setD(r); const eigen = r.domains.find((x) => !x.endsWith('onmicrosoft.com')); if (eigen) setDom(eigen); }).catch((e) => setFout(e.message)); };
  useEffect(() => { if (s.source.access) laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const adres = (m) => doel[m.mail] ?? `${m.mail.split('@')[0]}@${dom}`;
  const lijst = useMemo(() => (d?.mailboxes || []).filter((m) => !q || `${m.name} ${m.mail}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const zet = async () => {
    const rows = d.mailboxes.filter((m) => vink.includes(m.mail)).map((m) => ({ ...m, target: adres(m) }));
    const r = await act('ct.users', { source: bron, rows }, { msg: `${rows.length} e-mailgebruiker(s) klaarzetten...` });
    if (r) { const n = {}; r.results.forEach((x) => { n[x.mail] = x; }); setRes({ ...res, ...n }); sessionStorage.setItem('ct.doelen', JSON.stringify(r.results.filter((x) => x.ok).map((x) => x.target))); toast(`${r.results.filter((x) => x.ok).length} van ${r.results.length} klaargezet.`, 'g'); }
  };
  const lees = (f) => { const rd = new FileReader(); rd.onload = () => laad(String(rd.result)); rd.readAsText(f); };
  return <div className="ct-pv">
    {!s.source.access && <div className="ap-blok"><b><FileUp size={14} /> mailboxen.csv van de bron laden</b><span className="hint" style={{ margin: 0 }}>Het bestand dat het script in de bron maakt.</span><input type="file" accept=".csv" onChange={(e) => e.target.files[0] && lees(e.target.files[0])} /></div>}
    {fout && <Msg kind="err">{fout}</Msg>}
    {s.source.access && !d && !fout && <Loading text="Postvakken van de bron ophalen..." />}
    {d && <>
      <div className="btns" style={{ alignItems: 'center' }}>
        <div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek postvak..." /></div>
        <label className="f" style={{ margin: 0 }}>Nieuw domein <select value={dom} onChange={(e) => setDom(e.target.value)}>{d.domains.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>
      </div>
      <div className="hint">Het nieuwe adres wordt het e-mailadres en de aanmeldnaam in deze klant. Pas het per regel aan als dat nodig is. Geef pas na de verhuizing een Exchange-licentie (anders maakt Microsoft een leeg postvak).</div>
      <div className="btns ap-bulk"><AllesVink ids={lijst.map((m) => m.mail)} value={vink} onChange={setVink} />
        {vink.length > 0 && <Btn s v="p" icon={Users} onClick={zet}>{vink.length} e-mailgebruiker(s) klaarzetten</Btn>}</div>
      <div className="list ct-lijst">{lijst.map((m) => {
        const t = d.target[adres(m)]; const r = res[m.mail];
        return <div key={m.mail} className={`li${vink.includes(m.mail) ? ' on' : ''}`}>
          <input type="checkbox" checked={vink.includes(m.mail)} onChange={() => setVink((v) => (v.includes(m.mail) ? v.filter((x) => x !== m.mail) : [...v, m.mail]))} />
          <span className="m"><b>{m.name}</b><small>{m.mail}{m.type === 'SharedMailbox' ? ' · gedeeld postvak' : ''}{m.archive ? ' · met archief' : ''}</small></span>
          <ArrowRight size={14} />
          <input className="ct-doel" value={adres(m)} onChange={(e) => setDoel({ ...doel, [m.mail]: e.target.value })} />
          <span className="ct-st">
            {r ? (r.ok ? <Chip k="g"><CheckCircle2 size={11} /> klaar</Chip> : <Chip k="r" title={r.text}>fout</Chip>)
              : t ? (t.type === 'MailUser' ? <Chip k={t.guid?.toLowerCase() === m.guid.toLowerCase() ? 'g' : 'o'}>{t.guid?.toLowerCase() === m.guid.toLowerCase() ? 'klaar' : 'e-mailgebruiker'}</Chip> : <Chip k="r" title="Heeft al een postvak in deze klant">heeft al postvak</Chip>) : <Chip k="mu">nog niet</Chip>}
            {m.inScope === false && !r?.ok && <Chip k="o" title="Staat nog niet in de scopegroep van de bron (gebeurt bij klaarzetten)">niet in scope</Chip>}
          </span>
          {r && !r.ok && <div className="ct-fout">{r.text}</div>}
        </div>;
      })}</div>
      <div className="btns"><Btn v="p" icon={ArrowRight} onClick={verder}>Verder: migreren</Btn></div>
    </>}
  </div>;
}

function Migreren({ bron, s, naarMigraties }) {
  const [x, setX] = useState(() => ({ name: `Van ${(s.source.name || '').slice(0, 30)} ${new Date().toISOString().slice(0, 10)}`, targets: (() => { try { return JSON.parse(sessionStorage.getItem('ct.doelen') || '[]').join('\n'); } catch { return ''; } })(), autoComplete: false, notify: '' }));
  const start = async () => {
    const r = await act('ct.batch', { source: bron, name: x.name, targets: x.targets.split(/[\n,;]/).map((y) => y.trim()).filter(Boolean), autoComplete: x.autoComplete, notify: x.notify }, { msg: 'Migratie starten...' });
    if (r) { toast('Migratie gestart. Volg de voortgang onder Migraties.', 'g'); naarMigraties(); }
  };
  return <div className="ct-pv">
    <div className="ap-blok"><b><Truck size={14} /> Migratie starten</b>
      <label className="f">Naam<input value={x.name} onChange={(e) => setX({ ...x, name: e.target.value })} /></label>
      <label className="f">Postvakken (nieuwe adressen, één per regel)<textarea rows={6} className="bh-mono" value={x.targets} onChange={(e) => setX({ ...x, targets: e.target.value })} /></label>
      <label className="ap-vink"><input type="checkbox" checked={x.autoComplete} onChange={(e) => setX({ ...x, autoComplete: e.target.checked })} /> Direct afronden na synchroniseren (anders rond je zelf af op het afgesproken moment)</label>
      <label className="f">Meldingen naar (optioneel)<input value={x.notify} onChange={(e) => setX({ ...x, notify: e.target.value })} placeholder="jij@justdata.nl" /></label>
      <div className="btns"><Btn v="p" icon={Send} disabled={!x.name.trim() || !x.targets.trim()} onClick={start}>Migratie starten</Btn></div>
    </div>
    <div className="ct-na"><b><ShieldCheck size={14} /> Na het afronden</b>
      <ol><li>Geef de gebruikers in deze klant een licentie met Exchange Online (binnen 30 dagen).</li><li>Verhuis het domein: weghalen bij de bron, toevoegen en DNS (MX, autodiscover) bij deze klant.</li>
        <li>Zet in de bron het postvak om of verwijder het, en ruim daarna de migratie-app op (App-registraties).</li></ol>
      <a href="https://learn.microsoft.com/microsoft-365/enterprise/cross-tenant-mailbox-migration" onClick={(e) => { e.preventDefault(); act('open.url', { url: e.currentTarget.href }, { quiet: true }); }}>Uitleg van Microsoft <ExternalLink size={12} /></a></div>
  </div>;
}
