// OneDrive en SharePoint van tenant naar tenant (v2.90). Backend: h_m365kopie.py. Vanuit de doelklant: bron kiezen, twee tijdelijke apps
// met toestemming, koppelen (gebruiker -> gebruiker, bibliotheek -> bibliotheek), kopiëren en synchroniseren tot de overstap.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Building2, CheckCircle2, Copy, ExternalLink, FolderSync, Globe, HardDrive, Play, RefreshCw, Square, Trash2, Users } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox } from '../ui.jsx';

const mb = (n) => (n > 1073741824 ? `${(n / 1073741824).toFixed(1)} GB` : `${Math.round(n / 1048576)} MB`);
const kopieer = (t, wat) => navigator.clipboard.writeText(t).then(() => toast(`${wat} gekopieerd.`, 'g'));

export default function MigratieBestanden() {
  const [bron, setBron] = useState(() => { try { return JSON.parse(sessionStorage.getItem('fk.bron') || 'null'); } catch { return null; } });
  const kies = (b) => { setBron(b); try { sessionStorage.setItem('fk.bron', JSON.stringify(b)); } catch { /* geen opslag */ } };
  return bron ? <Stappen bron={bron} wissel={() => kies(null)} /> : <Bron onKies={kies} />;
}

export function Bron({ onKies }) {
  const [k, setK] = useState(null);
  const [q, setQ] = useState('');
  const [dom, setDom] = useState('');
  useEffect(() => { api('customers', {}, { quiet: true }).then((r) => setK(r.customers.filter((x) => !x.own))).catch(() => setK([])); }, []);
  const l = (k || []).filter((x) => !q || `${x.name} ${x.domain}`.toLowerCase().includes(q.toLowerCase()));
  return <>
    <div className="ct-uitleg">
      <div className="ct-stroom"><span><Building2 size={18} /> Bron (oude omgeving)</span><ArrowRight size={18} /><span className="doel"><Building2 size={18} /> Deze klant (nieuwe omgeving)</span></div>
      <p>OneDrives en SharePoint-bibliotheken kopiëren van de ene Microsoft 365-omgeving naar de andere, met mappen en datums. Daarna synchroniseren tot de overstap: alleen nieuwe en gewijzigde bestanden gaan over.</p>
      <p className="hint" style={{ margin: 0 }}>Niet mee: versiegeschiedenis, delen en machtigingen. Je opent deze pagina bij de <b>doelklant</b>.</p>
    </div>
    <div className="ct-twee" style={{ marginTop: 12 }}>
      <div className="ap-blok"><b>Een klant van Justdata</b>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." />
        {!k ? <Loading /> : <div className="list" style={{ maxHeight: 280 }}>{l.map((x) => <div key={x.id} className="li" onClick={() => onKies({ id: x.id, name: x.name, domain: x.domain })}>
          <Building2 size={15} /><span className="m"><b>{x.name}</b><small>{x.domain}</small></span></div>)}</div>}</div>
      <div className="ap-blok"><b>Een andere organisatie</b><span className="hint" style={{ margin: 0 }}>Werkt ook zonder GDAP: hun globale beheerder geeft via een link alleen leesrechten.</span>
        <label className="f">Domein of tenant-ID van de bron<input value={dom} onChange={(e) => setDom(e.target.value)} placeholder="bedrijf.onmicrosoft.com" /></label>
        <div><Btn v="p" icon={ArrowRight} disabled={dom.trim().length < 4} onClick={() => onKies({ domain: dom.trim().toLowerCase(), name: dom.trim().toLowerCase() })}>Verder</Btn></div></div>
    </div>
  </>;
}

export function AppKaart({ nr, titel, uitleg, st, rollen, maak, weg, laad, wie }) {
  const ok = st.app && !st.missing.length;
  return <div className={`ct-stap${ok ? ' klaar' : ''}`}><span className="ct-nr">{ok ? <CheckCircle2 size={20} /> : nr}</span><div className="ct-inhoud">
    <b>{titel}</b><span className="hint" style={{ margin: 0 }}>{uitleg}</span>
    {st.app && <div className="ct-checks">{rollen.map((r) => <span key={r} className={`ct-vink${st.consented.includes(r) ? ' ok' : ''}`}>{st.consented.includes(r) ? <CheckCircle2 size={14} /> : '○'} {r}</span>)}</div>}
    {st.error && <div className="hint" style={{ color: 'var(--rd)' }}>{st.error}</div>}
    {st.app && st.missing.length > 0 && <div className="ct-handmatig"><Msg kind="warn">Toestemming nodig van een <b>globale beheerder van {wie}</b>. Open de link en log in met zo'n account, of stuur de link door.</Msg>
      <div className="btns"><Btn s icon={ExternalLink} onClick={() => act('open.url', { url: st.consentUrl }, { quiet: true })}>Link openen</Btn><Btn s icon={Copy} onClick={() => kopieer(st.consentUrl, 'Toestemmingslink')}>Link kopiëren</Btn><Btn s icon={RefreshCw} onClick={laad}>Opnieuw controleren</Btn></div></div>}
  </div>{!st.app ? <Btn v="p" icon={Play} onClick={maak}>Aanmaken</Btn> : weg && <Btn s v="dl" icon={Trash2} title="Na de migratie verwijderen" onClick={weg} />}</div>;
}

