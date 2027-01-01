// Google Drive naar OneDrive / SharePoint (v2.89). Backend: h_drive.py. Stappen: Google-sleutel, tijdelijke app met toestemming,
// bronnen kiezen (gebruikers -> OneDrive, gedeelde drives -> SharePoint-bibliotheek), starten en volgen. Herhalen = alleen wat nieuw of gewijzigd is.
import { useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, Copy, ExternalLink, FileKey2, FolderInput, HardDrive, Play, RefreshCw, Square, Trash2, Users } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox } from '../ui.jsx';

const mb = (n) => (n > 1073741824 ? `${(n / 1073741824).toFixed(1)} GB` : `${Math.round(n / 1048576)} MB`);

export default function MigratieDrive() {
  const [s, setS] = useState(null);
  const [fout, setFout] = useState('');
  const laad = () => api('drive.status', {}, { quiet: true }).then(setS).catch((e) => setFout(e.message));
  useEffect(() => { laad(); }, []);
  if (fout && !s) return <Msg kind="err">{fout}</Msg>;
  if (!s) return <Loading text="Controleren..." />;
  if (s.job && (s.job.state === 'bezig' || s.job.items.length)) return <Voortgang s={s} laad={laad} />;
  return <Wizard s={s} laad={laad} />;
}

function Wizard({ s, laad }) {
  const stap1 = !!s.key; const stap2 = s.app && !s.missing.filter((r) => r !== 'User.Read.All').length;
  return <div className="ct-stappen">
    <div className="ct-uitleg"><p>Bestanden uit Google Drive overzetten naar OneDrive (per gebruiker) en gedeelde drives naar een SharePoint-bibliotheek. Google Docs, Spreadsheets en Presentaties worden Word, Excel en PowerPoint; mappen en wijzigingsdatum blijven. Opnieuw starten zet alleen nieuwe en gewijzigde bestanden over.</p>
      <p className="hint" style={{ margin: 0 }}>Het overzetten loopt via deze computer: laat de app openstaan (netwerk en slaapstand). Voor grote hoeveelheden: 's avonds starten.</p></div>
    <Sleutel s={s} laad={laad} klaar={stap1} />
    <AppStap s={s} laad={laad} klaar={stap2} />
    <div className={`ct-stap${stap1 && stap2 ? '' : ' dicht'}`}><span className="ct-nr">3</span><div className="ct-inhoud"><b>Wat gaat er over?</b>
      {stap1 && stap2 ? <Bronnen laad={laad} /> : <span className="hint" style={{ margin: 0 }}>Eerst stap 1 en 2.</span>}</div></div>
  </div>;
}

function Sleutel({ s, laad, klaar }) {
  const [json, setJson] = useState('');
  const [admin, setAdmin] = useState('');
  const lees = (f) => { const rd = new FileReader(); rd.onload = () => setJson(String(rd.result)); rd.readAsText(f); };
  const ok = async () => { if (await act('drive.key', { json, admin }, { msg: 'Google-sleutel testen...' })) { setJson(''); laad(); } };
  return <div className={`ct-stap${klaar ? ' klaar' : ''}`}><span className="ct-nr">{klaar ? <CheckCircle2 size={20} /> : 1}</span><div className="ct-inhoud">
    <b>Google-serviceaccount</b>
    {klaar ? <span className="hint" style={{ margin: 0 }}>Geladen: {s.key.email} (beheerder {s.key.admin}). Alleen in het geheugen; na het sluiten van de app opnieuw laden.</span> : <>
      <span className="hint" style={{ margin: 0 }}>Hetzelfde serviceaccount als voor de Google-mailmigratie. Zet in de Google-beheerconsole bij Domeinbrede delegatie voor dit client-ID de bereiken
        <code> https://www.googleapis.com/auth/drive.readonly</code> en <code>https://www.googleapis.com/auth/admin.directory.user.readonly</code>.</span>
      <div className="ap-twee"><label className="f">JSON-sleutelbestand<input type="file" accept=".json" onChange={(e) => e.target.files[0] && lees(e.target.files[0])} /></label>
        <label className="f">Adres van een Google-beheerder<input value={admin} onChange={(e) => setAdmin(e.target.value)} placeholder="beheer@bedrijf.nl" /></label></div>
      <div><Btn v="p" icon={FileKey2} disabled={!json || !admin.includes('@')} onClick={ok}>Laden en testen</Btn></div></>}
  </div></div>;
}

