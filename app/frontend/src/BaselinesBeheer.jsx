// Baselines fase 2: catalogus met pakketten, normenkaders (NIS2, NEN 7510, IBP) en eigen baselines; eigen baseline samenstellen
// en een baseline vastleggen uit een voorbeeldklant (voorwaardelijke toegang, locaties, Intune-beleid). Backend: h_baselines.py.
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, BookOpen, Camera, Copy, Eye, Layers, Pencil, Plus, Rocket, Scale, Trash2 } from 'lucide-react';
import { api } from './api.js';
import { ask, Msg, toast } from './overlays.jsx';
import { Btn, Check, Chip, cx, Leeg, Loading, norm, SearchBox } from './ui.jsx';
import { beleidBekijken, klusKlaar, SOORT, StatusChip } from './baselinesDeel.jsx';

const Bolletjes = ({ n }) => <span className="bl-gewicht" title={`Gewicht ${n}: telt ${n}x in de score`}>{'●'.repeat(n)}<i>{'●'.repeat(3 - n)}</i></span>;

// ------------------------------------------------------------------------------------------ catalogus
export function Catalogus({ cat, ov, naarUitrollen, herlaad }) {
  const [open, setOpen] = useState('');
  const [modus, setModus] = useState(null);   // null | {soort: 'eigen', b?} | {soort: 'vastleggen', b?}
  const regel = Object.fromEntries(cat.rules.map((r) => [r.key, r]));
  if (modus?.soort === 'eigen') return <EigenEditor cat={cat} start={modus.b} kopie={modus.kopie} klaar={(id) => { setModus(null); herlaad(); if (id) setOpen(id); }} />;
  if (modus?.soort === 'vastleggen') return <Vastleggen cat={cat} ov={ov} doel={modus.b} klaar={(id) => { setModus(null); herlaad(); if (id) setOpen(id); }} />;
  const weg = async (b) => {
    const n = (ov?.customers || []).filter((k) => k.baselines.some((x) => x.id === b.id)).length;
    if (!await ask(`Eigen baseline '${b.name}' verwijderen?${n ? ` Hij is toegewezen aan ${n} klant(en); daar verdwijnt hij ook.` : ''} Bij de klanten verandert niets.`, 'Verwijderen', true)) return;
    await api('bl.eigen.weg', { id: b.id });
    toast('Eigen baseline verwijderd.', 'ok');
    herlaad();
  };
  const soorten = ['pakket', 'norm', 'eigen'];
  return (
    <>
      <div className="bl-balk">
        <span className="mu">Pakketten zijn de standaard van Justdata, normenkaders koppelen dezelfde onderdelen aan NIS2, NEN 7510 en het IBP-normenkader, eigen baselines stel je zelf samen of leg je vast uit een klant.</span>
        <span className="sp" />
        <Btn icon={Plus} onClick={() => setModus({ soort: 'eigen' })}>Eigen baseline</Btn>
        <Btn v="p" icon={Camera} onClick={() => setModus({ soort: 'vastleggen' })}>Vastleggen uit voorbeeldklant</Btn>
      </div>
      {soorten.map((s) => {
        const lijst = cat.baselines.filter((b) => b.kind === s);
        return (
          <section key={s} className="bl-soort">
            <h3>{SOORT[s]}</h3>
            {!lijst.length && s === 'eigen' && (
              <Leeg klein icon={Camera} titel="Nog geen eigen baselines" uitleg="Leg de inrichting van een goed ingerichte klant vast (voorwaardelijke toegang, locaties, Intune-beleid) en rol die uit naar andere klanten, of stel zelf onderdelen samen.">
                <Btn v="p" icon={Camera} onClick={() => setModus({ soort: 'vastleggen' })}>Vastleggen uit voorbeeldklant</Btn>
              </Leeg>)}
            <div className="bl-kaarten">
              {lijst.map((b) => {
                const keys = Object.keys(b.rules);
                const nPol = keys.filter((k) => regel[k]?.policy).length;
                return (
                  <div key={b.id} className="bl-kaart">
                    <div className="bl-kaart-kop">{s === 'norm' ? <Scale size={18} /> : s === 'eigen' ? <Camera size={18} /> : <Layers size={18} />}<h4>{b.name}</h4>
                      <Chip k="b">{keys.length} onderdelen</Chip>{nPol > 0 && <Chip k="o">{nPol} policies</Chip>}{b.manual?.length > 0 && <Chip k="mu">{b.manual.length} organisatorisch</Chip>}
                      <span className="sp" />
                      <Btn s onClick={() => setOpen(open === b.id ? '' : b.id)}>{open === b.id ? 'Verbergen' : 'Onderdelen'}</Btn>
                      {b.builtin ? <Btn s icon={Copy} title="Eigen baseline maken met deze onderdelen als begin" onClick={() => setModus({ soort: 'eigen', kopie: b })}>Kopie</Btn>
                        : <><Btn s icon={Pencil} onClick={() => setModus({ soort: 'eigen', b })}>Bewerken</Btn>
                          <Btn s icon={Camera} title="Meer policies uit een klant aan deze baseline toevoegen" onClick={() => setModus({ soort: 'vastleggen', b })}>Aanvullen</Btn>
                          <Btn s icon={Trash2} onClick={() => weg(b)} title="Verwijderen" aria-label="Verwijderen" /></>}
                      <Btn s v="p" icon={Rocket} onClick={() => naarUitrollen({ baseline: b.id })}>Uitrollen</Btn></div>
                    <p>{b.desc}</p>
                    {b.source && <p className="mu">Vastgelegd uit {b.source}{b.by ? ` door ${b.by}` : ''}.</p>}
                    <div className="bl-tel">{cat.products.map((p) => { const n = keys.filter((k) => regel[k]?.product === p).length; return n ? <span key={p}>{p}: <b>{n}</b></span> : null; })}</div>
                    {open === b.id && <Onderdelen b={b} regel={regel} cat={cat} />}
                  </div>);
              })}
            </div>
          </section>);
      })}
      <Msg kind="info">Gewicht (●) bepaalt hoe zwaar een onderdeel telt in de score. Onderdelen die niet in de licentie van een klant zitten, tellen bij die klant niet mee.</Msg>
    </>);
}

