// Pax8: actuele licentieprijzen (maand en jaar) gekoppeld aan de Autotask-diensten en per klant de Pax8-abonnementen naast het
// contract. Bestellen gaat in Pax8 > Bestellen (Pax8Inkoop.jsx). Instellingen > Pax8 (koppeling en diensten) en het bedrijfsvenster (per klant).
import { useEffect, useRef, useState } from 'react';
import { Archive, ArrowRightLeft, CheckCircle2, Link2, Plus, RefreshCw, Search } from 'lucide-react';
import { act, api } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Loading, MeerMenu } from './ui.jsx';

const eur = (n) => (n == null || n === '' ? '-' : `€ ${Number(n).toFixed(2).replace('.', ',')}`);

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
      <div className="hint" style={{ marginTop: 0 }}>Actuele inkoop- en verkoopprijzen van licenties (maand- en jaartermijn) voor de Autotask-diensten, contracten en het samenstellen van een contract; per klant wat er in Pax8 loopt. Bestellen, ophogen en opzeggen doe je bij Pax8 in het menu. API-sleutel: Pax8 &gt; Integrations &gt; API credentials &gt; Create API credential.</div>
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
  const [inst, setInst] = useState(null);
  const bewaard = useRef(null);   // laatste instellingen die de server kent: daarnaar terug als bewaren mislukt
  const [q, setQ] = useState('');
  const laad = (fresh) => api('px.licenties', { fresh: !!fresh }, { quiet: true }).then((r) => { setD(r); setInst(r.settings || null); bewaard.current = r.settings || null; }).catch((e) => setD({ error: e.message, products: [] }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Card title="Licenties en prijzen (Pax8)" icon={ArrowRightLeft}><Loading text="Pax8-producten, prijzen en abonnementen ophalen..." /></Card>;
  if (d.configured === false) return null;
  const koppel = async (items) => { if (await act('px.koppel', { items }, { msg: 'Koppelen...' })) laad(); };
  const nieuwe = async (p, t) => {
    const r = await act('px.dienst.nieuw', { productId: p.id, productName: p.name, term: t.term }, { msg: 'Autotask-dienst aanmaken...' });
    if (r) { toast(`Dienst ${r.name} aangemaakt en gekoppeld.`, 'g'); laad(true); }
  };
  const bijwerken = async (contracts, ids) => {
    if (contracts && !await ask('Ook de prijs op alle lopende contracten van klanten gelijkzetten aan Pax8? Dat verandert wat klanten vanaf nu betalen voor deze licenties.', 'Ook contracten', true)) return;
    const r = await act('px.bijwerken', { contracts, ids }, { msg: 'Prijzen overnemen uit Pax8...' });
    if (r) { toast(`${r.services} dienst(en)${contracts ? ` en ${r.contracts} contractregel(s)` : ''} bijgewerkt.${r.errors.length ? ` Niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); if (r.notes?.length) toast(`Let op: ${r.notes.slice(0, 3).join('; ')}`, 'o'); laad(true); }
  };
  const zetInst = async (n) => {
    setInst(n);
    const r = await act('px.instellingen', { settings: n }, { nobusy: true });
    if (r) bewaard.current = r.settings; else setInst(bewaard.current);
  };
  const toevoegen = async () => {
    const r = await openModal((close) => <ProductKiezen close={close} />, { wide: true });
    if (!r) return;
    const x = await act('px.product.toevoegen', { id: r.productId, name: r.productName }, { msg: 'Product toevoegen en diensten aanmaken...' });
    if (!x) return;
    toast(`${r.productName} toegevoegd${x.created.length ? `, ${x.created.length} Autotask-dienst(en) aangemaakt` : ''}.${x.errors?.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors?.length ? 'e' : 'g');
    laad();
  };
  const voorstellen = d.products.flatMap((p) => p.terms.filter((t) => !t.service && t.suggest).map((t) => ({ serviceId: t.suggest.id, productId: p.id, productName: p.name, term: t.term })));
  const afwijkend = d.products.reduce((n, p) => n + p.terms.filter((t) => t.differs).length, 0);
  const lijst = d.products.filter((p) => !q || p.name.toLowerCase().includes(q.toLowerCase()));
  return (
    <Card title="Licenties en prijzen (Pax8)" icon={ArrowRightLeft} right={<div className="btns">
      <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
      {d.canEdit && <Btn s v="p" onClick={() => bijwerken(false)}>Prijzen nu overnemen</Btn>}
      {/* v2.159: de minder gebruikte acties onder Meer */}
      {d.canEdit && <MeerMenu items={[
        { icon: Plus, label: 'Pax8-product toevoegen', onClick: toevoegen },
        { icon: RefreshCw, label: 'Prijzen ook op lopende contracten', onClick: () => bijwerken(true) },
        { icon: CheckCircle2, label: 'Alles aanmaken in Autotask', title: 'Voor elk product en elke termijn de ontbrekende Autotask-dienst aanmaken met de Pax8-prijzen', onClick: async () => { const r = await act('px.alles.aanmaken', {}, { msg: 'Diensten aanmaken en koppelen in Autotask...' }); if (r) { toast(`${r.done} dienst(en) aangemaakt of gekoppeld.${r.errors.length ? ` Niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(true); } } },
        { icon: Archive, label: 'Opruimen', title: 'Oude testdiensten van Pax8 en losse licentiediensten die nergens bij horen op inactief zetten', onClick: async () => { if (await opruimen()) laad(true); } },
      ]} />}</div>}>
      <div className="hint" style={{ marginTop: 0 }}>De Pax8-producten die jullie afnemen (uit de abonnementen van alle klanten), elk met de drie termijnen: <b>maand-maand</b> (maandelijks opzegbaar), <b>maand-jaar</b> (jaarcontract, maandelijks gefactureerd) en <b>jaar-jaar</b> (jaarcontract, jaarlijks vooraf; de goedkoopste). Koppel elke termijn aan een eigen Autotask-dienst of laat de app die aanmaken; daarna blijven inkoop en verkoop gelijk aan Pax8{d.lastSync ? ` (laatst ${d.lastSync})` : ''}.</div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.canEdit && inst && <div className="row" style={{ gap: 18, flexWrap: 'wrap', alignItems: 'center', margin: '6px 0 10px' }}>
        <Check checked={inst.autoServices} onChange={(v) => zetInst({ ...inst, autoServices: v })}>Elke dag automatisch de dienstprijzen bijwerken</Check>
        <Check checked={inst.autoContracts} disabled={!inst.autoServices} onChange={(v) => zetInst({ ...inst, autoContracts: v })}>ook op lopende contracten</Check>
        <span>Verkoopprijs: <select value={inst.verkoop} onChange={(e) => zetInst({ ...inst, verkoop: e.target.value })} style={{ width: 'auto' }}>
          <option value="srp">adviesprijs van Pax8</option><option value="marge">inkoop + marge</option></select></span>
        {inst.verkoop === 'marge' && <span><input type="number" value={inst.marge} onChange={(e) => setInst({ ...inst, marge: e.target.value })} onBlur={() => zetInst(inst)} style={{ width: 70 }} /> %</span>}
      </div>}
      {d.canEdit && voorstellen.length > 0 && <Msg kind="info">{voorstellen.length} Autotask-dienst(en) gevonden met dezelfde naam en termijn. <button className="linkknop" onClick={() => koppel(voorstellen)}>Alle voorstellen koppelen</button></Msg>}
      {afwijkend > 0 && <Msg kind="warn">{afwijkend} gekoppelde dienst(en) wijken af van Pax8: klik op Prijzen nu overnemen.</Msg>}
      <div style={{ width: 320, margin: '4px 0 8px' }}><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product..." style={{ width: '100%' }} /></div>
      <div style={{ overflow: 'auto' }}>
        <table className="vastkop px-tabel">
          <thead><tr><th>Pax8-product / termijn</th><th>Inkoop</th><th>Verkoop</th><th>Bij klanten</th><th>Autotask-dienst</th><th /></tr></thead>
          <tbody>{lijst.map((p) => [
            <tr key={p.id} className="px-product"><td colSpan={6}><b>{p.name}</b>{p.total ? <span className="hint" style={{ margin: '0 0 0 8px' }}>{p.total} in gebruik</span> : null}
              {p.error && <span className="hint" style={{ color: 'var(--rd)', marginLeft: 8 }}>{p.error}</span>}
              {p.extra && d.canEdit && <button className="linkknop" style={{ marginLeft: 8 }} onClick={async () => { if (await act('px.product.toevoegen', { id: p.id, remove: true }, { msg: 'Uit de lijst halen...' })) laad(); }}>uit de lijst</button>}</td></tr>,
            ...p.terms.map((t) => (
              <tr key={`${p.id}-${t.term}`} style={t.differs ? { background: '#fff6e8' } : undefined}>
                <td style={{ paddingLeft: 22 }}>{t.label}{!t.found && <div className="hint" style={{ color: 'var(--rd)', margin: 0 }}>Pax8 heeft voor deze termijn geen prijs</div>}</td>
                <td>{eur(t.buy)} {t.perYear ? 'per jaar' : 'p/m'}{t.perYear && t.buyMonth != null && <div className="hint" style={{ margin: 0 }}>omgerekend {eur(t.buyMonth)} p/m</div>}{t.service && <div className="hint" style={{ margin: 0 }}>Autotask {eur(t.service.cost)}</div>}</td>
                <td><b>{eur(t.sell)}</b> {t.perYear ? 'per jaar' : 'p/m'}{t.perYear && t.sellMonth != null && <div className="hint" style={{ margin: 0 }}>omgerekend {eur(t.sellMonth)} p/m</div>}{t.service && <div className="hint" style={{ margin: 0 }}>Autotask {eur(t.service.price)}</div>}</td>
                <td>{t.qty ? `${t.qty} (${t.customers} klant${t.customers === 1 ? '' : 'en'})` : '-'}</td>
                <td>{d.canEdit ? (
                  <select value={t.service ? t.service.id : ''} onChange={(e) => koppel([{ serviceId: e.target.value ? +e.target.value : (t.service || {}).id, productId: e.target.value ? p.id : null, productName: p.name, term: t.term }])} style={{ width: 300 }}>
                    <option value="">{t.service ? 'Ontkoppelen' : 'Niet gekoppeld'}</option>
                    {t.suggest && !t.service && <option value={t.suggest.id}>Voorstel: {t.suggest.name}</option>}
                    {d.services.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                  </select>) : (t.service ? t.service.name : <span className="hint">niet gekoppeld</span>)}</td>
                <td style={{ whiteSpace: 'nowrap' }}>{d.canEdit && <>
                  {!t.service && t.suggest && <Btn s onClick={() => koppel([{ serviceId: t.suggest.id, productId: p.id, productName: p.name, term: t.term }])}>Koppelen</Btn>}
                  {!t.service && t.found && <Btn s onClick={() => nieuwe(p, t)} title={`Autotask-dienst '${p.name} (${t.short})' aanmaken met deze prijzen`}>Dienst aanmaken</Btn>}
                  {t.service && t.differs && <Btn s onClick={() => bijwerken(false, [t.service.id])}>Overnemen</Btn>}</>}</td>
              </tr>))])}</tbody>
        </table>
      </div>
      {!d.products.length && <div className="hint">Geen lopende Pax8-abonnementen gevonden. Voeg producten toe met 'Pax8-product toevoegen'.</div>}
    </Card>);
}

async function opruimen() {
  const r = await act('px.opruimen', {}, { msg: 'Diensten in Autotask nalopen...' });
  if (!r) return false;
  const lijst = r.candidates || [];
  if (!lijst.length) { toast('Niets op te ruimen: alle licentiediensten in Autotask horen bij de afspraak.', 'g'); return false; }
  const ids = await openModal((close) => <Opruimen lijst={lijst} close={close} />, { wide: true });
  if (!ids || !ids.length) return false;
  const x = await act('px.opruimen', { doen: true, ids }, { msg: 'Op inactief zetten in Autotask...' });
  if (x) toast(`${x.done} dienst(en) op inactief gezet.${x.errors.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors.length ? 'e' : 'g');
  return !!x;
}

function Opruimen({ lijst, close }) {
  const vrij = lijst.filter((x) => !x.onContract);
  const [sel, setSel] = useState(vrij.map((x) => x.id));
  return (
    <>
      <h3>Licentiediensten opruimen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Deze Autotask-diensten lijken op licenties, maar zijn niet aan Pax8 gekoppeld en volgen niet de afspraak (bijv. oude testsyncs van Pax8). Ze gaan op <b>inactief</b> (omkeerbaar in Autotask) en verdwijnen uit de app. Diensten die nog op een lopend contract staan worden niet aangeraakt.</div>
      <div className="list" style={{ maxHeight: 380 }}>{lijst.map((x) => (
        <label key={x.id} className="li" style={{ cursor: x.onContract ? 'default' : 'pointer' }}>
          <input type="checkbox" disabled={x.onContract} checked={sel.includes(x.id)} onChange={(e) => setSel((s) => (e.target.checked ? [...s, x.id] : s.filter((y) => y !== x.id)))} />
          <span className="m"><b>{x.name}</b>{x.onContract && <small>staat nog op een lopend contract: blijft staan</small>}</span></label>))}</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!sel.length} onClick={() => close(sel)}>{sel.length} op inactief zetten</button></div>
    </>);
}

function ProductKiezen({ close }) {
  const [q, setQ] = useState('');
  const [res, setRes] = useState([]);
  const tm = useRef(null);
  useEffect(() => {
    clearTimeout(tm.current);
    if (q.trim().length < 2) { setRes([]); return undefined; }
    tm.current = setTimeout(() => api('px.producten', { q: q.trim() }, { quiet: true }).then((r) => setRes(r.products)).catch(() => setRes([])), 350);
    return () => clearTimeout(tm.current);
  }, [q]);
  return (
    <>
      <h3>Pax8-product toevoegen</h3>
      <div className="ts-zoek"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in Pax8 (naam, leverancier, SKU)..." /></div>
      <div className="list" style={{ maxHeight: 340, marginTop: 6 }}>{res.map((p) => (
        <div key={p.id} className="li" onClick={() => close({ productId: p.id, productName: p.name })}><span className="m"><b>{p.name}</b><small>{[p.vendor, p.sku].filter(Boolean).join(' · ')}</small></span></div>))}
        {q.trim().length >= 2 && !res.length && <div className="li empty">Niets gevonden.</div>}</div>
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
        {d.canEdit && (d.candidates || []).length > 0 && <div className="btns">{d.candidates.map((x) => <Btn key={x.id} s onClick={async () => { if (await act('px.klant.koppel', { companyId, pax8Id: x.id }, { msg: 'Koppelen...' })) laad(null); }}>Koppelen aan {x.name}</Btn>)}</div>}
      </Card>);
  }
  const verschil = (d.subscriptions || []).filter((x) => x.delta && x.serviceId);
  const gelijk = async () => {
    if (!await ask(`Aantallen op het contract gelijkzetten aan Pax8?\n\n${verschil.map((x) => `${x.product} (${x.termLabel}): ${x.contractQty} -> ${x.contractQty + x.delta}`).join('\n')}`, 'Gelijkzetten')) return;
    const r = await act('px.gelijkzetten', { contractId: cid, items: verschil.map((x) => ({ serviceId: x.serviceId, delta: x.delta, from: x.contractQty, name: x.product })) }, { msg: 'Contract aanpassen...' });
    if (r) { toast(`${r.ok} dienst(en) aangepast.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(cid); }
  };
  return (
    <Card title={`Licenties volgens Pax8 (${d.company.name})`} icon={ArrowRightLeft} right={<div className="btns">
      {d.contracts.length > 1 && <select value={cid || ''} onChange={(e) => laad(+e.target.value)} style={{ width: 'auto' }}>{d.contracts.map((k) => <option key={k.id} value={k.id}>{k.name}{k.default ? ' (standaard)' : ''}</option>)}</select>}
      {d.canEdit && verschil.length > 0 && cid && <Btn s v="p" onClick={gelijk}>Contract gelijkzetten ({verschil.length})</Btn>}</div>}>
      {verschil.length > 0 ? <Msg kind="warn">{verschil.length} licentie(s) wijken af tussen Pax8 en het contract.</Msg> : <div className="hint" style={{ marginTop: 0 }}>{(d.subscriptions || []).some((x) => x.kind === 'lang') ? 'Er loopt een meerjarig contract in Pax8: controleer de aantallen zelf, de app past die niet aan.' : 'Pax8 en het contract komen overeen.'}</div>}
      <table className="vastkop"><thead><tr><th>Licentie</th><th>Termijn</th><th>Pax8</th><th>Contract</th><th>Inkoop / verkoop</th></tr></thead>
        <tbody>{(d.subscriptions || []).map((x) => (
          <tr key={x.id} style={x.delta ? { background: '#fff6e8' } : undefined}>
            <td><b>{x.product}</b>{x.kind && x.kind !== 'gewoon' ? <div className="hint">{x.kind === 'lang' ? 'meerjarig contract: controleer het contract zelf' : `${x.kind}: hoort niet op het contract`}</div> : !x.mapped && <div className="hint">geen Autotask-dienst gekoppeld (Instellingen &gt; Pax8)</div>}{x.status && x.status !== 'Active' && <Chip k="mu">{x.status}</Chip>}</td>
            <td>{x.termLabel}{x.end ? <div className="hint">tot {x.end}</div> : null}</td>
            <td>{x.qty}</td><td>{x.mapped ? x.contractQty : '-'}{x.delta ? <Chip k="o">{x.delta > 0 ? '+' : ''}{x.delta}</Chip> : null}</td>
            <td>{eur(x.cost)} / {eur(x.price)}</td>
          </tr>))}</tbody></table>
      {!(d.subscriptions || []).length && <div className="hint">Geen lopende abonnementen in Pax8.</div>}
    </Card>);
}
