// Producten importeren (v2.119): pakbon, factuur, orderbevestiging of webshopbestelling inlezen (PDF, foto, Excel, CSV of geplakte
// tekst) en de producten die er nog niet zijn in een keer in Autotask aanmaken. Bestaande producten (zelfde artikel- of typenummer)
// worden nooit opnieuw aangemaakt; 'lijkt op' moet sales zelf kiezen. Gebruikt in de offerte (ProductPaneel) en in Voorraad.
import { useState } from 'react';
import { CheckCircle2, FileUp, Upload } from 'lucide-react';
import { act } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';

const eur = (n) => (n === null || n === undefined || n === '' ? '-' : `€ ${Number(n).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const leesBestand = (f) => new Promise((ok, fout) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = fout; r.readAsDataURL(f); });
const SOORT = { pakbon: 'Pakbon', factuur: 'Factuur', orderbevestiging: 'Orderbevestiging', webshopbestelling: 'Webshopbestelling', offerte: 'Offerte van leverancier', prijslijst: 'Prijslijst', anders: 'Document' };
const metMarge = (kost, m) => (kost === null || kost === undefined || kost === '' || Number(kost) <= 0 ? '' : Math.round(Number(kost) * (1 + Number(m || 0) / 100) * 100) / 100);

// Voorraad: in een eigen venster
export const productenImporteren = () => openModal((close) => <div><h3><FileUp size={18} /> Producten importeren</h3>
  <ProductImport knop="Aanmaken in Autotask" onKlaar={(r) => close(r)} onAnnuleer={() => close(null)} /></div>, { wide: true });

export function ProductImport({ onKlaar, onAnnuleer, knop = 'Toevoegen aan de offerte', offerte = false }) {
  const [bron, setBron] = useState({ name: '', data: '', text: '' });
  const [d, setD] = useState(null);           // uitkomst van vr.import.lees
  const [rij, setRij] = useState([]);         // bewerkbare regels
  const [marge, setMarge] = useState('');
  const [bezig, setBezig] = useState(false);
  const [uitkomst, setUitkomst] = useState(null);

  const kies = async (f) => {
    if (!f) return;
    if (f.size > 10 * 1024 * 1024) { toast('Het bestand is groter dan 10 MB.', 'e'); return; }
    setBron({ name: f.name, data: await leesBestand(f), text: '' });
  };
  const uitlezen = async () => {
    setBezig(true);
    const x = await act('vr.import.lees', { ...(bron.data ? { name: bron.name, data: bron.data } : { text: bron.text }), ...(marge !== '' ? { marge: Number(marge) } : {}) },
      { msg: 'Document uitlezen en vergelijken met de producten in Autotask (dit duurt even)...', nobusy: true });
    setBezig(false);
    if (!x) return;
    setD(x); setMarge(String(x.margin));
    setRij(x.lines.map((l) => ({ ...l, mee: true, price: l.price ?? '', cost: l.cost ?? '', updateCost: false })));
  };
  const zet = (i, w) => setRij(rij.map((r) => (r.i === i ? { ...r, ...w } : r)));
  const margeToepassen = () => setRij(rij.map((r) => (r.action === 'nieuw' && r.cost !== '' ? { ...r, price: metMarge(r.cost, marge) } : r)));

  const mee = rij.filter((r) => r.mee);
  const probleem = (r) => {
    if (!r.mee) return '';
    if (!r.action) return 'kies: bestaand product of nieuw';
    if (r.action === 'bestaand' && !r.productId) return 'kies het product';
    if (r.action === 'nieuw') {
      if (!String(r.name || '').trim()) return 'productnaam ontbreekt';
      if (r.cost === '' || Number(r.cost) < 0) return 'inkoopprijs ontbreekt';
      if (r.price === '' || Number(r.price) < 0) return 'verkoopprijs ontbreekt';
    }
    return '';
  };
  const open = mee.filter((r) => probleem(r));
  const nNieuw = mee.filter((r) => r.action === 'nieuw' && r.sameAs === undefined).length;

  const maak = async () => {
    setBezig(true);
    const x = await act('vr.import.maak', {
      items: mee.map((r) => ({ i: r.i, action: r.action, productId: r.action === 'bestaand' ? r.productId : undefined, brand: r.brand, name: r.name, model: r.model, sku: r.sku,
        cost: r.cost === '' ? null : Number(r.cost), price: r.price === '' ? null : Number(r.price), qty: Number(r.qty) || 1, updateCost: r.updateCost })),
      doc: { key: d.doc.key, kind: d.doc.kind, supplier: d.doc.supplier, number: d.doc.number }, marge: marge === '' ? undefined : Number(marge),
    }, { msg: `${mee.length} regel(s) verwerken in Autotask...`, nobusy: true });
    setBezig(false);
    if (!x) return;
    setUitkomst(x);
    if (!x.errors) { if (!offerte) toast(`${x.created} nieuw product(en) aangemaakt in Autotask.`, 'g'); onKlaar(x); }
  };

  if (uitkomst) {   // alleen als er fouten waren: laten zien wat wel en niet lukte
    const goed = uitkomst.results.filter((r) => !r.error);
    return (
      <>
        <Msg kind="warn">{uitkomst.errors} regel(s) lukten niet in Autotask. De rest is wel verwerkt{offerte ? ' en wordt aan de offerte toegevoegd' : ''}.</Msg>
        <ul>{uitkomst.results.map((r) => <li key={r.i}>{r.error ? <span style={{ color: 'var(--rd)' }}>{r.name}: {r.error}</span> : <span>{r.name}: {r.created ? 'aangemaakt' : 'bestond al'}</span>}</li>)}</ul>
        <div className="btns"><Btn v="p" onClick={() => onKlaar({ ...uitkomst, results: goed })}>{offerte ? `${goed.length} regel(s) toevoegen aan de offerte` : 'Sluiten'}</Btn></div>
      </>);
  }

  if (!d) {
    return (
      <>
        <div className="hint" style={{ marginTop: 0 }}>Pakbon, factuur, orderbevestiging of bestelling van een webshop: <b>PDF</b>, foto (JPG/PNG), Excel (XLSX) of CSV. Of plak de tekst van de bestelmail.
          Producten die al in Autotask staan (zelfde artikel- of typenummer) worden nooit opnieuw aangemaakt.</div>
        <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap', marginTop: 6 }}>
          <label className="btn s"><Upload size={14} /> Bestand kiezen
            <input type="file" accept=".pdf,.jpg,.jpeg,.png,.xlsx,.csv,.txt,.tsv,.htm,.html,.eml" style={{ display: 'none' }} onChange={(e) => kies(e.target.files[0])} /></label>
          {bron.name && <span><FileUp size={14} /> {bron.name} <button type="button" className="linkknop" onClick={() => setBron({ name: '', data: '', text: '' })}>weghalen</button></span>}
          <span style={{ marginLeft: 'auto' }}>Marge voor nieuwe producten <input type="number" step="1" value={marge} placeholder="standaard" onChange={(e) => setMarge(e.target.value)} style={{ width: 80 }} /> %</span>
        </div>
        {!bron.name && <textarea rows={5} value={bron.text} onChange={(e) => setBron({ ...bron, text: e.target.value })} style={{ width: '100%', marginTop: 6 }}
          placeholder="...of plak hier de tekst van de orderbevestiging of webshopbestelling (bijv. uit de bevestigingsmail)" />}
        <div className="btns" style={{ marginTop: 8 }}>
          <Btn v="p" icon={FileUp} disabled={bezig || (!bron.data && bron.text.trim().length < 10)} onClick={uitlezen}>{bezig ? 'Bezig met uitlezen...' : 'Uitlezen'}</Btn>
          {onAnnuleer && <Btn onClick={onAnnuleer}>Annuleren</Btn>}
        </div>
      </>);
  }

  return (
    <>
      <div className="row" style={{ gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <b>{SOORT[d.doc.kind] || 'Document'}{d.doc.number ? ` ${d.doc.number}` : ''}</b>
        {d.doc.supplier && <span>van {d.doc.supplier}</span>}
        <Chip k="g">{rij.filter((r) => r.status === 'bestaat').length} bestaat al</Chip>
        {rij.some((r) => r.status === 'lijkt') && <Chip k="o">{rij.filter((r) => r.status === 'lijkt').length} lijkt op een bestaand product</Chip>}
        <Chip k="b">{rij.filter((r) => r.status === 'nieuw').length} nieuw</Chip>
        <span style={{ marginLeft: 'auto' }}>Marge <input type="number" step="1" value={marge} onChange={(e) => setMarge(e.target.value)} style={{ width: 70 }} /> %
          <Btn s onClick={margeToepassen} title="Verkoopprijs van alle nieuwe producten opnieuw berekenen uit de inkoop">Toepassen op nieuwe</Btn></span>
      </div>
      {d.warnings.map((w) => <Msg key={w} kind="warn">{w}</Msg>)}
      {d.doc.note && <div className="hint">Opmerking op het document: {d.doc.note}</div>}
      <div style={{ overflowX: 'auto' }}>
        <table className="tbl" style={{ width: '100%', minWidth: 940, marginTop: 6 }}>
          <thead><tr><th style={{ width: 26 }} /><th style={{ width: 210 }}>Product in Autotask</th><th style={{ width: 110 }}>Merk</th><th style={{ minWidth: 220 }}>Product</th><th style={{ width: 120 }}>Type</th><th style={{ width: 110 }}>Artikelnr.</th>
            <th style={{ width: 60 }}>Aantal</th><th style={{ width: 90 }}>Inkoop</th><th style={{ width: 90 }}>Verkoop</th></tr></thead>
          <tbody>{rij.map((r) => {
            const nieuw = r.action === 'nieuw';
            const fout = probleem(r);
            // alleen een nieuw product is te bewerken; bij een bestaand product gewoon de tekst van het document
            const inp = (k, w, type = 'text') => (nieuw ? <input type={type} step="0.01" value={r[k] ?? ''} disabled={!r.mee} onChange={(e) => zet(r.i, { [k]: e.target.value })} style={{ width: w || '100%' }} />
              : <span style={{ fontSize: 12.5 }}>{r[k] || ''}</span>);
            return (
              <tr key={r.i} style={{ opacity: r.mee ? 1 : 0.45, background: !r.sure && r.mee ? 'var(--orl)' : undefined }}>
                <td><input type="checkbox" checked={r.mee} onChange={(e) => zet(r.i, { mee: e.target.checked })} title="Meenemen" /></td>
                <td>
                  {r.status === 'bestaat' && <><Chip k="g"><CheckCircle2 size={12} /> bestaat al</Chip><div className="hint" style={{ margin: 0 }}>{r.match.name}{r.match.model ? ` · ${r.match.model}` : ''}</div>
                    {r.costChanged && <label className="hint" style={{ margin: 0, display: 'flex', gap: 4 }}><input type="checkbox" checked={r.updateCost} onChange={(e) => zet(r.i, { updateCost: e.target.checked })} />
                      inkoop bijwerken ({eur(r.oldCost)} → {eur(r.cost)})</label>}</>}
                  {r.status === 'lijkt' && <select value={r.action === 'bestaand' ? String(r.productId) : r.action} onChange={(e) => {
                    const w = e.target.value;
                    if (w === 'nieuw' || w === '') zet(r.i, { action: w, productId: undefined });
                    else { const o = r.options.find((x) => String(x.id) === w); zet(r.i, { action: 'bestaand', productId: o.id, price: o.price ?? r.price }); }
                  }} style={{ width: '100%', borderColor: r.action ? undefined : 'var(--or)' }}>
                    <option value="">Kies: lijkt op...</option>
                    {r.options.map((o) => <option key={o.id} value={String(o.id)}>Zelfde als: {o.name}{o.model ? ` (${o.model})` : ''}</option>)}
                    <option value="nieuw">Nee, nieuw product aanmaken</option>
                  </select>}
                  {r.status === 'nieuw' && <Chip k="b">nieuw aanmaken</Chip>}
                  {r.sameAs !== undefined && nieuw && <div className="hint" style={{ margin: 0 }}>zelfde als regel {r.sameAs + 1}: één product</div>}
                  {!r.sure && <div className="hint" style={{ margin: 0, color: 'var(--or)' }}>Twijfel: {r.doubt || 'controleer deze regel'}</div>}
                  {fout && <div className="hint" style={{ margin: 0, color: 'var(--rd)' }}>{fout}</div>}
                </td>
                <td>{inp('brand')}</td><td>{inp('name')}</td><td>{inp('model')}</td><td>{inp('sku')}</td>
                <td><input type="number" min="1" step="1" value={r.qty} disabled={!r.mee} onChange={(e) => zet(r.i, { qty: e.target.value })} style={{ width: 55 }} /></td>
                <td>{nieuw ? inp('cost', 80, 'number') : eur(r.cost)}</td>
                <td>{nieuw || offerte ? <input type="number" step="0.01" value={r.price ?? ''} disabled={!r.mee} onChange={(e) => zet(r.i, { price: e.target.value })} style={{ width: 80 }} /> : eur(r.price)}</td>
              </tr>);
          })}</tbody>
        </table>
      </div>
      <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}>
        <Btn v="p" disabled={bezig || !mee.length || open.length > 0} onClick={maak}>
          {bezig ? 'Bezig...' : `${knop} (${mee.length} regel${mee.length === 1 ? '' : 's'}${nNieuw ? `, ${nNieuw} nieuw in Autotask` : ''})`}</Btn>
        <Btn onClick={() => { setD(null); setRij([]); }}>Ander document</Btn>
        {onAnnuleer && <Btn onClick={onAnnuleer}>Annuleren</Btn>}
        {open.length > 0 && <span className="hint" style={{ margin: 0, color: 'var(--rd)' }}>Nog {open.length} regel(s) aanvullen of kiezen.</span>}
      </div>
      {!offerte && <div className="hint">Alleen de producten worden aangemaakt. Aantallen komen op voorraad via de bestellijst of Pakbonnen (Binnen melden), zodat er niets dubbel wordt geteld.</div>}
    </>);
}