function Onderdelen({ b, regel, cat }) {
  const keys = Object.keys(b.rules);
  return (
    <div className="bl-regels">
      {cat.products.map((p) => { const l = keys.filter((k) => regel[k]?.product === p); return l.length ? (
        <section key={p}><h4>{p}</h4>
          {l.map((k) => { const r = regel[k]; return (
            <div key={k} className="bl-regel">
              <div className="bl-r1"><b>{r.title}</b>{b.refs?.[k] && <Chip k="b" title="Verwijzing in het normenkader">{b.refs[k]}</Chip>}<span className="sp" /><Bolletjes n={b.rules[k]} />
                {r.licText.map((t) => <Chip key={t} k="mu">{t.split(' (')[0]}</Chip>)}{!r.canFix && <Chip k="o">handmatig</Chip>}
                {r.policy && <Btn s icon={Eye} onClick={() => beleidBekijken(k)}>Bekijken</Btn>}</div>
              <div className="bl-r2">{r.what}</div><div className="bl-r3 mu">Medewerkers merken: {r.notice}</div>
              {r.warn?.length > 0 && <div className="bl-r3"><Chip k="o">let op</Chip> {r.warn.join(' ')}</div>}
              {r.manual && r.policy && <div className="bl-r3"><Chip k="r">niet over te zetten</Chip> {r.manual}</div>}
            </div>); })}
        </section>) : null; })}
      {b.manual?.length > 0 && (
        <section><h4>Organisatorische maatregelen <small className="mu">(per klant af te vinken, tellen niet mee in de score)</small></h4>
          {[...new Set(b.manual.map((m) => m.category))].map((c) => (
            <div key={c} className="bl-regel"><div className="bl-r1"><b>{c}</b></div>
              <ul className="bl-lijst">{b.manual.filter((m) => m.category === c).map((m) => <li key={m.key}>{m.title} {m.ref && <Chip k="b">{m.ref}</Chip>}</li>)}</ul></div>))}
        </section>)}
    </div>);
}

