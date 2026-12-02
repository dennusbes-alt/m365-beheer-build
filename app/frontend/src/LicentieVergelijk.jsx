// Management > Licenties: per klant en per licentie Pax8, Microsoft 365 en Autotask (de app) naast elkaar, met de verschillen.
// Corrigeren: per licentie en termijn het goede aantal kiezen. Autotask past de app automatisch aan; voor Pax8 komt er een taak
// ('In Pax8 aanpassen', dat doet de directie zelf in Pax8). Microsoft volgt Pax8 vanzelf.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, Download, KeyRound, RefreshCw, Search, Wand2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, csv } from './ui.jsx';
import { openBedrijf } from './store.jsx';

const SOORT = { 'pax8-at': ['Autotask ≠ Pax8', 'r'], 'pax8-ms': ['Pax8 ≠ Microsoft', 'o'], 'alleen-ms': ['Alleen in Microsoft', 'o'], tekort: ['Tekort in Microsoft', 'r'], vrij: ['Vrij in Microsoft', 'mu'] };
const n0 = (x) => (x == null ? '-' : x);

function Klant({ k, open, onOpen, onKlaar }) {
  // doel per licentie+termijn: standaard het Pax8-aantal (Pax8 factureert); de directie kan elk getal kiezen
  const start = () => Object.fromEntries(k.products.flatMap((p) => p.terms.map((t) => [`${p.key}|${t.term}`, String(t.pax8)])));
  const [doel, setDoel] = useState(start);
  useEffect(() => { setDoel(start()); }, [k]); // eslint-disable-line react-hooks/exhaustive-deps
  const regels = k.products.flatMap((p) => p.terms.map((t) => ({ p, t, d: doel[`${p.key}|${t.term}`] })));
  const wijzig = regels.filter(({ t, d }) => d !== '' && !Number.isNaN(+d) && (+d !== t.at || +d !== t.pax8));
  const corrigeer = async () => {
    const items = wijzig.map(({ p, t, d }) => ({ key: p.key, name: p.name, pax8Product: p.pax8Product, term: t.term, target: +d, at: t.at, pax8: t.pax8, serviceId: t.serviceId, contractId: t.contractId }));
    const at = items.filter((x) => x.target !== x.at).length, p8 = items.filter((x) => x.target !== x.pax8).length;
    if (!await ask(`${k.name}: ${at ? `${at} aantal(len) in Autotask aanpassen (automatisch)` : ''}${at && p8 ? ' en ' : ''}${p8 ? `${p8} taak/taken voor Pax8 maken (doe je zelf in Pax8)` : ''}?`, 'Corrigeren')) return;
    const r = await act('mg.lic.corrigeer', { companyId: k.id, company: k.name, items }, { msg: 'Corrigeren in Autotask...' });
    if (r) { toast(`${k.name}: ${r.autotask.length} aangepast in Autotask${r.pax8Tasks ? `, ${r.pax8Tasks} taak voor Pax8` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g'); onKlaar(); }
  };
  return (
    <div className={`lv-klant${k.issues ? ' fout' : ''}`}>
      <button type="button" className="lv-kop" onClick={onOpen}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <b>{k.name}</b>
        <span className="lv-chips">
          {k.issues ? <Chip k="r">{k.issues} licentie(s) met verschil</Chip> : <Chip k="g"><CheckCircle2 size={11} /> klopt</Chip>}
          {!k.pax8Id && <Chip k="mu">niet in Pax8</Chip>}
          {k.msState === 'geen' && <Chip k="mu">geen Microsoft-koppeling</Chip>}
          {k.msState === 'laden' && <Chip k="mu">Microsoft laden...</Chip>}
          {k.msState === 'fout' && <Chip k="o" title={k.msError}>Microsoft niet te lezen</Chip>}
        </span>
      </button>
      {open && <div className="lv-body">
        <div className="lv-tabel-wrap"><table className="lv-tabel">
          <thead><tr><th>Licentie</th><th>Termijn</th><th className="r">Pax8</th><th className="r">Microsoft<br /><small>ingekocht / in gebruik</small></th><th className="r">Autotask<br /><small>(de app)</small></th><th>Verschil</th><th>Goed aantal</th></tr></thead>
          <tbody>{k.products.map((p) => {
            const rijen = p.terms.length ? p.terms : [{ term: '-', short: '-', pax8: 0, at: 0, none: true }];
            return (
              <Fragment key={p.key}>{rijen.map((t, i) => {
                const verschilAt = !t.none && t.pax8 !== t.at;
                const d = doel[`${p.key}|${t.term}`] ?? '';
                return (
                  <tr key={t.term} className={i === 0 ? 'eerste' : ''}>
                    {i === 0 && <td rowSpan={rijen.length}><b>{p.name}</b>{!p.pax8Product && <div className="hint" style={{ margin: 0 }}>niet via Pax8</div>}</td>}
                    <td>{t.short}{t.contract ? <div className="hint" style={{ margin: 0 }}>{t.contract}</div> : null}</td>
                    <td className={`r${verschilAt ? ' rood' : ''}`}><b>{t.none ? '-' : t.pax8}</b>{i === 0 && rijen.length > 1 ? <div className="hint" style={{ margin: 0 }}>totaal {p.pax8Total}</div> : null}</td>
                    {i === 0 && <td rowSpan={rijen.length} className={`r${p.issues.some((x) => x.kind === 'pax8-ms' || x.kind === 'tekort') ? ' oranje' : ''}`}>
                      {p.ms ? <><b>{p.ms.bought}</b> / {p.ms.assigned}{p.ms.free ? <div className="hint" style={{ margin: 0 }}>{p.ms.free} vrij</div> : null}</> : <span className="hint" style={{ margin: 0 }}>{k.msState === 'ok' ? 'niet gevonden' : '-'}</span>}</td>}
                    <td className={`r${verschilAt ? ' rood' : ''}`}><b>{t.none ? '-' : t.at}</b></td>
                    {i === 0 && <td rowSpan={rijen.length}>{p.issues.length ? p.issues.map((x, j) => <div key={j} className="lv-issue"><Chip k={SOORT[x.kind]?.[1] || 'mu'}>{SOORT[x.kind]?.[0]}</Chip> {x.text}</div>)
                      : <Chip k="g"><CheckCircle2 size={11} /> gelijk</Chip>}</td>}
                    <td>{t.none || !p.pax8Product ? <span className="hint" style={{ margin: 0 }}>{p.pax8Product ? '' : 'eerst in Pax8 bestellen'}</span> : <div className="lv-doel">
                      <input type="number" min={0} value={d} onChange={(e) => setDoel({ ...doel, [`${p.key}|${t.term}`]: e.target.value })} />
                      <button type="button" className="linkknop" onClick={() => setDoel({ ...doel, [`${p.key}|${t.term}`]: String(t.pax8) })} title="Zoals in Pax8">= Pax8</button>
                      {p.ms && p.terms.length === 1 && <button type="button" className="linkknop" onClick={() => setDoel({ ...doel, [`${p.key}|${t.term}`]: String(p.ms.assigned) })} title="Zoveel als er in Microsoft in gebruik zijn">= in gebruik</button>}
                      {t.pax8Task && <Chip k="o" title={`Taak van ${t.pax8Task.by}`}>Pax8-taak: {t.pax8Task.from} → {t.pax8Task.to}</Chip>}
                    </div>}</td>
                  </tr>);
              })}</Fragment>);
          })}</tbody>
        </table></div>
        <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}>
          <Btn s v="p" icon={Wand2} disabled={!wijzig.length} onClick={corrigeer}>{wijzig.length ? `Corrigeren (${wijzig.length})` : 'Alles klopt met de gekozen aantallen'}</Btn>
          <span className="hint" style={{ margin: 0 }}>Autotask wordt automatisch aangepast (contract van de klant, vanaf vandaag). Wijkt Pax8 af van het goede aantal, dan komt er een taak om het in Pax8 te doen.</span>
          <button type="button" className="linkknop" style={{ marginLeft: 'auto' }} onClick={() => openBedrijf(k.id)}>Bedrijf openen</button>
        </div>
      </div>}
    </div>);
}

export default function LicentieVergelijk({ tabs }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('verschil');
  const [open, setOpen] = useState(new Set());
  const laad = (fresh) => api('mg.lic.vergelijk', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, customers: [] }));
  useEffect(() => { laad(false); }, []);
  useEffect(() => {   // vult zich terwijl Pax8/Autotask en Microsoft per klant binnenkomen
    if (!d || !(d.busy || d.microsoft?.busy)) return undefined;
    const t = setTimeout(() => laad(false), 2500);
    return () => clearTimeout(t);
  }, [d]);
  const lijst = useMemo(() => (d?.customers || []).filter((k) => (!q || k.name.toLowerCase().includes(q.toLowerCase())) &&
    (filter === 'alle' || (filter === 'verschil' && k.issues) || (filter === 'at' && k.atDiff) || (filter === 'pax8' && k.pax8Diff))), [d, q, filter]);
  const alles = async () => {
    const n = (d?.customers || []).filter((k) => k.atDiff).length;
    if (!await ask(`Bij ${n} klant(en) Autotask gelijk zetten aan Pax8 (alle verschillen Autotask ≠ Pax8)? Dit past de aantallen op de contracten aan vanaf vandaag.`, 'Gelijk zetten')) return;
    const r = await act('mg.lic.alles', {}, { msg: 'Autotask gelijk zetten aan Pax8...' });
    if (r) { toast(`${r.ok} aantal(len) aangepast in Autotask${r.errors.length ? `; niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g'); setD(null); laad(true); }
  };
  const taak = async (t) => { if (await act('mg.lic.taak', { id: t.id, done: true }, { msg: 'Afvinken...' })) { toast('Afgevinkt; Pax8 wordt opnieuw opgehaald.', 'g'); laad(true); } };
  const exporteer = () => csv(`licentievergelijking-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Licentie', 'Termijn', 'Pax8', 'Microsoft ingekocht', 'Microsoft in gebruik', 'Autotask', 'Verschillen'],
    ...(d?.customers || []).flatMap((k) => k.products.flatMap((p) => (p.terms.length ? p.terms : [{ short: '-', pax8: '', at: '' }]).map((t) => [k.name, p.name, t.short, t.pax8, p.ms?.bought ?? '', p.ms?.assigned ?? '', t.at, p.issues.map((x) => x.text).join(' | ')])))]);
  const tot = d?.totals || {};
  return (
    <>
      {tabs}
      <div className="card" style={{ marginTop: 10 }}>
        <h3 style={{ margin: 0, display: 'flex', gap: 8, alignItems: 'center' }}><KeyRound size={18} />Licenties: Pax8, Microsoft 365 en Autotask (de app)</h3>
        <div className="hint" style={{ margin: '4px 0 0' }}>Per klant en per licentie naast elkaar. <b style={{ color: 'var(--rd)' }}>Rood</b> = Autotask (wat de app registreert) wijkt af van Pax8; <b style={{ color: 'var(--or)' }}>oranje</b> = Pax8 wijkt af van Microsoft.
          Corrigeer per klant met het goede aantal: Autotask past de app automatisch aan, Pax8 doe je zelf (de app maakt er een taak van). Microsoft volgt Pax8 vanzelf.</div>
      </div>
      {!d ? <Loading text="Licenties ophalen uit Pax8, Microsoft en Autotask..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        {d.pax8 === false && <Msg kind="info">Pax8 is niet gekoppeld (Instellingen &gt; Pax8): de vergelijking toont alleen Microsoft en Autotask.</Msg>}
        <div className="lv-tegels">
          <div><small>Klanten</small><b>{n0(tot.customers)}</b><span>{n0(tot.withIssues)} met verschillen</span></div>
          <div className="rood"><small>Autotask ≠ Pax8</small><b>{n0(tot.atDiff)}</b><span>automatisch te corrigeren</span></div>
          <div className="oranje"><small>Pax8 ≠ Microsoft</small><b>{n0(tot.pax8Diff)}</b><span>nakijken in Pax8</span></div>
          <div><small>Licenties in Pax8</small><b>{n0(tot.pax8)}</b><span>Microsoft {n0(tot.ms)} · Autotask {n0(tot.at)}</span></div>
        </div>
        {(d.busy || d.microsoft?.busy) && <div className="hint">{d.busy ? d.step : ''} {d.microsoft?.busy ? `Microsoft 365: ${d.microsoft.done} van ${d.microsoft.total} klanten gelezen...` : ''}</div>}
        {d.tasks?.length > 0 && <Card title={`In Pax8 aanpassen (${d.tasks.length})`} icon={ClipboardCheck}>
          <div className="hint" style={{ marginTop: 0 }}>Doe dit in het Pax8-portaal en vink het daarna af. Autotask is al aangepast.</div>
          {d.tasks.map((t) => <div key={t.id} className="lv-taak"><span><b>{t.company}</b> · {t.name} ({t.short}): <b>{t.from} → {t.to}</b><small>{t.by}, {t.at}</small></span>
            <Btn s v="p" icon={CheckCircle2} onClick={() => taak(t)}>Gedaan in Pax8</Btn></div>)}
        </Card>}
        <div className="btns" style={{ margin: '12px 0', alignItems: 'center' }}>
          <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." /></div>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: 'auto' }}>
            <option value="verschil">Alleen klanten met verschillen</option><option value="at">Autotask ≠ Pax8</option><option value="pax8">Pax8 ≠ Microsoft</option><option value="alle">Alle klanten</option></select>
          <Btn s onClick={() => setOpen(new Set(open.size ? [] : lijst.map((k) => k.id)))}>{open.size ? 'Alles inklappen' : 'Alles uitklappen'}</Btn>
          {tot.atDiff > 0 && <Btn s v="p" icon={Wand2} onClick={alles}>Autotask overal gelijk aan Pax8</Btn>}
          <Btn s icon={Download} onClick={exporteer}>CSV</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        </div>
        {d.at && <div className="hint" style={{ margin: '0 0 8px' }}>Stand van {d.at}.</div>}
        {!lijst.length ? <Msg kind="info">{d.busy ? 'Bezig met ophalen...' : filter === 'verschil' ? 'Geen verschillen: Pax8, Microsoft en Autotask kloppen.' : 'Geen klanten gevonden.'}</Msg>
          : lijst.map((k) => <Klant key={k.id} k={k} open={open.has(k.id)} onOpen={() => setOpen((s) => { const n = new Set(s); if (n.has(k.id)) n.delete(k.id); else n.add(k.id); return n; })} onKlaar={() => { setD(null); laad(true); }} />)}
        {d.unmatchedPax8?.length > 0 && <Card title={`Pax8-klanten zonder Autotask-bedrijf (${d.unmatchedPax8.length})`} icon={AlertTriangle}>
          <div className="hint" style={{ marginTop: 0 }}>Deze Pax8-klanten zijn niet aan een Autotask-bedrijf gekoppeld (andere naam?). Koppel ze in het bedrijfsvenster &gt; Contracten &gt; Licenties volgens Pax8.</div>
          {d.unmatchedPax8.join(', ')}</Card>}
      </>}
    </>);
}
