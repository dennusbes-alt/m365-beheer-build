// Datto EDR: licenties (EDR en AV) per apparaat toewijzen of weghalen (ook in bulk), policies per organisatie/klant (actief of niet),
// een policy bewerken en snel exclusions toevoegen (ook vanuit een melding). Backend: h_edrbeleid.py.
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, FileCode2, Plus, RefreshCw, Save, ShieldCheck, ShieldOff, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox } from './ui.jsx';

export const LIC = [['edr', 'EDR'], ['av', 'AV']];

// Licentie-chips van een apparaat: groen = heeft hem, grijs doorgestreept = niet, ? = niet af te leiden uit Datto EDR
export function LicChips({ l }) {
  if (!l) return null;
  return <>{LIC.map(([k, n]) => (l[k] == null ? null
    : <Chip key={k} k={l[k] ? 'g' : 'mu'} title={l[k] ? `${n}-licentie toegewezen` : `Geen ${n}-licentie`}><span style={l[k] ? undefined : { textDecoration: 'line-through' }}>{n}</span></Chip>))}</>;
}

function LicKeuze({ n, aan, close }) {
  const [soort, setSoort] = useState(['edr']);
  const zet = (k) => setSoort((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  return (
    <>
      <h3>{aan ? 'Licentie toevoegen' : 'Licentie weghalen'} · {n} apparaat/apparaten</h3>
      <div className="hint" style={{ marginTop: 0 }}>Welke licentie? Elk apparaat kan een EDR- en een AV-licentie hebben.</div>
      {LIC.map(([k, l]) => <label key={k} className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={soort.includes(k)} onChange={() => zet(k)} />
        <span><b>{l}</b> <small className="hint" style={{ margin: 0 }}>{k === 'edr' ? 'Datto EDR, Ransomware Detection, Automated Response, Microsoft Defender' : 'Datto AV (antivirus)'}</small></span></label>)}
      {!aan && soort.includes('av') && <Msg kind="warn">AV weghalen verwijdert de antivirus van het apparaat; bestanden in quarantaine zijn daarna niet meer terug te zetten.</Msg>}
      {!aan && <div className="hint">Handmatig weghalen gaat voor het automatisch toewijzen: daarna wijs je hem zelf weer toe als dat nodig is.</div>}
      {aan && <div className="hint">Lukt het niet voor een apparaat, dan is de licentiepool waarschijnlijk vol (Datto EDR &gt; Admin &gt; Account).</div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className={`btn ${aan ? 'p' : 'd'}`} disabled={!soort.length} onClick={() => close(soort)}>{aan ? 'Toevoegen' : 'Weghalen'}</button></div>
    </>);
}

// Licenties toevoegen (aan) of weghalen voor een of meer apparaten (agent-id's); geeft true als het gelukt is
export async function licentiesWijzigen(ids, aan) {
  const soort = await openModal((close) => <LicKeuze n={ids.length} aan={aan} close={close} />);
  if (!soort) return false;
  const r = await act('edr.licentie', { ids, types: soort, assign: aan }, { msg: `${aan ? 'Licenties toevoegen' : 'Licenties weghalen'} in Datto EDR...` });
  if (r) toast(`${soort.map((s) => s.toUpperCase()).join(' en ')}-licentie ${aan ? 'toegevoegd aan' : 'weggehaald bij'} ${r.ok} apparaat/apparaten.`, 'g');
  return !!r;
}

// ---------------------------------------------------------------- exclusions
const SOORT = [['bestand', 'Bestand'], ['map', 'Map'], ['proces', 'Proces'], ['hash', 'Hash (SHA-256)']];
const UITLEG = {
  bestand: 'Volledig pad, zonder \\ aan het eind. Bijv. C:\\Program Files\\Tool\\tool.exe',
  map: 'Map met \\ aan het eind (geldt ook voor alles eronder). Bijv. C:\\Program Files\\Exact\\',
  proces: 'Volledig pad van het programma. Bijv. C:\\Program Files\\Backup\\agent.exe',
  hash: 'SHA-256 van het bestand (64 tekens). Alleen Windows.',
};

// Snel een exclusion maken: vanuit een melding (voorgevuld) of los; kies de policy/policies (de AV-policy van de klant staat bovenaan)
export function ExclusieMaken({ hostname, alert, policyId, close }) {
  const sha = alert?.sha256 || (alert?.sha1 && alert.sha1.length === 64 ? alert.sha1 : '');
  const start = alert?.process && /\.exe/i.test(alert.process) && !alert?.path ? 'proces' : alert?.path ? 'bestand' : sha ? 'hash' : 'map';
  const [soort, setSoort] = useState(start);
  const voor = (s) => (s === 'hash' ? sha : s === 'proces' ? (alert?.process || '').split(' ')[0] : s === 'map' ? (alert?.path || '').replace(/[^\\]+$/, '') : alert?.path || '');
  const [waarde, setWaarde] = useState(voor(start));
  const [notitie, setNotitie] = useState(alert ? `Uit melding: ${alert.name}`.slice(0, 200) : '');
  const [d, setD] = useState(null);
  const [kies, setKies] = useState(policyId ? [policyId] : []);
  useEffect(() => {
    (hostname ? api('edr.beleid.voor', { hostname }, { quiet: true }) : api('edr.beleid.lijst', {}, { quiet: true })).then((r) => {
      setD(r);
      if (!policyId) { const av = (r.policies || []).find((p) => p.type === 'Datto AV' && p.enabled); if (av) setKies([av.id]); }
    }).catch((e) => setD({ error: e.message, policies: [] }));
  }, [hostname]); // eslint-disable-line react-hooks/exhaustive-deps
  const wissel = (s) => { setSoort(s); setWaarde(voor(s) || waarde); };
  const opslaan = async () => {
    const r = await act('edr.exclusie', { policyIds: kies, kind: soort, value: waarde, note: notitie }, { msg: 'Exclusion toevoegen in Datto EDR...' });
    if (!r) return;
    const al = r.done.filter((x) => x.already).length;
    toast(`Exclusion ${r.value} toegevoegd aan ${r.done.length - al} policy/policies${al ? ` (${al} had hem al)` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g');
    close(true);
  };
  return (
    <>
      <h3><ShieldOff size={18} style={{ verticalAlign: -3 }} /> Exclusion maken{hostname ? ` · ${hostname}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Datto AV slaat dit voortaan over. Maak een exclusion zo smal mogelijk (liever een bestand of proces dan een hele map).</div>
      <div className="btns" style={{ marginTop: 6 }}>{SOORT.map(([k, l]) => <Btn key={k} s v={soort === k ? 'p' : ''} onClick={() => wissel(k)}>{l}</Btn>)}</div>
      <label className="f">{soort === 'hash' ? 'Hash' : soort === 'proces' ? 'Proces (volledig pad)' : 'Pad'}</label>
      <input value={waarde} onChange={(e) => setWaarde(e.target.value)} style={{ width: '100%', fontFamily: 'Consolas, monospace' }} autoFocus />
      <div className="hint" style={{ margin: '2px 0 0' }}>{UITLEG[soort]} * mag (niet in de stationsletter, een netwerkpad of een omgevingsvariabele).</div>
      <label className="f">Opmerking (optioneel)</label>
      <input value={notitie} onChange={(e) => setNotitie(e.target.value)} style={{ width: '100%' }} placeholder="Waarom, bijv.: boekhoudpakket, vals alarm" />
      <label className="f">In welke policy?</label>
      {!d ? <Loading text="Policies ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : (
        <div className="edrp-kies">{(d.policies || []).map((p) => (
          <label key={p.id} className="chk"><input type="checkbox" checked={kies.includes(p.id)} onChange={(e) => setKies((s) => (e.target.checked ? [...s, p.id] : s.filter((x) => x !== p.id)))} />
            <span><b>{p.name}</b> <Chip k={p.type === 'Datto AV' ? 'b' : 'mu'}>{p.type}</Chip>{!p.enabled && <Chip k="mu">uit</Chip>}
              <small className="hint" style={{ margin: 0, display: 'block' }}>{p.assignedTo.join(', ') || (p.global ? 'alle organisaties' : 'niet toegewezen')}{p.exclusions ? ` · ${p.exclusions} exclusion(s)` : ''}</small></span></label>))}
          {!(d.policies || []).length && <div className="hint">Geen policies gevonden.</div>}</div>)}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!kies.length || !waarde.trim()} onClick={opslaan}>Exclusion toevoegen{kies.length > 1 ? ` (${kies.length} policies)` : ''}</button></div>
    </>);
}

// ---------------------------------------------------------------- policy bewerken
const VERBORGEN = /^(id|createdOn|createdBy|updatedOn|updatedBy|modifiedOn|createdAt|updatedAt|version|organizationId)$/;
const label = (k) => k.split('.').pop().replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase());
// alle losse instellingen (aan/uit, getal, tekst) met hun pad, behalve exclusion-lijsten (die hebben een eigen blok)
function velden(o, pad = '', uit = []) {
  Object.entries(o || {}).forEach(([k, v]) => {
    const p = pad ? `${pad}.${k}` : k;
    if (!pad && VERBORGEN.test(k)) return;
    if (v && typeof v === 'object' && !Array.isArray(v)) velden(v, p, uit);
    else if (['boolean', 'number', 'string'].includes(typeof v) || v === null) uit.push([p, v]);
  });
  return uit;
}
const haal = (o, p) => p.split('.').reduce((x, k) => (x == null ? x : x[k]), o);
const zetIn = (o, p, w) => { const n = structuredClone(o); const d = p.split('.'); let x = n; d.slice(0, -1).forEach((k) => { x[k] = x[k] ?? {}; x = x[k]; }); x[d[d.length - 1]] = w; return n; };
const tekstVan = (x) => (typeof x === 'string' ? x : Object.entries(x || {}).filter(([k]) => !/^(id)$/.test(k)).map(([k, v]) => (/type|kind/i.test(k) ? `[${v}]` : String(v))).join(' '));

function PolicyBewerken({ id, close }) {
  const [d, setD] = useState(null);
  const [p, setP] = useState(null);
  const [ruw, setRuw] = useState(false);
  const [json, setJson] = useState('');
  const laad = () => api('edr.beleid', { id }, { quiet: true }).then((r) => { setD(r); setP(r.policy); setJson(JSON.stringify(r.policy, null, 2)); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Policy ophalen uit Datto EDR..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const gewijzigd = JSON.stringify(p) !== JSON.stringify(d.policy);
  const opslaan = async () => {
    let nieuw = p;
    if (ruw) { try { nieuw = JSON.parse(json); } catch { toast('De JSON klopt niet (controleer komma\'s en aanhalingstekens).', 'e'); return; } }
    const r = await act('edr.beleid.opslaan', { id, policy: nieuw }, { msg: 'Policy opslaan in Datto EDR...' });
    if (r) { toast('Policy opgeslagen in Datto EDR.', 'g'); close(true); }
  };
  const lijsten = d.exclusionLists || [];
  const exclWeg = async (lp, i) => {
    const r = await act('edr.exclusie.weg', { policyId: id, list: lp, index: i }, { msg: 'Exclusion weghalen...' });
    if (r) { toast('Exclusion weggehaald.', 'g'); laad(); }
  };
  const nieuwe = () => close('excl');   // de app toont een venster tegelijk: Policies opent het exclusion-venster en daarna dit weer
  const vlist = velden(p).filter(([k]) => !lijsten.some((l) => k.startsWith(`${l.path}.`)));
  const naamK = Object.keys(p).find((k) => /^(name|title)$/i.test(k));
  const aanK = Object.keys(p).find((k) => /^(enabled|active|isEnabled|isActive)$/i.test(k));
  return (
    <>
      <div className="headrow"><h3 style={{ margin: 0 }}><FileCode2 size={18} style={{ verticalAlign: -3 }} /> {haal(p, naamK || 'name') || 'Policy'}</h3><Chip k="b">{d.type}</Chip></div>
      {naamK && <><label className="f">Naam</label><input value={p[naamK] || ''} onChange={(e) => setP({ ...p, [naamK]: e.target.value })} style={{ width: '100%' }} /></>}
      {aanK && <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={!!p[aanK]} onChange={(e) => setP({ ...p, [aanK]: e.target.checked })} /><span>Policy staat aan</span></label>}
      <div className="edrp-blok">
        <div className="headrow" style={{ margin: 0 }}><b><ShieldOff size={15} style={{ verticalAlign: -2 }} /> Exclusions</b><Btn s v="p" icon={Plus} onClick={nieuwe}>Exclusion toevoegen</Btn></div>
        {lijsten.length ? lijsten.map((l) => (
          <div key={l.path} style={{ marginTop: 6 }}>{lijsten.length > 1 && <div className="hint" style={{ margin: '0 0 2px' }}>{label(l.path)}</div>}
            {(haal(d.policy, l.path) || []).map((x, i) => (
              <div key={i} className="edrp-excl"><code>{tekstVan(x)}</code><button type="button" className="linkknop" title="Weghalen" onClick={() => exclWeg(l.path, i)}><Trash2 size={14} /></button></div>))}
            {!(haal(d.policy, l.path) || []).length && <div className="hint" style={{ margin: 0 }}>Nog geen exclusions.</div>}
          </div>))
          : <div className="hint" style={{ margin: '4px 0 0' }}>Deze policy heeft (nog) geen exclusion-lijst. Toevoegen maakt er een aan.</div>}
      </div>
      <div className="edrp-blok">
        <b>Instellingen</b>
        {!ruw ? <div className="edrp-velden">{vlist.filter(([k]) => k !== naamK && k !== aanK).map(([k, v]) => {
          const w = haal(p, k);
          return (
            <label key={k} className="edrp-veld"><span title={k}>{label(k)}</span>
              {typeof v === 'boolean' ? <input type="checkbox" checked={!!w} onChange={(e) => setP(zetIn(p, k, e.target.checked))} />
                : typeof v === 'number' ? <input type="number" value={w ?? ''} onChange={(e) => setP(zetIn(p, k, e.target.value === '' ? null : +e.target.value))} />
                  : <input value={w ?? ''} onChange={(e) => setP(zetIn(p, k, e.target.value))} />}
            </label>);
        })}{!vlist.length && <div className="hint">Geen losse instellingen.</div>}</div>
          : <textarea rows={18} value={json} onChange={(e) => setJson(e.target.value)} style={{ width: '100%', fontFamily: 'Consolas, monospace', fontSize: 12 }} spellCheck={false} />}
        <button type="button" className="linkknop" style={{ marginTop: 6 }} onClick={() => { if (!ruw) setJson(JSON.stringify(p, null, 2)); setRuw(!ruw); }}>{ruw ? 'Terug naar de instellingen' : 'Geavanceerd: alles als JSON bewerken'}</button>
      </div>
      <div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button>
        <button className="btn p" disabled={!ruw && !gewijzigd} onClick={opslaan}><Save size={14} /> Opslaan in Datto EDR</button></div>
    </>);
}

// ---------------------------------------------------------------- tabblad Policies: per organisatie/klant de (actieve) policies
export function Policies({ kop }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [alleen, setAlleen] = useState(true);
  const [dicht, setDicht] = useState(() => new Set());
  const laad = (fresh) => api('edr.beleid.lijst', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, groups: [] }));
  useEffect(() => { laad(false); }, []);
  const open = async (id) => {
    let r; let gewijzigd = false;
    do {
      r = await openModal((close) => <PolicyBewerken id={id} close={close} />, { wide: true });
      if (r === 'excl') gewijzigd = !!(await openModal((close) => <ExclusieMaken policyId={id} close={close} />, { wide: true })) || gewijzigd;
    } while (r === 'excl');
    if (r || gewijzigd) laad(true);
  };
  const snel = async () => { if (await openModal((close) => <ExclusieMaken close={close} />, { wide: true })) laad(true); };
  if (!d) return <div className="klanten breed"><h2 style={{ margin: '0 0 8px' }}>Datto EDR</h2>{kop}<Loading text="Policies ophalen uit Datto EDR..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2>{kop}<Msg kind="info">Datto EDR is nog niet gekoppeld (Instellingen &gt; Datto EDR).</Msg></div>;
  const zoek = q.trim().toLowerCase();
  const groepen = (d.groups || []).map((g) => ({ ...g, policies: g.policies.filter((p) => (!alleen || p.enabled) && (!zoek || `${g.name} ${p.name} ${p.type}`.toLowerCase().includes(zoek))) }))
    .filter((g) => g.policies.length);
  return (
    <div className="klanten breed">
      <div className="headrow" style={{ marginBottom: 8 }}><div className="m"><h2 style={{ margin: 0 }}>Datto EDR</h2>
        <div className="hint" style={{ margin: 0 }}>Per klant (locatie in Datto EDR) de policies; organisatiebrede policies gelden voor alle klanten. Klik op een policy om hem te bewerken. {d.count} policies, bijgewerkt {d.at}.</div></div>
        <Btn s v="p" icon={ShieldOff} onClick={snel}>Snel een exclusion</Btn>
        <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn></div>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.unassigned && <Msg kind="info">Welke policy bij welke klant (locatie) hoort, kon nog niet worden opgehaald uit Datto EDR. De policies staan daarom per soort. Bewerken en exclusions maken werkt wel.</Msg>}
      <div className="btns" style={{ alignItems: 'center', marginBottom: 8 }}>
        <SearchBox value={q} onChange={setQ} placeholder="Zoek organisatie of policy..." />
        <label className="chk" style={{ margin: 0 }}><input type="checkbox" checked={alleen} onChange={(e) => setAlleen(e.target.checked)} /><span>Alleen actieve policies</span></label>
      </div>
      <div className="mk-groepen">
        {groepen.map((g) => {
          const isOpen = !!zoek || !dicht.has(g.name);
          return (
            <div key={g.name} className="mk-groep">
              <button type="button" className="mk-kop" onClick={() => setDicht((s) => { const t = new Set(s); if (t.has(g.name)) t.delete(g.name); else t.add(g.name); return t; })}>
                {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<b>{g.name}</b>{g.org && <Chip k="b">geldt voor alle klanten</Chip>}<span className="hint" style={{ margin: 0 }}>{g.active} actief</span></button>
              {isOpen && <div className="edrp-lijst">{g.policies.map((p) => (
                <button key={p.id} type="button" className={`edrp-pol${p.enabled ? '' : ' uit'}`} onClick={() => open(p.id)}>
                  <ShieldCheck size={16} /><span className="m"><b>{p.name}</b><small>{[p.type, p.exclusions ? `${p.exclusions} exclusion(s)` : '', p.updated && `gewijzigd ${p.updated}`].filter(Boolean).join(' · ')}</small></span>
                  <Chip k={p.enabled ? 'g' : 'mu'}>{p.enabled ? 'actief' : 'uit'}</Chip></button>))}</div>}
            </div>);
        })}
        {!groepen.length && <div className="hint" style={{ padding: 10 }}>{d.count ? 'Geen policies die passen.' : 'Geen policies gevonden in Datto EDR.'}</div>}
      </div>
    </div>);
}
