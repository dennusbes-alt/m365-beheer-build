// Instellingen > Telefonie (IPOne): de producten die medewerkers kunnen aanvragen (vaste telefonie en mobiel), met inkoop en verkoop
// van IPOne. Maandelijks de IPOne-export (inkoop- of verkoopfactuur, CSV) inlezen houdt prijzen en het voorstel per klant actueel.
// Telefonie wordt buiten Autotask en de app gefactureerd: op het contract staat de dienst met prijs 0.
import { useEffect, useRef, useState } from 'react';
import { FileUp, Pencil, Phone, Plus, RefreshCw } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading } from './ui.jsx';

const eur = (n) => (n == null || n === '' ? '-' : `€ ${Number(n).toFixed(2).replace('.', ',')}`);

function Bewerk({ p, close }) {
  const [v, setV] = useState({ key: p?.key || '', name: p?.name || '', group: p?.group || 'Telefonie', cost: p?.cost ?? '', price: p?.price ?? '', hidden: !!p?.hidden });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Phone size={18} />{p ? 'Product aanpassen' : 'Product toevoegen'}</h3>
      <label className="f">Naam (zoals op de IPOne-factuur)</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} autoFocus />
      <label className="f">Soort</label>
      <select value={v.group} onChange={z('group')}><option value="Telefonie">Vaste telefonie</option><option value="Mobiel">Mobiel</option></select>
      <div className="row" style={{ gap: 12 }}>
        <div><label className="f">Inkoop p/m</label><input type="number" step="0.01" value={v.cost} onChange={z('cost')} style={{ width: 130 }} /></div>
        <div><label className="f">Verkoop p/m</label><input type="number" step="0.01" value={v.price} onChange={z('price')} style={{ width: 130 }} /></div>
      </div>
      <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={v.hidden} onChange={z('hidden')} /><span>Verbergen (niet meer aan te vragen)</span></label>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={v.name.trim().length < 3} onClick={() => close(v)}>Opslaan</button></div>
    </>);
}

export default function TelefonieInstellingen() {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const bestand = useRef(null);
  const laad = () => api('tel.catalogus', {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  const bewerk = async (p) => {
    const v = await openModal((close) => <Bewerk p={p} close={close} />);
    const r = v && await act('tel.product.set', v, { msg: 'Opslaan...' });
    if (r) { toast(r.error || 'Opgeslagen.', r.error ? 'e' : 'g'); laad(); }
  };
  const inlezen = async (f) => {
    if (!f) return;
    const tekst = await f.text();
    const r = await act('tel.inlezen', { csv: tekst, name: f.name }, { msg: 'IPOne-factuur inlezen...' });
    if (r) { toast(`${r.kind === 'inkoop' ? 'Inkoopfactuur' : 'Verkoopfactuur'} ingelezen: ${r.products} producten, ${r.new} nieuw, ${r.changed} prijs gewijzigd.`, 'g'); laad(); }
  };
  if (!d) return <Loading text="IPOne-producten ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const lijst = d.products.filter((p) => !q || p.name.toLowerCase().includes(q.toLowerCase()));
  const soorten = [...new Set(lijst.map((p) => p.kind))];
  return (
    <>
      <Card title="Telefonie (IPOne)" icon={Phone}>
        <div className="hint" style={{ marginTop: 0 }}>Medewerkers vragen vaste telefonie en mobiel aan vanuit een ticket; de directie bestelt in het IPOne-portaal en rondt af in Servicedesk &gt; Licenties.
          Op het contract komt 'IPOne - product' met prijs € 0: telefonie wordt buiten Autotask gefactureerd. Inkoop en verkoop staan op de dienst en hier, ter informatie.</div>
        <div className="btns" style={{ alignItems: 'center' }}>
          <input ref={bestand} type="file" accept=".csv,text/csv" style={{ display: 'none' }} onChange={(e) => { inlezen(e.target.files[0]); e.target.value = ''; }} />
          <Btn s v="p" icon={FileUp} onClick={() => bestand.current?.click()}>IPOne-factuur inlezen (CSV)</Btn>
          <Btn s icon={Plus} onClick={() => bewerk(null)}>Product toevoegen</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Vernieuwen</Btn>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoeken..." style={{ marginLeft: 'auto', width: 200 }} />
        </div>
        <div className="hint">Lees elke maand de inkoopfactuur (prijzen van IPOne) en de verkoopfactuur (wat elke klant afneemt) in. Met de verkoopfactuur stelt de app bij een aanvraag voor wat die klant al het meest heeft.
          {d.import ? ` Laatst ingelezen: ${d.import.name || d.import.kind} op ${d.import.at}.` : ' Nog niets ingelezen: de prijzen zijn die van november 2026.'}</div>
      </Card>
      <div style={{ height: 14 }} />
      {soorten.map((s) => (
        <Card key={s} title={s} icon={Phone}>
          <table className="tbl tel-tbl"><thead><tr><th>Product</th><th style={{ textAlign: 'right' }}>Inkoop</th><th style={{ textAlign: 'right' }}>Verkoop</th><th style={{ textAlign: 'right' }}>Marge</th><th>Autotask</th><th /></tr></thead>
            <tbody>{lijst.filter((p) => p.kind === s).map((p) => (
              <tr key={p.key} style={p.hidden ? { opacity: 0.5 } : null}>
                <td>{p.name} {p.old && <Chip k="mu">ouder product</Chip>} {p.hidden && <Chip k="mu">verborgen</Chip>}</td>
                <td style={{ textAlign: 'right' }}>{eur(p.cost)}</td><td style={{ textAlign: 'right' }}>{eur(p.price)}</td>
                <td style={{ textAlign: 'right' }}>{p.price != null && p.cost != null ? eur(p.price - p.cost) : '-'}</td>
                <td>{p.serviceId ? <Chip k="g">gekoppeld</Chip> : <Chip k="mu" title="De Autotask-dienst wordt aangemaakt bij de eerste bestelling">nog niet</Chip>}</td>
                <td><Btn s icon={Pencil} onClick={() => bewerk(p)} title="Aanpassen" /></td>
              </tr>))}</tbody></table>
        </Card>))}
    </>);
}
