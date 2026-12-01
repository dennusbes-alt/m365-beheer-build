// Contract kopiëren / verlengen (v2.80): nieuw contract met alles van het oude. Je ziet vooraf precies wat overgaat en past aantallen,
// prijzen, looptijd en het standaardcontract aan. Het oude contract blijft staan (of gaat op inactief als je dat aanvinkt).
import { useEffect, useState } from 'react';
import { CheckCircle2, Copy } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Chip, Loading } from './ui.jsx';
import { StandaardKeuze } from './Contracten.jsx';

const eur = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const nl = (s) => String(s || '').slice(0, 10).split('-').reverse().join('-');

export async function contractKopie(id) {
  const r = await openModal((close) => <Kopie id={id} close={close} />, { xl: true });
  if (!r) return false;
  const x = await act('bd.contract.kopie', r, { msg: 'Nieuw contract maken en alles overzetten in Autotask...' });
  if (!x) return false;
  await openModal((close) => (<>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Contract {x.name} staat klaar</h3>
    {x.done.length > 0 && <div className="hint" style={{ marginTop: 0 }}>Overgezet: {x.done.join(' · ')}</div>}
    {x.wasDefault.length > 0 && <Msg kind="info">{x.wasDefault.join(', ')} is niet meer het standaardcontract.</Msg>}
    {x.errors.length > 0 ? <Msg kind="warn">Niet alles is gelukt, controleer dit in Autotask:{x.errors.map((e) => <div key={e}>· {e}</div>)}</Msg> : <Msg kind="ok">Alles is overgezet.</Msg>}
    <div className="foot"><button className="btn p" onClick={() => close(true)}>Sluiten</button></div>
  </>), { wide: true });
  toast(`Contract ${x.name} aangemaakt.`, 'g');
  return true;
}