function Stappen({ bron, wissel }) {
  const [s, setS] = useState(null);
  const [fout, setFout] = useState('');
  const laad = () => { setFout(''); return api('fk.status', { source: bron }, { quiet: true }).then(setS).catch((e) => setFout(e.message)); };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && !s) return <><Msg kind="err">{fout}</Msg><Btn s onClick={wissel}>Andere bron</Btn></>;
  if (!s) return <Loading text="Beide omgevingen controleren..." />;
  const app = async (b, remove) => { if (remove && !(await ask(`Tijdelijke app ${b ? 'voor de bron' : 'in deze klant'} verwijderen? Doe dit na de migratie.`, 'Verwijderen', true))) return; if (await act('fk.app', { bron: b, remove }, { msg: remove ? 'Verwijderen...' : 'Aanmaken...' })) laad(); };
  const klaar = s.doel.app && !s.doel.missing.filter((r) => ['Files.ReadWrite.All', 'Sites.ReadWrite.All'].includes(r)).length && s.bron.app && !s.bron.missing.length;
  if (s.job && (s.job.state === 'bezig' || s.job.state === 'wacht' || s.job.items.length)) return <><Kop s={s} wissel={wissel} laad={laad} /><Voortgang s={s} laad={laad} /></>;
  return <>
    <Kop s={s} wissel={wissel} laad={laad} />
    <div className="ct-stappen">
      <AppKaart nr={1} titel="Lees-app voor de bron" wie={s.source.name} uitleg="Wordt in deze klant geregistreerd; de bron geeft hem via de link alleen leesrechten op bestanden en sites."
        st={s.bron} rollen={['Files.Read.All', 'Sites.Read.All', 'User.Read.All']} maak={() => app(true)} weg={() => app(true, true)} laad={laad} />
      <AppKaart nr={2} titel="Schrijf-app in deze klant" wie={s.target.name} uitleg="Dezelfde tijdelijke migratie-app als voor Google Drive en PST (één toestemming voor alles)."
        st={s.doel} rollen={['Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All']} maak={() => app(false)} weg={() => app(false, true)} laad={laad} />
      <div className={`ct-stap${klaar ? '' : ' dicht'}`}><span className="ct-nr">3</span><div className="ct-inhoud"><b>Wat gaat er over?</b>
        {klaar ? <Koppelen bron={bron} laad={laad} /> : <span className="hint" style={{ margin: 0 }}>Eerst stap 1 en 2 (met toestemming).</span>}</div></div>
    </div>
  </>;
}

export function Kop({ s, wissel, laad }) {
  return <div className="ct-kop"><span className="ct-tenant"><small>Van</small><b>{s.source.name}</b></span><ArrowRight size={20} /><span className="ct-tenant doel"><small>Naar</small><b>{s.target.name}</b></span>
    <span style={{ flex: 1 }} /><Btn s icon={RefreshCw} onClick={laad}>Controleren</Btn><Btn s onClick={wissel}>Andere bron</Btn></div>;
}

