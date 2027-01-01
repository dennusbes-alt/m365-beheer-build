// Pax8 > Ongebruikt: Pax8-abonnementen naast Microsoft 365 (via de centrale klantkoppeling). Per product: niet toegewezen, toegewezen aan
// uitgeschakelde accounts en accounts die meer dan 90 dagen niet hebben aangemeld. Selecteren -> begeleid opzeggen/minderen; export als CSV.
import { useEffect, useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Download, Euro, KeyRound, Link2, RefreshCw, Search, Trash2, UserX, Users } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Chip, Loading, csv } from './ui.jsx';
import { Kpi, KpiRij } from './Rijk.jsx';
import { naarM365 } from './koppelingen.js';
import { opzeggen } from './Pax8Opzeggen.jsx';

const eur = (n) => (n == null ? '' : new Intl.NumberFormat('nl-NL', { style: 'currency', currency: 'EUR' }).format(n));
const nl = (d) => (d ? String(d).slice(0, 10).split('-').reverse().join('-') : '');
const kort = (t) => String(t || '').replace(/\s*\[New Commerce Experience\]\s*/i, '');
const USE = { uit: ['account uitgeschakeld', 'r'], ongebruikt: ['> 90 dagen niet aangemeld', 'o'] };

export default function Ongebruikt() {
  const [s, setS] = useState(null);
  const [q, setQ] = useState('');
  const [sel, setSel] = useState({});
  const [open, setOpen] = useState(null);
  const [f, setF] = useState('alle');
  const laad = (start) => api('px.inkoop.ongebruikt', { start: !!start }, { quiet: true }).then(setS).catch((e) => setS({ error: e.message || String(e) }));
  useEffect(() => { laad(false); }, []);
  useEffect(() => { if (s?.busy) { const t = setTimeout(() => laad(false), 2000); return () => clearTimeout(t); } return undefined; }, [s]);
  const rijen = useMemo(() => {
    const r = s?.data?.rows || [];
    const w = q.trim().toLowerCase();
    return r.filter((x) => (f === 'alle' || (f === 'direct' ? x.advice?.now : f === 'later' ? !x.advice?.now : f === 'vrij' ? x.free > 0 : f === 'uit' ? x.disabled > 0 : x.inactive > 0))
      && (!w || `${x.company} ${x.product} ${x.tenant}`.toLowerCase().includes(w)));
  }, [s, q, f]);
  if (!s) return <Loading text="Ophalen..." />;
  if (s.error) return <Msg kind="err">{s.error}</Msg>;
  const d = s.data;
  const fout = !s.busy && (s.step || '').startsWith('Fout') ? s.step : '';
  if (!d && fout) return <Msg kind="err">{fout} <button className="linkknop" onClick={() => laad(true)}>Opnieuw proberen</button></Msg>;
  if (!d) return <div className="rk-leeg"><Loading text={`${s.step || 'Bezig...'}${s.total ? ` (${s.done} van ${s.total} klanten)` : ''}`} /></div>;
  const alle = d.rows;
  const tot = alle.reduce((a, x) => ({ n: a.n + x.removable, eur: a.eur + (x.saving || 0) }), { n: 0, eur: 0 });
  const gekozen = alle.filter((x) => sel[x.id]);
  const n = (k) => alle.filter((x) => (k === 'direct' ? x.advice?.now : k === 'later' ? !x.advice?.now : k === 'vrij' ? x.free > 0 : k === 'uit' ? x.disabled > 0 : x.inactive > 0)).length;
  const exporteer = () => csv(`Pax8-ongebruikt-${new Date().toISOString().slice(0, 10)}.csv`, [
    ['Klant', 'Tenant', 'Product', 'Termijn', 'Pax8 aantal', 'Microsoft gekocht', 'Toegewezen', 'Niet toegewezen', 'Uitgeschakeld', '>90 dagen niet aangemeld', 'Kan eraf', 'Besparing inkoop p/m', 'Eerst mogelijk', 'Gebruikers'],
    ...alle.map((x) => [x.company, x.tenant, kort(x.product), x.termLabel, x.qty, x.msTotal, x.msUsed, x.free, x.disabled, x.inactive, x.removable,
      x.saving != null ? String(x.saving).replace('.', ',') : '', x.advice?.now ? 'per direct' : nl(x.advice?.date), x.users.map((u) => `${u.upn} (${(USE[u.use] || [u.use])[0]})`).join(', ')])]);
  const zegOp = async (lijst) => { if (await opzeggen(lijst.map((x) => ({ id: x.id, remove: x.removable })), { titel: 'Ongebruikte licenties opzeggen of minderen' })) { setSel({}); laad(true); } };
  return (
    <>
      <KpiRij>
        <Kpi icon={KeyRound} n={alle.length} l="Producten met ongebruikte licenties" s={`bij ${new Set(alle.map((x) => x.company)).size} klanten`} k="b" />
        <Kpi icon={UserX} n={tot.n} l="Licenties kunnen eraf" s="niet toegewezen, uitgeschakeld of > 90 dagen ongebruikt" k="o" />
        <Kpi icon={Euro} n={eur(tot.eur)} l="Mogelijke besparing p/m" s="inkoop Pax8" k="g" />
        <Kpi icon={Link2} n={d.without.length} l="Niet te vergelijken" s="geen koppeling of geen toegang" k="p" />
      </KpiRij>
      {fout && <Msg kind="err">De laatste vergelijking is niet gelukt; hieronder staat de vorige stand. {fout}</Msg>}
      <div className="px-uitleg"><Users size={16} /><span>Pax8 naast Microsoft 365, per klant via de klantkoppeling. Stand {d.at}. Selecteer regels en zeg in een keer op of minder: de app kiest per abonnement wat kan (per direct of per einde termijn).</span>
        <Btn s icon={RefreshCw} disabled={s.busy} onClick={() => laad(true)}>{s.busy ? `Bezig ${s.done}/${s.total}...` : 'Opnieuw vergelijken'}</Btn><Btn s icon={Download} onClick={exporteer}>Exporteren (CSV)</Btn></div>
      <div className="cd-balk sdq-bulk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant of product..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>{[['alle', 'Alle'], ['vrij', 'Niet toegewezen'], ['uit', 'Uitgeschakeld'], ['oud', '> 90 dagen'], ['direct', 'Kan per direct'], ['later', 'Per einde termijn']]
          .map(([k, l]) => <button type="button" key={k} className={f === k ? 'on' : ''} onClick={() => setF(k)}>{l}<span>{k === 'alle' ? alle.length : n(k)}</span></button>)}</div>
        <label className="oz-alles"><input type="checkbox" checked={rijen.length > 0 && rijen.every((x) => sel[x.id])} onChange={(e) => setSel(e.target.checked ? Object.fromEntries(rijen.map((x) => [x.id, true])) : {})} />alles</label>
        <Btn v="d" icon={Trash2} disabled={!gekozen.length} onClick={() => zegOp(gekozen)}>Opzeggen / minderen ({gekozen.length})</Btn>
      </div>
      <div className="cd-lijst">
        {!rijen.length && <div className="rk-leeg"><KeyRound size={34} /><b>Niets ongebruikt in deze selectie</b><span>Mooi zo, of kies een ander filter.</span></div>}
        {rijen.map((x) => {
          const isOpen = open === x.id;
          return (
            <div key={x.id} className={`cd-kaart oz-ong${sel[x.id] ? ' gekozen' : ''}`}>
              <div className="cd-rij">
                <input type="checkbox" checked={!!sel[x.id]} onChange={(e) => setSel({ ...sel, [x.id]: e.target.checked })} />
                <span className="cd-naam" onClick={() => setOpen(isOpen ? null : x.id)} style={{ cursor: 'pointer' }}><b>{kort(x.product)}</b><small>{x.company} · {x.termLabel} · {x.qty} in Pax8, {x.msUsed} van {x.msTotal} toegewezen</small></span>
                <span className="oz-chips">{x.free > 0 && <Chip k="b">{x.free} niet toegewezen</Chip>}{x.disabled > 0 && <Chip k="r">{x.disabled} uitgeschakeld</Chip>}{x.inactive > 0 && <Chip k="o">{x.inactive} &gt; 90 dagen</Chip>}</span>
                <span className="px-klqty"><b>{x.removable}</b><small>kan eraf</small></span>
                <span className="px-klgeld"><b>{eur(x.saving)}</b><small>p/m</small></span>
                <Chip k={x.advice?.now ? 'g' : 'mu'} title={x.advice?.reason}>{x.advice?.now ? 'per direct' : `per ${nl(x.advice?.date)}`}</Chip>
                <button type="button" className="linkknop" onClick={() => setOpen(isOpen ? null : x.id)}>{isOpen ? <ChevronDown size={17} /> : <ChevronRight size={17} />}</button>
              </div>
              {isOpen && <div className="cd-detail">
                <div className="hint" style={{ marginTop: 0 }}>{x.advice?.reason}</div>
                {x.users.length ? <table className="px-hist"><thead><tr><th>Gebruiker</th><th>Account</th><th>Waarom</th><th>Laatst aangemeld</th></tr></thead>
                  <tbody>{x.users.map((u) => <tr key={u.upn}><td>{u.name}</td><td>{u.upn}</td><td><Chip k={(USE[u.use] || [])[1]}>{(USE[u.use] || [u.use])[0]}</Chip></td><td>{u.last ? nl(u.last) : 'nooit'}</td></tr>)}</tbody></table>
                  : <div className="hint">Alleen niet-toegewezen licenties.</div>}
                <div className="btns" style={{ marginTop: 8 }}>
                  <Btn s icon={Users} onClick={() => naarM365({ tid: x.tid, company: x.tenant, view: 'users' })}>Gebruikers in Microsoft 365</Btn>
                  <Btn s v="d" icon={Trash2} onClick={() => zegOp([x])}>Opzeggen / minderen</Btn>
                </div>
              </div>}
            </div>);
        })}
      </div>
      {d.without.length > 0 && <details className="oz-zonder"><summary>{d.without.length} Pax8-klant(en) niet te vergelijken</summary>
        {d.without.map((x) => <div key={x.pax8Id}>{x.company}: <span className="hint" style={{ margin: 0 }}>{x.reason}</span></div>)}
        <div className="hint">Koppel ze in Instellingen &gt; Klantkoppelingen.</div></details>}
    </>);
}
