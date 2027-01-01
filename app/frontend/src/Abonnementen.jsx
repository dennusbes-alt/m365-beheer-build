// Eigen abonnementen (v2.105): Telefoon- en tabletbeheer (Intune) en Secudoc (beveiligd mailen), plus pakketten (service bundles).
// - AbonnementKeuze: kiezen in elke invoer (afronden, ticketvenster, samensteller).
// - abonnementWijzigen(t): +/- direct op het standaard servicedeskcontract van de klant (abo.wijzig); de wijziging komt vanzelf bij de
//   abonnementswijzigingen voor Exact (Ready to Invoice).
// - AbonnementenInstellingen (Instellingen > Abonnementen, directie): prijzen per abonnement en de huidige klanten met aantallen
//   (beginstand), die op het standaardcontract van de klant in Autotask worden gezet.
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Layers, Minus, Package, Plus, Save, Search, Smartphone, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, Kies } from './ui.jsx';
import { KlantKiezen } from './ContractDocs.jsx';

const eur = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const PAKKET_EERST = ['Basis', 'Extra Veilig', 'Extra Veilig++'];
let _abo = null;
let _pak = null;
export const aboLijst = (fresh) => (!fresh && _abo ? _abo : (_abo = api('abo.lijst', { fresh: !!fresh }, { quiet: true }).catch((e) => { _abo = null; throw e; })));
const pakketLijst = () => (_pak || (_pak = api('bd.contract.catalogus', {}, { quiet: true })
  .then((r) => (r.items || []).filter((x) => x.kind === 'bundle')
    .sort((a, b) => ((PAKKET_EERST.indexOf(a.name) + 1 || 99) - (PAKKET_EERST.indexOf(b.name) + 1 || 99)) || a.name.localeCompare(b.name)))
  .catch((e) => { _pak = null; throw e; })));

// ---------------------------------------------------------------- keuze
// kind 'abonnement': value {key, product}; kind 'pakket': value {itemId, product}
export function AbonnementKeuze({ kind = 'abonnement', value, onChange }) {
  const [l, setL] = useState(null);
  useEffect(() => {
    let weg = false;
    (kind === 'pakket' ? pakketLijst().then((items) => ({ items })) : aboLijst()).then((r) => { if (!weg) setL(r); }).catch((e) => { if (!weg) setL({ error: e.message }); });
    return () => { weg = true; };
  }, [kind]);
  if (!l) return <Loading text={kind === 'pakket' ? 'Pakketten ophalen...' : 'Abonnementen ophalen...'} />;
  if (l.error) return <Msg kind="warn">{l.error}</Msg>;
  if (kind === 'pakket') {
    return (
      <select value={value?.itemId || ''} onChange={(e) => { const p = l.items.find((x) => String(x.id) === e.target.value); onChange({ itemId: p ? p.id : '', product: p ? p.name : '' }); }} style={{ width: '100%' }}>
        <option value="">Kies het pakket (service bundle)...</option>
        {l.items.map((p) => <option key={p.id} value={p.id}>{p.name}{p.price != null ? ` (${eur(p.price)} p/m per gebruiker)` : ''}</option>)}
      </select>);
  }
  return (
    <div className="tel-keuze"><div style={{ display: 'grid', gap: 6 }}>
      {l.items.map((a) => (
        <button key={a.key} type="button" className={`tel-kaart${value?.key === a.key ? ' on' : ''}`} onClick={() => onChange({ key: a.key, product: a.name })}>
          <span className="tel-vink">{value?.key === a.key ? <CheckCircle2 size={18} /> : <i />}</span>
          <span className="tel-tekst"><b>{a.name}</b><small>{a.unitLabel || `per ${a.unit}`}{a.note ? ` · ${a.note}` : ''}</small></span>
          <span className="tel-prijs">{eur(a.price)}<small>p/m</small></span>
        </button>))}
    </div></div>);
}

// ---------------------------------------------------------------- +/- vanuit een ticket of het bedrijfsvenster
export function abonnementWijzigen(t) {
  return openModal((close) => <AboVenster t={t} close={close} />);
}

