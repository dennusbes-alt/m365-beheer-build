// Datto RMM: alles van een apparaat (hardware, netwerk, updates, beveiliging, logboek), beleid en dekking per klant, en nieuwe apparaten goedkeuren.
// Aanpasbaar in de app: klantinstellingen, proxy, variabelen (klant en alle klanten), eigen velden, garantie en beleid uit Datto EDR.
// Wat Datto niet via de koppeling geeft (goedkeuren, policies toewijzen) opent in een venster van Datto zelf: rmm.pagina.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowLeft, BadgeCheck, Cpu, Download, ExternalLink, EyeOff, HardDrive, History, ListChecks, MonitorCheck, Network, Package, Pencil, Plus, RefreshCcw, ShieldCheck, SlidersHorizontal, Trash2, Wifi, WifiOff } from 'lucide-react';
import { act, api, lees } from './api.js';
import { EdrBlok } from './Edr.jsx';
import { PolicyBewerken, ExclusieMaken } from './EdrBeleid.jsx';
import { SoftwareBlok } from './RmmMeldingen.jsx';
import { doorgeven } from './store.jsx';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, csv, Leeg, Loading, SearchBox, Vernieuw } from './ui.jsx';

const vandaag = () => new Date().toISOString().slice(0, 10);
const nlDatum = (d) => (d ? d.split('-').reverse().join('-') : '');
const Rijen = ({ r }) => (r || []).map(([l, w], i) => <div key={l + i} className="mk-rij"><span>{l}</span><b>{w}</b></div>);
const Kop = ({ children }) => <div className="ap-groep-l">{children}</div>;
const kopieer = async (t) => { try { await navigator.clipboard.writeText(t); toast('Gekopieerd.', 'g'); } catch { toast('Kopiëren lukte niet.'); } };
const Kopie = ({ t }) => (t ? <button type="button" className="linkknop" title="Kopiëren" onClick={() => kopieer(t)}>{t}</button> : null);

export const INFO_TABS = [['overzicht', 'Overzicht'], ['hardware', 'Hardware', Cpu], ['netwerk', 'Netwerk', Network], ['software', "Programma's", Package], ['updates', 'Updates', ListChecks], ['veilig', 'Beveiliging en beleid', ShieldCheck], ['log', 'Logboek', History]];

function useLees(actie, body, sleutel) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [n, setN] = useState(0);
  useEffect(() => {
    let aan = true; setFout('');
    if (!n) setD(null);
    api(actie, { ...body, fresh: n > 0 }, { quiet: true }).then((r) => aan && setD(r)).catch((e) => aan && setFout(e.message));
    return () => { aan = false; };
  }, [sleutel, n]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, fout, () => setN((x) => x + 1)];
}
const Wacht = ({ fout, opnieuw, tekst }) => (fout ? <Msg kind="warn">{fout} <button type="button" className="linkknop" onClick={opnieuw}>Opnieuw proberen</button></Msg> : <Loading text={tekst} />);

const Schijf = ({ s }) => (
  <div className="ri-schijf"><div><b>{s.name}</b><span>{s.free} vrij van {s.size}</span></div>
    <div className="ri-balk" role="img" aria-label={`${s.used}% gebruikt`}><i className={s.used >= 95 ? 'rood' : s.used >= 85 ? 'geel' : ''} style={{ width: `${s.used}%` }} /></div></div>);

export function InfoBlok({ tab, x }) {
  const info = ['hardware', 'netwerk', 'veilig'].includes(tab);
  return <>{info && <Gegevens key={x.uid} tab={tab} x={x} />}
    {tab === 'software' && <SoftwareBlok uid={x.uid} naam={x.name} begin />}
    {tab === 'updates' && <Updates key={x.uid} x={x} />}
    {tab === 'log' && <Logboek key={x.uid} x={x} />}</>;
}

