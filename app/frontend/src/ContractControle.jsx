// Management > Contractcontrole (directie): per klant wat op het contract staat, wat de klant echt gebruikt (Datto RMM, Datto EDR,
// Pax8) en wat Kaseya rekent (ingelezen Kaseya-factuur). Met de marge per klant, het pakket (of een voorstel) en per verschil een
// knop om het aantal op het contract gelijk te zetten. Rekenwerk in de backend: h_kaseyacontrole.py.
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, BadgeEuro, CheckCircle2, ChevronDown, ChevronRight, Download, FileSpreadsheet, Layers, Link2, RefreshCw, Scale, Search, Wand2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Chip, Loading, csv } from './ui.jsx';
import { openBedrijf } from './store.jsx';
import { kaseyaFactuurInlezen } from './Kaseya.jsx';

const eur = (n) => (n == null ? '-' : `€ ${Number(n).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const n0 = (x) => (x == null ? '-' : x);
const NIVEAU = { err: ['r', 'Actie nodig'], warn: ['o', 'Verschil'], info: ['b', 'Nakijken'], ok: ['g', 'Klopt'] };
const CAT = { pakket: 'Pakket', kaseya: 'Kaseya-dienst', licentie: 'Licentie (Pax8)', overig: 'Overig' };
const FILTERS = {
  actie: ['Met verschillen', (k) => k.worst !== 'ok'],
  gemist: ['Nog niet gefactureerd', (k) => k.missed > 0],
  zonder: ['Kaseya zonder contract', (k) => k.signals.some((s) => s.level === 'err' && !s.action && /Geen pakket/.test(s.text))],
  marge: ['Negatieve marge', (k) => k.margin != null && k.margin < 0],
  alle: ['Alle klanten', () => true],
};

function Klant({ k, open, onOpen, onResult }) {
  const zet = async (acties) => {
    if (!await ask(`${k.name}: ${acties.map((a) => `${a.name} ${a.delta > 0 ? '+' : ''}${a.delta}`).join(', ')} op het contract (vanaf vandaag)?`, 'Aanpassen')) return;
    const r = await act('mg.kc.aanpassen', { items: acties }, { msg: 'Contract aanpassen in Autotask...' });
    if (r) { toast(`${r.done.join('; ')}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g'); if (r.result) onResult(r.result); }
  };
  const plus = k.signals.filter((s) => s.action && s.action.delta > 0).map((s) => s.action);
  return (
    <div className={`lv-klant${k.worst === 'err' ? ' fout' : k.worst === 'warn' ? ' let' : ''}`}>
      <button type="button" className="lv-kop" onClick={onOpen}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <span className="lv-naam"><b>{k.name}</b>
          <small>{k.packageName ? `${k.packageName} · ` : k.suggestedName ? `geen pakket (voorstel: ${k.suggestedName}) · ` : ''}omzet {eur(k.revenue)} p/m{k.cost != null ? ` · Kaseya ${eur(k.cost)} p/m` : ''}</small></span>
        <span className="lv-chips">
          <Chip k={NIVEAU[k.worst][0]}>{k.worst === 'ok' ? <><CheckCircle2 size={11} /> klopt</> : `${k.signals.length} ${NIVEAU[k.worst][1].toLowerCase()}`}</Chip>
          {k.missed > 0 && <Chip k="o">+{eur(k.missed)} p/m te factureren</Chip>}
          {k.margin != null && <Chip k={k.margin < 0 ? 'r' : 'mu'}>marge {eur(k.margin)}</Chip>}
        </span>
      </button>
      {open && <div className="lv-body">
        <div className="lv-samen">
          <div><small>Pakket</small><b>{k.packageName || (k.suggestedName ? <span style={{ color: 'var(--or)' }}>geen (voorstel: {k.suggestedName})</span> : 'geen')}</b></div>
          <div><small>Gebruikers contract / Kaseya</small><b>{n0(k.usersContract)} / {n0(k.usersKaseya)}</b></div>
          <div><small>Postvakken (Pax8)</small><b>{n0(k.mailboxes)}</b></div>
          <div><small>Apparaten RMM / EDR</small><b>{n0(k.devices)} / {n0(k.agents)}</b></div>
          <div><small>Omzet p/m</small><b>{eur(k.revenue)}</b><span>pakket + Kaseya {eur(k.revenueKaseya)} · licenties {eur(k.revenueLicenses)}</span></div>
          <div className={k.margin != null && k.margin < 0 ? 'oranje' : ''}><small>Kaseya-kosten p/m</small><b>{eur(k.cost)}</b>{k.margin != null ? <span>marge {eur(k.margin)}</span> : null}</div>
        </div>
        {k.signals.length > 0 && <div style={{ margin: '8px 0' }}>
          {k.signals.map((s, i) => (
            <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: '4px 0' }}>
              <Chip k={NIVEAU[s.level][0]}>{NIVEAU[s.level][1]}</Chip><span style={{ flex: 1 }}>{s.text}</span>
              {s.action && <Btn s icon={Wand2} onClick={() => zet([s.action])}>{s.action.delta > 0 ? `+${s.action.delta} op contract` : `${s.action.delta} op contract`}</Btn>}
            </div>))}
          {plus.length > 1 && <Btn s v="p" icon={Wand2} onClick={() => zet(plus)}>Alles wat nog niet gefactureerd is op het contract zetten</Btn>}
        </div>}
        <div className="lv-tabel-wrap"><table className="lv-tabel">
          <thead><tr><th>Op het contract</th><th>Soort</th><th>Contract</th><th className="r">Aantal</th><th className="r">Prijs</th><th className="r">Per maand</th></tr></thead>
          <tbody>{k.lines.length ? k.lines.map((r, i) => <tr key={i}><td>{r.name}</td><td>{CAT[r.cat]}</td><td className="hint" style={{ margin: 0 }}>{r.contract}</td>
            <td className="r">{r.units}</td><td className="r">{eur(r.price)}</td><td className="r">{eur(r.monthly)}</td></tr>)
            : <tr><td colSpan={6} className="hint">Geen lopend contract met diensten of pakketten.</td></tr>}</tbody>
        </table></div>
        {k.kaseyaItems.length > 0 && <div className="hint">Direct bij Kaseya voor deze klant: {k.kaseyaItems.map((x) => `${x.item} (${x.qty} × ${eur(x.rate)})`).join(', ')}.</div>}
        {k.orgs.length > 0 && <div className="hint">Naam op de Kaseya-factuur: {k.orgs.join(', ')}.</div>}
        <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={() => openBedrijf(k.companyId)}>Bedrijf openen</Btn></div>
      </div>}
    </div>);
}