function AboVenster({ t, close }) {
  const [kind, setKind] = useState('abonnement');
  const [keuze, setKeuze] = useState({});
  const [qty, setQty] = useState(1);
  const [voor, setVoor] = useState('');
  const [bezig, setBezig] = useState(false);
  const n = parseInt(qty, 10) || 0;
  const klaar = (kind === 'pakket' ? !!keuze.itemId : !!keuze.key) && n !== 0;
  const opslaan = async () => {
    setBezig(true);
    const r = await act('abo.wijzig', { companyId: t.companyId, company: t.company || '', kind, ...(kind === 'pakket' ? { itemId: keuze.itemId } : { key: keuze.key }),
      qty: n, forWho: voor.trim(), ticketId: t.id || null, ticketNumber: t.number || t.ticketNumber || '' }, { msg: 'Op het contract zetten...' });
    setBezig(false);
    if (r) { toast(`${r.result}. Staat bij de abonnementswijzigingen voor Exact.`, 'g'); close(r); }
  };
  return (
    <>
      <h3>Abonnement of pakket +/-{t.company ? `: ${t.company}` : ''}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Gaat direct op het standaard servicedeskcontract van de klant (Full Service of Time &amp; Materials) en komt
        {t.id ? ' via dit ticket' : ' via een Ready to Invoice-ticket'} bij Facturatie &gt; Abonnementswijzigingen om in Exact te verwerken.</div>
      <div className="btns" style={{ margin: '8px 0' }}>
        <Kies on={kind === 'abonnement'} icon={Smartphone} onClick={() => { setKind('abonnement'); setKeuze({}); }}>Abonnement</Kies>
        <Kies on={kind === 'pakket'} icon={Package} onClick={() => { setKind('pakket'); setKeuze({}); }}>Pakket (per gebruiker)</Kies>
      </div>
      <AbonnementKeuze kind={kind} value={keuze} onChange={setKeuze} />
      <div className="btns" style={{ margin: '10px 0 0', alignItems: 'center' }}>
        <Btn s icon={Minus} onClick={() => setQty(n - 1 === 0 ? -1 : n - 1)} title="Eraf" />
        <input type="number" value={qty} onChange={(e) => setQty(e.target.value)} style={{ width: 80, textAlign: 'center' }} />
        <Btn s icon={Plus} onClick={() => setQty(n + 1 === 0 ? 1 : n + 1)} title="Erbij" />
        <span className="hint" style={{ margin: 0 }}>{n > 0 ? `${n} erbij` : n < 0 ? `${-n} eraf` : ''}</span>
      </div>
      <input value={voor} onChange={(e) => setVoor(e.target.value)} placeholder="Voor wie / welk toestel (optioneel)" style={{ width: '100%', marginTop: 8 }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!klaar || bezig} onClick={opslaan}>{n < 0 ? 'Eraf halen' : 'Erbij zetten'}</button></div>
    </>);
}

// ---------------------------------------------------------------- Instellingen > Abonnementen
export function AbonnementenInstellingen() {
  return <><AboPrijzen /><div style={{ height: 14 }} /><AboStand /></>;
}

