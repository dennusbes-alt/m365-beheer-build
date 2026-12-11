// Standaardinrichting > mappen van Teams vanzelf in Verkenner (OneDrive + Intune, std.teams.*, v2.137.1).
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Cloud, Folder, FolderSync, LogIn, RefreshCw, Save, Users } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal } from '../overlays.jsx';
import { Btn, Check, Chip, Loading, SearchBox } from '../ui.jsx';
import { toonKlus } from '../Klus.jsx';

const getal = (n) => Number(n || 0).toLocaleString('nl-NL');
const mapwoord = (n) => (n === 1 ? '1 map' : `${n} mappen`);

// sel = {teamId: {listId: naam zoals in Verkenner}}
const uitGekozen = (l) => l.filter((x) => x.teamId).reduce((a, x) => ({ ...a, [x.teamId]: { ...a[x.teamId], [x.listId]: x.name } }), {});

function Team({ t, sel, zet, many, laadLibs, info }) {
  const [open, setOpen] = useState(false);
  const aan = Object.keys(sel).length;
  useEffect(() => { if (open && !info) laadLibs(t); }, [open, info]); // eslint-disable-line react-hooks/exhaustive-deps
  const vink = async (v) => {
    if (!v) { zet({}); return; }
    setOpen(true);
    const r = info?.libs ? info : await laadLibs(t);
    const l = r?.libs?.[0];
    if (l) zet({ [l.listId]: l.name });
  };
  return (
    <div className={`tmap-team${aan ? ' aan' : ''}`}>
      <div className="tmap-kop">
        <Check checked={aan > 0} onChange={vink}><b>{t.name}</b></Check>
        {t.public && <Chip k="o" title="Iedereen in de organisatie mag hierbij, ook wie geen lid is">openbaar team</Chip>}
        <button type="button" className="linkknop" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />}{aan ? mapwoord(aan) : 'mappen bekijken'}</button>
      </div>
      {open && <div className="tmap-libs">
        {!info || info.bezig ? <Loading text="Mappen ophalen..." /> : info.error ? <div className="fout">{info.error}</div> : <>
          {info.libs.map((l) => (
            <Check key={l.listId} checked={!!sel[l.listId]} onChange={(v) => { const n = { ...sel }; if (v) n[l.listId] = l.name; else delete n[l.listId]; zet(n); }}>
              {l.title} <small>{l.count === 1 ? '1 bestand of map' : `${getal(l.count)} bestanden en mappen`}</small>
              {l.count > many && <small className="let">Veel bestanden: dit kan OneDrive op de computer traag maken. Microsoft raadt het boven de {getal(many)} af.</small>}
            </Check>))}
          {!info.libs.length && <div className="hint">Dit team heeft nog geen bestanden.</div>}
          {info.members != null && <small className="tmap-leden"><Users size={13} /> {info.members === 1 ? '1 lid krijgt' : `${info.members} leden krijgen`} deze mappen</small>}
        </>}
      </div>}
    </div>);
}