function Kopie({ id, close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null);
  useEffect(() => {
    api('bd.contract.kopie.info', { id }, { quiet: true }).then((r) => {
      setD(r);
      setV({ name: r.contract.contractName, start: r.start, end: r.end, std: r.contract.default ? true : r.otherDefault ? false : null, setup: false, closeOld: r.expired,
        items: r.services.map((s) => ({ ...s, aan: (s.units || 0) > 0 || s.units == null, qty: s.units || 1, price: s.price ?? '' })), others: r.others.map((o) => o.key),
        milestones: r.milestones.map((m) => ({ ...m, aan: false })), blocks: r.blocks.map((b) => ({ ...b, aan: true })) });
    }).catch((e) => setD({ error: e.message }));
  }, [id]);
  if (!d || (!v && !d.error)) return <Loading text="Contract met alles erop ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></>;
  const z = (k, w) => setV((o) => ({ ...o, [k]: w }));
  const rij = (i, k, w) => z('items', v.items.map((x, j) => (j === i ? { ...x, [k]: w } : x)));
  const aan = v.items.filter((x) => x.aan);
  const totaal = aan.reduce((t, x) => t + (Number(x.qty) || 0) * (Number(x.price) || 0), 0);
  const fout = v.name.trim().length < 2 ? 'Vul de naam in.' : !v.start || !v.end || v.end <= v.start ? 'De einddatum moet na de begindatum liggen.' : aan.some((x) => !(Number(x.qty) >= 1)) ? 'Vul bij elke dienst een aantal van minstens 1 in.'
    : v.std === null ? 'Kies of dit het standaardcontract wordt.' : '';
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Copy size={18} />{d.expired ? 'Contract verlengen' : 'Kopie van contract'}: {d.contract.contractName}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{d.contract.type} · {nl(d.contract.startDate)} t/m {nl(d.contract.endDate)} {d.expired && <Chip k="o">verlopen</Chip>}{d.contract.default && <Chip k="g">standaardcontract</Chip>}. Alles hieronder gaat naar een nieuw contract; pas aan wat anders moet.</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div style={{ flex: '1 1 340px' }}><label className="f">Naam van het nieuwe contract</label><input value={v.name} onChange={(e) => z('name', e.target.value)} style={{ width: '100%' }} /></div>
        <div><label className="f">Begin</label><input type="date" value={v.start} onChange={(e) => z('start', e.target.value)} /></div>
        <div><label className="f">Einde (looptijd was {d.months} mnd)</label><input type="date" value={v.end} onChange={(e) => z('end', e.target.value)} /></div>
      </div>
      <StandaardKeuze value={v.std} onChange={(w) => z('std', w)} huidig={d.contract.default ? `${d.contract.contractName} (dit contract)` : d.otherDefault} />
      {v.std && v.start > new Date().toISOString().slice(0, 10) && <Msg kind="warn">Het nieuwe contract begint op {nl(v.start)}. Tot die dag kan Autotask er geen tijd op boeken; zet het dan later pas op standaard, of laat het oude contract tot die dag standaard.</Msg>}
      <label className="f" style={{ marginTop: 12 }}>Diensten en pakketten ({aan.length} van {v.items.length})</label>
      {!v.items.length ? <div className="hint" style={{ marginTop: 0 }}>Geen diensten of pakketten op dit contract.</div> : (
        <table style={{ width: '100%' }}><thead><tr><th style={{ width: 30 }} /><th>Dienst / pakket</th><th style={{ width: 100 }}>Aantal</th><th style={{ width: 140 }}>Prijs per stuk</th><th style={{ width: 120, textAlign: 'right' }}>Per periode</th></tr></thead>
          <tbody>{v.items.map((x, i) => (
            <tr key={`${x.kind}${x.id}`} style={{ opacity: x.aan ? 1 : 0.5 }}><td><input type="checkbox" checked={x.aan} onChange={(e) => rij(i, 'aan', e.target.checked)} /></td>
              <td><b>{x.name}</b> {x.kind === 'bundle' && <Chip k="mu">pakket (service bundle)</Chip>}{x.text && <div className="hint" style={{ margin: 0 }}>{x.text}</div>}{!x.units && <div className="hint" style={{ margin: 0, color: 'var(--or)' }}>Aantal stond niet (meer) op het contract: controleer het.</div>}</td>
              <td><input type="number" min={1} value={x.qty} onChange={(e) => rij(i, 'qty', e.target.value)} style={{ width: 80 }} /></td>
              <td><input type="number" step="0.01" value={x.price} onChange={(e) => rij(i, 'price', e.target.value)} style={{ width: 120 }} /></td>
              <td style={{ textAlign: 'right' }}>{x.aan ? eur((Number(x.qty) || 0) * (Number(x.price) || 0)) : ''}</td></tr>))}
            <tr><td /><td colSpan={3}><b>Totaal</b></td><td style={{ textAlign: 'right' }}><b>{eur(totaal)}</b></td></tr></tbody></table>)}
      <label className="f" style={{ marginTop: 12 }}>Gaat ook mee</label>
      <div style={{ display: 'grid', gap: 4 }}>
        <label className="chk"><input type="checkbox" checked disabled readOnly /><span>Eigenschappen: soort, omschrijving, contactpersoon, SLA, facturatie-instellingen, inkoopordernummer en eigen velden</span></label>
        {d.others.map((o) => <label key={o.key} className="chk"><input type="checkbox" checked={v.others.includes(o.key)} onChange={(e) => z('others', e.target.checked ? [...v.others, o.key] : v.others.filter((y) => y !== o.key))} /><span>{o.label} ({o.count})</span></label>)}
        {v.blocks.map((b, i) => <label key={b.id} className="chk"><input type="checkbox" checked={b.aan} onChange={(e) => z('blocks', v.blocks.map((y, j) => (j === i ? { ...y, aan: e.target.checked } : y)))} /><span>Nieuw urenblok van {b.hours} uur à {eur(b.rate)} (zoals het laatste blok)</span></label>)}
        {v.milestones.map((m, i) => <label key={m.id} className="chk"><input type="checkbox" checked={m.aan} onChange={(e) => z('milestones', v.milestones.map((y, j) => (j === i ? { ...y, aan: e.target.checked } : y)))} /><span>Mijlpaal opnieuw: {m.title} ({eur(m.amount)})</span></label>)}
        {Number(d.contract.setupFee) > 0 && <label className="chk"><input type="checkbox" checked={v.setup} onChange={(e) => z('setup', e.target.checked)} /><span>Setupkosten opnieuw rekenen ({eur(d.contract.setupFee)})</span></label>}
      </div>
      <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={v.closeOld} onChange={(e) => z('closeOld', e.target.checked)} /><span>Oude contract op inactief zetten{d.expired ? ' (het is verlopen)' : ''}</span></label>
      <div className="foot">{fout && <span className="hint" style={{ margin: 0, color: 'var(--or)' }}>{fout}</span>}<button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!!fout} onClick={() => close({ id, name: v.name.trim(), start: v.start, end: v.end, default: !!v.std, setup: v.setup, closeOld: v.closeOld,
          items: aan.map((x) => ({ kind: x.kind, itemId: x.itemId, qty: Number(x.qty), price: x.price === '' ? null : Number(x.price), text: x.text, name: x.name })), others: v.others,
          milestones: v.milestones.filter((m) => m.aan), blocks: v.blocks.filter((b) => b.aan) })}>Nieuw contract maken</button></div>
    </>);
}
