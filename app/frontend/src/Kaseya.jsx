// Kaseya-producten: wat Justdata bij Kaseya afneemt (inkoop), in welke pakketten het zit en los op contracten (bijv. alleen
// Datto RMM + EDR bij een klant zonder pakket). Instellingen > Kaseya-producten (directie) en het bedrijfsvenster (Contracten).
import { useEffect, useState } from 'react';
import { Layers, Plus, Save, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Loading } from './ui.jsx';

export function KaseyaProducten() {
  const [d, setD] = useState(null);
  const [rijen, setRijen] = useState([]);
  const laad = () => api('ks.lijst', {}, { quiet: true }).then((r) => { setD(r); setRijen(r.products); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const zet = (i, k, w) => setRijen((r) => r.map((x, j) => (j === i ? { ...x, [k]: w } : x)));
  const pak = (i, p, aan) => setRijen((r) => r.map((x, j) => (j === i ? { ...x, packages: aan ? [...new Set([...(x.packages || []), p])] : (x.packages || []).filter((y) => y !== p) } : x)));
  const opslaan = async () => {
    const r = await act('ks.opslaan', { products: rijen }, { msg: 'Kaseya-producten opslaan en Autotask-diensten bijwerken...' });
    if (r) { toast(`Opgeslagen.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); laad(); }
  };
  const bundels = async () => {
    const r = await act('ks.pakketten', {}, { msg: 'Kaseya-diensten onder de pakketten zetten...' });
    if (r) toast(`${r.added} Kaseya-dienst(en) toegevoegd aan de pakketten.${r.errors.length ? ` Niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g');
  };
  return (
    <Card title="Kaseya-producten" icon={Layers} right={d.canEdit && <div className="btns">
      <Btn s icon={Plus} onClick={() => setRijen([...rijen, { name: '', unit: 'gebruiker', packages: [], includes: '', cost: '', price: '' }])}>Product</Btn>
      <Btn s v="p" icon={Save} onClick={opslaan}>Opslaan</Btn>
      <Btn s onClick={bundels} title="Kaseya-diensten onder de Service Bundles Basis / Extra Veilig / Extra Veilig++ zetten">Pakketten in Autotask bijwerken</Btn></div>}>
      <div className="hint" style={{ marginTop: 0 }}>Wat Justdata bij Kaseya afneemt, met de inkoopprijs per maand (Kaseya heeft geen openbare API: vul de prijzen van de Kaseya-factuur in). Vink aan in welke pakketten een product zit; de rest kun je los op een contract zetten (bijv. alleen Datto RMM + EDR voor een klant zonder pakket). Elk product wordt een Autotask-dienst 'Kaseya - naam'.</div>
      {d.suggested && <Msg kind="info">Dit is een voorstel op basis van wat de pakketten nu aanbieden (Basis = Kaseya 365 User; Extra Veilig(++) = meer). Pas het aan, vul de prijzen in en sla op.</Msg>}
      <div style={{ overflow: 'auto' }}>
        <table className="vastkop vr-stuk">
          <thead><tr><th>Product</th><th>Eenheid</th><th>Inkoop p/m</th><th>Verkoop p/m (los)</th>{Object.values(d.packages).map((p) => <th key={p}>{p}</th>)}<th>Wat zit erin</th><th /></tr></thead>
          <tbody>{rijen.map((x, i) => (
            <tr key={x.id || i}>
              <td><input value={x.name} onChange={(e) => zet(i, 'name', e.target.value)} style={{ width: 190 }} disabled={!d.canEdit} /></td>
              <td><select value={x.unit} onChange={(e) => zet(i, 'unit', e.target.value)} disabled={!d.canEdit} style={{ width: 'auto' }}>{Object.entries(d.units).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
              <td><input type="number" step="0.01" value={x.cost ?? ''} onChange={(e) => zet(i, 'cost', e.target.value)} style={{ width: 80 }} disabled={!d.canEdit} /></td>
              <td><input type="number" step="0.01" value={x.price ?? ''} onChange={(e) => zet(i, 'price', e.target.value)} style={{ width: 80 }} disabled={!d.canEdit} /></td>
              {Object.keys(d.packages).map((p) => <td key={p} style={{ textAlign: 'center' }}><input type="checkbox" checked={(x.packages || []).includes(p)} onChange={(e) => pak(i, p, e.target.checked)} disabled={!d.canEdit} /></td>)}
              <td><input value={x.includes || ''} onChange={(e) => zet(i, 'includes', e.target.value)} style={{ width: 260 }} disabled={!d.canEdit} /></td>
              <td>{d.canEdit && <Btn s icon={Trash2} onClick={() => setRijen(rijen.filter((_, j) => j !== i))} title="Weghalen uit de lijst" />}</td>
            </tr>))}</tbody>
        </table>
      </div>
    </Card>);
}

// Bedrijfsvenster > Contracten: een Kaseya-product los op een contract zetten (of het aantal aanpassen)
export async function kaseyaOpContract(contracten) {
  const r = await openModal((close) => <OpContract contracten={contracten} close={close} />, { wide: true });
  if (!r) return false;
  const x = await act('ks.contract', r, { msg: 'Contract aanpassen...' });
  if (x) toast(`Kaseya-product ${x.result}.`, 'g');
  return !!x;
}

function OpContract({ contracten, close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState({ contractId: (contracten.find((k) => k.default) || contracten[0] || {}).id || '', productId: '', qty: 1 });
  useEffect(() => { api('ks.lijst', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, products: [] })); }, []);
  if (!d) return <Loading />;
  const p = d.products.find((x) => x.id === v.productId);
  return (
    <>
      <h3><Layers size={18} style={{ verticalAlign: -3 }} /> Kaseya-product op het contract</h3>
      <div className="hint" style={{ marginTop: 0 }}>Bijv. alleen Datto RMM + EDR voor een klant zonder pakket, of een extra Kaseya-product naast het pakket. Min-aantal haalt eraf.</div>
      <label className="f">Contract</label>
      <select value={v.contractId} onChange={(e) => setV({ ...v, contractId: +e.target.value })}>{contracten.map((k) => <option key={k.id} value={k.id}>{k.name}{k.default ? ' (standaard)' : ''}</option>)}</select>
      <label className="f">Kaseya-product</label>
      <select value={v.productId} onChange={(e) => setV({ ...v, productId: e.target.value })}>
        <option value="">Kies...</option>{d.products.filter((x) => x.serviceId).map((x) => <option key={x.id} value={x.id}>{x.name} ({d.units[x.unit]}{x.price != null ? `, € ${Number(x.price).toFixed(2)}` : ''})</option>)}</select>
      {!d.products.some((x) => x.serviceId) && <Msg kind="warn">Sla eerst de Kaseya-producten op (Instellingen &gt; Kaseya-producten); dan bestaan de Autotask-diensten.</Msg>}
      {p && p.includes && <div className="hint">{p.includes}</div>}
      <label className="f">Aantal (+ erbij, - eraf)</label><input type="number" value={v.qty} onChange={(e) => setV({ ...v, qty: e.target.value })} style={{ width: 90 }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!v.contractId || !v.productId || !(parseInt(v.qty, 10) || 0)} onClick={() => close({ ...v, qty: parseInt(v.qty, 10) })}>Op het contract</button></div>
    </>);
}