function Kiezer({ d, close }) {
  const [sel, setSel] = useState(() => uitGekozen(d.chosen));
  const [infos, setInfos] = useState({});
  const [q, setQ] = useState('');
  const [fast, setFast] = useState(d.active ? d.fast : d.fastPossible);
  const [oud, setOud] = useState(() => d.others.map((x) => x.id));
  const [login, setLogin] = useState(null);   // SharePoint laat het Justdata-account niet binnen
  const laadLibs = async (t) => {
    setInfos((x) => ({ ...x, [t.id]: { bezig: true } }));
    let r;
    try { r = await api('std.teams.libs', { groupId: t.id }, { quiet: true }); setLogin(null); } catch (e) { r = { error: e.klantLogin ? 'Hier is eerst toegang tot SharePoint voor nodig, zie bovenaan.' : e.message }; if (e.klantLogin) setLogin(t); }
    setInfos((x) => ({ ...x, [t.id]: r }));
    return r;
  };
  const inloggen = async () => {
    const r = await act('spm.klantlogin', { site: login.site }, { msg: 'Inloggen met een beheeraccount van de klant (browser)...' });
    if (r) { const t = login; setLogin(null); setInfos({}); laadLibs(t); }
  };
  const gekozen = d.teams.filter((t) => Object.keys(sel[t.id] || {}).length);
  const namen = gekozen.flatMap((t) => Object.values(sel[t.id])).sort((a, b) => a.localeCompare(b, 'nl'));
  const lijst = d.teams.filter((t) => t.name.toLowerCase().includes(q.trim().toLowerCase())).sort((a, b) => !!d.chosen.find((x) => x.teamId === b.id) - !!d.chosen.find((x) => x.teamId === a.id));
  const kwijt = d.chosen.filter((x) => !x.teamId);
  const openbaar = gekozen.filter((t) => t.public);
  return (<>
    <h3>Teams-mappen in Verkenner</h3>
    <div className="hint" style={{ marginTop: 0 }}>Vink de teams aan. Elk lid krijgt de mappen van zijn eigen teams vanzelf in Verkenner.</div>
    {login && <Msg kind="warn"><span>Microsoft laat het Justdata-account niet in de bestanden van deze klant. Log één keer in met een beheeraccount van de klant; dat geldt alleen voor deze sessie. Is bij Mapmachtigingen de Justdata-app ingericht, dan is dit niet nodig.</span>
      {login.site && <div style={{ marginTop: 8 }}><Btn s v="p" icon={LogIn} onClick={inloggen}>Inloggen met beheeraccount van de klant</Btn></div>}</Msg>}
    <div className="tmap-vak">
      <div>
        {d.teams.length > 8 && <SearchBox value={q} onChange={setQ} placeholder="Zoek een team..." />}
        <div className="tmap-lijst">{lijst.map((t) => <Team key={t.id} t={t} sel={sel[t.id] || {}} zet={(v) => setSel((s) => ({ ...s, [t.id]: v }))} many={d.many} laadLibs={laadLibs} info={infos[t.id]} />)}
          {!lijst.length && <div className="li empty">Geen team gevonden</div>}</div>
      </div>
      <aside className="tmap-voorbeeld" aria-label="Voorbeeld van Verkenner">
        <b>Zo staat het in Verkenner</b>
        <ul><li><Cloud size={15} /> OneDrive</li><li className="kop"><FolderSync size={15} /> Naam van de klant</li>
          {namen.map((n, i) => <li key={n + i} className="sub"><Folder size={15} /> {n}</li>)}{!namen.length && <li className="sub leeg">Nog niets gekozen</li>}</ul>
        <small>Iemand ziet alleen de mappen van teams waar die persoon lid van is.</small>
      </aside>
    </div>
    <label className="f">Hoe snel</label>
    <Check checked={fast} disabled={!d.fastPossible} onChange={setFast}>Meteen koppelen in plaats van binnen 8 uur</Check>
    <div className="hint">{d.fastPossible ? 'OneDrive start daarvoor een of meer keer opnieuw op. Open bestanden blijven open. Lukt het niet meteen, dan komen de mappen alsnog binnen 8 uur.' : 'Kan nu niet: de app mist hier het recht om scripts in Intune te zetten.'}</div>
    {d.others.length > 0 && <><label className="f">Dit regelt nu al Teams-mappen</label>
      {d.others.map((x) => <div key={x.id}><Check checked={oud.includes(x.id)} onChange={(v) => setOud(v ? [...oud, x.id] : oud.filter((i) => i !== x.id))}><b>{x.name}</b> vervangen{x.libs.length > 0 && <small> nu: {x.libs.map((l) => l.name).join(', ')}</small>}</Check></div>)}
      <div className="hint">Laat je dit staan, dan kan het botsen en krijgen medewerkers mogelijk geen van beide. Er wordt altijd eerst een kopie bewaard.</div></>}
    {kwijt.length > 0 && <Msg kind="warn">Van {kwijt.map((x) => x.name).join(', ')} bestaat het team niet meer. Die koppeling vervalt als je opslaat.</Msg>}
    {openbaar.length > 0 && <Msg kind="info">{openbaar.map((t) => t.name).join(', ')}: dit is een openbaar team. Iedereen in de organisatie mag bij de bestanden, dus iemand uit een ander gekozen team kan deze map ook krijgen.</Msg>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Save} disabled={!namen.length && !d.active}
      onClick={() => close({ teams: Object.fromEntries(gekozen.map((t) => [t.id, Object.keys(sel[t.id])])), fast: fast && d.fastPossible, replace: oud })}>{namen.length ? `${mapwoord(namen.length)} instellen` : d.active ? 'Niets meer koppelen' : 'Instellen'}</Btn></div>
  </>);
}