function Gegevens({ tab, x }) {
  const [d, fout, opnieuw] = useLees('rmm.info', { uid: x.uid }, x.uid);
  const [g, setG] = useState(null);
  if (!d) return <Wacht fout={fout} opnieuw={opnieuw} tekst="Gegevens ophalen uit Datto RMM..." />;
  const garantie = g ?? d.warranty;
  const zetGarantie = async () => {
    const v = await openModal((close) => <Garantie nu={garantie} naam={x.name} close={close} />);
    if (v == null) return;
    const r = await act('rmm.garantie', { uid: x.uid, name: x.name, date: v }, { msg: 'Opslaan in Datto RMM...' });
    if (r) { setG(r.warranty); toast('Garantiedatum opgeslagen in Datto RMM.', 'g'); }
  };
  const zetVeld = async (n, w) => {
    const v = await openModal((close) => <EigenVeld n={n} w={w} naam={x.name} bezet={Object.fromEntries(d.udf)} close={close} />);
    if (v && await act('rmm.veld', { uid: x.uid, name: x.name, ...v }, { msg: 'Opslaan in Datto RMM...' })) { toast('Eigen veld opgeslagen in Datto RMM.', 'g'); opnieuw(); }
  };
  if (tab === 'netwerk') return <>
    <div className="ri-ip"><div><span>Publiek IP</span><b>{d.publicIp ? <Kopie t={d.publicIp} /> : 'onbekend'}</b></div><div><span>Intern IP</span><b>{d.ip ? <Kopie t={d.ip} /> : 'onbekend'}</b></div></div>
    {d.nics?.length > 0 && <><Kop>Netwerkkaarten</Kop>{d.nics.map((n, i) => <div key={i} className="ri-nic"><b>{n.name}</b>{n.kind && n.kind !== n.name && <small>{n.kind}</small>}
      <div>{n.ipv4 && <span>IPv4 <Kopie t={n.ipv4} /></span>}{n.mac && <span>MAC <Kopie t={n.mac} /></span>}{n.ipv6 && <span>IPv6 <Kopie t={n.ipv6} /></span>}</div></div>)}</>}
    {d.snmp?.length > 0 && <><Kop>Netwerkbeheer (SNMP)</Kop><Rijen r={d.snmp} /></>}</>;
  if (tab === 'veilig') return <>
    <Kop>Antivirus</Kop>
    <div className="mk-rij"><span>{d.av.name || 'Antivirus'}</span><b>{d.av.state ? <Chip k={d.av.ok ? 'g' : 'o'}>{d.av.state}</Chip> : 'onbekend'}</b></div>
    <EdrBlok hostname={x.name} rmmUid={x.uid} />
    {x.siteUid && <GeldendBeleid siteUid={x.siteUid} naam={x.name} />}</>;
  return <>
    {d.note && <Msg kind="info">{d.note}</Msg>}
    {d.hardware.length > 0 && <><Kop>Apparaat</Kop><Rijen r={d.hardware} /></>}
    {d.disks?.length > 0 && <><Kop>{d.kind === 'esxihost' ? 'Opslag' : 'Schijven'}</Kop>{d.disks.map((s, i) => <Schijf key={i} s={s} />)}</>}
    {d.toner?.length > 0 && <><Kop>Toner en verbruik</Kop>{d.toner.map((t, i) => (t.pct == null ? <div key={i} className="mk-rij"><span>{t.name}</span><b>onbekend</b></div>
      : <div key={i} className="ri-schijf"><div><b>{t.name}</b><span>{t.pct}% over</span></div><div className="ri-balk"><i className={t.pct <= 5 ? 'rood' : t.pct <= 15 ? 'geel' : ''} style={{ width: `${t.pct}%` }} /></div></div>))}</>}
    {d.guests?.length > 0 && <><Kop>Virtuele servers</Kop>{d.guests.map((v) => <div key={v.name} className="mk-rij"><span>{v.name}</span><b>{[v.mem, v.snaps ? `${v.snaps} snapshot(s)` : ''].filter(Boolean).join(' · ')}</b></div>)}</>}
    {d.memory?.length > 0 && <><Kop>Geheugenmodules</Kop>{d.memory.map((m, i) => <div key={i} className="mk-rij"><span>{m.name}{m.info ? ` · ${m.info}` : ''}</span><b>{m.size}</b></div>)}</>}
    {d.os?.length > 0 && <><Kop>Besturingssysteem</Kop><Rijen r={d.os} /></>}
    {d.mobile?.length > 0 && <><Kop>Mobiel</Kop><Rijen r={d.mobile} /></>}
    {d.screens?.length > 0 && <><Kop>Schermen</Kop>{d.screens.map((s, i) => <div key={i} className="mk-rij"><span>{s.name}</span><b>{s.size}</b></div>)}</>}
    <Kop>Datto en garantie</Kop><Rijen r={d.agent} />
    <div className="mk-rij"><span>Garantie tot</span><b>{garantie ? <>{nlDatum(garantie)} {garantie < vandaag() && <Chip k="o">verlopen</Chip>}</> : 'niet ingevuld'}{d.mayEdit && <> <button type="button" className="linkknop" onClick={zetGarantie}>wijzigen</button></>}</b></div>
    <Kop>Eigen velden in Datto</Kop>
    {d.udf.map(([n, w]) => <div key={n} className="mk-rij"><span>Eigen veld {n}</span><b>{w}{d.mayEdit && <> <button type="button" className="linkknop" onClick={() => zetVeld(n, w)}>wijzigen</button></>}</b></div>)}
    {!d.udf.length && <div className="hint" style={{ margin: 0 }}>Nog geen eigen velden ingevuld.</div>}
    {d.mayEdit && <button type="button" className="linkknop" onClick={() => zetVeld(null, '')}>Eigen veld invullen</button>}
    {d.devices?.length > 0 && <details className="ri-meer"><summary>Aangesloten apparaten ({d.devices.length})</summary>{d.devices.map((a, i) => <div key={i} className="mk-rij"><span>{a.name}</span><b>{a.kind}</b></div>)}</details>}
    <div className="btns" style={{ marginTop: 10 }}><Vernieuw s onClick={opnieuw} /></div>
  </>;
}

