// Instellingen > Klantkoppelingen: één klant in drie systemen (Autotask, Microsoft 365, Pax8). De app koppelt zelf op website/domein en naam;
// wat niet zeker is, koppel je hier met een klik. Alle onderdelen (Pax8, licenties, tickets, bedrijfsvenster) gebruiken deze koppeling.
import { useEffect, useMemo, useState } from 'react';
import { Building2, Cloud, Link2, RefreshCw, ShoppingCart, Sparkles, Unlink } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Card, Loading, SearchBox } from './ui.jsx';
const Pills = ({ v, set, opties }) => (
  <div className="rk-pills px-pills">{opties.map(([k, l]) => <button type="button" key={k} className={v === k ? 'on' : ''} onClick={() => set(k)}>{l}</button>)}</div>);

const FILTERS = [['open', 'Nog te koppelen'], ['alle', 'Alle'], ['compleet', 'Compleet']];

function Cel({ ok, naam, sub, leeg, onClick, icon: I }) {
  return (
    <div className={`kp-cel ${ok ? 'kp-ok' : 'kp-mist'}`}>
      <I size={14} />
      {ok ? <span><b>{naam}</b>{sub ? <small> {sub}</small> : null}</span> : <span className="kp-leeg">{leeg}</span>}
      {onClick && <button type="button" className="px-koppelknop" onClick={onClick}>{ok ? 'wijzigen' : 'koppelen'}</button>}
    </div>);
}

export default function Klantkoppelingen() {
  const [d, setD] = useState(null);
  const [f, setF] = useState('open');
  const [q, setQ] = useState('');
  const laad = (auto) => api('koppel.overzicht', { auto: !!auto }, { quiet: !auto }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); }, []);
  const rijen = useMemo(() => {
    if (!d?.rows) return [];
    const w = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const compleet = (r) => r.tid && r.companyId != null && r.pax8Id;
    return d.rows.filter((r) => (f === 'alle' || (f === 'compleet' ? compleet(r) : !compleet(r)))
      && w.every((y) => `${r.tenant} ${r.domain} ${r.company} ${r.pax8Name}`.toLowerCase().includes(y)));
  }, [d, f, q]);
  if (!d) return <Card title="Klantkoppelingen" icon={Link2}><Loading text="Koppelingen ophalen..." /></Card>;
  if (d.error) return <Card title="Klantkoppelingen" icon={Link2}><Msg kind="warn">{d.error}</Msg></Card>;
  const n = (soort) => d.rows.filter((r) => (soort === 'm365' ? r.tid && r.companyId == null : soort === 'pax8' ? r.pax8Id && r.companyId == null : r.tid && r.companyId != null && r.pax8Id)).length;
  const auto = async () => { const r = await act('koppel.overzicht', { auto: true }, { msg: 'Automatisch koppelen op website, domein en naam...' }); if (r) { setD(r); const k = (r.last?.linked || []).length; toast(k ? `${k} koppeling(en) gemaakt.` : 'Geen nieuwe zekere koppelingen gevonden.', k ? 'g' : 'i'); } };
  const kiesAt = async (r) => { if (await openModal((close) => <AutotaskKiezen r={r} close={close} />)) laad(false); };
  const kiesTenant = async (r) => { if (await openModal((close) => <TenantKiezen r={r} rows={d.rows} close={close} />)) laad(false); };
  const kiesPax8 = async (r) => { if (await openModal((close) => <Pax8Kiezen r={r} rows={d.rows} close={close} />)) laad(false); };
  return (
    <Card title="Klantkoppelingen: Autotask, Microsoft 365 en Pax8" icon={Link2} right={<div className="btns"><Btn s icon={RefreshCw} onClick={() => laad(false)}>Vernieuwen</Btn><Btn s v="p" icon={Sparkles} onClick={auto}>Automatisch koppelen</Btn></div>}>
      <div className="px-uitleg"><Link2 size={16} /><span>Elke klant bestaat in drie systemen. Gekoppeld weet de hele app (tickets, licenties, Pax8, bedrijfsvenster) van elkaar welke tenant,
        welk Autotask-bedrijf en welk Pax8-bedrijf bij elkaar horen. De app koppelt elk half uur vanzelf op website/domein en naam (alleen als het zeker is); wat overblijft, koppel je hier.</span></div>
      <div className="kp-tellers">
        <span><b>{n('compleet')}</b> compleet</span><span><b>{n('m365')}</b> Microsoft 365 zonder Autotask</span><span><b>{n('pax8')}</b> Pax8 zonder Autotask</span>
      </div>
      <div className="px-zoekrij"><SearchBox value={q} onChange={setQ} placeholder="Zoek klant, domein..." /><Pills v={f} set={setF} opties={FILTERS} /></div>
      <div className="kp-lijst">
        <div className="kp-kop"><span>Microsoft 365</span><span>Autotask</span><span>Pax8</span></div>
        {!rijen.length ? <div className="hint">Niets te tonen.</div> : rijen.slice(0, 400).map((r) => (
          <div key={`${r.tid}|${r.companyId}|${r.pax8Id}`} className="kp-rij">
            <Cel icon={Cloud} ok={!!r.tid} naam={r.tenant} sub={r.domain} leeg="geen tenant" onClick={r.companyId != null ? () => kiesTenant(r) : null} />
            <Cel icon={Building2} ok={r.companyId != null} naam={r.company || `#${r.companyId}`} sub={r.auto ? `(automatisch op ${r.auto})` : ''} leeg="niet gekoppeld" onClick={() => kiesAt(r)} />
            <Cel icon={ShoppingCart} ok={!!r.pax8Id} naam={r.pax8Name} leeg="geen Pax8-bedrijf" onClick={r.companyId != null ? () => kiesPax8(r) : null} />
          </div>))}
      </div>
    </Card>);
}

