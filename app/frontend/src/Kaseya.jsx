// Losse Kaseya-diensten: Datto RMM (losse agent), Datto EDR (antivirus en EDR), Inky (e-mailbeveiliging) en Alleen back-up
// (Microsoft 365 / SaaS of endpoint). Instellingen > Kaseya (prijzen, directie) en het bedrijfsvenster (op het contract zetten).
import { useEffect, useState } from 'react';
import { FileSpreadsheet, Layers, RefreshCw, Save, Upload } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Loading } from './ui.jsx';

const eur = (n) => (n == null || n === '' ? '-' : `€ ${Number(n).toFixed(2).replace('.', ',')}`);

export function KaseyaProducten() {
  const [d, setD] = useState(null);
  const [rijen, setRijen] = useState([]);
  const laad = () => api('ks.lijst', {}, { quiet: true }).then((r) => { setD(r); setRijen(r.products); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const zet = (i, k, w) => setRijen((r) => r.map((x, j) => (j === i ? { ...x, [k]: w } : x)));
  const opslaan = async () => {
    const r = await act('ks.opslaan', { products: rijen.map((x) => ({ id: x.id, cost: x.cost, price: x.price })) }, { msg: 'Prijzen opslaan en Autotask-diensten bijwerken...' });
    if (r) { toast(`Opgeslagen.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(); }
  };
  return (
    <Card title="Losse Kaseya-diensten" icon={Layers} right={d.canEdit && <Btn s v="p" icon={Save} onClick={opslaan}>Opslaan</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>Wat een klant los kan afnemen, zonder pakket of naast het pakket. In de pakketten Basis, Extra Veilig en Extra Veilig++ zit Kaseya al; die staan hier niet.
        Vul de inkoop en verkoop per eenheid per maand in. Bij opslaan maakt de app per dienst een Autotask-dienst met deze naam aan, of werkt die bij.
        Op een contract zetten doe je in het bedrijfsvenster (Contracten &gt; Kaseya-diensten). De aantallen komen daar uit Datto RMM, Datto EDR, de back-up en Pax8.</div>
      <table className="vastkop">
        <thead><tr><th>Dienst</th><th>Eenheid</th><th>Inkoop p/m</th><th>Verkoop p/m</th><th>Marge</th><th>Aantal komt uit</th><th>Autotask</th></tr></thead>
        <tbody>{rijen.map((x, i) => {
          const marge = x.cost !== '' && x.cost != null && x.price !== '' && x.price != null ? Number(x.price) - Number(x.cost) : null;
          return (
            <tr key={x.id}>
              <td><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>{x.includes}</div></td>
              <td>{d.units[x.unit]}</td>
              <td><input type="number" step="0.01" value={x.cost ?? ''} onChange={(e) => zet(i, 'cost', e.target.value)} style={{ width: 90 }} disabled={!d.canEdit} /></td>
              <td><input type="number" step="0.01" value={x.price ?? ''} onChange={(e) => zet(i, 'price', e.target.value)} style={{ width: 90 }} disabled={!d.canEdit} /></td>
              <td>{marge == null ? '-' : <span style={{ color: marge < 0 ? 'var(--err)' : undefined }}>{eur(marge)}</span>}</td>
              <td className="hint">{x.source}</td>
              <td>{x.serviceId ? 'dienst bestaat' : <span className="hint">nog aanmaken (opslaan)</span>}</td>
            </tr>);
        })}</tbody>
      </table>
    </Card>);
}

// Bedrijfsvenster > Contracten: losse Kaseya-diensten aanvinken en op een contract zetten (aantal volgens de koppelingen)
export async function kaseyaOpContract(contracten, bedrijf = {}) {
  const r = await openModal((close) => <OpContract contracten={contracten} bedrijf={bedrijf} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('ks.contract', { ...r, companyId: bedrijf.id, companyName: bedrijf.name }, { msg: r.contractId === 'nieuw-tm' ? 'Time & Materials-contract aanmaken en diensten toevoegen...' : 'Contract aanpassen...' });
  if (x) toast(`Op het contract: ${x.result}.${x.errors?.length ? ` Niet gelukt: ${x.errors.join('; ')}` : ''}`, x.errors?.length ? 'e' : 'g');
  return !!x;
}

function OpContract({ contracten, bedrijf, close }) {
  const [d, setD] = useState(null);
  const [tel, setTel] = useState(null);
  const [contractId, setContractId] = useState((contracten.find((k) => k.default) || contracten[0] || {}).id || 'nieuw-tm');
  const [keuze, setKeuze] = useState({});   // key -> {aan, qty, zelf}: zelf = aantal met de hand ingevuld
  const [backup, setBackup] = useState('backup-saas');
  useEffect(() => { api('ks.lijst', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, products: [] })); }, []);
  const tellen = () => {
    setTel(null);
    api('ks.telling', { companyId: bedrijf.id, companyName: bedrijf.name, contractId }, { quiet: true }).then(setTel).catch((e) => setTel({ error: e.message, counts: {}, onContract: {} }));
  };
  useEffect(tellen, [contractId]);
  useEffect(() => {   // voorstel: aantal volgens de koppeling minus wat al op het contract staat
    if (!tel || !d) return;
    const n = {};
    for (const p of d.products) {
      const t = (tel.counts || {})[p.id] || {};
      const op = (tel.onContract || {})[p.id] || 0;
      const verschil = t.qty != null ? t.qty - op : 0;
      n[p.id] = { aan: (keuze[p.id] || {}).aan ?? false, ...((keuze[p.id] || {}).zelf ? { qty: keuze[p.id].qty, zelf: true } : { qty: verschil || (op ? 0 : 1) }) };
    }
    setKeuze(n);
    if ((tel.counts?.['backup-endpoint']?.qty || 0) > 0 && !(tel.counts?.['backup-saas']?.qty)) setBackup('backup-endpoint');
  }, [tel, d]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading />;
  const zonderDienst = d.products.filter((p) => !p.serviceId);
  const zichtbaar = d.products.filter((p) => !p.id.startsWith('backup-') || p.id === backup);
  const gekozen = zichtbaar.filter((p) => keuze[p.id]?.aan && (parseInt(keuze[p.id].qty, 10) || 0));
  const zet = (k, w) => setKeuze({ ...keuze, [k]: { ...(keuze[k] || {}), ...w } });
  const totaal = gekozen.reduce((t, p) => t + (Number(p.price) || 0) * (parseInt(keuze[p.id].qty, 10) || 0), 0);
  const rij = (p) => {
    const t = (tel?.counts || {})[p.id] || {};
    const op = (tel?.onContract || {})[p.id];
    const k = keuze[p.id] || {};
    return (
      <tr key={p.id}>
        <td><label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', cursor: 'pointer' }}>
          <input type="checkbox" checked={!!k.aan} disabled={!p.serviceId} onChange={(e) => zet(p.id, { aan: e.target.checked })} />
          <span><b>{p.group === 'Alleen back-up' ? 'Alleen back-up' : p.name}</b><span className="hint" style={{ display: 'block', margin: 0 }}>{p.includes}</span></span></label>
          {p.group === 'Alleen back-up' && <div className="btns" style={{ margin: '4px 0 0 24px' }}>
            {d.products.filter((x) => x.group === 'Alleen back-up').map((x) => <button key={x.id} type="button" className={`btn s${backup === x.id ? ' p' : ''}`} onClick={() => setBackup(x.id)}>
              {x.id === 'backup-saas' ? 'Microsoft 365 (SaaS)' : 'Endpoint (computer/server)'}</button>)}</div>}</td>
        <td className="hint">{tel ? (t.qty != null ? <b style={{ color: 'var(--text)' }}>{t.qty}</b> : '-') : <Loading />}{tel && <div style={{ margin: 0 }}>{t.note}</div>}</td>
        <td>{op != null ? op : contractId === 'nieuw-tm' ? '-' : 0}</td>
        <td><input type="number" value={k.qty ?? ''} onChange={(e) => zet(p.id, { qty: e.target.value, aan: true, zelf: true })} style={{ width: 80 }} disabled={!p.serviceId} /></td>
        <td>{eur(p.price)} {d.units[p.unit]}</td>
      </tr>);
  };
  return (
    <>
      <h3><Layers size={18} style={{ verticalAlign: -3 }} /> Losse Kaseya-diensten voor {bedrijf.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Vink aan wat de klant los afneemt. Het aantal is een voorstel uit Datto RMM, Datto EDR, de back-up en Pax8, min wat al op het contract staat. Een min-aantal haalt eraf.</div>
      <label className="f">Contract</label>
      <select value={contractId} onChange={(e) => { setTel(null); setKeuze(Object.fromEntries(Object.entries(keuze).map(([k, w]) => [k, { aan: w.aan }])));   // ander contract: aantallen opnieuw voorstellen
        setContractId(e.target.value === 'nieuw-tm' ? 'nieuw-tm' : +e.target.value); }}>
        {contracten.map((k) => <option key={k.id} value={k.id}>{k.name}{k.type ? ` (${k.type})` : ''}{k.default ? ' · standaard' : ''}</option>)}
        <option value="nieuw-tm">+ Nieuw Time &amp; Materials-contract aanmaken</option></select>
      {contractId === 'nieuw-tm' && <div className="hint">{contracten.length ? '' : 'Deze klant heeft nog geen contract. '}De app maakt een Time &amp; Materials-contract (standaardcontract, tarief L1/L2) en zet de diensten daar los op.</div>}
      {zonderDienst.length > 0 && <Msg kind="warn">Nog geen Autotask-dienst voor: {zonderDienst.map((p) => p.name).join(', ')}. Vul de prijzen in bij Instellingen &gt; Kaseya en sla op.</Msg>}
      {tel?.error && <Msg kind="warn">Aantallen ophalen lukte niet: {tel.error}</Msg>}
      <table className="vastkop" style={{ marginTop: 8 }}>
        <thead><tr><th>Dienst</th><th>Volgens koppeling</th><th>Op contract</th><th>Erbij (+) / eraf (-)</th><th>Prijs</th></tr></thead>
        <tbody>{zichtbaar.map(rij)}</tbody>
      </table>
      <div className="row" style={{ justifyContent: 'space-between', marginTop: 6 }}>
        <Btn s icon={RefreshCw} onClick={tellen}>Aantallen opnieuw ophalen</Btn>
        {gekozen.length > 0 && <span>Verandering per maand: <b>{eur(totaal)}</b></span>}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!gekozen.length} onClick={() => close({ contractId, items: gekozen.map((p) => ({ productId: p.id, qty: parseInt(keuze[p.id].qty, 10) })) })}>Op het contract</button></div>
    </>);
}

// Kaseya-factuur inlezen (Excel-export uit het Kaseya-portaal, tabblad Details): inkoop en verbruik per klant (h_kaseya.ks.factuur)
export async function kaseyaFactuurInlezen() {
  const bestand = await new Promise((klaar) => {
    const inp = document.createElement('input');
    inp.type = 'file';
    inp.accept = '.xls,.xml';
    inp.onchange = () => klaar(inp.files?.[0] || null);
    inp.click();
  });
  if (!bestand) return null;
  const r = await act('ks.factuur', { name: bestand.name, data: await bestand.text() }, { msg: 'Kaseya-factuur inlezen...' });
  if (r) toast(`Factuur ${r.summary.invoice} ingelezen: ${r.summary.customers.length} klanten met verbruik${r.updated.length ? `; inkoop bijgewerkt: ${r.updated.join(', ')}` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g');
  return r;
}

const SOORT = { user: 'Kaseya 365 User (plaatsen)', endpoint: 'Kaseya 365 Endpoint (plaatsen)', perklant: 'Per klant (verbruik)', klant: 'Van een klant', algemeen: 'Algemeen', intern: 'Eigen kosten' };

// Instellingen > Kaseya: laatst ingelezen factuur en van welke factuurregel de inkoop van elke losse dienst komt
export function KaseyaFactuur() {
  const [d, setD] = useState(null);
  const [links, setLinks] = useState({});
  const [los, setLos] = useState([]);
  const laad = () => Promise.all([api('ks.factuur.lees', {}, { quiet: true }), api('ks.lijst', {}, { quiet: true })])
    .then(([f, l]) => { setD(f); setLinks(f.links || {}); setLos(l.products || []); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const s = d.summary;
  const inlezen = async () => { if (await kaseyaFactuurInlezen()) laad(); };
  const koppel = async () => {
    const r = await act('ks.factuur.koppel', { links }, { msg: 'Inkoop koppelen...' });
    if (r) { toast(`Opgeslagen${r.updated.length ? `; inkoop bijgewerkt: ${r.updated.join(', ')}` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g'); laad(); }
  };
  const keuzes = s ? [['@user', `Kaseya 365 User, gemiddeld (${eur(s.user.rate)})`], ['@endpoint', `Kaseya 365 Endpoint, gemiddeld (${eur(s.endpoint.rate)})`],
    ...s.products.filter((p) => p.soort !== 'intern' && p.rate > 0).map((p) => [p.item, `${p.item} (${eur(p.rate)})`])] : [];
  return (
    <Card title="Kaseya-factuur (inkoop)" icon={FileSpreadsheet} right={d.canEdit && <Btn s icon={Upload} onClick={inlezen}>Factuur inlezen</Btn>}>
      <div className="hint" style={{ marginTop: 0 }}>Kaseya heeft geen API voor facturen of inkoopprijzen. Lees daarom elke maand de factuur in: in het Kaseya-portaal de factuur
        exporteren naar Excel (met het tabblad Details). De app haalt daar de inkoop per product en het verbruik per klant uit en gebruikt dat in Management &gt; Contractcontrole.</div>
      {!s ? <Msg kind="info">Nog geen factuur ingelezen.</Msg> : <>
        <div className="row" style={{ gap: 18, flexWrap: 'wrap' }}>
          <span>Factuur <b>{s.invoice}</b> ({s.period}){s.readAt ? `, ingelezen ${s.readAt}` : ''}</span>
          <span>Totaal <b>{eur(s.total)}</b></span>
          <span>Kaseya 365 User: <b>{s.user.used}</b> van <b>{s.user.seats}</b> plaatsen in gebruik</span>
          <span>Kaseya 365 Endpoint: <b>{s.endpoint.seats}</b> plaatsen</span>
        </div>
        <table className="vastkop" style={{ marginTop: 8 }}>
          <thead><tr><th>Product op de factuur</th><th>Soort</th><th className="r">Aantal</th><th className="r">Per stuk</th><th className="r">Totaal</th></tr></thead>
          <tbody>{s.products.map((p) => <tr key={p.item}><td>{p.item}</td><td className="hint">{SOORT[p.soort] || p.soort}</td>
            <td className="r">{p.qty}</td><td className="r" style={{ whiteSpace: 'nowrap' }}>{eur(p.rate)}</td><td className="r" style={{ whiteSpace: 'nowrap' }}>{eur(p.total)}</td></tr>)}</tbody>
        </table>
        <div style={{ fontWeight: 700, marginTop: 10 }}>Inkoop van de losse diensten automatisch uit de factuur</div>
        <div className="hint" style={{ marginTop: 0 }}>Kies per losse dienst waar de inkoop vandaan komt. Bij elke nieuwe factuur werkt de app de inkoop (en de Autotask-dienst) dan zelf bij.</div>
        <table className="vastkop">
          <thead><tr><th>Losse dienst</th><th>Inkoop nu</th><th>Inkoop komt uit</th></tr></thead>
          <tbody>{los.map((p) => <tr key={p.id}><td>{p.name}</td><td>{eur(p.cost)}</td>
            <td><select value={links[p.id] || ''} disabled={!d.canEdit} onChange={(e) => setLinks({ ...links, [p.id]: e.target.value })}>
              <option value="">(zelf invullen)</option>{keuzes.map(([w, l]) => <option key={w} value={w}>{l}</option>)}</select></td></tr>)}</tbody>
        </table>
        {d.canEdit && <div className="btns" style={{ marginTop: 6 }}><Btn s v="p" icon={Save} onClick={koppel}>Opslaan en inkoop bijwerken</Btn></div>}
      </>}
    </Card>);
}

// Oude naam (Instellingen importeert hem nog)
export const KaseyaKlanten = KaseyaFactuur;