function Garantie({ nu, naam, close }) {
  const [v, setV] = useState(nu || '');
  return <><h3>Garantie van {naam}</h3><label className="f">Garantie tot en met</label><input type="date" autoFocus value={v} onChange={(e) => setV(e.target.value)} style={{ width: 200 }} />
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>{nu && <button type="button" className="btn" onClick={() => close('')}>Datum weghalen</button>}
      <button type="button" className="btn p" disabled={!v || v === nu} onClick={() => close(v)}>Opslaan</button></div></>;
}

function EigenVeld({ n, w, naam, bezet, close }) {
  const [nr, setNr] = useState(n || '');
  const [v, setV] = useState(w || '');
  const vol = !n && bezet[nr];
  return <><h3>Eigen veld van {naam}</h3>
    {!n && <><label className="f">Nummer van het veld (1 tot 300)</label><input type="number" min="1" max="300" autoFocus value={nr} onChange={(e) => setNr(e.target.value)} style={{ width: 120 }} />
      <div className="hint">De nummers zijn in Datto voor alle klanten gelijk. Kies een nummer dat jullie nergens anders voor gebruiken, want componenten kunnen er ook in schrijven.</div></>}
    <label className="f">{n ? `Veld ${n}` : 'Waarde'}</label><input autoFocus={!!n} maxLength={255} value={v} onChange={(e) => setV(e.target.value)} />
    {vol && <Msg kind="warn">Veld {nr} is al ingevuld met "{vol}". Opslaan vervangt dat.</Msg>}
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>{n && <button type="button" className="btn" onClick={() => close({ n, value: '' })}>Leegmaken</button>}
      <button type="button" className="btn p" disabled={!(nr >= 1 && nr <= 300) || !v.trim() || v === w} onClick={() => close({ n: +nr, value: v.trim() })}>Opslaan</button></div></>;
}

function Updates({ x }) {
  const [d, fout, opnieuw] = useLees('rmm.info.updates', { uid: x.uid }, x.uid);
  const [welk, setWelk] = useState('pending');
  const [q, setQ] = useState('');
  if (!d) return <Wacht fout={fout} opnieuw={opnieuw} tekst="Updates ophalen uit Datto RMM..." />;
  const lijst = d[welk].filter((p) => `${p.title} ${p.kb}`.toLowerCase().includes(q.trim().toLowerCase()));
  return <>
    {d.error && <Msg kind="warn">{d.error}</Msg>}
    <Kop>Patchbeleid</Kop>
    {d.policies.length ? d.policies.map((p, i) => <Patchbeleid key={p.uid || i} p={p} />) : <div className="hint">Voor dit apparaat geldt in Datto geen patchbeleid.</div>}
    <div className="schakel" style={{ margin: '12px 0 8px' }}>{[['pending', 'Staan klaar'], ['denied', 'Niet goedgekeurd'], ['installed', 'Geïnstalleerd']].map(([k, l]) => <button key={k} type="button" className={welk === k ? 'on' : ''} onClick={() => setWelk(k)}>{l} ({d[k].length}{d[k].length >= 250 ? '+' : ''})</button>)}</div>
    {d[welk].length > 8 && <SearchBox value={q} onChange={setQ} placeholder="Zoek op naam of KB-nummer..." />}
    {lijst.length ? <div className="wu-lijst" style={{ maxHeight: 340 }}>{lijst.map((p, i) => <div key={i}>{p.title}<small>{[p.kb && `KB${String(p.kb).replace(/^KB/i, '')}`, p.date, p.level, p.driver && 'driver', p.reboot && 'herstart nodig'].filter(Boolean).join(' · ')}</small></div>)}</div>
      : <div className="hint">{q ? 'Niets gevonden.' : welk === 'pending' ? 'Er staan geen updates klaar.' : 'Geen updates in deze lijst.'}</div>}
    <div className="btns" style={{ marginTop: 8 }}><Vernieuw s onClick={opnieuw} /></div></>;
}

function Patchbeleid({ p }) {
  return <div className="ri-beleid"><div><b>{p.name}</b>{!p.on ? <Chip k="mu">staat uit</Chip> : p.audit ? <Chip k="o">controleert alleen</Chip> : <Chip k="g">actief</Chip>}<small>{p.site ? 'alleen deze klant' : 'alle klanten'}{p.when ? ` · ${p.when}` : ''}{p.devices ? ` · ${p.devices.length} computer(s)` : ''}</small></div>
    {p.rules?.length > 0 && <ul>{p.rules.map((r) => <li key={r}>{r}</li>)}</ul>}</div>;
}