function AboPrijzen() {
  const [d, setD] = useState(null);
  const [rij, setRij] = useState({});
  const laad = (fresh) => aboLijst(fresh).then((r) => { setD(r); setRij(Object.fromEntries(r.items.map((x) => [x.key, { ...x }]))); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); }, []);
  if (!d) return <Card title="Abonnementen" icon={Smartphone}><Loading text="Abonnementen ophalen..." /></Card>;
  if (d.error) return <Card title="Abonnementen" icon={Smartphone}><Msg kind="warn">{d.error}</Msg></Card>;
  const zet = (k, w) => setRij({ ...rij, [k]: { ...rij[k], ...w } });
  const bewaar = async (k) => {
    const x = rij[k];
    const r = await act('abo.product.set', { key: k === '_nieuw' ? '' : k, name: x.name, unit: x.unit, cost: x.cost, price: x.price, note: x.note }, { msg: 'Opslaan en in Autotask bijwerken...' });
    if (r) { _abo = null; toast(r.autotaskError ? `Bewaard; Autotask: ${r.autotaskError}` : 'Bewaard en de dienst in Autotask bijgewerkt.', r.autotaskError ? 'o' : 'g'); laad(true); }
  };
  const nieuw = () => {   // pas bij Opslaan in de gedeelde lijst en in Autotask
    if (rij._nieuw) return;
    const x = { key: '_nieuw', name: '', unit: 'gebruiker', cost: 0, price: 0, note: '' };
    setRij({ ...rij, _nieuw: x }); setD({ ...d, items: [...d.items, x] });
  };
  const weg = async (k) => { if (k === '_nieuw') { laad(false); return; } if (await ask(`'${rij[k].name}' niet meer aanbieden? (Lopende contracten veranderen niet.)`, 'Weghalen', true) && await act('abo.product.set', { key: k, weg: true }, { quiet: true })) { _abo = null; laad(true); } };
  return (
    <Card title="Abonnementen die Justdata verkoopt" icon={Smartphone} right={d.canEdit ? <Btn s icon={Plus} onClick={nieuw}>Abonnement toevoegen</Btn> : null}>
      <div className="hint" style={{ marginTop: 0 }}>Elk abonnement is een dienst in Autotask (met inkoop en verkoop) en staat overal waar je abonnementen kiest: sales (samensteller en offerte),
        tickets, het bedrijfsvenster en afronden. Plussen en minnen gaat altijd op het standaard servicedeskcontract van de klant en komt op Ready to Invoice voor Exact.</div>
      {d.items.map((a) => { const x = rij[a.key] || a; return (
        <div key={a.key} className="card" style={{ padding: '8px 12px', margin: '6px 0', display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'flex-end' }}>
          <div style={{ flex: '2 1 240px' }}><label className="f">Naam</label>
            <input value={x.name} placeholder="Naam van het abonnement" disabled={!d.canEdit} onChange={(e) => zet(a.key, { name: e.target.value })} style={{ width: '100%' }} /></div>
          <div><label className="f">Per</label><select value={x.unit} disabled={!d.canEdit} onChange={(e) => zet(a.key, { unit: e.target.value })} style={{ width: 'auto' }}>
            {Object.entries(d.units || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
          <div><label className="f">Inkoop p/m</label><input type="number" step="0.01" value={x.cost} disabled={!d.canEdit} onChange={(e) => zet(a.key, { cost: e.target.value })} style={{ width: 90 }} /></div>
          <div><label className="f">Verkoop p/m</label><input type="number" step="0.01" value={x.price} disabled={!d.canEdit} onChange={(e) => zet(a.key, { price: e.target.value })} style={{ width: 90 }} /></div>
          <div style={{ flex: '3 1 260px' }}><label className="f">Toelichting</label><input value={x.note || ''} disabled={!d.canEdit} onChange={(e) => zet(a.key, { note: e.target.value })} style={{ width: '100%' }} /></div>
          <div className="btns" style={{ margin: 0, alignItems: 'center' }}>{d.canEdit && <><Btn s v="p" icon={Save} onClick={() => bewaar(a.key)}>Opslaan</Btn><Btn s icon={Trash2} title="Niet meer aanbieden" onClick={() => weg(a.key)} /></>}
            {a.key === '_nieuw' ? <Chip k="o">nieuw</Chip> : a.serviceId ? <Chip k="g">in Autotask</Chip> : <Chip k="o">dienst volgt bij gebruik</Chip>}</div>
        </div>); })}
    </Card>);
}

function AboStand() {
  const [d, setD] = useState(null);
  const [rows, setRows] = useState([]);
  const [zoek, setZoek] = useState('');
  const [uit, setUit] = useState(null);
  const orig = useRef({});
  const laad = (fresh) => api('abo.stand', { fresh: !!fresh }, { quiet: true }).then((r) => {
    setD(r); setRows(r.rows.map((x) => ({ ...x, counts: { ...(x.counts || {}) } })));
    orig.current = Object.fromEntries(r.rows.map((x) => [x.companyId, JSON.stringify(x.counts || {})]));
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(true); }, []);
  if (!d) return <Card title="Huidige klanten en aantallen" icon={Layers}><Loading text="Ophalen..." /></Card>;
  if (d.error) return <Card title="Huidige klanten en aantallen" icon={Layers}><Msg kind="warn">{d.error}</Msg></Card>;
  const gewijzigd = rows.filter((x) => orig.current[x.companyId] !== JSON.stringify(x.counts || {}));
  const zet = (cid, key, v) => setRows(rows.map((x) => (x.companyId === cid ? { ...x, counts: { ...x.counts, [key]: v === '' ? '' : Math.max(0, parseInt(v, 10) || 0) } } : x)));
  const erbij = async () => {
    const k = await openModal((close) => <KlantKiezen close={close} titel="Klant toevoegen" uitleg="Welke klant neemt een van deze abonnementen af?" />);
    if (!k) return;
    if (rows.some((x) => x.companyId === k.id)) { toast(`${k.name} staat er al in.`, 'o'); return; }
    setRows([{ companyId: k.id, company: k.name, counts: Object.fromEntries(d.items.map((a) => [a.key, 0])) }, ...rows]);
  };
  const opslaan = async () => {
    // alleen wat hier echt is aangepast: de rest kan intussen via een ticket zijn gewijzigd en mag niet terug naar het oude aantal
    const oud = (x) => JSON.parse(orig.current[x.companyId] || '{}');
    const lijst = gewijzigd.map((x) => ({ companyId: x.companyId, company: x.company, counts: Object.fromEntries(Object.entries(x.counts).map(([k, v]) => [k, parseInt(v, 10) || 0]).filter(([k, v]) => v !== (oud(x)[k] || 0))) }))
      .filter((x) => Object.keys(x.counts).length);
    if (!lijst.length) { toast('Vul eerst een aantal in.', 'o'); return; }
    if (!await ask(`${lijst.length} klant(en) bijwerken? De aantallen worden op het standaard servicedeskcontract in Autotask gezet (verschil met wat er nu staat). `
      + 'Dit is de historische stand (staat al in Exact): het gaat niet naar Facturatie.', 'Bijwerken')) return;
    const r = await act('abo.stand.set', { rows: lijst }, { msg: 'Op de contracten zetten...' });
    if (r) { setUit(r); toast(r.errors?.length ? `Deels gelukt: ${r.errors.length} fout(en).` : 'Alle aantallen staan op de contracten.', r.errors?.length ? 'o' : 'g'); laad(true); }
  };
  const q = zoek.trim().toLowerCase();
  const zicht = rows.filter((x) => !q || String(x.company || '').toLowerCase().includes(q));
  const totaal = (key) => rows.reduce((s, x) => s + (parseInt(x.counts?.[key], 10) || 0), 0);
  return (
    <Card title="Huidige klanten en aantallen" icon={Layers} right={d.canEdit ? <Btn s icon={Plus} onClick={erbij}>Klant toevoegen</Btn> : null}>
      <div className="hint" style={{ marginTop: 0 }}>Voer per klant in hoeveel er nu lopen. Bij opslaan zet de app het verschil op het standaard servicedeskcontract van de klant in Autotask
        (Full Service of Time &amp; Materials; zonder contract wordt Time &amp; Materials aangemaakt). Dit is de historische stand die al in Exact staat: het gaat
        niet naar Facturatie. Daarna kloppen de aantallen; elke volgende +/- (ticket, bedrijf, afronden) gaat wel naar Ready to Invoice voor Exact.</div>
      <div className="btns" style={{ alignItems: 'center', margin: '4px 0 8px' }}>
        <div className="ts-zoek" style={{ minWidth: 220 }}><Search size={14} /><input value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek klant..." /></div>
        {d.items.map((a) => <Chip key={a.key}>{a.name}: {totaal(a.key)}</Chip>)}
      </div>
      {!rows.length && <div className="hint">Nog geen klanten ingevoerd. Klik op Klant toevoegen.</div>}
      {rows.length > 0 && <table style={{ width: '100%' }}><thead><tr><th>Klant</th>{d.items.map((a) => <th key={a.key} style={{ textAlign: 'center' }}>{a.name}<div className="hint" style={{ margin: 0, fontWeight: 400 }}>{a.unitLabel || `per ${a.unit}`}</div></th>)}<th>Bijgewerkt</th></tr></thead><tbody>
        {zicht.map((x) => (
          <tr key={x.companyId} style={{ background: orig.current[x.companyId] !== JSON.stringify(x.counts || {}) ? '#fff7e6' : undefined }}>
            <td><b>{x.company}</b></td>
            {d.items.map((a) => <td key={a.key} style={{ textAlign: 'center' }}><input type="number" min="0" disabled={!d.canEdit} value={x.counts?.[a.key] ?? 0} onChange={(e) => zet(x.companyId, a.key, e.target.value)} style={{ width: 80, textAlign: 'center' }} /></td>)}
            <td className="hint">{x.by ? `${x.by} · ${x.at || ''}` : 'nieuw'}</td>
          </tr>))}
      </tbody></table>}
      {d.canEdit && <div className="btns" style={{ marginTop: 10, alignItems: 'center' }}>
        <Btn v="p" icon={Save} disabled={!gewijzigd.length} onClick={opslaan}>Opslaan en op de contracten zetten{gewijzigd.length ? ` (${gewijzigd.length})` : ''}</Btn>
      </div>}
      {uit && <div style={{ marginTop: 8 }}>{(uit.results || []).map((r, i) => <div key={i} className="hint" style={{ margin: 0 }}><b>{r.company}</b>: {(r.result || []).join('; ') || 'niets gewijzigd'}</div>)}
        {(uit.errors || []).map((r, i) => <Msg key={i} kind="warn">{r}</Msg>)}</div>}
    </Card>);
}