function Koppelen({ orgs, onResult }) {
  const [keuze, setKeuze] = useState({});
  const [lijst, setLijst] = useState({});
  const zoek = (org, q) => {
    if (q.trim().length < 2) return;
    api('sd.bedrijven', { q: q.trim() }, { quiet: true }).then((r) => setLijst((x) => ({ ...x, [org]: r.companies || [] }))).catch(() => {});
  };
  const koppel = async (org) => {
    const r = await act('mg.kc.koppel', { org, companyId: keuze[org] }, { msg: 'Koppelen...' });
    if (r?.result) { toast(`${org} gekoppeld.`, 'g'); onResult(r.result); }
  };
  return (
    <div className="card" style={{ padding: '8px 12px', marginTop: 10 }}>
      <b><Link2 size={14} /> Klanten op de Kaseya-factuur zonder Autotask-bedrijf ({orgs.length})</b>
      <div className="hint" style={{ marginTop: 2 }}>De naam op de factuur wijkt af van Autotask. Koppel ze één keer; daarna gaat het vanzelf.</div>
      {orgs.map((org) => (
        <div key={org} className="row" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 4 }}>
          <span style={{ minWidth: 220 }}><b>{org}</b></span>
          <input placeholder="Zoek bedrijf in Autotask..." onChange={(e) => zoek(org, e.target.value)} style={{ width: 220 }} />
          <select value={keuze[org] || ''} onChange={(e) => setKeuze({ ...keuze, [org]: e.target.value })}>
            <option value="">(kies)</option>{(lijst[org] || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <Btn s disabled={!keuze[org]} onClick={() => koppel(org)}>Koppelen</Btn>
        </div>))}
    </div>);
}