// beleid uit Datto EDR openen en aanpassen (zelfde venster als Bewaking > Datto EDR); geldt het voor alle klanten, dan eerst een waarschuwing
async function edrOpenen(p) {
  if (p.scope !== 'klant' && !await ask(`${p.name} geldt voor alle klanten.\n\nEen wijziging werkt dus ook bij de andere klanten door.`, 'Toch openen')) return false;
  let r; let anders = false;
  do {
    r = await openModal((close) => <PolicyBewerken id={p.id} close={close} />, { wide: true });
    if (r === 'excl') anders = !!(await openModal((close) => <ExclusieMaken policyId={p.id} close={close} />, { wide: true })) || anders;
  } while (r === 'excl');
  return !!r || anders;
}
const EdrBeleid = ({ p, onAnders }) => <div className="ri-beleid"><div><b>{p.name}</b>{onAnders && <Btn s icon={Pencil} onClick={async () => { if (await edrOpenen(p)) onAnders(); }}>Aanpassen</Btn>}<Chip k="i">{p.kind}</Chip><small>{p.scope === 'klant' ? 'op deze klant gezet' : 'geldt voor alle klanten'}{p.exclusions ? ` · ${p.exclusions} uitzondering(en)` : ''}</small></div></div>;

function GeldendBeleid({ siteUid, naam }) {
  const [d, fout, opnieuw] = useLees('rmm.klant', { siteUid }, siteUid);
  if (!d) return <><Kop>Beleid</Kop><Wacht fout={fout} opnieuw={opnieuw} tekst="Beleid van deze klant ophalen..." /></>;
  const patch = d.patch.filter((p) => p.devices.includes(naam));
  return <><Kop>Beleid uit Datto EDR</Kop>{d.edr.length ? d.edr.map((p) => <EdrBeleid key={p.id} p={p} onAnders={d.mayEdit ? opnieuw : null} />) : <div className="hint">{d.edrError || 'Voor deze klant is in Datto EDR geen beleid gevonden.'}</div>}
    <Kop>Patchbeleid</Kop>{patch.length ? patch.map((p) => <Patchbeleid key={p.uid} p={{ ...p, devices: null }} />) : <div className="hint">{d.noPolicy.some((y) => y.name === naam) ? 'Voor dit apparaat geldt geen patchbeleid.' : 'Kijk bij het tabblad Updates.'}</div>}
    <div className="btns" style={{ marginTop: 8 }}><Btn s icon={ExternalLink} onClick={() => dattoPagina('beleid', siteUid)} title="Monitoring, software en agentinstellingen staan alleen in Datto zelf">Policies toewijzen of bekijken in Datto</Btn></div></>;
}

function Logboek({ x }) {
  const [dagen, setDagen] = useState(30);
  const [d, fout, opnieuw] = useLees('rmm.info.log', { uid: x.uid, days: dagen }, `${x.uid}|${dagen}`);
  return <><div className="headrow" style={{ margin: '4px 0 8px' }}><span className="hint" style={{ margin: 0 }}>Opdrachten, wijzigingen en opgeloste meldingen</span>
    <select value={dagen} onChange={(e) => setDagen(+e.target.value)} style={{ width: 'auto' }} aria-label="Periode">{[7, 30, 90].map((n) => <option key={n} value={n}>{n} dagen</option>)}</select></div>
    {!d ? <Wacht fout={fout} opnieuw={opnieuw} tekst="Logboek ophalen uit Datto RMM..." /> : <>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.rows.length ? <div className="wu-lijst" style={{ maxHeight: 460 }}>{d.rows.map((r, i) => <div key={i}>{r.text || r.kind}<small>{[r.at, r.kind, r.who].filter(Boolean).join(' · ')}</small></div>)}</div> : !d.error && <div className="hint">Geen activiteiten in deze periode.</div>}</>}</>;
}

// ---------------------------------------------------------------- pagina's van Datto zelf
export async function dattoPagina(soort, siteUid) {
  const r = await act('rmm.pagina', { soort, siteUid }, { msg: 'Datto RMM openen...' });
  if (!r) return null;
  if (!r.window) await act('open.url', { url: r.url }, { nobusy: true, quiet: true });
  const waar = soort === 'goedkeuren' ? 'Devices > Device Approvals' : 'Policies';
  toast(r.known || siteUid ? 'Datto RMM is geopend.' : `Datto RMM is geopend. Kom je niet vanzelf op de juiste pagina, klik dan op ${waar}. De app onthoudt de pagina daarna.`, 'g');
  return r;
}

