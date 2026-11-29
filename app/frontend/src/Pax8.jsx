// Pax8: actuele licentieprijzen (maand en jaar) gekoppeld aan de Autotask-diensten en per klant de Pax8-abonnementen naast het
// contract. De app bestelt niets in Pax8. Instellingen > Pax8 (koppeling en diensten) en het bedrijfsvenster (per klant).
import { useEffect, useRef, useState } from 'react';
import { ArrowRightLeft, CheckCircle2, Link2, RefreshCw, Search, Unlink } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Loading } from './ui.jsx';

const eur = (n) => (n == null || n === '' ? '-' : `€ ${Number(n).toFixed(2)}`);
const TERMEN_KORT = { month: 'maand', year: 'jaar', yearUpfront: 'jaar vooraf' };

export function Pax8Koppeling() {
  const [s, setS] = useState(null);
  const [v, setV] = useState({ id: '', secret: '' });
  const laad = () => api('px.status', {}, { quiet: true }).then(setS).catch(() => setS({ configured: false }));
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  const bewaar = async () => { if (await act('px.keys.set', v, { msg: 'Pax8-koppeling controleren...' })) { toast('Pax8 gekoppeld.', 'g'); setV({ id: '', secret: '' }); laad(); } };
  const weg = async () => { if (await ask('Pax8 ontkoppelen?', 'Ontkoppelen', true) && await act('px.keys.delete', {}, { msg: 'Ontkoppelen...' })) laad(); };
  return (
    <div className="card" style={{ padding: 18 }}>
      <h3 style={{ marginTop: 0 }}><Link2 size={18} /> Pax8</h3>
      <div className="hint" style={{ marginTop: 0 }}>Actuele inkoop- en verkoopprijzen van licenties (maand- en jaartermijn) voor de Autotask-diensten, contracten en het samenstellen van een contract; per klant wat er in Pax8 loopt. De app bestelt niets in Pax8. API-sleutel: Pax8 &gt; Integrations &gt; API credentials &gt; Create API credential.</div>
      {s.configured ? <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip><span className="hint" style={{ margin: 0 }}>{s.mapped} dienst(en) gekoppeld{s.lastSync ? ` · prijzen bijgewerkt ${s.lastSync}` : ''}</span>{s.admin && <Btn s onClick={weg}>Ontkoppelen</Btn>}</div>
        : !s.admin ? <Msg kind="info">Alleen de app-beheerder kan Pax8 koppelen.</Msg> : (
          <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div><label className="f">Client ID</label><input value={v.id} onChange={(e) => setV({ ...v, id: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
            <div><label className="f">Client secret</label><input type="password" value={v.secret} onChange={(e) => setV({ ...v, secret: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
            <Btn v="p" icon={CheckCircle2} disabled={!v.id || !v.secret} onClick={bewaar}>Koppelen</Btn>
          </div>)}
    </div>);
}

export function Pax8Diensten() {
  const [d, setD] = useState(null);
  const [alles, setAlles] = useState(false);
  const [inst, setInst] = useState(null);
  const laad = () => api('px.diensten', { all: alles }, { quiet: true }).then((r) => { setD(r); setInst(r.settings || null); }).catch((e) => setD({ error: e.message, services: [] }));
  useEffect(() => { setD(null); laad(); }, [alles]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Card title="Diensten en licenties" icon={ArrowRightLeft}><Loading text="Diensten en Pax8-prijzen ophalen..." /></Card>;
  if (d.configured === false) return null;
  const voorstellen = d.services.filter((x) => !x.map && x.suggest);
  const koppel = async (items) => { if (await act('px.koppel', { items }, { msg: 'Koppelen...' })) { toast('Opgeslagen.', 'g'); laad(); } };
  const kies = async (x) => {
    const r = await openModal((close) => <ProductKiezen x={x} close={close} />, { wide: true });
    if (r) koppel([{ serviceId: x.id, ...r }]);
  };
  const bijwerken = async (contracts, ids) => {
    if (contracts && !await ask('Ook de prijs op alle lopende contracten van klanten gelijkzetten aan Pax8? Dat verandert wat klanten vanaf nu betalen voor deze licenties.', 'Ook contracten', true)) return;
    const r = await act('px.bijwerken', { contracts, ids }, { msg: 'Prijzen overnemen uit Pax8...' });
    if (r) { toast(`${r.services} dienst(en)${contracts ? ` en ${r.contracts} contractregel(s)` : ''} bijgewerkt.${r.errors.length ? ` Niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(); }
  };
  const zetInst = async (n) => { setInst(n); await act('px.instellingen', { settings: n }, { quiet: true, nobusy: true }); };
  const afwijkend = d.services.filter((x) => x.map && x.differs).length;
  return (
    <Card title="Diensten en licenties (Pax8)" icon={ArrowRightLeft} right={<div className="btns">
      <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Vernieuwen</Btn>
      {d.canEdit && <Btn s v="p" onClick={() => bijwerken(false)}>Prijzen nu overnemen</Btn>}
      {d.canEdit && <Btn s onClick={() => bijwerken(true)}>+ ook op lopende contracten</Btn>}</div>}>
      <div className="hint" style={{ marginTop: 0 }}>Koppel elke licentiedienst in Autotask aan het Pax8-product en de termijn (maand of jaar). Daarna houdt de app inkoop- en verkoopprijs gelijk aan Pax8{d.lastSync ? ` (laatst ${d.lastSync})` : ''}, ook bij het samenstellen van contracten en bij licentie afronden.</div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.canEdit && inst && <div className="row" style={{ gap: 18, flexWrap: 'wrap', alignItems: 'center', margin: '6px 0 10px' }}>
        <Check checked={inst.autoServices} onChange={(v) => zetInst({ ...inst, autoServices: v })}>Elke dag automatisch de dienstprijzen bijwerken</Check>
        <Check checked={inst.autoContracts} disabled={!inst.autoServices} onChange={(v) => zetInst({ ...inst, autoContracts: v })}>ook op lopende contracten</Check>
        <span>Verkoopprijs: <select value={inst.verkoop} onChange={(e) => zetInst({ ...inst, verkoop: e.target.value })} style={{ width: 'auto' }}>
          <option value="srp">adviesprijs van Pax8</option><option value="marge">inkoop + marge</option></select></span>
        {inst.verkoop === 'marge' && <span><input type="number" value={inst.marge} onChange={(e) => setInst({ ...inst, marge: e.target.value })} onBlur={() => zetInst(inst)} style={{ width: 70 }} /> %</span>}
      </div>}
      {d.canEdit && voorstellen.length > 0 && <Msg kind="info">{voorstellen.length} voorstel(len) op naam. <button className="linkknop" onClick={() => koppel(voorstellen.map((x) => ({ serviceId: x.id, ...x.suggest })))}>Alle voorstellen overnemen</button></Msg>}
      {afwijkend > 0 && <Msg kind="warn">{afwijkend} gekoppelde dienst(en) wijken af van Pax8.</Msg>}
      <div style={{ overflow: 'auto' }}>
        <table className="vastkop">
          <thead><tr><th>Dienst in Autotask</th><th>Pax8-product</th><th>Termijn</th><th>Inkoop Autotask / Pax8</th><th>Verkoop Autotask / Pax8</th><th /></tr></thead>
          <tbody>{d.services.map((x) => {
            const m = x.map || x.suggest;
            return (
              <tr key={x.id} style={x.differs ? { background: '#fff6e8' } : undefined}>
                <td><b>{x.name}</b></td>
                <td>{m ? <>{m.productName}{!x.map && <Chip k="o">voorstel</Chip>}</> : <span className="hint">niet gekoppeld</span>}{x.pax8Error && <div className="hint" style={{ color: 'var(--rd)' }}>{x.pax8Error}</div>}</td>
                <td>{m && d.canEdit ? <select value={m.term} onChange={(e) => koppel([{ serviceId: x.id, productId: m.productId, productName: m.productName, term: e.target.value }])} style={{ width: 'auto' }}>
                  {Object.entries(d.terms).map(([k, l]) => <option key={k} value={k} disabled={x.pax8 && !x.pax8.terms.includes(k)}>{l}</option>)}</select> : m ? d.terms[m.term] : ''}
                  {x.pax8 && !x.pax8.found && <div className="hint" style={{ color: 'var(--rd)' }}>geen prijs voor deze termijn</div>}</td>
                <td>{eur(x.cost)} / <b>{eur(x.pax8?.buy)}</b></td>
                <td>{eur(x.price)} / <b>{eur(x.pax8?.sell)}</b></td>
                <td style={{ whiteSpace: 'nowrap' }}>{d.canEdit && <>
                  {!x.map && x.suggest && <Btn s v="p" onClick={() => koppel([{ serviceId: x.id, ...x.suggest }])}>Koppelen</Btn>}
                  <Btn s icon={Search} onClick={() => kies(x)} title="Ander Pax8-product kiezen" />
                  {x.map && x.differs && <Btn s onClick={() => bijwerken(false, [x.id])}>Overnemen</Btn>}
                  {x.map && <Btn s icon={Unlink} onClick={() => koppel([{ serviceId: x.id, productId: null }])} title="Ontkoppelen" />}</>}</td>
              </tr>);
          })}</tbody>
        </table>
      </div>
      {!d.services.length && <div className="hint">Nog geen gekoppelde diensten en geen voorstellen. <button className="linkknop" onClick={() => setAlles(true)}>Alle diensten tonen</button></div>}
      {d.services.length > 0 && !alles && <button className="linkknop" onClick={() => setAlles(true)}>Ook diensten zonder voorstel tonen (om handmatig te koppelen)</button>}
    </Card>);
}

function ProductKiezen({ x, close }) {
  const [q, setQ] = useState(x.name.replace(/\(.*?\)/g, '').trim());
  const [res, setRes] = useState(null);
  const [term, setTerm] = useState((x.map || x.suggest || {}).term || 'year');
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (q.trim().length < 2) { setRes([]); return undefined; }
    tm.current = setTimeout(() => api('px.producten', { q: q.trim() }, { quiet: true }).then((r) => setRes(r.products)).catch(() => setRes([])), 350);
    return () => clearTimeout(tm.current);
  }, [q]);
  return (
    <>
      <h3>Pax8-product voor: {x.name}</h3>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in Pax8 (naam, leverancier, SKU)..." /></div>
      <div className="btns" style={{ margin: '8px 0' }}>Termijn: {['month', 'year', 'yearUpfront'].map((t) => <Btn key={t} s v={term === t ? 'p' : ''} onClick={() => setTerm(t)}>{TERMEN_KORT[t]}</Btn>)}</div>
      {!res ? <Loading /> : <div className="list" style={{ maxHeight: 340 }}>{res.map((p) => (
        <div key={p.id} className="li" onClick={() => close({ productId: p.id, productName: p.name, term })}><span className="m"><b>{p.name}</b><small>{[p.vendor, p.sku].filter(Boolean).join(' · ')}</small></span></div>))}
        {!res.length && <div className="li empty">Niets gevonden.</div>}</div>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

// Bedrijfsvenster: wat loopt er in Pax8, en klopt het contract?
export function Pax8Klant({ companyId, companyName }) {
  const [d, setD] = useState(null);
  const [cid, setCid] = useState(null);
  const laad = (c) => api('px.klant', { companyId, companyName, contractId: c || null }, { quiet: true }).then((r) => { setD(r); setCid(r.contractId); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(null); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || d.configured === false) return null;
  if (d.error) return <Msg kind="warn">Pax8: {d.error}</Msg>;
  if (!d.company) {
    return (
      <Card title="Licenties volgens Pax8" icon={ArrowRightLeft}>
        <div className="hint" style={{ marginTop: 0 }}>Deze klant is in Pax8 niet op naam gevonden.</div>
        {(d.candidates || []).length > 0 && <div className="btns">{d.candidates.map((x) => <Btn key={x.id} s onClick={async () => { if (await act('px.klant.koppel', { companyId, pax8Id: x.id }, { msg: 'Koppelen...' })) laad(null); }}>Koppelen aan {x.name}</Btn>)}</div>}
      </Card>);
  }
  const verschil = (d.subscriptions || []).filter((x) => x.delta && x.serviceId);
  const gelijk = async () => {
    if (!await ask(`Aantallen op het contract gelijkzetten aan Pax8?\n\n${verschil.map((x) => `${x.product} (${x.termLabel}): ${x.contractQty} -> ${x.qty}`).join('\n')}`, 'Gelijkzetten')) return;
    const r = await act('px.gelijkzetten', { contractId: cid, items: verschil.map((x) => ({ serviceId: x.serviceId, delta: x.delta, name: x.product })) }, { msg: 'Contract aanpassen...' });
    if (r) { toast(`${r.ok} dienst(en) aangepast.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(cid); }
  };
  return (
    <Card title={`Licenties volgens Pax8 (${d.company.name})`} icon={ArrowRightLeft} right={<div className="btns">
      {d.contracts.length > 1 && <select value={cid || ''} onChange={(e) => laad(+e.target.value)} style={{ width: 'auto' }}>{d.contracts.map((k) => <option key={k.id} value={k.id}>{k.name}{k.default ? ' (standaard)' : ''}</option>)}</select>}
      {d.canEdit && verschil.length > 0 && cid && <Btn s v="p" onClick={gelijk}>Contract gelijkzetten ({verschil.length})</Btn>}</div>}>
      {verschil.length > 0 ? <Msg kind="warn">{verschil.length} licentie(s) wijken af tussen Pax8 en het contract.</Msg> : <div className="hint" style={{ marginTop: 0 }}>Pax8 en het contract komen overeen.</div>}
      <table className="vastkop"><thead><tr><th>Licentie</th><th>Termijn</th><th>Pax8</th><th>Contract</th><th>Inkoop / verkoop</th></tr></thead>
        <tbody>{(d.subscriptions || []).map((x) => (
          <tr key={x.id} style={x.delta ? { background: '#fff6e8' } : undefined}>
            <td><b>{x.product}</b>{!x.mapped && <div className="hint">geen Autotask-dienst gekoppeld (Instellingen &gt; Pax8)</div>}{x.status && x.status !== 'Active' && <Chip k="mu">{x.status}</Chip>}</td>
            <td>{x.termLabel}{x.end ? <div className="hint">tot {x.end}</div> : null}</td>
            <td>{x.qty}</td><td>{x.mapped ? x.contractQty : '-'}{x.delta ? <Chip k="o">{x.delta > 0 ? '+' : ''}{x.delta}</Chip> : null}</td>
            <td>{eur(x.cost)} / {eur(x.price)}</td>
          </tr>))}</tbody></table>
      {!(d.subscriptions || []).length && <div className="hint">Geen lopende abonnementen in Pax8.</div>}
    </Card>);
}
