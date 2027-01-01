// Management > Licenties: de conceptfactuur van Pax8 naast het aantal op de contracten in Autotask (h_pax8concept). Alleen lezen.
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Download, ReceiptText, RefreshCw } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { openBedrijf } from './store.jsx';
import { Btn, Card, Chip, csv, Kies, Loading, norm, SearchBox } from './ui.jsx';

export default function Pax8Concept({ klaar }) {
  const [open, setOpen] = useState(false);
  const [maand, setMaand] = useState(1);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [alleen, setAlleen] = useState(true);
  const [q, setQ] = useState('');
  const [keer, setKeer] = useState(0);
  useEffect(() => {
    if (!open) return undefined;
    let geldig = true; setD(null); setFout('');
    api('mg.lic.concept', { month: maand, fresh: keer > 0 }, { quiet: true }).then((r) => geldig && setD(r)).catch((e) => geldig && setFout(e.message));
    return () => { geldig = false; };
  }, [open, maand, keer, klaar]);
  const geld = (n) => (d?.currency ? Number(n || 0).toLocaleString('nl-NL', { style: 'currency', currency: d.currency }) : Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
  const afwijk = (d?.customers || []).filter((k) => k.diffs).length;
  const lijst = (d?.customers || []).filter((k) => (!alleen || !d.ready || k.diffs) && norm(k.name).includes(norm(q).trim()));
  const exporteer = () => csv(`pax8-concept-${maand ? 'volgende' : 'deze'}-maand.csv`, [['Klant', 'Product', 'Soort', 'Aantal op concept', 'Aantal op contract', 'Inkoop'], ...d.customers.flatMap((k) => k.products.map((p) => [k.name, p.name, p.kinds.join(', '), p.qty ?? '', p.contract ?? '', p.cost]))]);
  return (
    <Card title="Conceptfactuur van Pax8" icon={ReceiptText} right={<button type="button" className="linkknop" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <>Inklappen <ChevronDown size={13} /></> : <>Tonen <ChevronRight size={13} /></>}</button>}>
      {!open ? <div className="hint" style={{ margin: 0 }}>Wat Pax8 gaat factureren, naast wat op de contracten staat.</div> : <>
        <div className="btns"><Kies on={maand === 1} onClick={() => setMaand(1)}>Volgende maand</Kies><Kies on={maand === 0} onClick={() => setMaand(0)}>Deze maand</Kies>
          <Btn s icon={RefreshCw} onClick={() => setKeer((n) => n + 1)}>Vernieuwen</Btn><Btn s icon={Download} disabled={!d?.lines} onClick={exporteer}>CSV</Btn></div>
        {fout ? <Msg kind="warn">{fout}</Msg> : !d ? <Loading text="Conceptfactuur ophalen uit Pax8..." /> : !d.lines ? <div className="hint">Er staan nog geen regels op deze conceptfactuur.</div> : <>
          <div className="hint" style={{ marginTop: 0 }}>Stand van {d.at} · {d.customers.length} klanten · inkoop {d.mixed ? 'in verschillende valuta' : geld(d.total)}. Dit is een momentopname: de echte factuur kan anders zijn en verbruik achteraf staat er niet op. Licenties die per jaar vooruit betaald zijn, staan er alleen op in de maand van verlenging. De app past niets aan.</div>
          {!d.ready && <Msg kind="info">De aantallen op de contracten worden nog opgehaald. Ze staan erbij zodra de vergelijking hierboven klaar is.</Msg>}
          <div className="btns" style={{ alignItems: 'center' }}><div style={{ flex: '1 1 220px' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /></div>
            {d.ready && <label className="chk"><input type="checkbox" checked={alleen} onChange={(e) => setAlleen(e.target.checked)} /><span>Alleen verschillen ({afwijk} klanten)</span></label>}</div>
          {!lijst.length ? <div className="hint">{alleen && !q ? 'Geen verschillen: de aantallen op de conceptfactuur en de contracten zijn gelijk.' : 'Niets gevonden.'}</div> : (
            <div style={{ maxHeight: 520, overflow: 'auto' }}><table style={{ width: '100%' }}>
              <thead><tr><th>Product</th><th>Soort</th><th style={{ textAlign: 'right' }}>Op concept</th><th style={{ textAlign: 'right' }}>Op contract</th><th style={{ textAlign: 'right' }}>Inkoop</th></tr></thead>
              {lijst.map((k) => (
                <tbody key={k.pax8Id || k.name}>
                  <tr><td colSpan={4}>{k.id != null ? <button type="button" className="linkknop" onClick={() => openBedrijf(k.id)}><b>{k.name}</b></button> : <b>{k.name}</b>} {k.diffs > 0 && <Chip k="o">{k.diffs} verschil{k.diffs === 1 ? '' : 'len'}</Chip>}{d.ready && !k.matched && <Chip k="mu">geen klant in Autotask gevonden</Chip>}</td><td style={{ textAlign: 'right' }}><b>{geld(k.cost)}</b></td></tr>
                  {k.products.filter((p) => !alleen || !d.ready || p.diff || q).map((p, i) => (
                    <tr key={`${p.productId}${p.name}${i}`}><td style={{ paddingLeft: 20 }}>{p.name}</td><td><small>{p.kinds.join(', ')}</small></td><td style={{ textAlign: 'right' }}>{p.qty ?? '-'}</td>
                      <td style={{ textAlign: 'right' }}>{p.contract == null ? '-' : p.diff ? <Chip k="o">{p.contract}</Chip> : p.contract}</td><td style={{ textAlign: 'right' }}>{geld(p.cost)}</td></tr>))}
                </tbody>))}
            </table></div>)}
        </>}
      </>}
    </Card>);
}