export default function ContractControle({ tabs }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('actie');
  const [open, setOpen] = useState(new Set());
  const lijstRef = useRef(null);
  const laad = (vers) => api('mg.kc.status', { vers: !!vers }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(false); }, []);
  useEffect(() => {
    if (!d?.busy) return undefined;
    const t = setTimeout(() => laad(false), 2500);
    return () => clearTimeout(t);
  }, [d]);
  const r = d?.result;
  const zetResult = (res) => setD((x) => ({ ...x, result: res }));
  const lijst = useMemo(() => (r?.customers || []).filter((k) => (!q || k.name.toLowerCase().includes(q.toLowerCase())) && FILTERS[filter][1](k)), [r, q, filter]);
  const tot = r?.totals || {};
  const inv = r?.invoice;
  const toon = (f) => { setFilter(f); setQ(''); setTimeout(() => lijstRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50); };
  const tel = (f) => (r?.customers || []).filter(FILTERS[f][1]).length;
  const tegel = (f, I, label, n, sub, kleur) => (
    <button type="button" className={`qd-tegel mt-tegel lv-tegel${filter === f ? ' on' : ''}${kleur ? ` ${kleur}` : ''}`} onClick={() => toon(f)}>
      <I size={18} /><span className="l">{label}</span><span className="n">{r ? n : '…'}</span><span className="s">{sub}</span></button>);
  const inlezen = async () => { if (await kaseyaFactuurInlezen()) laad(false); };
  const exporteer = () => csv(`contractcontrole-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Pakket', 'Voorstel pakket', 'Gebruikers contract', 'Gebruikers Kaseya', 'Postvakken Pax8',
    'Apparaten RMM', 'Agents EDR', 'Omzet p/m', 'Omzet pakket+Kaseya p/m', 'Kaseya-kosten p/m', 'Marge p/m', 'Nog te factureren p/m', 'Signalen'],
  ...(r?.customers || []).map((k) => [k.name, k.packageName, k.suggestedName, k.usersContract ?? '', k.usersKaseya ?? '', k.mailboxes ?? '', k.devices ?? '', k.agents ?? '',
    k.revenue, k.revenueKaseya, k.cost ?? '', k.margin ?? '', k.missed, k.signals.map((s) => s.text).join(' | ')])]);
  const alles = async () => {
    const acties = (r?.customers || []).flatMap((k) => k.signals.filter((s) => s.action && s.action.delta > 0).map((s) => s.action));
    if (!acties.length || !await ask(`${acties.length} aantal(len) verhogen op de contracten (alles wat nog niet gefactureerd is, ${eur(tot.missed)} per maand)?`, 'Alles aanpassen')) return;
    const x = await act('mg.kc.aanpassen', { items: acties }, { msg: 'Contracten aanpassen in Autotask...' });
    if (x) { toast(`${x.done.length} aangepast${x.errors.length ? `; niet gelukt: ${x.errors.slice(0, 3).join('; ')}` : ''}.`, x.errors.length ? 'e' : 'g'); if (x.result) zetResult(x.result); }
  };
  return (
    <>
      {tabs}
      <div className="mt-hero lv-hero">
        <div className="mt-hero-tekst">
          <h2>Contractcontrole: contract, gebruik en Kaseya</h2>
          <div className="mt-hero-sub">{d?.at ? `Stand ${d.at} · ` : ''}{inv ? `Kaseya-factuur ${inv.invoice} (${inv.period})` : 'nog geen Kaseya-factuur ingelezen'}
            {d?.busy ? ` · ${d.step || 'ophalen...'}` : ''}</div>
        </div>
        <div className="mt-hero-acties">
          <Btn s icon={FileSpreadsheet} onClick={inlezen}>Kaseya-factuur inlezen</Btn>
          <Btn s icon={Download} onClick={exporteer} disabled={!r}>CSV</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD({ ...d, busy: true }); laad(true); }}>Vernieuwen</Btn>
        </div>
      </div>
      {!d || (!r && d.busy) ? <Loading text={d?.step || 'Contracten, Datto en Pax8 ophalen...'} /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        {r && <>
          {!inv && <Msg kind="info">Lees de maandelijkse Kaseya-factuur in (Excel-export uit het Kaseya-portaal, met het tabblad Details) voor de Kaseya-kosten en de marge per klant.
            Zonder factuur vergelijkt de app het contract alleen met Datto RMM, Datto EDR en Pax8.</Msg>}
          <div className="qd-tegels mt-tegels lv-tegels2">
            {tegel('actie', Scale, 'Klanten met verschillen', tel('actie'), `van ${r.customers.length} klanten`, tel('actie') ? 'oranje' : '')}
            {tegel('gemist', BadgeEuro, 'Nog niet gefactureerd', eur(tot.missed), `per maand · ${tel('gemist')} klanten`, tot.missed ? 'rood' : '')}
            {tegel('zonder', AlertTriangle, 'Kaseya zonder contract', tel('zonder'), 'gebruik maar geen pakket of dienst', tel('zonder') ? 'rood' : '')}
            {tegel('marge', Layers, 'Negatieve marge', tel('marge'), inv ? `omzet ${eur(tot.revenueKaseya)} · Kaseya ${eur(tot.cost)} p/m` : 'factuur nodig', tel('marge') ? 'rood' : '')}
          </div>
          {inv && <div className="card" style={{ padding: '8px 12px', marginTop: 10 }}>
            <b>Kaseya-factuur {inv.invoice}</b> <span className="hint" style={{ margin: 0 }}>· {inv.period} · ingelezen {inv.readAt}</span>
            <div className="row" style={{ gap: 18, flexWrap: 'wrap', marginTop: 4 }}>
              <span>Totaal <b>{eur(inv.total)}</b></span>
              <span>Toegerekend aan klanten <b>{eur(inv.allocated)}</b></span>
              <span>Algemeen (niet per klant) <b>{eur(inv.general)}</b></span>
              <span>Eigen kosten (MSP, support) <b>{eur(inv.internal)}</b></span>
            </div>
            <div className="row" style={{ gap: 18, flexWrap: 'wrap', marginTop: 4 }}>
              <span>Kaseya 365 User: <b>{inv.user.used}</b> in gebruik van <b>{inv.user.seats}</b> plaatsen ({eur(inv.user.rate)} per gebruiker)
                {inv.user.unused > 0 && <Chip k="o">{inv.user.unused} ongebruikt · {eur(inv.user.unused * inv.user.rate)} p/m</Chip>}</span>
              <span>Kaseya 365 Endpoint: <b>{inv.endpoint.seats}</b> plaatsen ({eur(inv.endpoint.rate)} gemiddeld){inv.devices != null && <>, <b>{inv.devices}</b> apparaten in Datto RMM bij deze klanten
                {inv.endpointDiff > 0 ? <Chip k="o">{inv.endpointDiff} plaatsen meer dan apparaten</Chip> : inv.endpointDiff < 0 ? <Chip k="b">{-inv.endpointDiff} apparaten meer dan plaatsen</Chip> : null}</>}</span>
            </div>
            <div className="hint">Kaseya-kosten per klant = gebruikers × tarief Kaseya 365 User + apparaten in Datto RMM × gemiddeld Endpoint-tarief + wat Kaseya direct per klant rekent (bijv. SIEM, BCDR).
              Marge = omzet van pakket en Kaseya-diensten min die kosten; licenties (Pax8) staan apart in Management &gt; Licenties.</div>
          </div>}
          {inv?.unmatched?.length > 0 && <Koppelen orgs={inv.unmatched} onResult={zetResult} />}
          <div ref={lijstRef} className="row" style={{ gap: 8, alignItems: 'center', margin: '12px 0 6px', flexWrap: 'wrap' }}>
            <div className="ts-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." /></div>
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>{Object.entries(FILTERS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
            <span className="hint" style={{ margin: 0 }}>{lijst.length} klant(en)</span>
            {tot.missed > 0 && <Btn s v="p" icon={Wand2} onClick={alles} style={{ marginLeft: 'auto' }}>Alles op de contracten zetten</Btn>}
          </div>
          {lijst.map((k) => <Klant key={k.companyId} k={k} open={open.has(k.companyId)} onResult={zetResult}
            onOpen={() => setOpen((s) => { const n = new Set(s); if (n.has(k.companyId)) n.delete(k.companyId); else n.add(k.companyId); return n; })} />)}
          {!lijst.length && <div className="hint">Geen klanten in deze selectie.</div>}
          <div className="hint" style={{ marginTop: 10 }}>Bronnen: Autotask (lopende contracten){r.sources.rmm ? ', Datto RMM' : ''}{r.sources.edr ? ', Datto EDR' : ''}{r.sources.pax8 ? ', Pax8' : ''}{r.sources.invoice ? ', Kaseya-factuur' : ''}.
            Het pakket komt uit het contract (Basis / Extra Veilig / Extra Veilig++); zonder pakket doet de app een voorstel op basis van wat de klant bij Kaseya gebruikt.</div>
        </>}
      </>}
    </>);
}
