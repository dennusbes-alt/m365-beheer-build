// v2.122: Pax8 als eigen onderdeel (startscherm, groep Commercieel), alleen voor de inkoop (rechten.PAX8_INKOOP).
// Tabbladen: Bestellen (klant -> producten -> winkelmand -> controleren bij Pax8 -> bestellen), Klantenoverzicht (alle licenties per klant,
// per looptijd en betaalperiode, met het verschil met vorige maand), Abonnementen (aantal wijzigen, opzeggen, historie) en Bestelhistorie.
// Een Pax8-bedrijf aanmaken (`Pax8BedrijfNieuw`) wordt ook gebruikt in Sales (nieuwe klant) en in het bedrijfsvenster.
import { useEffect, useMemo, useState } from 'react';
import { Building2, CheckCircle2, ClipboardCheck, History, KeyRound, Minus, Plus, RefreshCw, Search, ShoppingCart, Trash2, Users, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Tabs } from './ui.jsx';
import { Kpi, KpiRij } from './Rijk.jsx';
import { DataTabel } from './MgInzicht.jsx';
import { doorgeven, openBedrijf, startTab } from './store.jsx';
import { pax8BedrijfMaken } from './Pax8Bedrijf.jsx';

const eur = (v) => (v == null || v === '' ? '-' : `€ ${Number(v).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '');
const maandNaam = (m) => (m ? new Date(`${m}-01T12:00:00`).toLocaleDateString('nl-NL', { month: 'long', year: 'numeric' }) : '');
// volgorde en kleur van de soorten (looptijd-betaling)
const SOORT_VOLG = ['maand-maand', 'jaar-maand', 'jaar-jaar', '2 jaar-maand', '2 jaar-2 jaar', '3 jaar-maand', '3 jaar-jaar', '3 jaar-3 jaar'];
const soortSort = (a, b) => { const i = SOORT_VOLG.indexOf(a); const j = SOORT_VOLG.indexOf(b); return (i < 0 ? 99 : i) - (j < 0 ? 99 : j) || a.localeCompare(b); };
const SOORT_UITLEG = {
  'maand-maand': 'maandelijks opzegbaar, per maand betalen',
  'jaar-maand': 'jaarverbintenis, per maand betalen',
  'jaar-jaar': 'jaarverbintenis, per jaar vooraf betalen',
};

const verbintenis = (t) => { const s = String(t || '').toLowerCase(); const n = (s.match(/\d+/) || [])[0];
  return !s || /month/.test(s) ? 'maandelijks opzegbaar' : /year/.test(s) ? `verbintenis ${n && n !== '1' ? `${n} jaar` : '1 jaar'}` : `verbintenis ${t}`; };

export function Delta({ n, title }) {
  if (n == null) return null;
  const k = n > 0 ? 'plus' : n < 0 ? 'min' : 'nul';
  return <span className={`px-delta ${k}`} title={title || 'Verschil met vorige maand'}>{n > 0 ? `+${n}` : n < 0 ? `${n}` : '0'}</span>;
}

export default function Pax8Inkoop() {
  const [tab, setTab] = useState(() => startTab('pax8', 'bestellen'));
  const [gen, setGen] = useState(0);
  useEffect(() => {
    const ga = (e) => { const t = e.detail?.pax8; if (t) setTab((oud) => { if (doorgeven.pax8 || oud !== t) setGen((g) => g + 1); return t; }); };
    window.addEventListener('jd-naar', ga);
    return () => window.removeEventListener('jd-naar', ga);
  }, []);
  return (
    <div className="px8">
      <Tabs scherm="pax8" value={tab} onChange={setTab} tabs={[['bestellen', 'Bestellen', ShoppingCart], ['klanten', 'Klantenoverzicht', Users],
        ['abonnementen', 'Abonnementen', KeyRound], ['historie', 'Bestelhistorie', History]]} />
      {tab === 'bestellen' && <Bestellen key={gen} naar={setTab} />}
      {tab === 'klanten' && <Klantenoverzicht key={gen} />}
      {tab === 'abonnementen' && <Abonnementen key={gen} />}
      {tab === 'historie' && <Historie key={gen} />}
    </div>);
}

// ---------------------------------------------------------------- 1. Bestellen
function Bestellen({ naar }) {
  const [d, setD] = useState(null);
  const [klant, setKlant] = useState(null);
  const [q, setQ] = useState('');
  const [mand, setMand] = useState([]);
  const [vooraf] = useState(() => { const x = doorgeven.pax8; delete doorgeven.pax8; return x || null; });
  const [check, setCheck] = useState(null);   // {ok, error} van de proefbestelling
  const laad = (fresh) => api('px.inkoop.start', { fresh }, { quiet: !fresh }).then((r) => {
    setD(r);
    if (vooraf && !klant) {
      const k = r.companies.find((x) => (vooraf.pax8Id && x.id === vooraf.pax8Id) || (vooraf.autotaskId != null && x.autotaskId === Number(vooraf.autotaskId)));
      if (k) setKlant(k);
    }
  }).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setCheck(null); }, [mand, klant]);
  if (!d) return <Loading text="Pax8-klanten ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const nieuw = async () => { const r = await pax8BedrijfMaken({}); if (r) { await laad(true); } };
  const regels = mand.map((x, i) => ({ ...x, lineItemNumber: i + 1 }));
  const totaal = regels.reduce((s, x) => ({ buy: s.buy + (Number(x.option.buy) || 0) * x.quantity, sell: s.sell + (Number(x.option.sell) || 0) * x.quantity }), { buy: 0, sell: 0 });
  const body = () => ({ companyId: klant.id, companyName: klant.name, requestId: vooraf?.requestId || '',
    lines: regels.map((x) => ({ productId: x.productId, name: x.name, quantity: x.quantity, billingTerm: x.option.billingTerm, commitmentTermId: x.option.commitmentTermId, provisioning: x.provisioning, termLabel: x.option.label })) });
  const controleer = async () => { const r = await act('px.inkoop.controleer', body(), { msg: 'Pax8 controleert de bestelling...' }); if (r) setCheck(r); };
  const bestel = async () => {
    const tekst = `Bestellen bij Pax8 voor ${klant.name}:\n\n${regels.map((x) => `${x.quantity}x ${x.name} (${x.option.label})`).join('\n')}\n\nInkoop ${eur(totaal.buy)} per termijn. Dit is een echte bestelling: Pax8 levert en factureert.`;
    if (!await ask(tekst, 'Nu bestellen')) return;
    const r = await act('px.inkoop.bestel', { ...body(), confirm: true }, { msg: 'Bestellen bij Pax8...' });
    if (r) {
      setMand([]); setCheck(null);
      openModal((close) => <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--ok, #16a34a)" />Besteld bij Pax8</h3>
        <div className="pre">{r.what}{r.orderId ? `\n\nBestelnummer: ${r.orderId}` : ''}{r.request ? '\n\nDe licentieaanvraag is bijgewerkt (besteld). Rond hem af in Servicedesk > Licenties: dan wordt het contract in Autotask aangepast.' : ''}</div>
        <div className="foot"><button className="btn" onClick={() => { close(true); naar('historie'); }}>Naar bestelhistorie</button><button className="btn p" onClick={() => close(true)}>Klaar</button></div></>);
    }
  };
  return (
    <>
      <div className="px-stappen">
        <span className={klant ? 'klaar' : 'nu'}>1. Klant</span><span className={klant ? (mand.length ? 'klaar' : 'nu') : ''}>2. Producten</span>
        <span className={mand.length ? (check?.ok ? 'klaar' : 'nu') : ''}>3. Controleren bij Pax8</span><span className={check?.ok ? 'nu' : ''}>4. Bestellen</span>
      </div>
      {vooraf?.requestId && <Msg kind="info">Bestelling voor een licentieaanvraag{vooraf.what ? `: ${vooraf.what}` : ''}. Na het bestellen staat de aanvraag op besteld.</Msg>}
      {!klant ? <KlantKiezen d={d} q={q} setQ={setQ} kies={setKlant} nieuw={nieuw} ververs={() => laad(true)} />
        : <>
          <div className="px-klantbalk">
            <Building2 size={18} /><b>{klant.name}</b>
            <Chip k={klant.status === 'Active' ? 'g' : 'o'}>{klant.status === 'Active' ? 'actief in Pax8' : klant.status}</Chip>
            {klant.subs > 0 && <span className="hint" style={{ margin: 0 }}>{klant.subs} abonnementen, {klant.qty} licenties</span>}
            {klant.autotaskId != null && <button className="linkknop" onClick={() => openBedrijf(klant.autotaskId)}>Bedrijf openen</button>}
            <Btn s onClick={() => { if (!mand.length || window.confirm('Winkelmand leegmaken en een andere klant kiezen?')) { setKlant(null); setMand([]); } }}>Andere klant</Btn>
          </div>
          {klant.status !== 'Active' && <Msg kind="warn">Dit Pax8-bedrijf is niet actief ({klant.status}). Pax8 laat pas bestellen als er een contactpersoon voor Admin, Billing en Technical is: vul die aan in Pax8 of maak het bedrijf opnieuw aan via 'Nieuw Pax8-bedrijf'.</Msg>}
          <div className="px-bestel">
            <Catalogus klant={klant} vooraf={vooraf} voegToe={(x) => setMand((m) => [...m, x])} />
            <Card title={`Winkelmand${mand.length ? ` (${mand.length})` : ''}`} icon={ShoppingCart} className="px-mand">
              {!mand.length ? <div className="hint" style={{ margin: 0 }}>Nog leeg. Kies links een product en de termijn.</div>
                : <>
                  {regels.map((x, i) => (
                    <div key={i} className="px-mandregel">
                      <div className="px-mandnaam"><b>{x.name}</b><span className="hint" style={{ margin: 0 }}>{x.option.label} · {x.option.billingLabel}{` · ${verbintenis(x.option.commitmentTerm)}`}</span>
                        {Object.values(x.provisioning || {}).filter(Boolean).length > 0 && <span className="hint" style={{ margin: 0 }} title={Object.entries(x.provisioning).filter(([, w]) => w).map(([k, w]) => `${k}: ${w}`).join(' · ')}>Gegevens voor Pax8 ingevuld ({Object.values(x.provisioning).filter(Boolean).length})</span>}</div>
                      <div className="px-aantal">
                        <button className="btn s" onClick={() => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: Math.max(1, y.quantity - 1) } : y)))}><Minus size={13} /></button>
                        <input type="number" min={1} value={x.quantity} onChange={(e) => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: Math.max(1, Number(e.target.value) || 1) } : y)))} />
                        <button className="btn s" onClick={() => setMand(mand.map((y, j) => (j === i ? { ...y, quantity: y.quantity + 1 } : y)))}><Plus size={13} /></button>
                      </div>
                      <div className="px-bedrag">{eur((Number(x.option.buy) || 0) * x.quantity)}<span className="hint" style={{ margin: 0 }}>verkoop {eur((Number(x.option.sell) || 0) * x.quantity)}</span></div>
                      <button className="btn s" title="Weghalen" onClick={() => setMand(mand.filter((_, j) => j !== i))}><Trash2 size={13} /></button>
                    </div>))}
                  <div className="px-totaal"><span>Totaal per termijn</span><b>{eur(totaal.buy)}</b><span className="hint" style={{ margin: 0 }}>verkoop {eur(totaal.sell)}</span></div>
                  {check && (check.ok ? <Msg kind="ok">Pax8 heeft de bestelling gecontroleerd: alles klopt. Je kunt bestellen.</Msg> : <Msg kind="err">Pax8 keurt de bestelling af: {check.error}</Msg>)}
                  <div className="btns" style={{ marginTop: 8 }}>
                    <Btn icon={ClipboardCheck} v={check?.ok ? '' : 'p'} onClick={controleer} disabled={klant.status !== 'Active'}>Controleren bij Pax8</Btn>
                    <Btn icon={ShoppingCart} v="p" onClick={bestel} disabled={!check?.ok}>Bestellen</Btn>
                  </div>
                  {!check?.ok && <div className="hint">Eerst controleren: Pax8 kijkt dan zonder te bestellen of alles klopt (termijn, verbintenis, gegevens).</div>}
                </>}
            </Card>
          </div>
        </>}
    </>);
}

function KlantKiezen({ d, q, setQ, kies, nieuw, ververs }) {
  const zicht = useMemo(() => {
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return d.companies.filter((x) => w.every((y) => `${x.name} ${x.city} ${x.website}`.toLowerCase().includes(y)));
  }, [d, q]);
  return (
    <Card title="Voor welke klant bestel je?" icon={Building2} right={<div className="btns"><Btn s icon={RefreshCw} onClick={ververs}>Vernieuwen</Btn><Btn s v="p" icon={Plus} onClick={nieuw}>Nieuw Pax8-bedrijf</Btn></div>}>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek de klant in Pax8..." autoFocus />
      <div className="px-klanten">
        {zicht.slice(0, 120).map((x) => (
          <button key={x.id} className="px-klant" onClick={() => kies(x)}>
            <b>{x.name}</b>
            <span className="hint" style={{ margin: 0 }}>{[x.city, x.subs ? `${x.subs} abonnementen, ${x.qty} licenties` : 'nog geen abonnementen'].filter(Boolean).join(' · ')}</span>
            {x.status !== 'Active' && <Chip k="o">{x.status}</Chip>}
            {x.autotaskId == null && <Chip title="Nog niet gekoppeld aan een Autotask-bedrijf">geen koppeling</Chip>}
          </button>))}
        {!zicht.length && <div className="hint">Niets gevonden. Staat de klant nog niet in Pax8? Gebruik 'Nieuw Pax8-bedrijf'.</div>}
      </div>
    </Card>);
}

function Catalogus({ klant, vooraf, voegToe }) {
  const [q, setQ] = useState('');
  const [lev, setLev] = useState('');
  const [af, setAf] = useState(false);
  const [d, setD] = useState(null);
  const [sort, setSort] = useState(['', 'asc']);
  useEffect(() => {
    let weg = false;
    const t = setTimeout(() => api('px.inkoop.catalogus', { q, vendor: lev, alleenAfgenomen: af }, { quiet: true }).then((r) => { if (!weg) setD(r); }).catch((e) => !weg && setD({ error: e.message || String(e) })), 250);
    return () => { weg = true; clearTimeout(t); };
  }, [q, lev, af]);
  useEffect(() => { if (d?.loading) { const t = setTimeout(() => setQ((x) => `${x}`), 3000); return () => clearTimeout(t); } return undefined; }, [d]);
  useEffect(() => { if (vooraf?.productId) kies({ id: vooraf.productId, name: vooraf.what || '' }, vooraf.qty); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = async (p, qty) => {
    const r = await openModal((close) => <ProductVenster p={p} klant={klant} qty={qty} close={close} />, { wide: true });
    if (r) { voegToe(r); toast(`${r.quantity}x ${r.name} in de winkelmand.`, 'g'); }
  };
  const rijen = useMemo(() => {
    const x = [...(d?.products || [])];
    const [k, r] = sort;
    if (k) x.sort((a, b) => { const u = typeof a[k] === 'number' ? a[k] - b[k] : String(a[k]).localeCompare(String(b[k]), 'nl'); return r === 'asc' ? u : -u; });
    return x;
  }, [d, sort]);
  const th = (k, l, r) => <th className={`${r ? 'r' : ''} ${sort[0] === k ? 'aan' : ''}`} onClick={() => setSort([k, sort[0] === k && sort[1] === 'asc' ? 'desc' : 'asc'])} style={{ cursor: 'pointer' }}>{l}{sort[0] === k ? (sort[1] === 'asc' ? ' ▲' : ' ▼') : ''}</th>;
  return (
    <Card title="Producten" icon={Search}>
      <div className="mgi-balk">
        <label className="mgi-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek product, leverancier of SKU..." autoFocus /></label>
        <select value={lev} onChange={(e) => setLev(e.target.value)} className={lev ? 'aan' : ''}><option value="">Leverancier: alle</option>{(d?.vendors || []).map(([k, n]) => <option key={k} value={k}>{k} ({n})</option>)}</select>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={af} onChange={(e) => setAf(e.target.checked)} />Alleen wat we al afnemen</label>
        {d && <span className="mgi-telling">{d.total > rijen.length ? `${rijen.length} van ${d.total}` : rijen.length}</span>}
      </div>
      {d?.loading && <div className="hint">De volledige Pax8-catalogus wordt op de achtergrond geladen{d.source === 'zoeken' ? '; tot die tijd zoekt de app rechtstreeks in Pax8 (typ minstens 2 tekens)' : ''}.</div>}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {!d ? <Loading text="Catalogus..." /> : (
        <div className="mgi-scroll px-cat">
          <table>
            <thead><tr>{th('name', 'Product')}{th('vendor', 'Leverancier')}{th('sku', 'SKU')}{th('ownCustomers', 'Klanten', true)}{th('ownQty', 'Licenties', true)}<th /></tr></thead>
            <tbody>
              {rijen.map((p) => <tr key={p.id} className="klik" onClick={() => kies(p)}>
                <td><b>{p.name}</b>{p.commit && <Chip title="Vereist een verbintenis (commitment)">verbintenis</Chip>}{p.desc && <div className="hint" style={{ margin: 0 }}>{p.desc.slice(0, 120)}</div>}</td>
                <td>{p.vendor}</td><td className="hint">{p.sku}</td><td className="r">{p.ownCustomers || ''}</td><td className="r">{p.ownQty || ''}</td>
                <td className="r"><Btn s v="p" icon={Plus} onClick={(e) => { e.stopPropagation(); kies(p); }}>Kiezen</Btn></td></tr>)}
              {!rijen.length && <tr><td colSpan={6} className="hint">{q.length < 2 && d.source === 'zoeken' ? 'Typ om te zoeken.' : 'Niets gevonden.'}</td></tr>}
            </tbody>
          </table>
        </div>)}
    </Card>);
}

function ProductVenster({ p, klant, qty, close }) {
  const [d, setD] = useState(null);
  const [opt, setOpt] = useState('');
  const [n, setN] = useState(Math.max(1, Number(qty) || 1));
  const [prov, setProv] = useState({});
  useEffect(() => {
    api('px.inkoop.product', { productId: p.id, companyId: klant.id, autotaskCompanyId: klant.autotaskId }, { msg: 'Bestelopties ophalen bij Pax8...' }).then((r) => {
      setD(r); setProv(r.defaults || {});
      const voorkeur = r.options.find((o) => o.label === 'jaar-maand') || r.options[0];
      if (voorkeur) setOpt(voorkeur.key);
    }).catch((e) => setD({ error: e.message || String(e) }));
  }, [p.id, klant.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Bestelopties..." />;
  if (d.error) return <><Msg kind="err">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></>;
  const o = d.options.find((x) => x.key === opt);
  const verplicht = d.provisioning.filter((v) => !(v.key === 'msDomain' && /yes/i.test(prov.msCustExists || '')) && !(v.key === 'msTenantId' && /no/i.test(prov.msCustExists || '')));
  const leeg = verplicht.filter((v) => !String(prov[v.key] ?? '').trim());
  const ok = o && n >= 1 && (!d.requiresCommitment || o.commitmentTermId) && !leeg.length;
  return (
    <>
      <h3>{d.name || p.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{d.vendor}{d.sku ? ` · ${d.sku}` : ''} · voor {klant.name}</div>
      {d.desc && <div className="hint">{d.desc}</div>}
      <label className="f">Termijn en betaling</label>
      {!d.options.length && <Msg kind="warn">Pax8 geeft geen prijzen voor dit product bij deze klant.</Msg>}
      <div className="px-opties">
        {d.options.map((x) => (
          <label key={x.key} className={`px-optiekaart ${opt === x.key ? 'on' : ''}`}>
            <input type="radio" checked={opt === x.key} onChange={() => setOpt(x.key)} />
            <span><b>{x.label}</b><span className="hint" style={{ margin: 0 }}>{x.billingLabel}{` · ${verbintenis(x.commitmentTerm)}`}</span>
              {x.rules && <span className="hint" style={{ margin: 0 }}>{x.rules.down === false ? 'minderen niet tijdens de termijn' : 'minderen mag'}{x.rules.earlyCancel === false ? ' · niet tussentijds opzeggen' : ''}{x.rules.autoRenew ? ' · verlengt automatisch' : ''}</span>}</span>
            <span className="px-prijs">{eur(x.buy)}<span className="hint" style={{ margin: 0 }}>verkoop {eur(x.sell)}</span></span>
          </label>))}
      </div>
      {o && d.requiresCommitment && !o.commitmentTermId && <Msg kind="warn">Dit product vraagt een verbintenis, maar Pax8 gaf voor deze termijn geen verbintenis-id. Kies een andere termijn of bestel deze in Pax8 zelf.</Msg>}
      {o?.tiers?.length > 1 && <div className="hint">Staffel: {o.tiers.map((t) => `${t.from}${t.to ? `-${t.to}` : '+'}: ${eur(t.buy)}`).join(' · ')}</div>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'end', marginTop: 8 }}>
        <div><label className="f">Aantal</label><input type="number" min={1} value={n} onChange={(e) => setN(Math.max(1, Number(e.target.value) || 1))} style={{ width: 90 }} /></div>
        {o && <div className="hint" style={{ margin: 0 }}>Inkoop {eur((Number(o.buy) || 0) * n)} · verkoop {eur((Number(o.sell) || 0) * n)} per termijn</div>}
      </div>
      {d.provisioning.length > 0 && <>
        <label className="f" style={{ marginTop: 12 }}><b>Gegevens die Pax8 nodig heeft</b></label>
        {d.provisioning.map((v) => {
          if (!verplicht.includes(v)) return null;
          return (
            <div key={v.key} style={{ marginBottom: 6 }}>
              <label className="f">{v.label}{v.description ? <span className="hint" style={{ margin: 0 }}> · {v.description}</span> : null}</label>
              {v.options?.length ? <select value={prov[v.key] || ''} onChange={(e) => setProv({ ...prov, [v.key]: e.target.value })} style={{ width: 360 }}><option value="">Kies...</option>{v.options.map((w) => <option key={w} value={w}>{w}</option>)}</select>
                : <input type={/date/i.test(v.key) ? 'date' : /email/i.test(v.key) ? 'email' : 'text'} value={prov[v.key] || ''} onChange={(e) => setProv({ ...prov, [v.key]: e.target.value })} style={{ width: 360 }} />}
            </div>);
        })}
        {leeg.length > 0 && <div className="hint">Nog in te vullen: {leeg.map((v) => v.label).join(', ')}.</div>}
      </>}
      {d.dependencies?.length > 0 && <Msg kind="info">Afhankelijk van: {d.dependencies.map((g) => `${g.name}${g.products.length ? ` (${g.products.map((y) => y.name).join(', ')})` : ''}`).join('; ')}. Zorg dat de klant dat al heeft of bestel het mee.</Msg>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ productId: d.productId, name: d.name || p.name, quantity: n, option: o, provisioning: Object.fromEntries(verplicht.map((v) => [v.key, prov[v.key]])) })}>In winkelmand</button></div>
    </>);
}

// ---------------------------------------------------------------- 2. Klantenoverzicht
function Klantenoverzicht() {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState(null);
  const [wg, setWg] = useState('klanten');
  const laad = (fresh) => api('px.inkoop.klanten', { fresh }, { msg: fresh ? 'Pax8 ophalen...' : undefined, quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Loading text="Licenties van alle klanten ophalen bij Pax8..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const soorten = [...new Set(d.lines.map((x) => x.soort))].sort(soortSort);
  const tot = d.customers.reduce((s, x) => ({ qty: s.qty + x.qty, prev: s.prev + x.prev, cost: s.cost + x.monthCost, price: s.price + x.monthPrice }), { qty: 0, prev: 0, cost: 0, price: 0 });
  const gewijzigd = d.customers.filter((x) => x.diff !== 0).length;
  const perSoort = Object.fromEntries(soorten.map((s) => [s, d.lines.filter((x) => x.soort === s).reduce((a, x) => a + x.qty, 0)]));
  const basis = d.estimated ? 'Er is nog geen bewaarde stand van vorige maand: het verschil is geschat uit de start- en opzegdatums (nieuwe en opgezegde abonnementen; aantalwijzigingen worden pas vanaf volgende maand zichtbaar).'
    : `Verschil t.o.v. ${maandNaam(d.base)}${d.baseAt ? ` (stand van ${datum(d.baseAt.slice(0, 10))} ${d.baseAt.slice(11)})` : ''}. De app legt de stand elke maand vast bij het openen van dit overzicht.`;
  const kolKlant = [
    { k: 'name', l: 'Klant', f: (r) => <span className="px-klantnaam"><b>{r.name}</b>{r.status && r.status !== 'Active' && <Chip k="o">{r.status}</Chip>}{r.pendingCancel > 0 && <Chip k="o" title="Abonnement(en) met een geplande opzegging">{r.pendingCancel} opzegging</Chip>}</span> },
    { k: 'diff', l: 'Verschil', r: true, t: 'Aantal licenties nu min vorige maand', f: (r) => <Delta n={r.diff} title={`Vorige maand ${r.prev}, nu ${r.qty}`} /> },
    { k: 'qty', l: 'Licenties', r: true, som: 'n' },
    { k: 'prev', l: 'Vorige maand', r: true, som: 'n' },
    ...soorten.map((s) => ({ k: `s:${s}`, l: s, r: true, t: SOORT_UITLEG[s] || s, v: (r) => r.perSoort[s] || 0, f: (r) => r.perSoort[s] || '', som: 'n' })),
    { k: 'products', l: 'Producten', r: true },
    { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) },
    { k: 'monthPrice', l: 'Verkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthPrice) },
    { k: 'marge', l: 'Marge p/m', r: true, som: 'eur', v: (r) => Math.round((r.monthPrice - r.monthCost) * 100) / 100, f: (r) => eur(r.monthPrice - r.monthCost) },
  ];
  const kolRegel = (metKlant) => [
    ...(metKlant ? [{ k: 'company', l: 'Klant' }] : []),
    { k: 'product', l: 'Product', f: (r) => <span><b>{r.product}</b>{r.gone && <Chip k="r">weg sinds vorige maand</Chip>}{r.status === 'PendingCancel' && <Chip k="o">opzegging{r.cancelDate ? ` per ${datum(r.cancelDate)}` : ''}</Chip>}</span> },
    { k: 'soort', l: 'Soort', t: 'Looptijd-betaling', f: (r) => <Chip k={r.soort === 'maand-maand' ? '' : r.soort.endsWith('-jaar') ? 'g' : 'b'} title={SOORT_UITLEG[r.soort] || ''}>{r.soort}</Chip> },
    { k: 'looptijdLabel', l: 'Looptijd' },
    { k: 'betalingLabel', l: 'Betaling' },
    { k: 'diff', l: 'Verschil', r: true, v: (r) => r.qty - r.prev, f: (r) => <Delta n={r.qty - r.prev} title={`Vorige maand ${r.prev}`} /> },
    { k: 'qty', l: 'Aantal', r: true, som: 'n' },
    { k: 'prev', l: 'Vorige maand', r: true, som: 'n' },
    { k: 'start', l: 'Sinds', f: (r) => datum(r.start) },
    { k: 'commitmentEnd', l: 'Einde termijn', f: (r) => datum(r.commitmentEnd) },
    { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) },
    { k: 'monthPrice', l: 'Verkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthPrice) },
  ];
  const filterSoort = { k: 'soort', l: 'Soort', opties: soorten.map((s) => [s, s]), fn: (r, w) => r.soort === w };
  const filterLooptijd = { k: 'lt', l: 'Looptijd', opties: [...new Set(d.lines.map((x) => x.looptijdLabel))].map((s) => [s, s]), fn: (r, w) => r.looptijdLabel === w };
  const filterBetaling = { k: 'bt', l: 'Betaling', opties: [...new Set(d.lines.map((x) => x.betalingLabel))].map((s) => [s, s]), fn: (r, w) => r.betalingLabel === w };
  const filterVerschil = (veld) => ({ k: 'vs', l: 'Verschil', opties: [['meer', 'Meer dan vorige maand'], ['minder', 'Minder dan vorige maand'], ['gelijk', 'Gelijk'], ['anders', 'Gewijzigd']],
    fn: (r, w) => { const n = veld(r); return w === 'meer' ? n > 0 : w === 'minder' ? n < 0 : w === 'gelijk' ? n === 0 : n !== 0; } });
  const k = kies && d.customers.find((x) => x.id === kies);
  return (
    <>
      <KpiRij>
        <Kpi icon={Users} n={d.customers.length} l="Klanten" s={gewijzigd ? `${gewijzigd} met een wijziging` : 'geen wijzigingen'} k="b" />
        <Kpi icon={KeyRound} n={<>{tot.qty} <Delta n={tot.qty - tot.prev} /></>} l="Licenties" s={`vorige maand ${tot.prev}`} k="c" />
        {soorten.slice(0, 4).map((s) => <Kpi key={s} n={perSoort[s]} l={s} s={SOORT_UITLEG[s] || ''} k={s === 'maand-maand' ? 'o' : s.endsWith('-jaar') ? 'g' : 'p'} />)}
        <Kpi n={eur(tot.cost)} l="Inkoop per maand" s={`verkoop ${eur(tot.price)}`} k="n" />
      </KpiRij>
      <div className="px-uitleg"><span className="hint" style={{ margin: 0 }}>{basis}</span><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn><Btn s icon={Plus} onClick={async () => { if (await pax8BedrijfMaken({})) laad(true); }}>Nieuw Pax8-bedrijf</Btn></div>
      <div className="btns" style={{ marginTop: 8 }}>
        <Btn s v={wg === 'klanten' ? 'p' : ''} onClick={() => setWg('klanten')}>Per klant</Btn>
        <Btn s v={wg === 'regels' ? 'p' : ''} onClick={() => setWg('regels')}>Alle licenties</Btn>
      </div>
      {wg === 'klanten' ? <>
        <DataTabel titel="Pax8-licenties per klant" sub={`stand ${maandNaam(d.month)}`} kolommen={kolKlant} rijen={d.customers} zoek={['name']} sort={['name', 'asc']} max={200}
          filters={[filterVerschil((r) => r.diff), { k: 'st', l: 'Status', opties: [['opz', 'Met opzegging'], ['inact', 'Niet actief in Pax8'], ['leeg', 'Zonder licenties']], fn: (r, w) => (w === 'opz' ? r.pendingCancel > 0 : w === 'inact' ? r.status && r.status !== 'Active' : r.qty === 0) },
            { k: 'heeft', l: 'Heeft', opties: soorten.map((s) => [s, s]), fn: (r, w) => (r.perSoort[w] || 0) > 0 }]}
          onRij={(r) => setKies(r.id === kies ? null : r.id)} leeg="Geen klanten." />
        {k && <Card title={k.name} icon={Building2} right={<div className="btns"><Delta n={k.diff} /><span className="hint" style={{ margin: 0 }}>{k.prev} → {k.qty}</span>{k.autotaskId != null && <Btn s onClick={() => openBedrijf(k.autotaskId)}>Bedrijf openen</Btn>}
          <Btn s v="p" icon={ShoppingCart} onClick={() => { doorgeven.pax8 = { pax8Id: k.id }; window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })); }}>Bestellen</Btn><Btn s icon={XCircle} onClick={() => setKies(null)}>Sluiten</Btn></div>}>
          <DataTabel titel={`Pax8-licenties ${k.name}`} sub={maandNaam(d.month)} kolommen={kolRegel(false)} rijen={d.lines.filter((x) => x.companyId === k.id)} zoek={['product']} sort={['product', 'asc']} filters={[filterSoort]} max={200} />
        </Card>}
      </> : <DataTabel titel="Alle Pax8-licenties" sub={`stand ${maandNaam(d.month)}`} kolommen={kolRegel(true)} rijen={d.lines} zoek={['company', 'product']} sort={['company', 'asc']} max={100}
        filters={[{ k: 'kl', l: 'Klant', opties: d.customers.map((x) => [x.id, x.name]), fn: (r, w) => r.companyId === w }, filterSoort, filterLooptijd, filterBetaling, filterVerschil((r) => r.qty - r.prev),
          { k: 'pr', l: 'Product', opties: [...new Set(d.lines.map((x) => x.product))].sort().map((s) => [s, s]), fn: (r, w) => r.product === w }]} />}
    </>);
}

// ---------------------------------------------------------------- 3. Abonnementen (wijzigen, opzeggen, historie)
function Abonnementen() {
  const [d, setD] = useState(null);
  const [opgezegd, setOpgezegd] = useState(false);
  const laad = (fresh) => api('px.inkoop.abonnementen', { cancelled: opgezegd, fresh }, { quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, [opgezegd]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Abonnementen ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const subs = d.subscriptions;
  const open = async (s) => { if (await openModal((close) => <AboVenster s={s} close={close} />, { wide: true })) laad(true); };
  const uniek = (k) => [...new Set(subs.map((x) => x[k]).filter(Boolean))].sort().map((x) => [x, x]);
  return (
    <>
      <div className="px-uitleg"><span className="hint" style={{ margin: 0 }}>Klik op een abonnement om het aantal te wijzigen, op te zeggen of de historie te zien. Microsoft (NCE): minderen of opzeggen kan alleen in de eerste 7 dagen na bestellen of verlengen; daarna per einde termijn.</span>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={opgezegd} onChange={(e) => setOpgezegd(e.target.checked)} />Ook opgezegde</label>
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
      <DataTabel titel="Pax8-abonnementen" kolommen={[
        { k: 'company', l: 'Klant' }, { k: 'product', l: 'Product', f: (r) => <span><b>{r.product}</b>{r.nceWindow && <Chip k="g" title="Binnen 7 dagen na bestellen/verlengen: minderen en opzeggen kan nog">7-dagenvenster</Chip>}</span> },
        { k: 'termLabel', l: 'Termijn' }, { k: 'qty', l: 'Aantal', r: true, som: 'n' }, { k: 'status', l: 'Status' }, { k: 'start', l: 'Sinds', f: (r) => datum(r.start) },
        { k: 'commitmentEnd', l: 'Einde termijn', f: (r) => datum(r.commitmentEnd) }, { k: 'monthCost', l: 'Inkoop p/m', r: true, som: 'eur', f: (r) => eur(r.monthCost) }]}
        rijen={subs} zoek={['company', 'product']} sort={['company', 'asc']} max={150} onRij={open}
        filters={[{ k: 'c', l: 'Klant', opties: uniek('company'), fn: (r, w) => r.company === w }, { k: 't', l: 'Termijn', opties: uniek('termLabel'), fn: (r, w) => r.termLabel === w },
          { k: 's', l: 'Status', opties: uniek('status'), fn: (r, w) => r.status === w }, { k: 'p', l: 'Product', opties: uniek('product'), fn: (r, w) => r.product === w }]} />
    </>);
}

function AboVenster({ s, close }) {
  const [n, setN] = useState(s.qty);
  const [wanneer, setWanneer] = useState(s.nceWindow ? 'nu' : 'einde');
  const [dat, setDat] = useState('');
  const [hist, setHist] = useState(null);
  useEffect(() => { api('px.inkoop.historie', { id: s.id }, { quiet: true }).then((r) => setHist(r.history)).catch(() => setHist([])); }, [s.id]);
  const wijzig = async () => {
    if (n < s.qty && !s.nceWindow && !await ask(`Minderen van ${s.qty} naar ${n}? Buiten het 7-dagenvenster weigert Pax8 dit bij Microsoft-jaarlicenties meestal.`, 'Toch proberen')) return;
    if (await act('px.inkoop.wijzig', { id: s.id, quantity: n }, { msg: 'Aantal wijzigen in Pax8...' })) { toast(`${s.product}: nu ${n}.`, 'g'); close(true); }
  };
  const zegOp = async () => {
    const w = wanneer === 'datum' ? dat : wanneer;
    if (!await ask(`${s.product} (${s.qty}) bij ${s.company} opzeggen ${w === 'nu' ? 'per direct' : w === 'einde' ? `per einde termijn${s.commitmentEnd ? ` (${datum(s.commitmentEnd)})` : ''}` : `per ${datum(w)}`}?`, 'Opzeggen', true)) return;
    if (await act('px.inkoop.opzeggen', { id: s.id, when: w, confirm: true }, { msg: 'Opzeggen in Pax8...' })) { toast('Opzegging doorgegeven aan Pax8.', 'g'); close(true); }
  };
  return (
    <>
      <h3>{s.product}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{s.company} · {s.termLabel} · {s.status}{s.commitmentEnd ? ` · termijn tot ${datum(s.commitmentEnd)}` : ''}</div>
      {s.nceWindow ? <Msg kind="ok">Binnen 7 dagen na bestellen of verlengen: minderen en opzeggen kan nu nog.</Msg> : null}
      <Card title="Aantal wijzigen" icon={Plus}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <button className="btn s" onClick={() => setN(Math.max(1, n - 1))}><Minus size={13} /></button>
          <input type="number" min={1} value={n} onChange={(e) => setN(Math.max(1, Number(e.target.value) || 1))} style={{ width: 80 }} />
          <button className="btn s" onClick={() => setN(n + 1)}><Plus size={13} /></button>
          <span className="hint" style={{ margin: 0 }}>nu {s.qty}{n !== s.qty ? ` → ${n} (${n > s.qty ? '+' : ''}${n - s.qty})` : ''}</span>
          <Btn s v="p" disabled={n === s.qty || s.status === 'Cancelled'} onClick={wijzig}>Wijzigen in Pax8</Btn>
        </div>
      </Card>
      <Card title="Opzeggen" icon={Trash2}>
        <div className="btns">
          {[['nu', 'Per direct'], ['einde', 'Einde termijn'], ['datum', 'Op datum']].map(([k, l]) => <Btn s key={k} v={wanneer === k ? 'p' : ''} onClick={() => setWanneer(k)}>{l}</Btn>)}
          {wanneer === 'datum' && <input type="date" value={dat} onChange={(e) => setDat(e.target.value)} />}
          <Btn s v="d" disabled={s.status === 'Cancelled' || (wanneer === 'datum' && !dat)} onClick={zegOp}>Opzeggen</Btn>
        </div>
      </Card>
      <Card title="Historie" icon={History}>
        {!hist ? <Loading /> : !hist.length ? <div className="hint" style={{ margin: 0 }}>Geen historie.</div>
          : <table className="px-hist"><thead><tr><th>Datum</th><th className="r">Aantal</th><th>Status</th><th>Betaling</th></tr></thead>
            <tbody>{hist.map((h, i) => <tr key={i}><td>{datum(h.date)}</td><td className="r">{h.qty}</td><td>{h.status}</td><td>{h.billingTerm}</td></tr>)}</tbody></table>}
      </Card>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div>
    </>);
}

// ---------------------------------------------------------------- 4. Bestelhistorie
function Historie() {
  const [d, setD] = useState(null);
  const [wg, setWg] = useState('orders');
  const laad = (fresh) => api('px.inkoop.bestellingen', { fresh }, { quiet: !fresh }).then(setD).catch((e) => setD({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Loading text="Bestellingen ophalen..." />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  const klanten = [...new Set(d.orders.map((x) => x.company).filter(Boolean))].sort().map((x) => [x, x]);
  const soorten = { bestelling: 'Bestelling', wijziging: 'Aantal gewijzigd', opzegging: 'Opzegging', bedrijf: 'Bedrijf aangemaakt' };
  return (
    <>
      <div className="px-uitleg"><span className="hint" style={{ margin: 0 }}>Bestellingen uit Pax8 (ook die in de Pax8-portal zijn gedaan) en het logboek van wat er via de app is besteld, gewijzigd en opgezegd.</span>
        <Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
      <div className="btns" style={{ marginTop: 8 }}>
        <Btn s v={wg === 'orders' ? 'p' : ''} onClick={() => setWg('orders')}>Bestellingen ({d.orders.length})</Btn>
        <Btn s v={wg === 'log' ? 'p' : ''} onClick={() => setWg('log')}>Logboek app ({d.log.length})</Btn>
      </div>
      {wg === 'orders' ? <DataTabel titel="Pax8-bestellingen" kolommen={[
        { k: 'date', l: 'Datum', f: (r) => datum(r.date) }, { k: 'company', l: 'Klant' }, { k: 'what', l: 'Wat' },
        { k: 'by', l: 'Besteld door' }, { k: 'viaApp', l: 'Via', v: (r) => (r.viaApp ? 'app' : 'Pax8'), f: (r) => (r.viaApp ? <Chip k="g">app</Chip> : <Chip>Pax8-portal</Chip>) }, { k: 'id', l: 'Bestelnummer', f: (r) => <span className="hint">{r.id}</span> }]}
        rijen={d.orders} zoek={['company', 'what', 'by', 'id']} sort={['date', 'desc']} max={100}
        filters={[{ k: 'c', l: 'Klant', opties: klanten, fn: (r, w) => r.company === w }, { k: 'v', l: 'Via', opties: [['app', 'App'], ['pax8', 'Pax8-portal']], fn: (r, w) => (w === 'app' ? r.viaApp : !r.viaApp) },
          { k: 'p', l: 'Periode', opties: [['30', 'Laatste 30 dagen'], ['90', 'Laatste 90 dagen'], ['365', 'Laatste jaar']], fn: (r, w) => r.date && (Date.now() - new Date(r.date).getTime()) / 864e5 <= Number(w) }]} />
        : <DataTabel titel="Pax8-logboek app" kolommen={[
          { k: 'at', l: 'Wanneer', f: (r) => `${datum(r.at.slice(0, 10))} ${r.at.slice(11)}` }, { k: 'by', l: 'Wie' }, { k: 'kind', l: 'Soort', f: (r) => soorten[r.kind] || r.kind }, { k: 'text', l: 'Wat' }]}
          rijen={d.log.map((x, i) => ({ ...x, id: i }))} zoek={['text', 'by']} sort={['at', 'desc']} max={100}
          filters={[{ k: 's', l: 'Soort', opties: Object.entries(soorten), fn: (r, w) => r.kind === w }, { k: 'w', l: 'Wie', opties: [...new Set(d.log.map((x) => x.by).filter(Boolean))].map((x) => [x, x]), fn: (r, w) => r.by === w }]} />}
    </>);
}