function AppStap({ s, laad, klaar }) {
  const maak = async () => { const r = await act('drive.app', {}, { msg: 'Tijdelijke app aanmaken...' }); if (r) { laad(); if (r.needsConsent) toast('Nog toestemming nodig van een globale beheerder van de klant (link hieronder).', 'e'); } };
  const kopieer = () => navigator.clipboard.writeText(s.consentUrl).then(() => toast('Toestemmingslink gekopieerd.', 'g'));
  return <div className={`ct-stap${klaar ? ' klaar' : ''}`}><span className="ct-nr">{klaar ? <CheckCircle2 size={20} /> : 2}</span><div className="ct-inhoud">
    <b>Tijdelijke migratie-app in deze klant</b>
    <span className="hint" style={{ margin: 0 }}>Microsoft laat beheerders via GDAP niet in de OneDrive van gebruikers schrijven. Een tijdelijke app met de rechten Files.ReadWrite.All en Sites.ReadWrite.All doet dat wel. Verwijder hem na de migratie.</span>
    {s.app && <div className="ct-checks">{['Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All'].map((r) => <span key={r} className={`ct-vink${s.consented.includes(r) ? ' ok' : ''}`}>{s.consented.includes(r) ? <CheckCircle2 size={14} /> : '○'} {r}</span>)}</div>}
    {s.app && s.missing.length > 0 && <div className="ct-handmatig"><Msg kind="warn">Toestemming voor rechten van Microsoft Graph mag alleen een <b>globale beheerder</b> van de klant geven. Open de link en log in met zo'n account, of stuur de link naar de klant.</Msg>
      <div className="btns"><Btn s icon={ExternalLink} onClick={() => act('open.url', { url: s.consentUrl }, { quiet: true })}>Link openen</Btn><Btn s icon={Copy} onClick={kopieer}>Link kopiëren</Btn><Btn s icon={RefreshCw} onClick={laad}>Opnieuw controleren</Btn></div></div>}
    <div className="btns">{!s.app ? <Btn v="p" icon={Play} onClick={maak}>App aanmaken</Btn> : <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask('Tijdelijke migratie-app verwijderen? Doe dit na de migratie.', 'Verwijderen', true) && await act('drive.app', { remove: true }, { msg: 'Verwijderen...' })) laad(); }}>App verwijderen</Btn>}</div>
  </div></div>;
}