function Koppelen({ bron, laad }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [doelU, setDoelU] = useState({});
  const [vink, setVink] = useState([]);
  const [q, setQ] = useState('');
  const [sites, setSites] = useState([]);   // [{id, srcSite, srcLib, dstSite, dstLib, folder}]
  const [libs, setLibs] = useState({});     // 'bron:siteId' -> libraries
  const [herhaal, setHerhaal] = useState(0);
  useEffect(() => { api('fk.sources', { source: bron }, { quiet: true }).then((r) => { setD(r); setDoelU(r.userMap); }).catch((e) => setFout(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const haalLibs = async (kant, siteId) => { const k = `${kant}:${siteId}`; if (!siteId || libs[k]) return libs[k]; const r = await api('fk.libraries', { source: bron, side: kant, siteId }, { quiet: true }).catch(() => ({ libraries: [] })); setLibs((o) => ({ ...o, [k]: r.libraries })); return r.libraries; };
  const zetSite = async (i, veld, w) => {
    const n = [...sites]; n[i] = { ...n[i], [veld]: w };
    if (veld === 'srcSite') { const l = await haalLibs('bron', w); n[i].srcLib = l?.find((x) => /^(documents|documenten|gedeelde documenten|shared documents)$/i.test(x.name))?.id || l?.[0]?.id || ''; if (!n[i].dstSite && d.siteMap[w]) { n[i].dstSite = d.siteMap[w]; const l2 = await haalLibs('doel', d.siteMap[w]); n[i].dstLib = l2?.find((x) => /^(documents|documenten|gedeelde documenten|shared documents)$/i.test(x.name))?.id || l2?.[0]?.id || ''; } }
    if (veld === 'dstSite') { const l = await haalLibs('doel', w); n[i].dstLib = l?.find((x) => /^(documents|documenten|gedeelde documenten|shared documents)$/i.test(x.name))?.id || l?.[0]?.id || ''; }
    setSites(n);
  };
  const lijst = useMemo(() => (d?.users || []).filter((u) => !q || `${u.name} ${u.upn}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const start = async () => {
    const items = [
      ...d.users.filter((u) => vink.includes(u.id)).map((u) => ({ kind: 'onedrive', src: u.id, dst: doelU[u.id], label: `OneDrive ${u.name}` })),
      ...sites.filter((x) => x.srcLib && x.dstLib).map((x) => ({ kind: 'site', src: x.srcLib, dst: x.dstLib, folder: x.folder, label: `${d.sites.find((y) => y.id === x.srcSite)?.name || 'Site'} → ${d.targetSites.find((y) => y.id === x.dstSite)?.name || ''}` })),
    ];
    const zonder = items.filter((i) => !i.dst);
    if (zonder.length) { toast(`Kies een doel voor: ${zonder.map((i) => i.label).join(', ')}`, 'e'); return; }
    if (!items.length) { toast('Kies minimaal één OneDrive of bibliotheek.', 'e'); return; }
    if (!(await ask(`${items.length} onderdeel/onderdelen kopiëren${herhaal ? ` en elke ${herhaal} minuten opnieuw synchroniseren tot je stopt` : ''}? Laat de app openstaan.`, 'Starten'))) return;
    if (await act('fk.start', { source: bron, items, repeat: herhaal }, { msg: 'Starten (apps aanmelden)...' })) laad();
  };
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="Gebruikers en sites van beide omgevingen ophalen..." />;
  return <>
    <datalist id="fk-doelu">{d.targetUsers.map((u) => <option key={u.id} value={u.upn} />)}</datalist>
    <div className="ap-blok"><b><Users size={14} /> OneDrives (gebruiker naar gebruiker)</b>
      <div className="btns"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek gebruiker..." /></div><AllesVink ids={lijst.map((u) => u.id)} value={vink} onChange={setVink} /></div>
      <div className="list ct-lijst">{lijst.map((u) => {
        const doel = d.targetUsers.find((x) => x.id === doelU[u.id]);
        return <div key={u.id} className={`li${vink.includes(u.id) ? ' on' : ''}`}>
          <input type="checkbox" checked={vink.includes(u.id)} onChange={() => setVink((v) => (v.includes(u.id) ? v.filter((x) => x !== u.id) : [...v, u.id]))} />
          <span className="m"><b>{u.name}</b><small>{u.upn}{u.enabled === false ? ' · uitgeschakeld' : ''}</small></span><ArrowRight size={14} />
          <input className="ct-doel" list="fk-doelu" defaultValue={doel?.upn || ''} placeholder="gebruiker in deze klant"
            onChange={(e) => { const t = d.targetUsers.find((x) => x.upn.toLowerCase() === e.target.value.trim().toLowerCase()); setDoelU({ ...doelU, [u.id]: t?.id || '' }); }} />
          {!doelU[u.id] && <Chip k="o">geen doel</Chip>}</div>;
      })}</div></div>
    <div className="ap-blok"><b><Globe size={14} /> SharePoint (bibliotheek naar bibliotheek)</b>
      <span className="hint" style={{ margin: 0 }}>Maak de doelsite zo nodig eerst aan (SharePoint). Kies optioneel een map in de doelbibliotheek, bijv. de naam van de oude site.</span>
      {sites.map((x, i) => <div key={x.id} className="fk-site">
        <select value={x.srcSite} onChange={(e) => zetSite(i, 'srcSite', e.target.value)}><option value="">Bronsite...</option>{d.sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select value={x.srcLib} onChange={(e) => zetSite(i, 'srcLib', e.target.value)}>{(libs[`bron:${x.srcSite}`] || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>
        <ArrowRight size={14} />
        <select value={x.dstSite} onChange={(e) => zetSite(i, 'dstSite', e.target.value)}><option value="">Doelsite...</option>{d.targetSites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select value={x.dstLib} onChange={(e) => zetSite(i, 'dstLib', e.target.value)}>{(libs[`doel:${x.dstSite}`] || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>
        <input value={x.folder} placeholder="map (optioneel)" onChange={(e) => { const n = [...sites]; n[i] = { ...x, folder: e.target.value }; setSites(n); }} />
        <Btn s v="dl" icon={Trash2} onClick={() => setSites(sites.filter((_, j) => j !== i))} /></div>)}
      <div><Btn s icon={HardDrive} onClick={() => setSites([...sites, { id: Date.now(), srcSite: '', srcLib: '', dstSite: '', dstLib: '', folder: '' }])}>Bibliotheek toevoegen</Btn></div></div>
    <div className="ap-blok"><b><FolderSync size={14} /> Synchroniseren</b>
      <div className="up-wie">
        <button type="button" className={!herhaal ? 'on' : ''} onClick={() => setHerhaal(0)}><Play size={16} /><b>Eén keer kopiëren</b><small>Later opnieuw starten = alleen wat nieuw of gewijzigd is</small></button>
        <button type="button" className={herhaal ? 'on' : ''} onClick={() => setHerhaal(60)}><RefreshCw size={16} /><b>Blijven synchroniseren tot de overstap</b><small>Elk uur opnieuw, tot je op Stoppen klikt</small></button>
      </div></div>
    <div className="btns"><Btn v="p" icon={FolderSync} disabled={!vink.length && !sites.some((x) => x.srcLib && x.dstLib)} onClick={start}>Kopiëren starten</Btn></div>
  </>;
}

function Voortgang({ s, laad }) {
  const [j, setJ] = useState(s.job);
  const t = useRef(null);
  useEffect(() => {
    const haal = () => api('fk.job', {}, { quiet: true, nobusy: true }).then((r) => { if (r.job) setJ(r.job); if (['bezig', 'wacht'].includes(r.job?.state)) t.current = setTimeout(haal, 3000); }).catch(() => { t.current = setTimeout(haal, 6000); });
    if (['bezig', 'wacht'].includes(j.state)) t.current = setTimeout(haal, 2000);
    return () => clearTimeout(t.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const tot = j.totals;
  const pct = tot.files ? Math.round(((tot.done + tot.skipped + tot.failed) * 100) / tot.files) : 0;
  const loopt = ['bezig', 'wacht'].includes(j.state);
  return <div className="ct-stappen">
    <div className="ap-blok"><div className="ap-bkop"><b><FolderSync size={14} /> {j.state === 'wacht' ? `Wacht op de volgende ronde (${j.next})` : loopt ? `Bezig, ronde ${j.round}` : `Klaar (${j.state})`}</b>
      <span>{loopt ? <Btn s v="d" icon={Square} onClick={async () => { if (await ask('Kopiëren stoppen? Opnieuw starten gaat verder waar het was.', 'Stoppen', true)) act('fk.stop', {}, { msg: 'Stoppen...' }); }}>Stoppen</Btn>
        : <Btn s v="p" icon={RefreshCw} onClick={() => { s.job = null; laad(); }}>Opnieuw synchroniseren / andere onderdelen</Btn>}</span></div>
      <div className="dr-balk"><i style={{ width: `${pct}%` }} /></div>
      <div className="hint" style={{ margin: 0 }}>{tot.done} gekopieerd · {tot.skipped} ongewijzigd · {tot.failed} fout · {mb(tot.bytes)} · gestart {j.started}{j.ended ? `, klaar ${j.ended}` : ''}{j.current ? ` · nu: ${j.current}` : ''}{j.repeat ? ` · elke ${j.repeat} min` : ''}</div>
      <div className="list ct-lijst">{j.items.map((it, i) => <div key={i} className="li"><span className="m"><b>{it.label}</b><small>{it.files ? `${it.done + it.skipped + it.failed} van ${it.files} bestanden · ${mb(it.bytes)}` : 'bestanden tellen...'}</small></span>
        <Chip k={it.state.startsWith('klaar') ? 'g' : it.state === 'fout' ? 'r' : it.state === 'bezig' ? 'b' : 'mu'}>{it.state}</Chip>{it.failed > 0 && <Chip k="r">{it.failed} fout</Chip>}</div>)}</div></div>
    {j.errors.length > 0 && <div className="ap-blok"><b>Niet gekopieerd ({j.errors.length})</b><div className="dr-fouten">{j.errors.map((e, i) => <div key={i}><b>{e.source}</b> {e.file && <code>{e.file}</code>} {e.error}</div>)}</div></div>}
  </div>;
}