export default function TeamsMappen() {
  const [d, setD] = useState(null);
  const laad = (fresh) => api('std.teams.stand', { fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => {
    laad(false);
    const klaar = (e) => { if (e.detail.titel === 'Teams-mappen') laad(true); };
    window.addEventListener('jd-klus-klaar', klaar);
    return () => window.removeEventListener('jd-klus-klaar', klaar);
  }, []);
  const kies = async () => {
    const b = await openModal((close) => <Kiezer d={d} close={close} />, { wide: true });
    if (!b) return;
    if (!Object.keys(b.teams).length && !await ask('Geen Teams-mappen meer vanzelf koppelen? Mappen die al in Verkenner staan, blijven daar tot de medewerker ze zelf loskoppelt.', 'Niets meer koppelen')) return;
    const k = await act('std.teams.zet', b, { msg: 'Teams-mappen instellen...' });
    if (k) toonKlus(k, { kolommen: [['tekst', 'Klaar']] });
  };
  const per = d?.teams ? d.teams.map((t) => ({ t, l: d.chosen.filter((x) => x.teamId === t.id) })).filter((x) => x.l.length) : [];
  return (
    <section className="stdi-groep"><h3>Teams-mappen<small>Bestanden van een team vanzelf in Verkenner</small></h3>
      <article className={`stdi-deel tmap ${d?.active ? 'ok' : ''}`}>
        <header><span className="stdi-ic"><FolderSync size={19} /></span><b>Mappen van Teams in Verkenner</b>{d && !d.error && <em>{d.active ? 'Ingesteld' : 'Nog niet ingesteld'}</em>}</header>
        <p>Je kiest per team welke mappen meekomen. Komt er iemand bij het team of gaat er iemand weg, dan gaat de koppeling vanzelf mee: Intune gebruikt de ledenlijst van het team zelf.</p>
        {!d ? <Loading text="Teams ophalen..." /> : d.error ? <Msg kind="warn">{d.error} <button type="button" className="linkknop" onClick={() => { setD(null); laad(true); }}><RefreshCw size={13} /> Opnieuw</button></Msg> : <>
          {per.length > 0 && <ul>{per.map(({ t, l }) => <li key={t.id} className="ok"><Folder size={15} /><span>{t.name}<small>{l.map((x) => x.name).join(', ')}</small></span></li>)}</ul>}
          {d.others.length > 0 && <ul><li className="dubbel"><FolderSync size={15} /><span>Er regelt al iets anders Teams-mappen<small>{d.others.map((x) => x.name).join(', ')}</small></span></li></ul>}
          <footer><small>{d.active ? (d.fast ? 'Wordt meteen gekoppeld' : 'Komt binnen 8 uur') : d.teams.length ? `${d.teams.length === 1 ? '1 team' : `${d.teams.length} teams`} bij deze klant` : 'Deze klant heeft geen teams'}</small>
            {d.teams.length > 0 && <Btn s v={d.active ? undefined : 'p'} onClick={kies}>{d.active ? 'Aanpassen' : 'Teams kiezen'}</Btn>}</footer>
        </>}
      </article>
    </section>);
}
