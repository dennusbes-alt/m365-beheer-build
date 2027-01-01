// Datto RMM-jobs: een of meer componenten uitvoeren op een of meer gekozen computers (bijv. de vaste set van een klant bij een
// nieuwe computer), en computers hernoemen (component 'Computer hernoemen', zonder herstart). Vanuit een ticket en vanuit
// Servicedesk > Apparaten (meerdere apparaten tegelijk, per klant).
import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Copy, Eye, EyeOff, HardDrive, KeyRound, Loader2, Pencil, Play, RefreshCw, Search, UserPlus, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, askType, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading } from './ui.jsx';
import { ApparaatKiezer } from './Apparaatkiezer.jsx';

// De stand van Datto-jobs volgen: {uid: stand}. Alleen wat nog loopt, in blokken van 60 (meer neemt de server niet per keer aan).
export function useJobs(jobs, elke = 8000) {
  const [st, setSt] = useState({});
  useEffect(() => {
    let t = null; let weg = false;
    const klaar = new Set();
    const vraag = async () => {
      let pauze = elke;
      const open = jobs.filter((j) => !klaar.has(j.uid));
      for (let i = 0; i < open.length && !weg; i += 60) {
        try {
          const r = await api('omg.job', { jobs: open.slice(i, i + 60).map((j) => ({ uid: j.uid, device: j.device })) }, { quiet: true });   // eslint-disable-line no-await-in-loop
          r.jobs.forEach((x) => { if (x.done) klaar.add(x.uid); });
          if (!weg) setSt((oud) => ({ ...oud, ...Object.fromEntries(r.jobs.map((x) => [x.uid, x])) }));
        } catch { pauze = 15000; }
      }
      if (!weg && jobs.some((j) => !klaar.has(j.uid))) t = setTimeout(vraag, pauze);
    };
    if (jobs.length) vraag();
    return () => { weg = true; clearTimeout(t); };
  }, [jobs]); // eslint-disable-line react-hooks/exhaustive-deps
  return st;
}

// Stand van een job in beeld: kleur van de chip, tekst en icoon. Onbekend (Datto gaf geen uitslag) is nooit 'gelukt'.
export function jobStand(s) {
  if (!s || !s.done) return { k: 'mu', tekst: !s ? 'gestart' : s.status || 'bezig', icoon: <Loader2 size={15} className="draai" /> };
  if (s.ok === false && !s.unknown) return { k: 'r', tekst: 'mislukt', icoon: <XCircle size={15} color="#c0392b" /> };
  if (s.unknown || s.ok !== true) return { k: 'o', tekst: 'onbekend, kijk in Datto RMM', icoon: <AlertTriangle size={15} color="#a86400" /> };
  return { k: 'g', tekst: 'gelukt', icoon: <CheckCircle2 size={15} color="#1b8a55" /> };
}