function AutotaskKiezen({ r, close }) {
  const naam = r.tenant || r.pax8Name || '';
  const [q, setQ] = useState(naam.replace(/\s+(b\.?v\.?|bv|holding|groep)\.?$/i, ''));
  const [lijst, setLijst] = useState(null);
  useEffect(() => {
    if (q.trim().length < 2) { setLijst([]); return undefined; }
    const t = setTimeout(() => api('sd.bedrijven', { q }, { quiet: true }).then((x) => setLijst(x.companies || [])).catch(() => setLijst([])), 250);
    return () => clearTimeout(t);
  }, [q]);
  const kies = async (a) => {
    const body = { companyId: a.id, companyName: a.name };
    if (r.tid) body.tid = r.tid;
    if (r.pax8Id) body.pax8Id = r.pax8Id;
    if (await act('koppel.zet', body, { msg: 'Koppelen...' })) { toast(`${naam} gekoppeld aan ${a.name}.`, 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Building2 size={18} />{naam} koppelen aan Autotask</h3>
      <SearchBox value={q} onChange={setQ} placeholder="Zoek in Autotask..." autoFocus />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
        {lijst === null ? <Loading /> : !lijst.length ? <div className="hint">Niets gevonden. Probeer een deel van de naam.</div>
          : lijst.slice(0, 10).map((a) => <button key={a.id} className="px-optie" onClick={() => kies(a)}><Building2 size={14} />{a.name}</button>)}
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

function Kiezer({ titel, icon: I, opties, zet, weg, close }) {
  const [q, setQ] = useState('');
  const zicht = opties.filter((o) => o.l.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 12);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><I size={18} />{titel}</h3>
      <SearchBox value={q} onChange={setQ} placeholder="Zoeken..." autoFocus />
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 8 }}>
        {!zicht.length ? <div className="hint">Niets gevonden.</div> : zicht.map((o) => <button key={o.k} className="px-optie" onClick={() => zet(o.k)}><I size={14} />{o.l}</button>)}
      </div>
      <div className="foot">{weg && <Btn icon={Unlink} onClick={weg}>Koppeling weghalen</Btn>}<button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

function TenantKiezen({ r, rows, close }) {
  const vrij = rows.filter((x) => x.tid && x.companyId == null).map((x) => ({ k: x.tid, l: `${x.tenant}${x.domain ? ` (${x.domain})` : ''}` }));
  const zet = async (tid) => { if (await act('koppel.zet', { companyId: r.companyId, companyName: r.company, tid }, { msg: 'Koppelen...' })) { toast('Tenant gekoppeld.', 'g'); close(true); } };
  return <Kiezer titel={`Microsoft 365-tenant van ${r.company}`} icon={Cloud} opties={vrij} zet={zet} weg={r.tid ? () => zet('') : null} close={close} />;
}

function Pax8Kiezen({ r, rows, close }) {
  const vrij = rows.filter((x) => x.pax8Id && x.companyId == null).map((x) => ({ k: x.pax8Id, l: x.pax8Name }));
  const zet = async (pax8Id) => { if (await act('koppel.zet', { companyId: r.companyId, companyName: r.company, pax8Id }, { msg: 'Koppelen...' })) { toast('Pax8-bedrijf gekoppeld.', 'g'); close(true); } };
  return <Kiezer titel={`Pax8-bedrijf van ${r.company}`} icon={ShoppingCart} opties={vrij} zet={zet} weg={r.pax8Id ? () => zet('') : null} close={close} />;
}