function Bronnen({ laad }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [doel, setDoel] = useState({});
  const [vink, setVink] = useState([]);
  const [q, setQ] = useState('');
  const [extra, setExtra] = useState('');
  const [sites, setSites] = useState(null);
  const [lib, setLib] = useState({});   // drive-id -> {siteId, libs, lib}
  useEffect(() => { api('drive.sources', {}, { quiet: true }).then(setD).catch((e) => setFout(e.message)); }, []);
  // Mislukt het, dan blijft de knop staan en zegt de melding waarom (eerst stond er een lege keuzelijst)
  const zoekSites = async () => { const r = await act('drive.sites', { q: '*' }); if (r) setSites(r.sites); };
  const kiesSite = async (did, siteId) => {
    const r = siteId ? await act('drive.libraries', { siteId }) : { libraries: [] };
    if (r) setLib({ ...lib, [did]: { siteId, libs: r.libraries, lib: r.libraries[0]?.id || '' } });
  };
  const gebruikers = useMemo(() => [...(d?.users || []), ...extra.split(/[\s,;]+/).filter((x) => x.includes('@')).map((m) => ({ mail: m.toLowerCase(), name: m, target: '' }))], [d, extra]);
  const lijst = gebruikers.filter((u) => !q || `${u.name} ${u.mail}`.toLowerCase().includes(q.toLowerCase()));
  const start = async () => {
    const items = [
      ...gebruikers.filter((u) => vink.includes(`u:${u.mail}`)).map((u) => ({ kind: 'user', google: u.mail, label: u.name || u.mail, target: doel[u.mail] ?? u.target })),
      ...(d?.drives || []).filter((x) => vink.includes(`d:${x.id}`)).map((x) => ({ kind: 'shared', google: x.id, label: `Gedeelde drive ${x.name}`, target: lib[x.id]?.lib, folder: x.name })),
    ];
    const zonder = items.filter((i) => !i.target);
    if (zonder.length) { toast(`Kies een doel voor: ${zonder.map((i) => i.label).join(', ')}`, 'e'); return; }
    if (!(await ask(`${items.length} bron(nen) overzetten? Laat de app openstaan tot het klaar is.`, 'Starten'))) return;
    if (await act('drive.start', { items }, { msg: 'Migratie starten...' })) laad();
  };
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="Google-gebruikers en gedeelde drives ophalen..." />;
  return <>
    {d.message && <Msg kind="warn">{d.message}</Msg>}
    <div className="ap-blok"><b><Users size={14} /> Gebruikers: Mijn Drive naar OneDrive</b>
      <div className="btns"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek gebruiker..." /></div><AllesVink ids={lijst.map((u) => `u:${u.mail}`)} value={vink} onChange={setVink} /></div>
      {!d.users.length && <label className="f">Google-adressen (één per regel)<textarea rows={3} value={extra} onChange={(e) => setExtra(e.target.value)} /></label>}
      <datalist id="m365-upn">{d.m365.map((u) => <option key={u} value={u} />)}</datalist>
      <div className="list ct-lijst">{lijst.map((u) => <div key={u.mail} className={`li${vink.includes(`u:${u.mail}`) ? ' on' : ''}`}>
        <input type="checkbox" checked={vink.includes(`u:${u.mail}`)} onChange={() => setVink((v) => (v.includes(`u:${u.mail}`) ? v.filter((x) => x !== `u:${u.mail}`) : [...v, `u:${u.mail}`]))} />
        <span className="m"><b>{u.name}</b><small>{u.mail}{u.suspended ? ' · geschorst' : ''}</small></span>
        <span className="hint" style={{ margin: 0 }}>naar OneDrive van</span>
        <input className="ct-doel" list="m365-upn" value={doel[u.mail] ?? u.target} placeholder="gebruiker in Microsoft 365" onChange={(e) => setDoel({ ...doel, [u.mail]: e.target.value })} />
        {!(doel[u.mail] ?? u.target) && <Chip k="o">geen doel</Chip>}</div>)}</div>
    </div>
    {d.drives.length > 0 && <div className="ap-blok"><b><HardDrive size={14} /> Gedeelde drives naar SharePoint</b>
      {!sites && <div><Btn s onClick={zoekSites}>SharePoint-sites ophalen</Btn></div>}
      <div className="list ct-lijst">{d.drives.map((x) => <div key={x.id} className={`li${vink.includes(`d:${x.id}`) ? ' on' : ''}`}>
        <input type="checkbox" checked={vink.includes(`d:${x.id}`)} onChange={() => setVink((v) => (v.includes(`d:${x.id}`) ? v.filter((y) => y !== `d:${x.id}`) : [...v, `d:${x.id}`]))} />
        <span className="m"><b>{x.name}</b><small>gedeelde drive · komt in een map met deze naam</small></span>
        {sites && <select value={lib[x.id]?.siteId || ''} onChange={(e) => kiesSite(x.id, e.target.value)}><option value="">Kies site...</option>{sites.map((st) => <option key={st.id} value={st.id}>{st.name}</option>)}</select>}
        {lib[x.id]?.libs?.length > 0 && <select value={lib[x.id].lib} onChange={(e) => setLib({ ...lib, [x.id]: { ...lib[x.id], lib: e.target.value } })}>{lib[x.id].libs.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select>}
      </div>)}</div></div>}
    <div className="btns"><Btn v="p" icon={FolderInput} disabled={!vink.length} onClick={start}>{vink.length || ''} overzetten</Btn></div>
  </>;
}

function Voortgang({ s, laad }) {
  const [j, setJ] = useState(s.job);
  const t = useRef(null);
  useEffect(() => {
    const haal = () => api('drive.job', {}, { quiet: true, nobusy: true }).then((r) => { if (r.job) setJ(r.job); if (r.job?.state === 'bezig') t.current = setTimeout(haal, 3000); }).catch(() => { t.current = setTimeout(haal, 6000); });
    if (j.state === 'bezig') t.current = setTimeout(haal, 2000);
    return () => clearTimeout(t.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const tot = j.totals;
  const pct = tot.files ? Math.round(((tot.done + tot.skipped + tot.failed) * 100) / tot.files) : 0;
  return <div className="ct-stappen">
    <div className="ap-blok"><div className="ap-bkop"><b><FolderInput size={14} /> Google Drive-migratie {j.state === 'bezig' ? 'loopt' : j.state}</b>
      <span>{j.state === 'bezig' ? <Btn s v="d" icon={Square} onClick={async () => { if (await ask('Migratie stoppen? Opnieuw starten gaat verder waar hij was (delta).', 'Stoppen', true)) act('drive.stop', {}, { msg: 'Stoppen...' }); }}>Stoppen</Btn>
        : <Btn s v="p" icon={Play} onClick={() => { s.job = null; laad(); }}>Nieuwe ronde / andere bronnen</Btn>}</span></div>
      <div className="dr-balk"><i style={{ width: `${pct}%` }} /></div>
      <div className="hint" style={{ margin: 0 }}>{tot.done} overgezet · {tot.skipped} overgeslagen (al aanwezig of kan niet mee) · {tot.failed} fout · {mb(tot.bytes)} · gestart {j.started}{j.ended ? `, klaar ${j.ended}` : ''}{j.current ? ` · nu: ${j.current}` : ''}</div>
      <div className="list ct-lijst">{j.items.map((it, i) => <div key={i} className="li"><span className="m"><b>{it.label}</b><small>{it.files ? `${it.done + it.skipped + it.failed} van ${it.files} bestanden · ${mb(it.bytes)}` : 'bestanden tellen...'}</small></span>
        <Chip k={it.state === 'klaar' ? 'g' : it.state === 'fout' ? 'r' : it.state === 'bezig' ? 'b' : 'mu'}>{it.state}</Chip>{it.failed > 0 && <Chip k="r">{it.failed} fout</Chip>}</div>)}</div>
    </div>
    {j.errors.length > 0 && <div className="ap-blok"><b>Niet overgezet ({j.errors.length})</b><div className="dr-fouten">{j.errors.map((e, i) => <div key={i}><b>{e.source}</b> {e.file && <code>{e.file}</code>} {e.error}</div>)}</div></div>}
  </div>;
}