// Bestaat het Datto-component wel? '' = ja of (nog) niet na te gaan, anders de uitleg die vooraf in het venster staat
function useComponentMist(patroon, naam, script) {
  const [mist, setMist] = useState('');
  useEffect(() => {
    api('rmm.componenten.lijst', {}, { quiet: true }).then((r) => {
      if (!(r.components || []).some((c) => patroon.test(c.name))) setMist(`Het Datto-component '${naam}' bestaat nog niet, daarom werkt dit nu niet. Maak het eenmalig aan in Datto RMM (Automation > Components) met het script ${script}.`);
    }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return mist;
}

const isWindows = (d) => !d.os || /windows/i.test(d.os);
const MAX_PC = 100; const MAX_COMP = 10; const MAX_JOBS = 200;   // per keer, zelfde grenzen als de server
const naStart = (r, setJobs) => {
  if (r.errors.length) toast(`Niet gestart: ${r.errors.slice(0, 5).join('; ')}${r.errors.length > 5 ? ` en nog ${r.errors.length - 5}` : ''}`, 'e');
  if (r.jobs.length) setJobs(r.jobs);   // niets gestart: het venster blijft staan om het opnieuw te proberen
};

export function JobStatus({ jobs }) {
  const st = useJobs(jobs);
  return (
    <div style={{ display: 'grid', gap: 6, marginTop: 8, maxHeight: 360, overflow: 'auto' }}>
      {jobs.map((j) => {
        const s = st[j.uid];
        const { k, tekst, icoon } = jobStand(s);
        return (
          <div key={j.uid} className="card" style={{ padding: 8 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{icoon}<b>{j.component || j.name}</b>
              <Chip k={k}>{tekst}</Chip></div>
            {s?.output && <details style={{ marginTop: 4 }}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Uitvoer</summary>
              <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11.5, maxHeight: 180, overflow: 'auto', margin: '4px 0 0' }}>{s.output}</pre></details>}
          </div>);
      })}
      <div className="hint" style={{ margin: 0 }}>Je kunt dit venster sluiten; de jobs lopen door in Datto (offline computers zodra ze online komen). Bij een ticket zet de app de uitkomst als notitie op het ticket zodra de job klaar is (zolang de app openstaat, tot 4 uur).</div>
    </div>);
}

// ---------------------------------------------------------------- component(en) uitvoeren
// t (ticket, optioneel): {id, number, companyId, company}; apparaten: vooraf gekozen [{uid, name, site}]; preset: componentnamen van de klant
export const componentUitvoeren = (t = null, apparaten = [], preset = [], label = '') =>
  openModal((close) => <ComponentUitvoeren t={t} vooraf={apparaten} preset={preset} label={label} close={close} />, { xl: true });

function ComponentUitvoeren({ t, vooraf, preset, label, close }) {
  const [comps, setComps] = useState(null);
  const [kies, setKies] = useState([]);
  const [cq, setCq] = useState('');
  const [devs, setDevs] = useState(vooraf);
  const [var_, setVar] = useState({});
  const [jobs, setJobs] = useState(null);
  useEffect(() => {
    api('rmm.componenten.lijst', {}, { quiet: true }).then((r) => {
      setComps(r.components);
      const p = r.components.filter((c) => preset.includes(c.name));
      if (p.length) setKies(p);
    }).catch((e) => { toast(e.message, 'e'); setComps([]); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const variabelen = [...new Set(kies.flatMap((c) => c.variables || []))];
  const teVeel = devs.length > MAX_PC ? `Kies hooguit ${MAX_PC} computers per keer (nu ${devs.length}).` : kies.length > MAX_COMP ? `Kies hooguit ${MAX_COMP} componenten per keer (nu ${kies.length}).`
    : devs.length * kies.length > MAX_JOBS ? `Dit zijn ${devs.length * kies.length} jobs (computers x componenten); hooguit ${MAX_JOBS} per keer.` : '';
  const gevonden = (comps || []).filter((c) => cq && `${c.name} ${c.description}`.toLowerCase().includes(cq.toLowerCase()) && !kies.some((k) => k.uid === c.uid)).slice(0, 10);
  const start = async () => {
    const r = await act('rmm.job.start', { devices: devs.map((d) => ({ uid: d.uid, name: d.name })), components: kies.map((c) => ({ uid: c.uid, name: c.name })), variables: var_,
      ticketId: t?.id, ticketNumber: t?.number }, { msg: 'Datto-jobs starten...' });
    if (r) naStart(r, setJobs);
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Play size={18} />{label || 'Datto-component uitvoeren'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t ? `Ticket ${t.number} · ${t.company}. ` : ''}Kies de computer(s) en de component(en). Per computer draaien ze na elkaar.</div>
      {jobs ? <><JobStatus jobs={jobs} /><div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div></> : <>
        <label className="f">1. Computers ({devs.length} gekozen)</label>
        <ApparaatKiezer meer companyId={t?.companyId ?? null} company={t?.company} value={devs} onChange={setDevs} hoogte="34vh" />
        <label className="f" style={{ marginTop: 12 }}>2. Component(en)</label>
        {preset.length > 0 && <div className="hint" style={{ marginTop: 0 }}>Vaste set voor deze klant: {preset.join(', ')} (staan al aangevinkt).</div>}
        {kies.map((c) => <div key={c.uid} className="btns" style={{ margin: '2px 0' }}><Chip k="g">{c.name}</Chip><button className="linkknop" onClick={() => setKies(kies.filter((k) => k.uid !== c.uid))}>weghalen</button></div>)}
        {comps === null ? <Loading text="Componenten ophalen uit Datto..." /> : <>
          <div className="ts-zoek"><Search size={14} /><input value={cq} onChange={(e) => setCq(e.target.value)} placeholder="Component zoeken (bijv. Office, printer, Coligo)..." /></div>
          {gevonden.length > 0 && <div style={{ display: 'grid', gap: 4, marginTop: 4 }}>{gevonden.map((c) => (
            <button key={c.uid} type="button" className="ts-proj" onClick={() => { setKies([...kies, c]); setCq(''); }}><b>{c.name}</b>{c.description ? ` · ${c.description}` : ''}</button>))}</div>}
        </>}
        {variabelen.length > 0 && <>
          <label className="f" style={{ marginTop: 12 }}>3. Variabelen</label>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2px 12px' }}>{variabelen.map((n) => (
            <div key={n}><label className="f">{n}</label><input value={var_[n] || ''} onChange={(e) => setVar({ ...var_, [n]: e.target.value })} style={{ width: '100%' }} placeholder="leeg = standaardwaarde van het component" /></div>))}</div>
        </>}
        {devs.some((d) => d.online === false) && <Msg kind="warn">Niet alle gekozen computers zijn online. Datto voert de jobs uit zodra ze online komen.</Msg>}
        {teVeel && <Msg kind="warn">{teVeel}</Msg>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!devs.length || !kies.length || !!teVeel} onClick={start}><Play size={14} /> Uitvoeren op {devs.length} computer(s)</button></div>
      </>}
    </>);
}

// ---------------------------------------------------------------- hernoemen (een of meer computers)
export const hernoemen = (apparaten, t = null) => openModal((close) => <Hernoemen apparaten={apparaten} t={t} close={close} />, { wide: true });

function Hernoemen({ apparaten: alle, t, close }) {
  const apparaten = alle.filter(isWindows);
  const overig = alle.filter((d) => !isWindows(d));
  const mist = useComponentMist(/computer\s*hernoem|rename\s*computer/i, 'Computer hernoemen', 'Computer-hernoemen.ps1');
  const [namen, setNamen] = useState(() => Object.fromEntries(apparaten.map((d) => [d.uid, ''])));
  const [dom, setDom] = useState({ open: false, user: '', pw: '' });
  const [jobs, setJobs] = useState(null);
  const geldig = (n) => !n || (/^[A-Za-z0-9-]{1,15}$/.test(n) && !/^[0-9]+$/.test(n) && !n.startsWith('-'));
  const ingevuld = apparaten.filter((d) => (namen[d.uid] || '').trim());
  const fout = apparaten.some((d) => !geldig((namen[d.uid] || '').trim()));
  const start = async () => {
    const r = await act('rmm.hernoemen', { items: ingevuld.map((d) => ({ uid: d.uid, name: d.name, newName: namen[d.uid].trim() })), ticketId: t?.id,
      domainUser: dom.user.trim() || undefined, domainPassword: dom.pw || undefined }, { msg: 'Hernoemen starten in Datto...' });
    if (r) naStart(r, setJobs);
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />{apparaten.length === 1 ? 'Computer hernoemen' : `${apparaten.length} computers hernoemen`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Via het Datto-component <b>Computer hernoemen</b>. De computer wordt <b>niet</b> herstart: de nieuwe naam werkt na de volgende herstart, die de gebruiker zelf doet.</div>
      {mist && <Msg kind="warn">{mist}</Msg>}
      {overig.length > 0 && <Msg kind="info">Niet voor {overig.map((d) => d.name).join(', ')}: dit werkt alleen op Windows.</Msg>}
      {jobs ? <><JobStatus jobs={jobs} /><div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div></> : <>
        <table style={{ width: '100%' }}><thead><tr><th>Klant</th><th>Huidige naam</th><th>Nieuwe naam (max. 15 tekens)</th></tr></thead>
          <tbody>{[...apparaten].sort((a, b) => `${a.site}${a.name}`.localeCompare(`${b.site}${b.name}`, 'nl')).map((d) => {
            const n = (namen[d.uid] || '').trim();
            return (
              <tr key={d.uid}><td>{d.site}</td><td><b>{d.name}</b>{d.online === false && <Chip k="mu">offline</Chip>}</td>
                <td><input value={namen[d.uid] || ''} maxLength={15} onChange={(e) => setNamen({ ...namen, [d.uid]: e.target.value.toUpperCase() })} style={{ width: 190, borderColor: geldig(n) ? undefined : '#c0392b' }} placeholder="bijv. KANTOOR-PC01" /></td></tr>);
          })}</tbody></table>
        {fout && <Msg kind="warn">Een computernaam mag maximaal 15 tekens hebben: letters, cijfers en een streepje (niet alleen cijfers).</Msg>}
        <button className="linkknop" style={{ marginTop: 8 }} onClick={() => setDom({ ...dom, open: !dom.open })}>{dom.open ? 'Domeinaccount verbergen' : 'Computer in een domein en lukt het niet? Met een domeinaccount'}</button>
        {dom.open && <div className="row" style={{ gap: 10 }}>
          <div><label className="f">Domeinaccount</label><input value={dom.user} onChange={(e) => setDom({ ...dom, user: e.target.value })} placeholder="DOMEIN\beheerder" /></div>
          <div><label className="f">Wachtwoord</label><input type="password" value={dom.pw} onChange={(e) => setDom({ ...dom, pw: e.target.value })} autoComplete="off" /></div></div>}
        {dom.open && dom.user.trim() && !dom.pw && <Msg kind="warn">Vul ook het wachtwoord van het domeinaccount in.</Msg>}
        {ingevuld.length > MAX_PC && <Msg kind="warn">Hernoem hooguit {MAX_PC} computers per keer (nu {ingevuld.length}).</Msg>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!ingevuld.length || fout || !!mist || ingevuld.length > MAX_PC || (!!dom.user.trim() && !dom.pw)} onClick={start}><Pencil size={14} /> {ingevuld.length} computer(s) hernoemen</button></div>
      </>}
    </>);
}

// ---------------------------------------------------------------- lokaal beheeraccount 'justdata': wachtwoord resetten of aanmaken
// Component 'Lokaal account justdata' (server/datto/Lokaal-account-justdata.ps1). Eerst resetten; meldt de job dat het account
// niet bestaat (missing), dan vraagt het venster of het moet worden aangemaakt (zelfde wachtwoord).
export const justdataAccount = (apparaten, t = null) => openModal((close) => <JustdataAccount apparaten={apparaten} t={t} close={close} />, { wide: apparaten.length > 1 });

const TEKENS = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!#%+=?@';
function maakWachtwoord(n = 16) {
  const r = new Uint32Array(n);
  crypto.getRandomValues(r);
  let w = Array.from(r, (x) => TEKENS[x % TEKENS.length]).join('');
  if (!/[A-Z]/.test(w) || !/[a-z]/.test(w) || !/[0-9]/.test(w) || !/[^A-Za-z0-9]/.test(w)) w = maakWachtwoord(n);   // altijd complex
  return w;
}

function JustdataAccount({ apparaten, t, close }) {
  const [pw, setPw] = useState(() => maakWachtwoord());
  const [zie, setZie] = useState(true);
  const [jobs, setJobs] = useState([]);   // [{uid, device, deviceName, create}]
  const st = useJobs(jobs, 6000);
  const [bezig, setBezig] = useState(false);
  const mist = useComponentMist(/lokaal\s*account\s*justdata|justdata\s*(wachtwoord|account|beheeraccount)/i, 'Lokaal account justdata', 'Lokaal-account-justdata.ps1');
  const windows = apparaten.filter(isWindows);
  const overig = apparaten.filter((d) => !isWindows(d));
  const sterk = pw.length >= 12 && /[A-Z]/.test(pw) && /[a-z]/.test(pw) && /[0-9]/.test(pw);
  const start = async (lijst, create) => {
    setBezig(true);
    const r = await act('rmm.justdata', { items: lijst.map((d) => ({ uid: d.uid, name: d.name })), password: pw, create, ticketId: t?.id },
      { msg: create ? 'Account justdata laten aanmaken via Datto...' : 'Wachtwoord justdata resetten via Datto...' });
    setBezig(false);
    if (!r) return;
    if (r.errors.length) toast(`Niet gestart: ${r.errors.join('; ')}`, 'e');
    const nieuw = r.jobs.map((j) => ({ ...j, create }));
    setJobs((oud) => [...oud.filter((o) => !nieuw.some((n) => n.device === o.device)), ...nieuw]);
  };
  const kopieer = () => navigator.clipboard?.writeText(pw).then(() => toast('Wachtwoord gekopieerd.', 'g'), () => toast('Kopiëren lukte niet.', 'e'));
  const ontbreekt = jobs.filter((j) => !j.create && st[j.uid]?.missing);
  const naam = (j) => j.deviceName || apparaten.find((d) => d.uid === j.device)?.name || '';
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />Wachtwoord account justdata resetten{apparaten.length > 1 ? ` (${apparaten.length} computers)` : `: ${apparaten[0]?.name}`}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Het lokale beheeraccount <b>justdata</b> krijgt dit wachtwoord, wordt aangezet en ontgrendeld, het wachtwoord verloopt niet meer en het account is lid van Administrators. Via het Datto-component <b>Lokaal account justdata</b>; offline computers voeren het uit zodra ze online komen.</div>
      {!jobs.length ? <>
        <label className="f">Nieuw wachtwoord</label>
        <div className="btns" style={{ margin: 0, flexWrap: 'nowrap' }}>
          <input type={zie ? 'text' : 'password'} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="off" spellCheck={false} style={{ flex: 1, fontFamily: 'Consolas, monospace' }} />
          <Btn s icon={zie ? EyeOff : Eye} onClick={() => setZie(!zie)} title={zie ? 'Verbergen' : 'Tonen'} />
          <Btn s icon={Copy} onClick={kopieer}>Kopiëren</Btn>
          <Btn s icon={RefreshCw} onClick={() => setPw(maakWachtwoord())}>Nieuw</Btn></div>
        {!sterk && <Msg kind="warn">Minimaal 12 tekens met hoofdletter, kleine letter en cijfer (anders weigert Windows het vaak).</Msg>}
        <div className="hint">Bewaar het wachtwoord waar jullie het beheeraccount vastleggen (bijv. IT Glue). De app slaat het nergens op; het gaat alleen als variabele naar de Datto-job.</div>
        {overig.length > 0 && <Msg kind="info">Niet voor {overig.map((d) => d.name).join(', ')}: dit werkt alleen op Windows.</Msg>}
        {mist && <Msg kind="warn">{mist}</Msg>}
        {windows.length > MAX_PC && <Msg kind="warn">Kies hooguit {MAX_PC} computers per keer (nu {windows.length}).</Msg>}
        <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
          <button className="btn p" disabled={!windows.length || !sterk || bezig || !!mist || windows.length > MAX_PC} onClick={() => start(windows, false)}><KeyRound size={14} /> {windows.length === 1 ? 'Wachtwoord resetten' : `Resetten op ${windows.length} computers`}</button></div>
      </> : <>
        <div style={{ display: 'grid', gap: 6, marginTop: 8, maxHeight: 360, overflow: 'auto' }}>
          {jobs.map((j) => {
            const s = st[j.uid];
            const klaar = s?.done;
            const mis = s?.missing && !j.create;
            const js = jobStand(s);
            const icoon = mis ? <UserPlus size={15} color="#a86400" /> : js.icoon;
            const tekst = mis ? 'account bestaat niet' : js.k === 'g' ? (j.create ? 'aangemaakt' : 'wachtwoord ingesteld') : js.tekst;
            return (
              <div key={j.uid} className="card" style={{ padding: 8 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{icoon}<b>{naam(j)}</b><span className="hint" style={{ margin: 0 }}>{j.create ? 'account aanmaken' : 'wachtwoord resetten'}</span>
                  <Chip k={mis ? 'o' : js.k}>{tekst}</Chip></div>
                {klaar && s.output && <details style={{ marginTop: 4 }} open={s.ok === false}><summary className="hint" style={{ cursor: 'pointer', margin: 0 }}>Uitvoer</summary>
                  <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11.5, maxHeight: 160, overflow: 'auto', margin: '4px 0 0' }}>{s.output.replace(/^KLAAR\s*$/m, '').trim()}</pre></details>}
              </div>);
          })}
        </div>
        {ontbreekt.length > 0 && <Msg kind="warn">
          <b>Het account justdata bestaat nog niet</b> op {ontbreekt.map(naam).join(', ')}. Aanmaken als lokaal beheerder (lid van Administrators) met hetzelfde wachtwoord?
          <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={UserPlus} disabled={bezig} onClick={() => start(ontbreekt.map((j) => ({ uid: j.device, name: naam(j) })), true)}>Account justdata aanmaken{ontbreekt.length > 1 ? ` (${ontbreekt.length})` : ''}</Btn></div>
        </Msg>}
        <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}><span className="hint" style={{ margin: 0 }}>Wachtwoord:</span><code style={{ fontSize: 13 }}>{zie ? pw : '••••••••••••'}</code>
          <Btn s icon={zie ? EyeOff : Eye} onClick={() => setZie(!zie)} /><Btn s icon={Copy} onClick={kopieer}>Kopiëren</Btn></div>
        <div className="hint" style={{ margin: '6px 0 0' }}>Je kunt dit venster sluiten; de jobs lopen door in Datto. Bij een ticket zet de app de uitkomst als notitie op het ticket zodra de job klaar is (zonder wachtwoord; zolang de app openstaat, tot 4 uur).</div>
        <div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div>
      </>}
    </>);
}

// ---------------------------------------------------------------- verplaatsen naar een andere klant (site) en uit RMM halen
export const verplaatsen = (apparaten) => openModal((close) => <Verplaatsen apparaten={apparaten} close={close} />);

function Verplaatsen({ apparaten, close }) {
  const [sites, setSites] = useState(null);
  const [q, setQ] = useState('');
  const [fout, setFout] = useState('');
  const [naar, setNaar] = useState(null);   // gekozen klant: eerst bevestigen (een venster tegelijk, dus in hetzelfde venster)
  const laad = () => { setFout(''); setSites(null); api('rmm.sites', {}, { quiet: true }).then((r) => setSites(r.sites)).catch((e) => { setFout(e.message); setSites([]); }); };
  useEffect(laad, []);
  const passend = (sites || []).filter((x) => !q || x.name.toLowerCase().includes(q.toLowerCase()));
  const zicht = passend.slice(0, 60);
  const kies = async (st) => {
    const r = await act('rmm.verplaatsen', { uids: apparaten.map((d) => d.uid), siteUid: st.uid }, { msg: 'Verplaatsen in Datto RMM...' });
    if (r) { toast(`${r.ok} apparaat/apparaten naar ${st.name} verplaatst.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); close(true); }
  };
  const n = apparaten.length;
  if (naar) return (
    <>
      <h3>Verplaatsen naar {naar.name}?</h3>
      <p>{n === 1 ? <b>{apparaten[0].name}</b> : <><b>{n} apparaten</b>: {apparaten.slice(0, 15).map((d) => d.name).join(', ')}{n > 15 ? ` en nog ${n - 15}` : ''}</>} {n === 1 ? 'gaat' : 'gaan'} in Datto RMM naar <b>{naar.name}</b>. Daarna gelden het beleid en de instellingen van die klant.</p>
      <div className="foot"><button type="button" className="btn" onClick={() => setNaar(null)}>Terug</button><button type="button" className="btn p" onClick={() => kies(naar)}>Verplaatsen</button></div>
    </>);
  return (
    <>
      <h3>{n} apparaat/apparaten naar een andere klant</h3>
      <div className="hint" style={{ marginTop: 0 }}>{apparaten.map((d) => d.name).join(', ')}</div>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek de klant (site) in Datto RMM..." /></div>
      {fout && <Msg kind="err">De klanten (sites) zijn niet opgehaald: {fout} <button type="button" className="linkknop" onClick={laad}>Opnieuw proberen</button></Msg>}
      {passend.length > zicht.length && <div className="hint">{zicht.length} van {passend.length} klanten in beeld. Typ een deel van de naam om de rest te vinden.</div>}
      {sites && !fout && !passend.length && <div className="hint">Geen klant gevonden.</div>}
      {!sites ? <Loading text="Sites ophalen..." /> : <div className="list" style={{ maxHeight: 320, marginTop: 6 }}>{zicht.map((x) => (
        <div key={x.uid} className="li" onClick={() => setNaar(x)}><span className="m"><b>{x.name}</b>{x.devices != null && <small>{x.devices} apparaten</small>}</span></div>))}</div>}
      <div className="foot"><button className="btn" onClick={() => close(false)}>Annuleren</button></div>
    </>);
}

// Definitief verwijderen: Datto heeft er geen API voor. De Datto-pagina opent in een venster van de app; de app kijkt zelf of het gelukt is.
function WegVenster({ apparaten, close }) {
  const [weg, setWeg] = useState([]);
  const [open, setOpen] = useState(false);
  const wegR = useRef([]);
  const kijk = async () => {
    const rest = apparaten.filter((d) => !wegR.current.includes(d.uid)).map((d) => d.uid);
    if (!rest.length) return;
    const r = await api('rmm.weg.stand', { uids: rest }, { quiet: true, nobusy: true }).catch(() => null);
    if (r?.gone.length) { wegR.current = [...wegR.current, ...r.gone]; setWeg(wegR.current); }
  };
  useEffect(() => { if (!open) return undefined; const t = setInterval(kijk, apparaten.length > 10 ? 20000 : 5000); return () => clearInterval(t); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const klaar = weg.length >= apparaten.length;
  useEffect(() => { if (klaar) { toast(`${apparaten.length === 1 ? apparaten[0].name : `${apparaten.length} apparaten`} definitief verwijderd uit Datto RMM.`, 'g'); const t = setTimeout(() => close(true), 1200); return () => clearTimeout(t); } return undefined; }, [klaar]); // eslint-disable-line react-hooks/exhaustive-deps
  const openen = async () => { const r = await act('rmm.weg.open', {}); if (!r) return; setOpen(true); if (r.url) act('open.url', { url: r.url }, { nobusy: true, quiet: true }); };
  return (
    <>
      <h3>Definitief verwijderen uit Datto RMM</h3>
      <div className="list" style={{ maxHeight: 220 }}>{apparaten.map((d) => <div key={d.uid} className="li" style={{ cursor: 'default' }}>{weg.includes(d.uid) ? <CheckCircle2 size={16} color="var(--gr)" /> : <HardDrive size={16} />}<span className="m"><b>{d.name}</b><small>{weg.includes(d.uid) ? 'verwijderd' : open ? 'wacht tot je hem in Datto verwijdert' : 'klaar om te verwijderen'}</small></span></div>)}</div>
      <Msg kind="info">{apparaten.length === 1 ? 'Datto opent bij dit apparaat. Kies daar Actions en dan Delete Device(s).' : 'Datto opent bij de site Te verwijderen. Vink daar alles aan (het vakje bovenaan de lijst) en kies Delete Device(s).'} De app ziet vanzelf wanneer het klaar is. Datto laat deze laatste klik niet door een andere app doen.</Msg>
      <div className="foot"><button type="button" className="btn" onClick={() => close(weg.length > 0 || true)}>Sluiten</button>{open && !klaar && <button type="button" className="btn" onClick={kijk}><RefreshCw size={14} /> Nu controleren</button>}{!klaar && <button type="button" className="btn p" autoFocus onClick={openen}>{open ? 'Datto nogmaals openen' : 'Openen en verwijderen'}</button>}</div>
    </>);
}

const PORTIE = 25;   // per keer klaarzetten: zo zie je de voortgang en duurt geen enkele aanvraag te lang
const isServer = (d) => /server/i.test(d.type || '') || /server/i.test(d.os || '');

export async function uitRmm(apparaten) {
  const n = apparaten.length;
  if (!n) return false;
  const perKlant = {};
  apparaten.forEach((d) => { const k = d.site || 'Zonder klant'; perKlant[k] = (perKlant[k] || 0) + 1; });
  const klanten = Object.entries(perKlant).sort((a, b) => b[1] - a[1]);
  const wat = n <= 20 ? apparaten.map((d) => d.name).join(', ')
    : `Bij ${klanten.length} klant(en): ${klanten.slice(0, 12).map(([k, a]) => `${k} (${a})`).join(', ')}${klanten.length > 12 ? ` en nog ${klanten.length - 12} klant(en)` : ''}`;
  const servers = apparaten.filter(isServer);
  const let_op = servers.length ? `\n\nLet op: hier zit${servers.length === 1 ? ' een server' : `ten ${servers.length} servers`} bij: ${servers.slice(0, 10).map((d) => d.name).join(', ')}.` : '';
  if (!await askType(`${n} apparaat/apparaten definitief verwijderen uit Datto RMM?\n\n${wat}${let_op}\n\nDit is niet terug te draaien: de geschiedenis van het apparaat in Datto gaat mee weg.`, 'VERWIJDER', 'Doorgaan')) return false;
  const klaar = [];
  const fouten = [];
  for (let i = 0; i < n; i += PORTIE) {
    const deel = apparaten.slice(i, i + PORTIE);
    // eslint-disable-next-line no-await-in-loop
    const r = await act('rmm.opruimen', { uids: deel.map((d) => d.uid), multi: n > 1, more: i + PORTIE < n, before: klaar.length }, { msg: n > PORTIE ? `Klaarzetten in Datto RMM: ${i} van ${n}...` : 'Klaarzetten in Datto RMM...' });
    if (!r) break;   // de foutmelding staat al op het scherm; wat klaarstaat gaat gewoon door
    fouten.push(...r.errors);
    klaar.push(...deel.filter((d) => !(r.failed || []).includes(d.uid)));
  }
  if (fouten.length) toast(`${fouten.length} niet gelukt: ${fouten.slice(0, 5).join('; ')}`, 'e');
  if (!klaar.length) return false;
  if (klaar.length < n) toast(`${klaar.length} van ${n} staan klaar in Datto RMM; de rest is niet gewijzigd.`);
  await openModal((close) => <WegVenster apparaten={klaar} close={close} />, { wide: true });
  return true;
}