// ------------------------------------------------------------------------------------------ eigen baseline samenstellen
function EigenEditor({ cat, start, kopie, klaar }) {
  const regel = Object.fromEntries(cat.rules.map((r) => [r.key, r]));
  const bron = start || kopie;
  const [naam, setNaam] = useState(start?.name || (kopie ? `${kopie.name} (eigen)` : ''));
  const [desc, setDesc] = useState(start?.desc || kopie?.desc || '');
  const [regels, setRegels] = useState(() => Object.fromEntries(Object.entries(bron?.rules || {}).filter(([k]) => regel[k] && !regel[k].policy)));
  const [pols, setPols] = useState(() => Object.fromEntries((start?.policies || []).map((p) => [p.key, p.weight || 2])));
  const [q, setQ] = useState('');
  const [bezig, setBezig] = useState(false);
  const [fout, setFout] = useState('');
  const catalogus = cat.rules.filter((r) => !r.policy && (!q || norm(`${r.title} ${r.what} ${r.product}`).includes(norm(q))));
  const zet = (k, w) => setRegels((o) => { const n = { ...o }; if (w) n[k] = w; else delete n[k]; return n; });
  const begin = (id) => { const b = cat.baselines.find((x) => x.id === id); if (b) setRegels((o) => ({ ...o, ...Object.fromEntries(Object.entries(b.rules).filter(([k]) => regel[k] && !regel[k].policy)) })); };
  const opslaan = async () => {
    setBezig(true); setFout('');
    try {
      const r = await api('bl.eigen.opslaan', { id: start?.id, name: naam, desc, rules: regels, ...(start ? { policies: pols } : {}) });
      toast(start ? 'Eigen baseline opgeslagen.' : 'Eigen baseline gemaakt. Wijs hem toe of rol hem uit.', 'ok');
      klaar(r.id);
    } catch (e) { setFout(String(e.message || e)); setBezig(false); }
  };
  const n = Object.keys(regels).length + Object.keys(pols).length;
  return (
    <div className="bl-wiz">
      <div className="bl-balk"><Btn icon={ArrowLeft} onClick={() => klaar(null)}>Terug</Btn><h3 style={{ margin: 0 }}>{start ? `${start.name} bewerken` : 'Eigen baseline'}</h3></div>
      <div className="bl-velden">
        <label>Naam<input value={naam} onChange={(e) => setNaam(e.target.value)} placeholder="Bijv. Zorg - huisartsen" maxLength={80} autoFocus /></label>
        <label>Omschrijving<input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Voor welke klanten en waarom" maxLength={500} /></label>
        <label>Aanvullen met
          <select value="" onChange={(e) => begin(e.target.value)}><option value="">Kies een pakket of normenkader...</option>
            {cat.baselines.filter((b) => b.kind !== 'eigen').map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
      </div>
      {start?.policies?.length > 0 && (
        <section className="bl-regels"><h4>Vastgelegde policies <small className="mu">(uit {start.source || 'een voorbeeldklant'}; vinkje weg = uit de baseline)</small></h4>
          {start.policies.map((p) => (
            <div key={p.key} className={cx('bl-regel', !pols[p.key] && 'uit')}>
              <div className="bl-r1">
                <Check checked={!!pols[p.key]} onChange={() => setPols((o) => { const x = { ...o }; if (x[p.key]) delete x[p.key]; else x[p.key] = p.weight || 2; return x; })}>
                  <b>{regel[p.key]?.title || p.name}</b></Check><span className="sp" />
                {pols[p.key] > 0 && <GewichtKeuze w={pols[p.key]} zet={(w) => setPols((o) => ({ ...o, [p.key]: w }))} />}
                <Btn s icon={Eye} onClick={() => beleidBekijken(p.key)}>Bekijken</Btn></div>
              {p.skip && <div className="bl-r3"><Chip k="r">niet over te zetten</Chip> {p.skip}</div>}
            </div>))}
        </section>)}
      <div className="bl-balk"><SearchBox value={q} onChange={setQ} placeholder="Onderdeel zoeken..." /><span className="sp" />
        <span className="mu">{Object.keys(regels).length} van {cat.rules.filter((r) => !r.policy).length} onderdelen gekozen</span>
        <Btn s onClick={() => setRegels({})}>Niets</Btn></div>
      <div className="bl-regels">
        {cat.products.map((p) => { const l = catalogus.filter((r) => r.product === p); return l.length ? (
          <section key={p}><h4>{p} <small className="mu">({l.filter((r) => regels[r.key]).length} van {l.length})</small></h4>
            {l.map((r) => (
              <div key={r.key} className={cx('bl-regel', !regels[r.key] && 'uit')}>
                <div className="bl-r1"><Check checked={!!regels[r.key]} onChange={() => zet(r.key, regels[r.key] ? 0 : 2)}><b>{r.title}</b></Check>
                  {r.serious && <Chip k="r" title="Een nieuwe afwijking hiervan is ernstig">ernstig</Chip>}<span className="sp" />
                  {regels[r.key] > 0 && <GewichtKeuze w={regels[r.key]} zet={(w) => zet(r.key, w)} />}
                  {r.licText.map((t) => <Chip key={t} k="mu">{t.split(' (')[0]}</Chip>)}{!r.canFix && <Chip k="o">handmatig</Chip>}</div>
                <div className="bl-r3 mu">{r.what}</div>
              </div>))}
          </section>) : null; })}
      </div>
      {fout && <Msg kind="err">{fout}</Msg>}
      <div className="bl-wiz-voet"><Btn onClick={() => klaar(null)}>Annuleren</Btn><span className="sp" />
        <Btn v="p" disabled={bezig || naam.trim().length < 2 || !n} onClick={opslaan}>{bezig ? 'Opslaan...' : `Opslaan (${n} onderdelen)`}</Btn></div>
    </div>);
}

function GewichtKeuze({ w, zet }) {
  return (
    <span className="bl-gewkeuze" role="group" aria-label="Gewicht">
      {[1, 2, 3].map((n) => <button key={n} type="button" className={cx(n <= w && 'on')} onClick={() => zet(n)} title={['', 'Telt licht', 'Telt normaal', 'Telt zwaar'][n]}>●</button>)}
    </span>);
}

// ------------------------------------------------------------------------------------------ vastleggen uit een voorbeeldklant
function Vastleggen({ cat, ov, doel, klaar }) {
  const [tid, setTid] = useState('');
  const [q, setQ] = useState('');
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [regels, setRegels] = useState({});
  const [pols, setPols] = useState(new Set());
  const [naam, setNaam] = useState('');
  const [desc, setDesc] = useState('');
  const [bezig, setBezig] = useState(false);
  const klanten = (ov?.customers || []).filter((k) => k.access !== false && (!q || norm(`${k.name} ${k.domain}`).includes(norm(q))));
  useEffect(() => {
    if (!tid) return;
    setD(null); setFout('');
    api('bl.vastleggen.lijst', { tid }, { quiet: true }).then((r) => {
      setD(r);
      if (!doel) setRegels(Object.fromEntries(r.rules.filter((x) => x.status === 'ok').map((x) => [x.key, x.weight || 2])));
      setPols(new Set(r.policies.filter((p) => p.id && !p.note).map((p) => `${p.kind}|${p.id}`)));
      if (!doel) setNaam(`Zoals ${r.name}`);
    }).catch((e) => setFout(String(e.message || e)));
  }, [tid]); // eslint-disable-line react-hooks/exhaustive-deps
  const perSoort = useMemo(() => {
    const m = {};
    (d?.policies || []).forEach((p) => { (m[p.kindText] = m[p.kindText] || []).push(p); });
    return Object.entries(m);
  }, [d]);
  const vastleggen = async () => {
    setBezig(true);
    try {
      const k = await api('bl.vastleggen', { tid, id: doel?.id, name: naam, desc, rules: regels, policies: [...pols].map((x) => { const [kind, id] = x.split('|'); return { kind, id }; }) });
      const r = await klusKlaar(k, { kolommen: [['n', 'Vastgelegd'], ['warnText', 'Let op']] });
      const ok = (r?.resultaten || []).find((x) => x.ok);
      if (ok) { toast(`Vastgelegd: ${ok.n}. Bekijk de onderdelen en rol hem uit.`, 'ok'); klaar(ok.id); } else setBezig(false);
    } catch (e) { toast(String(e.message || e), 'e'); setBezig(false); }
  };
  if (!tid) {
    return (
      <div className="bl-wiz">
        <div className="bl-balk"><Btn icon={ArrowLeft} onClick={() => klaar(null)}>Terug</Btn><h3 style={{ margin: 0 }}>{doel ? `${doel.name} aanvullen` : 'Vastleggen uit voorbeeldklant'}</h3></div>
        <p>Kies een klant die goed is ingericht. De app leest voorwaardelijke toegang, benoemde locaties, Intune-beleid (settings catalog, compliance, configuratieprofielen, beheersjablonen) en welke onderdelen uit de catalogus in orde zijn. Er verandert niets bij die klant.</p>
        <Msg kind="info">Groepen, locaties en authenticatiesterktes worden op naam bewaard, niet op id. Bij het uitrollen zoekt de app ze bij elke klant op naam; een ontbrekende groep wordt als lege beveiligingsgroep aangemaakt (vul de leden aan). Losse gebruikers vallen weg, behalve dat het noodaccount en de Justdata-beheerders altijd worden uitgesloten.</Msg>
        <div className="bl-balk"><SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." /></div>
        <div className="wu-kader" style={{ maxHeight: '52vh' }}>
          <table className="vastkop"><thead><tr><th>Klant</th><th>Licentie</th><th>Baselines</th></tr></thead>
            <tbody>{klanten.map((k) => (
              <tr key={k.id} className="klik" onClick={() => setTid(k.id)}><td><b>{k.name}</b><small className="bl-sub">{k.domain}</small></td><td>{k.product || '-'}</td>
                <td>{k.baselines.map((x) => <Chip key={x.id} k="b">{x.name}</Chip>)}</td></tr>))}</tbody></table>
        </div>
      </div>);
  }
  const nPol = pols.size;
  const nReg = Object.keys(regels).length;
  return (
    <div className="bl-wiz">
      <div className="bl-balk"><Btn icon={ArrowLeft} onClick={() => setTid('')}>Andere klant</Btn><h3 style={{ margin: 0 }}>{d ? `Vastleggen uit ${d.name}` : 'Klant lezen...'}</h3>
        {d?.product && <Chip k="mu">{d.product}</Chip>}</div>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text="Inrichting van de klant lezen (dit duurt even)..." /> : (
        <>
          {!doel && (
            <div className="bl-velden">
              <label>Naam van de baseline<input value={naam} onChange={(e) => setNaam(e.target.value)} maxLength={80} /></label>
              <label>Omschrijving<input value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={500} placeholder="Voor welke klanten" /></label>
            </div>)}
          {doel && <Msg kind="info">De gekozen policies komen bij <b>{doel.name}</b>. Een policy met dezelfde soort en naam wordt vervangen.</Msg>}
          <section className="bl-regels"><h4>Policies <small className="mu">({nPol} gekozen)</small></h4>
            {!perSoort.length && <p className="mu">Geen policies gevonden (of de licentie van deze klant heeft geen Entra ID P1 / Intune).</p>}
            {perSoort.map(([s, l]) => (
              <div key={s} className="bl-polgroep"><h5>{s}</h5>
                {l.map((p, i) => p.error ? <Msg key={i} kind="warn">Niet gelezen: {p.error}</Msg> : (
                  <div key={p.id} className={cx('bl-regel', !pols.has(`${p.kind}|${p.id}`) && 'uit')}>
                    <div className="bl-r1"><Check checked={pols.has(`${p.kind}|${p.id}`)} onChange={() => setPols((o) => { const x = new Set(o); const k = `${p.kind}|${p.id}`; x.has(k) ? x.delete(k) : x.add(k); return x; })}><b>{p.name}</b></Check>
                      {p.state && <Chip k={p.state === 'enabled' ? 'g' : p.state === 'disabled' ? 'mu' : 'o'}>{p.state === 'enabled' ? 'aan' : p.state === 'disabled' ? 'uit' : 'alleen rapporteren'}</Chip>}
                      {p.kind !== 'loc' && !p.assigned && p.kind !== 'ca' && <Chip k="mu">niet toegewezen</Chip>}</div>
                    {p.note && <div className="bl-r3 mu">{p.note}</div>}
                  </div>))}
              </div>))}
          </section>
          <section className="bl-regels"><h4>Onderdelen uit de catalogus <small className="mu">(wat bij deze klant in orde is, staat aan; {nReg} gekozen)</small></h4>
            {cat.products.map((p) => { const l = d.rules.filter((r) => r.product === p && r.status !== 'nvt'); return l.length ? (
              <details key={p} className="bl-vb"><summary><b>{p}</b> <small className="mu">{l.filter((r) => regels[r.key]).length} van {l.length}</small></summary>
                {l.map((r) => (
                  <div key={r.key} className={cx('bl-regel', !regels[r.key] && 'uit')}>
                    <div className="bl-r1"><Check checked={!!regels[r.key]} onChange={() => setRegels((o) => { const x = { ...o }; if (x[r.key]) delete x[r.key]; else x[r.key] = r.weight || 2; return x; })}><b>{r.title}</b></Check>
                      <span className="sp" /><StatusChip s={r.status} /></div>
                    <div className="bl-r3 mu">{r.text}</div>
                  </div>))}
              </details>) : null; })}
          </section>
          <div className="bl-wiz-voet"><Btn onClick={() => klaar(null)}>Annuleren</Btn><span className="sp" />
            <Btn v="p" icon={BookOpen} disabled={bezig || (!nPol && !nReg) || (!doel && naam.trim().length < 2)} onClick={vastleggen}>{bezig ? 'Vastleggen...' : `Vastleggen (${nPol} policies, ${nReg} onderdelen)`}</Btn></div>
        </>)}
    </div>);
}
