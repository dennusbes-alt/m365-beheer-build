// Configuratieprofiel inhoudelijk bewerken (v2.89): sjablonen/naleving (velden), settings catalog en endpoint security (instellingen),
// beheersjablonen (ADMX). Backend: h_profielbewerken.py. Wijzigingen worden pas bij Opslaan verstuurd.
import { useEffect, useMemo, useState } from 'react';
import { Plus, RotateCcw, Save, Search, SlidersHorizontal, Trash2, X } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Chip, Loading, SearchBox } from '../ui.jsx';

export default function ProfielEditor({ p, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [naam, setNaam] = useState(p.name);
  const [oms, setOms] = useState(p.desc || '');
  const [w, setW] = useState({});        // gewijzigde waarden: sleutel/index -> waarde
  const [weg, setWeg] = useState([]);    // weggehaalde instellingen (index of id)
  const [erbij, setErbij] = useState([]);// nieuwe instellingen
  const [q, setQ] = useState('');
  const [zoek, setZoek] = useState(false);
  useEffect(() => { api('in.profile.detail', { kind: p.kind, id: p.id }, { quiet: true }).then((r) => { setD(r); setNaam(r.name); setOms(r.desc); }).catch((e) => setFout(e.message)); }, [p.id, p.kind]);
  const aantal = Object.keys(w).length + weg.length + erbij.length + (d && (naam !== d.name || oms !== d.desc) ? 1 : 0);
  const sluit = async () => { if (!aantal || await ask('Er zijn wijzigingen die nog niet zijn opgeslagen. Toch sluiten?', 'Sluiten zonder opslaan', true)) close(false); };
  const opslaan = async () => {
    let extra = {};
    if (d.fields) extra = { changes: w };
    else if (d.settings) extra = { changes: Object.entries(w).map(([i, v]) => ({ path: d.settings[+i].path, value: v })), remove: weg, add: erbij.map((x) => x.instance) };
    else extra = { changes: Object.entries(w).map(([id, v]) => ({ id, enabled: v })), remove: weg, add: erbij.map((x) => x.id) };
    if (await act('in.profile.save', { kind: d.kind, id: p.id, name: naam, desc: oms, ...extra }, { msg: 'Opslaan in Intune...' })) { toast('Profiel opgeslagen. Apparaten krijgen de wijziging bij de volgende synchronisatie.', 'g'); close(true); }
  };
  if (fout) return <><h3><SlidersHorizontal size={18} /> {p.name}</h3><Msg kind="err">{fout}</Msg><div className="foot"><Btn onClick={() => close(false)}>Sluiten</Btn></div></>;
  if (!d) return <Loading text="Instellingen van het profiel ophalen..." />;
  return <>
    <h3><SlidersHorizontal size={18} /> Profiel bewerken <Chip>{p.type}</Chip></h3>
    <div className="pe-kop">
      <label className="f">Naam<input value={naam} onChange={(e) => setNaam(e.target.value)} /></label>
      <label className="f">Omschrijving<input value={oms} onChange={(e) => setOms(e.target.value)} /></label>
    </div>
    <div className="btns pe-balk"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek in de instellingen van dit profiel..." /></div>
      {!d.fields && <Btn s v="p" icon={Plus} onClick={() => setZoek(!zoek)}>Instelling toevoegen</Btn>}</div>
    {zoek && <Toevoegen d={d} p={p} onKies={(x) => { setErbij([...erbij, x]); toast(`'${x.name}' toegevoegd (nog opslaan).`, 'g'); }} />}
    {erbij.length > 0 && <div className="pe-nieuw"><b>Nieuw ({erbij.length})</b>{erbij.map((x, i) => <span key={i} className="up-chip">{x.name}{x.label ? `: ${x.label}` : ''}<button type="button" onClick={() => setErbij(erbij.filter((_, j) => j !== i))}><X size={12} /></button></span>)}</div>}
    <div className="pe-lijst">
      {d.fields && <Velden d={d} w={w} setW={setW} q={q} />}
      {d.settings && <Catalog d={d} w={w} setW={setW} weg={weg} setWeg={setWeg} q={q} />}
      {d.admx && <Admx d={d} w={w} setW={setW} weg={weg} setWeg={setWeg} q={q} />}
    </div>
    <div className="foot"><span className="hint" style={{ margin: 0, flex: 1 }}>{aantal ? `${aantal} wijziging(en) nog niet opgeslagen` : 'Geen wijzigingen'}</span>
      <Btn onClick={sluit}>Sluiten</Btn><Btn v="p" icon={Save} disabled={!aantal || !naam.trim()} onClick={opslaan}>Opslaan in Intune</Btn></div>
  </>;
}

const past = (q, ...t) => !q || t.join(' ').toLowerCase().includes(q.toLowerCase());

function Velden({ d, w, setW, q }) {
  const zet = (k, v) => setW({ ...w, [k]: v });
  const l = d.fields.filter((f) => past(q, f.label, f.key));
  if (!l.length) return <Msg kind="info">Geen instellingen gevonden.</Msg>;
  return l.map((f) => {
    const v = f.key in w ? w[f.key] : f.value;
    const gewijzigd = f.key in w;
    return (
      <div key={f.key} className={`pe-rij${gewijzigd ? ' gewijzigd' : ''}`}>
        <span className="pe-naam"><b>{f.label}</b><small>{f.key}</small></span>
        <span className="pe-waarde">
          {f.type === 'bool' && <div className="ca-stand"><button type="button" className={`enabled${v ? ' on' : ''}`} onClick={() => zet(f.key, true)}>Aan</button><button type="button" className={`disabled${!v ? ' on' : ''}`} onClick={() => zet(f.key, false)}>Uit</button></div>}
          {f.type === 'int' && <input type="number" value={v ?? ''} onChange={(e) => zet(f.key, e.target.value)} />}
          {f.type === 'str' && <input value={v ?? ''} placeholder="(niet ingesteld)" onChange={(e) => zet(f.key, e.target.value)} />}
          {f.type === 'list' && <textarea rows={Math.min(6, Math.max(2, (v || []).length + 1))} value={(v || []).join('\n')} placeholder="Eén per regel" onChange={(e) => zet(f.key, e.target.value.split('\n'))} />}
          {f.type === 'json' && <textarea rows={5} className="bh-mono" value={v ?? ''} onChange={(e) => zet(f.key, e.target.value)} />}
          {gewijzigd && <button type="button" className="pe-terug" title="Wijziging ongedaan maken" onClick={() => { const n = { ...w }; delete n[f.key]; setW(n); }}><RotateCcw size={13} /></button>}
        </span>
      </div>);
  });
}

function Catalog({ d, w, setW, weg, setWeg, q }) {
  // bij welke bovenste instelling hoort elke regel (voor weghalen en zoeken)
  const top = useMemo(() => { const t = []; let cur = -1; d.settings.forEach((s) => { if (s.depth === 0) cur = s.path[0]; t.push(cur); }); return t; }, [d]);
  const l = d.settings.map((s, i) => ({ s, i })).filter(({ s, i }) => past(q, s.name, s.desc, ...(s.options || []).map((o) => o.name)) || (q && d.settings.some((x, j) => top[j] === top[i] && x.depth === 0 && past(q, x.name))));
  if (!d.settings.length) return <Msg kind="info">Dit profiel heeft nog geen instellingen. Voeg er een toe.</Msg>;
  if (!l.length) return <Msg kind="info">Geen instellingen gevonden.</Msg>;
  return l.map(({ s, i }) => {
    const v = i in w ? w[i] : s.value;
    const isWeg = weg.includes(top[i]);
    const zet = (x) => setW({ ...w, [i]: x });
    return (
      <div key={i} className={`pe-rij${i in w ? ' gewijzigd' : ''}${isWeg ? ' weg' : ''}`} style={{ marginLeft: s.depth * 22 }}>
        <span className="pe-naam"><b>{s.name}</b>{s.desc && <small title={s.desc}>{s.desc}</small>}</span>
        <span className="pe-waarde">
          {s.type === 'choice' && <select value={v ?? ''} disabled={isWeg} onChange={(e) => zet(e.target.value)}>{!s.options.some((o) => o.id === v) && <option value={v}>{v}</option>}{s.options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>}
          {(s.type === 'str' || s.type === 'int') && <input type={s.type === 'int' ? 'number' : 'text'} disabled={isWeg} value={v ?? ''} onChange={(e) => zet(e.target.value)} />}
          {s.type === 'secret' && <input type="password" disabled={isWeg} value={v ?? ''} placeholder="(geheim, niet zichtbaar; typ om te vervangen)" onChange={(e) => zet(e.target.value)} />}
          {s.type === 'list' && <textarea disabled={isWeg} rows={Math.min(6, Math.max(2, (v || []).length + 1))} value={(v || []).join('\n')} placeholder="Eén per regel" onChange={(e) => zet(e.target.value.split('\n'))} />}
          {s.type === 'multi' && <span className="pe-multi">{s.options.map((o) => <label key={o.id}><input type="checkbox" disabled={isWeg} checked={(v || []).includes(o.id)} onChange={() => zet((v || []).includes(o.id) ? v.filter((x) => x !== o.id) : [...(v || []), o.id])} />{o.name}</label>)}</span>}
          {s.type === 'group' && <span className="hint" style={{ margin: 0 }}>groep</span>}
          {s.type === 'readonly' && <code className="pe-ro">{s.value}</code>}
          {i in w && <button type="button" className="pe-terug" title="Wijziging ongedaan maken" onClick={() => { const n = { ...w }; delete n[i]; setW(n); }}><RotateCcw size={13} /></button>}
          {s.depth === 0 && <button type="button" className="pe-weg" title={isWeg ? 'Toch houden' : 'Instelling weghalen'} onClick={() => setWeg(isWeg ? weg.filter((x) => x !== top[i]) : [...weg, top[i]])}>{isWeg ? <RotateCcw size={14} /> : <Trash2 size={14} />}</button>}
        </span>
        {s.type === 'choice' && i in w && <div className="pe-let">Andere keuze: instellingen die onder de oude keuze hingen vervallen. Vraagt de nieuwe keuze extra instellingen, dan meldt Intune dat bij opslaan.</div>}
      </div>);
  });
}

function Admx({ d, w, setW, weg, setWeg, q }) {
  const l = d.admx.filter((x) => past(q, x.name, x.category, x.explain));
  if (!d.admx.length) return <Msg kind="info">Dit beheersjabloon heeft nog geen instellingen. Voeg er een toe.</Msg>;
  if (!l.length) return <Msg kind="info">Geen instellingen gevonden.</Msg>;
  return l.map((x) => {
    const aan = x.id in w ? w[x.id] : x.enabled;
    const isWeg = weg.includes(x.id);
    return (
      <div key={x.id} className={`pe-rij${x.id in w ? ' gewijzigd' : ''}${isWeg ? ' weg' : ''}`}>
        <span className="pe-naam"><b>{x.name}</b><small>{x.scope} · {x.category}{x.values.length ? ` · ${x.values.join('; ')}` : ''}</small></span>
        <span className="pe-waarde">
          <div className="ca-stand"><button type="button" disabled={isWeg} className={`enabled${aan ? ' on' : ''}`} onClick={() => setW({ ...w, [x.id]: true })}>Ingeschakeld</button><button type="button" disabled={isWeg} className={`disabled${!aan ? ' on' : ''}`} onClick={() => setW({ ...w, [x.id]: false })}>Uitgeschakeld</button></div>
          <button type="button" className="pe-weg" title={isWeg ? 'Toch houden' : 'Instelling weghalen (niet geconfigureerd)'} onClick={() => setWeg(isWeg ? weg.filter((y) => y !== x.id) : [...weg, x.id])}>{isWeg ? <RotateCcw size={14} /> : <Trash2 size={14} />}</button>
        </span>
      </div>);
  });
}

export function Toevoegen({ d, p, onKies }) {
  const [q, setQ] = useState('');
  const [l, setL] = useState([]);
  const [bezig, setBezig] = useState(false);
  const [keuze, setKeuze] = useState(null);
  const [waarde, setWaarde] = useState('');
  useEffect(() => { if (q.trim().length < 2) { setL([]); return undefined; } const t = setTimeout(() => { setBezig(true); api('in.setting.search', { kind: d.kind === 'gp' ? 'gp' : 'sc', q, platforms: d.platforms || '' }, { quiet: true }).then((r) => setL(r.results)).catch((e) => toast(e.message, 'e')).finally(() => setBezig(false)); }, 400); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = async (x) => {
    if (d.kind === 'gp') { onKies({ id: x.id, name: x.name, label: 'ingeschakeld' }); return; }
    setKeuze(x); setWaarde(x.kind === 'choice' ? x.default : (x.defaultValue ?? ''));
  };
  const voegToe = async () => {
    const r = await api('in.setting.instance', { setting: keuze, value: waarde }, { quiet: true }).catch((e) => { toast(e.message, 'e'); return null; });
    if (r) { onKies({ instance: r.instance, name: keuze.name, label: keuze.kind === 'choice' ? (keuze.options.find((o) => o.id === waarde)?.name || '') : String(waarde) }); setKeuze(null); }
  };
  return <div className="ap-blok">
    <b><Search size={14} /> Instelling zoeken {d.kind === 'gp' ? 'in de beheersjablonen (ADMX)' : `in de settings catalog${p.platform ? ` (${p.platform})` : ''}`}</b>
    <SearchBox value={q} onChange={setQ} placeholder="Bijv. camera, bluetooth, OneDrive, screensaver..." autoFocus />
    {bezig && <Loading text="Zoeken..." />}
    {keuze ? <div className="pe-keuze"><b>{keuze.name}</b>{keuze.desc && <small>{keuze.desc}</small>}
      {keuze.kind === 'choice' ? <select value={waarde} onChange={(e) => setWaarde(e.target.value)}>{keuze.options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
        : <input type={keuze.valueType === 'int' ? 'number' : 'text'} value={waarde} onChange={(e) => setWaarde(e.target.value)} />}
      <div className="btns"><Btn s onClick={() => setKeuze(null)}>Terug</Btn><Btn s v="p" icon={Plus} onClick={voegToe}>Toevoegen</Btn></div></div>
      : <div className="list" style={{ maxHeight: 260 }}>{l.map((x) => <div key={x.id} className="li" onClick={() => kies(x)}><span className="m"><b>{x.name}</b><small>{[x.category || x.scope, x.desc].filter(Boolean).join(' · ')}</small></span><Plus size={15} /></div>)}
        {q.trim().length >= 2 && !bezig && !l.length && <div className="li empty">Niets gevonden. Groepen en lijsten met onderdelen voeg je toe in het Intune-beheercentrum.</div>}</div>}
  </div>;
}

// Nieuw configuratieprofiel: settings catalog (platform + instellingen zoeken), leeg beheersjabloon (ADMX) of kopie van een bestaand profiel.
const PLATFORMS = [['windows10', 'Windows'], ['macOS', 'macOS'], ['iOS', 'iOS/iPadOS'], ['linux', 'Linux']];
export function NieuwProfiel({ profielen, close }) {
  const [mode, setMode] = useState('sc');
  const [naam, setNaam] = useState('');
  const [oms, setOms] = useState('');
  const [plat, setPlat] = useState('windows10');
  const [inst, setInst] = useState([]);
  const [van, setVan] = useState('');
  const kopieBron = (profielen || []).find((x) => `${x.kind}:${x.id}` === van);
  const klaar = naam.trim() && (mode === 'sc' ? inst.length > 0 : mode === 'copy' ? !!kopieBron : true);
  const maak = async () => {
    const body = { mode, name: naam.trim(), desc: oms, platform: plat, settings: inst.map((x) => x.instance), ...(mode === 'copy' ? { from: { kind: kopieBron.kind, id: kopieBron.id } } : {}) };
    const r = await act('in.profile.new', body, { msg: 'Profiel aanmaken in Intune...' });
    if (r) { toast(`Profiel '${naam.trim()}' aangemaakt. Wijs het nu toe aan groepen.`, 'g'); close(r); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Plus size={18} />Nieuw configuratieprofiel</h3>
      <div className="rk-pills" style={{ marginTop: 0 }}>{[['sc', 'Settings catalog'], ['copy', 'Kopie van bestaand profiel'], ['gp', 'Beheersjabloon (ADMX)']].map(([k, l]) =>
        <button type="button" key={k} className={mode === k ? 'on' : ''} onClick={() => setMode(k)}>{l}</button>)}</div>
      <div className="hint">{mode === 'sc' ? 'De moderne manier: kies het platform en zoek de instellingen die je wilt vastleggen (bijv. camera, BitLocker, OneDrive, schermvergrendeling).'
        : mode === 'copy' ? 'Maakt een kopie met dezelfde instellingen, bijvoorbeeld om een variant voor een andere groep te maken.' : 'Een leeg beheersjabloon; daarna voeg je via Instellingen bewerken de ADMX-instellingen toe.'}</div>
      <label className="f">Naam</label>
      <input value={naam} onChange={(e) => setNaam(e.target.value)} placeholder="Bijv. Windows - Basisbeveiliging" style={{ width: '100%' }} autoFocus />
      <label className="f">Omschrijving (optioneel)</label>
      <input value={oms} onChange={(e) => setOms(e.target.value)} style={{ width: '100%' }} />
      {mode === 'sc' && <>
        <label className="f">Platform</label>
        <div className="rk-pills" style={{ margin: 0 }}>{PLATFORMS.map(([k, l]) => <button type="button" key={k} className={plat === k ? 'on' : ''} onClick={() => { setPlat(k); setInst([]); }}>{l}</button>)}</div>
        <label className="f">Instellingen ({inst.length})</label>
        {inst.map((x, i) => <div key={i} className="li" style={{ cursor: 'default' }}><span className="m"><b>{x.name}</b><small>{x.label}</small></span>
          <Btn s icon={Trash2} onClick={() => setInst(inst.filter((_, j) => j !== i))} /></div>)}
        <Toevoegen d={{ kind: 'sc', platforms: plat }} p={{ platform: (PLATFORMS.find(([k]) => k === plat) || [])[1] }} onKies={(x) => setInst([...inst, x])} />
      </>}
      {mode === 'copy' && <>
        <label className="f">Kopie van</label>
        <select value={van} onChange={(e) => { setVan(e.target.value); const b = (profielen || []).find((x) => `${x.kind}:${x.id}` === e.target.value); if (b && !naam) setNaam(`${b.name} (kopie)`); }} style={{ width: '100%' }}>
          <option value="">Kies een profiel...</option>
          {(profielen || []).map((x) => <option key={`${x.kind}:${x.id}`} value={`${x.kind}:${x.id}`}>{x.name} ({x.platform} · {x.type})</option>)}
        </select>
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><Btn v="p" icon={Plus} disabled={!klaar} onClick={maak}>Aanmaken</Btn></div>
    </>);
}