export function Goedkeuren({ onKies }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  const laad = (fresh) => api('rmm.nieuw', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, devices: [] }));
  useEffect(() => { laad(false); }, []);
  useEffect(() => {   // venster dicht: wat net is goedgekeurd meteen tonen
    if (!open) return undefined;
    const t = setInterval(() => api('rmm.pagina.stand', {}, { quiet: true, achter: true }).then((r) => { if (!r.open) { setOpen(false); laad(true); } }).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [open]);
  const ga = async () => { const r = await dattoPagina('goedkeuren'); if (r?.window) setOpen(true); };
  return <>
    <Card title="Nieuwe apparaten goedkeuren" icon={BadgeCheck} right={<Btn v="p" icon={ExternalLink} onClick={ga}>Goedkeuren openen</Btn>}>
      <p style={{ margin: 0 }}>De pagina van Datto opent in een venster van de app. Vink de apparaten aan en klik op <b>Approve</b>. Controleer wel of de computer bij de goede klant staat.</p>
      <div className="hint" style={{ margin: '6px 0 0' }}>Datto laat goedkeuren alleen op zijn eigen pagina toe. Wachtende apparaten kan de app daarom niet zelf tonen.</div>
      {open && <Msg kind="info">Het venster van Datto staat open. Sluit het als je klaar bent; dan werkt de app de lijst bij.</Msg>}</Card>
    <Card title="Kort geleden toegevoegd" icon={MonitorCheck} right={<Vernieuw s onClick={() => laad(true)} />}>
      {!d ? <Loading text="Nieuwe apparaten ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : !d.devices.length ? <Leeg klein icon={MonitorCheck} titel="Geen nieuwe apparaten" uitleg="Er is in de laatste 14 dagen geen apparaat bij gekomen." />
        : <div className="tbl"><table className="vastkop"><thead><tr><th>Computer</th><th>Klant</th><th>Gebruiker</th><th>Besturingssysteem</th><th>Toegevoegd</th><th>Status</th></tr></thead><tbody>{d.devices.map((x) => <tr key={x.uid} className="tegelklik" onClick={() => onKies(x.name)}>
          <td><b>{x.name}</b></td><td>{x.site}</td><td>{x.user}</td><td>{x.os}</td><td>{x.at}</td><td>{x.online ? <Chip k="g">online</Chip> : <Chip k="mu">offline</Chip>}</td></tr>)}</tbody></table></div>}</Card></>;
}

// ---------------------------------------------------------------- beleid en dekking per klant
const LETOP = { noEdr: ['Zonder EDR', 'computers zonder Datto EDR'], noPolicy: ['Zonder patchbeleid', 'Windows-computers zonder beleid voor updates'], av: ['Antivirus kijken', 'antivirus uit of niet bijgewerkt'], patchError: ['Updates mislukt', 'volgens Datto'] };

export function KlantBeleid({ onApparaat }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [f, setF] = useState('');
  const [sel, setSel] = useState(() => { const s = doorgeven.rmmBeleid || null; doorgeven.rmmBeleid = null; return s; });
  const laad = (fresh) => lees('rmm.klanten', { fresh: !!fresh }, setD).catch((e) => setD({ error: e.message, sites: [] }));
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = useMemo(() => (d?.sites || []).filter((s) => (!f || s[f] > 0) && `${s.name} ${s.edr.join(' ')} ${s.patch.join(' ')}`.toLowerCase().includes(q.trim().toLowerCase())), [d, f, q]);
  if (sel) return <KlantDetail site={sel} terug={() => setSel(null)} onApparaat={onApparaat} />;
  if (!d) return <Loading text="Beleid per klant ophalen..." />;
  if (d.configured === false) return <Msg kind="info">Datto RMM is nog niet gekoppeld.</Msg>;
  const som = (k) => d.sites.reduce((n, s) => n + s[k], 0);
  const getal = (s, k, tot) => (k === 'noEdr' && !d.edr ? <span className="hint">?</span> : !s[tot] ? <span className="hint">-</span> : s[k] ? <Chip k="o">{s[k]} van {s[tot]}</Chip> : <Chip k="g">in orde</Chip>);
  const exporteer = () => csv(`datto-beleid-${vandaag()}.csv`, [['Klant', 'Apparaten', 'Computers en servers', 'Zonder EDR', 'Zonder patchbeleid', 'Antivirus aandacht', 'Updates mislukt', 'EDR-beleid', 'Patchbeleid'], ...rijen.map((s) => [s.name, s.n, s.pcs, d.edr ? s.noEdr : '?', s.noPolicy, s.av, s.patchError, s.edr.join('; '), s.patch.join('; ')])]);
  return <>
    {d.error && <Msg kind="warn">{d.error}</Msg>}
    <div className="qd-tegels mt-tegels">{Object.entries(LETOP).map(([k, [l, s]]) => <button key={k} type="button" className={`qd-tegel mt-tegel${f === k ? ' on' : ''}`} onClick={() => setF(f === k ? '' : k)} title="Klik om alleen deze klanten te tonen"><AlertTriangle size={18} /><span className="l">{l}</span><span className="n" style={som(k) ? { color: 'var(--or)' } : undefined}>{k === 'noEdr' && !d.edr ? '?' : som(k)}</span><span className="s">{s}</span></button>)}</div>
    <div className="headrow" style={{ gap: 8, flexWrap: 'wrap' }}><div style={{ flex: '1 1 260px' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek een klant of beleid..." /></div>
      <Btn s icon={ExternalLink} onClick={() => dattoPagina('beleid')} title="Alle policies in Datto zelf, ook monitoring, software en agentinstellingen">Alle policies in Datto</Btn>{d.owner && <Btn s icon={HardDrive} onClick={() => openModal((close) => <AlgemeneVariabelen close={close} />)}>Variabelen voor alle klanten</Btn>}<Btn s icon={Download} disabled={!rijen.length} onClick={exporteer}>CSV</Btn><Vernieuw s onClick={() => laad(true)} /></div>
    <div className="hint" style={{ margin: '4px 0 0' }}>Computers die al 90 dagen niet gezien zijn, tellen niet mee in de dekking.</div>
    {d.edrError && <Msg kind="info">{d.edrError}</Msg>}
    {!rijen.length ? <Leeg icon={SlidersHorizontal} titel="Geen klanten met deze keuze" /> : <div className="tbl" style={{ marginTop: 8 }}><table className="vastkop"><thead><tr><th>Klant</th><th>Apparaten</th><th>EDR</th><th>Patchbeleid</th><th>Antivirus</th><th>Beleid uit Datto EDR</th></tr></thead>
      <tbody>{rijen.map((s) => <tr key={s.uid} className="tegelklik" onClick={() => setSel(s)}><td><b>{s.name}</b></td><td>{s.n}<small className="hint"> · {s.online} online{s.old ? ` · ${s.old} lang weg` : ''}</small></td><td>{getal(s, 'noEdr', 'pcs')}</td><td>{getal(s, 'noPolicy', 'win')}</td><td>{getal(s, 'av', 'pcs')}</td><td>{s.edr.length ? s.edr.join(', ') : <span className="hint">geen gevonden</span>}</td></tr>)}</tbody></table></div>}
  </>;
}

const Namen = ({ l, onApparaat }) => <div className="ri-namen">{l.map((x) => <button key={x.uid} type="button" onClick={() => onApparaat(x.name)} title={`${x.info} · klik om te openen`}>{x.name}</button>)}</div>;

function KlantDetail({ site, terug, onApparaat }) {
  const [d, fout, opnieuw] = useLees('rmm.klant', { siteUid: site.uid }, site.uid);
  const kop = <div className="headrow" style={{ gap: 8, flexWrap: 'wrap' }}><div style={{ display: 'flex', gap: 10, alignItems: 'center' }}><Btn s icon={ArrowLeft} onClick={terug}>Alle klanten</Btn><h3 style={{ margin: 0 }}>{site.name}</h3></div>
    <div className="btns" style={{ margin: 0 }}><Btn s icon={ExternalLink} onClick={() => dattoPagina('beleid', site.uid)}>Policies toewijzen of wijzigen in Datto</Btn><Vernieuw s onClick={opnieuw} /></div></div>;
  if (!d) return <>{kop}<Wacht fout={fout} opnieuw={opnieuw} tekst="Beleid en instellingen ophalen uit Datto..." /></>;
  const variabele = async (v) => {
    const r = await openModal((close) => <Variabele v={v} close={close} />);
    if (r && await act('rmm.variabele', { siteUid: site.uid, id: v?.id, ...r }, { msg: 'Opslaan in Datto RMM...' })) { toast('Variabele opgeslagen.', 'g'); opnieuw(); }
  };
  const weg = async (v) => { if (await ask(`Variabele ${v.name} bij ${site.name} weghalen?\n\nComponenten die deze waarde gebruiken, werken dan niet meer bij deze klant.`, 'Weghalen', true) && await act('rmm.variabele', { siteUid: site.uid, id: v.id, weg: true })) { toast('Variabele weggehaald.', 'g'); opnieuw(); } };
  const instellingen = async () => {
    const r = await openModal((close) => <KlantInstellingen e={d.edit} naam={site.name} close={close} />);
    if (r && await act('rmm.klant.zet', { siteUid: site.uid, ...r }, { msg: 'Opslaan in Datto RMM...' })) { toast('Instellingen opgeslagen in Datto RMM.', 'g'); opnieuw(); }
  };
  const punten = [
    d.edrLinked && d.noEdr.length && [`${d.noEdr.length} van ${d.pcs} computers hebben geen Datto EDR`, 'Datto zet EDR er vanzelf op als het beleid voor deze klant aanstaat en de computer online is.', d.noEdr],
    d.noPolicy.length && [`${d.noPolicy.length} van ${d.win} Windows-computers hebben geen patchbeleid`, 'Updates gaan dan alleen via Windows of Intune.', d.noPolicy],
    d.av.length && [`Bij ${d.av.length} computer(s) staat antivirus uit of is hij niet bijgewerkt`, '', d.av],
    d.patchError.length && [`Bij ${d.patchError.length} computer(s) zijn updates mislukt`, '', d.patchError]].filter(Boolean);
  return <>{kop}
    <div className="hint">{d.devices} apparaten · {d.online} online · {d.servers} server(s){d.old ? ` · ${d.old} al 90 dagen of langer niet gezien (telt niet mee in de dekking)` : ''} · stand van {d.at}</div>
    {d.error && <Msg kind="warn">{d.error}</Msg>}
    <div className="ri-twee">
      <Card title="Dekking" icon={ShieldCheck}>{punten.length ? punten.map(([t, u, l]) => <div key={t} className="ri-punt"><b><AlertTriangle size={14} /> {t}</b>{u && <p>{u}</p>}<Namen l={l} onApparaat={onApparaat} /></div>) : <div><Chip k="g">Alles in orde</Chip> Elke computer heeft {d.edrLinked ? 'EDR, ' : ''}werkende antivirus en patchbeleid.</div>}</Card>
      <Card title="Beleid uit Datto EDR" icon={ShieldCheck}>{d.edr.length ? d.edr.map((p) => <EdrBeleid key={p.id} p={p} onAnders={d.mayEdit ? opnieuw : null} />) : <div className="hint" style={{ margin: 0 }}>{d.edrError || 'In Datto EDR is voor deze klant geen beleid gevonden.'}</div>}</Card>
      <Card title="Patchbeleid" icon={ListChecks} right={<Btn s icon={ExternalLink} onClick={() => dattoPagina('beleid', site.uid)}>Toewijzen in Datto</Btn>}>{d.patch.length ? d.patch.map((p) => <Patchbeleid key={p.uid} p={p} />) : <div className="hint" style={{ margin: 0 }}>Geen patchbeleid gevonden bij de computers van deze klant.</div>}
        {d.patchRead[0] < d.patchRead[1] && <div className="hint">Gelezen bij {d.patchRead[0]} van {d.patchRead[1]} computers. Klik op Vernieuwen om verder te lezen.</div>}</Card>
      <Card title="Instellingen in Datto" icon={SlidersHorizontal} right={d.mayEdit && <Btn s icon={Pencil} onClick={instellingen}>Wijzigen</Btn>}><Rijen r={d.settings} />{d.mail.length > 0 && <><Kop>Krijgt e-mail van Datto</Kop>{d.mail.map((m, i) => <div key={i} className="mk-rij"><span>{m.name || m.email}{m.name && m.email ? ` · ${m.email}` : ''}</span><b>{m.gets.join(', ') || 'niets'}</b></div>)}</>}</Card>
      <Card title="Variabelen van deze klant" icon={HardDrive} right={d.mayEdit && <Btn s icon={Plus} onClick={() => variabele(null)}>Toevoegen</Btn>}>
        {d.vars.length ? d.vars.map((v) => <VarRij key={v.id} v={v} mag={d.mayEdit} anders={variabele} weg={weg} />) : <div className="hint" style={{ margin: 0 }}>Geen variabelen. Componenten gebruiken deze waarden, bijvoorbeeld een licentiecode.</div>}</Card>
      {d.filters.length > 0 && <Card title="Filters van deze klant" icon={SlidersHorizontal}>{d.filters.map((x) => <div key={x.name} className="mk-rij"><span>{x.name}</span><b>{x.text}</b></div>)}</Card>}
    </div>
    <Msg kind="info">Policies van Datto RMM (updates, monitoring, software en agentinstellingen) laat Datto alleen op zijn eigen pagina toewijzen en wijzigen. De knop opent die pagina direct bij deze klant. <button type="button" className="linkknop" onClick={() => dattoPagina('beleid', site.uid)}>Policies openen</button></Msg></>;
}

const VarRij = ({ v, mag, anders, weg }) => <div className="mk-rij ri-var"><span>{v.name}</span><b>{v.masked ? <><EyeOff size={13} /> afgeschermd</> : v.value}</b>
  {mag && <><Btn s icon={Pencil} title="Wijzigen" onClick={() => anders(v)} /><Btn s icon={Trash2} title="Weghalen" onClick={() => weg(v)} /></>}</div>;

function KlantInstellingen({ e, naam, close }) {
  const [s, setS] = useState({ description: e.description, notes: e.notes, onDemand: e.onDemand, splashtop: e.splashtop });
  const [met, setMet] = useState(!!e.proxy.host);
  const [p, setP] = useState({ ...e.proxy, password: '' });
  const zet = (k) => (w) => setS((x) => ({ ...x, [k]: w }));
  const proxyAnders = met && (p.password || ['host', 'port', 'type', 'username'].some((k) => String(p[k]) !== String(e.proxy[k])));
  const anders = Object.keys(s).filter((k) => s[k] !== e[k]);
  const proxy = !met && e.proxy.host ? { weg: true } : proxyAnders ? p : null;
  const klopt = !proxyAnders || (p.host.trim() && p.port >= 1 && p.port <= 65535);
  return <><h3>Instellingen van {naam}</h3>
    <label className="f">Omschrijving</label><input value={s.description} onChange={(x) => zet('description')(x.target.value)} />
    <label className="f">Notitie</label><textarea rows={3} value={s.notes} onChange={(x) => zet('notes')(x.target.value)} />
    <Check checked={s.splashtop} onChange={zet('splashtop')}>Splashtop vanzelf installeren</Check>
    <div className="hint">Splashtop is nodig om mee te kijken op een computer.</div>
    <Check checked={s.onDemand} onChange={zet('onDemand')}>Alleen op aanvraag (OnDemand)</Check>
    {s.onDemand && !e.onDemand && <Msg kind="warn">Bij OnDemand bewaakt Datto de computers van deze klant niet doorlopend. Gebruik dit niet voor een klant met een contract.</Msg>}
    <Check checked={met} onChange={setMet}>Computers van deze klant gaan via een proxy naar internet</Check>
    {met && <><div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr', gap: 8 }}>
      <div><label className="f">Server</label><input value={p.host} onChange={(x) => setP({ ...p, host: x.target.value })} /></div>
      <div><label className="f">Poort</label><input type="number" value={p.port} onChange={(x) => setP({ ...p, port: x.target.value })} /></div>
      <div><label className="f">Soort</label><select value={p.type} onChange={(x) => setP({ ...p, type: x.target.value })}><option value="http">HTTP</option><option value="socks4">SOCKS4</option><option value="socks5">SOCKS5</option></select></div></div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}><div><label className="f">Gebruikersnaam (als dat nodig is)</label><input value={p.username} autoComplete="off" onChange={(x) => setP({ ...p, username: x.target.value })} /></div>
        <div><label className="f">Wachtwoord</label><input type="password" autoComplete="new-password" value={p.password} onChange={(x) => setP({ ...p, password: x.target.value })} /></div></div>
      <div className="hint">Met een verkeerde proxy raken de computers hun verbinding met Datto kwijt. Wijzig je iets aan de proxy, vul dan ook het wachtwoord opnieuw in.</div></>}
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
      <button type="button" className="btn p" disabled={!klopt || !(anders.length || proxy)} onClick={() => close({ ...Object.fromEntries(anders.map((k) => [k, s[k]])), ...(proxy ? { proxy } : {}) })}>Opslaan</button></div></>;
}

// variabelen voor alle klanten (account); alleen de directie
function AlgemeneVariabelen({ close }) {
  const [d, fout, opnieuw] = useLees('rmm.variabelen', {}, 'alle');
  const [nu, setNu] = useState(null);   // {v} = bewerken of toevoegen
  const [weg, setWeg] = useState(null);
  const klaar = async (body, tekst) => { if (await act('rmm.variabele', { account: true, ...body }, { msg: 'Opslaan in Datto RMM...' })) { toast(tekst, 'g'); opnieuw(); } setNu(null); setWeg(null); };
  if (nu) return <Variabele v={nu.v} close={(r) => (r ? klaar({ id: nu.v?.id, ...r }, 'Variabele opgeslagen.') : setNu(null))} />;
  if (weg) return <><h3>Variabele {weg.name} weghalen?</h3><p>Componenten die deze waarde gebruiken, werken dan bij geen enkele klant meer.</p>
    <div className="foot"><button type="button" className="btn" onClick={() => setWeg(null)}>Annuleren</button><button type="button" className="btn d" data-bevestig onClick={() => klaar({ id: weg.id, weg: true }, 'Variabele weggehaald.')}>Weghalen</button></div></>;
  return <><h3>Variabelen voor alle klanten</h3><div className="hint">Componenten kunnen deze waarden bij elke klant gebruiken.</div>
    {!d ? <Wacht fout={fout} opnieuw={opnieuw} tekst="Variabelen ophalen..." /> : d.vars.length ? d.vars.map((v) => <VarRij key={v.id} v={v} mag anders={(x) => setNu({ v: x })} weg={setWeg} />) : <div className="hint">Er zijn nog geen algemene variabelen.</div>}
    <div className="foot"><button type="button" className="btn" onClick={() => close()}>Sluiten</button><button type="button" className="btn p" onClick={() => setNu({ v: null })}>Toevoegen</button></div></>;
}

function Variabele({ v, close }) {
  const [n, setN] = useState(v?.name || '');
  const [w, setW] = useState(v && !v.masked ? v.value : '');
  const [m, setM] = useState(!!v?.masked);
  return <><h3>{v ? 'Variabele wijzigen' : 'Variabele toevoegen'}</h3>
    <label className="f">Naam</label><input autoFocus={!v} value={n} onChange={(e) => setN(e.target.value.replace(/[^A-Za-z0-9_]/g, ''))} placeholder="Bijv. LicentieCode" />
    <label className="f">Waarde</label><input autoFocus={!!v} type={m ? 'password' : 'text'} autoComplete="off" value={w} onChange={(e) => setW(e.target.value)} placeholder={v?.masked ? 'Vul de nieuwe waarde in' : ''} />
    {!v && <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 10 }}><input type="checkbox" style={{ width: 'auto' }} checked={m} onChange={(e) => setM(e.target.checked)} /> Afgeschermd: de waarde is daarna nergens meer te lezen</label>}
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" disabled={!n || !w} onClick={() => close({ name: n, value: w, masked: m })}>Opslaan</button></div></>;
}
