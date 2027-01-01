// Management > Licenties: per klant en per licentie Pax8, Microsoft 365 en Autotask (de app) naast elkaar, met de verschillen.
// Bovenaan klikbare tegels (elk opent de lijst met precies die klanten), per klant een samenvatting (licenties, gebruik, ongebruikt
// betaald, inkoop/verkoop per maand, verlenging) en per licentie het gebruik in Microsoft en wie niet gebruikt.
// Corrigeren: per licentie en termijn het goede aantal kiezen. Autotask past de app automatisch aan; voor Pax8 komt er een taak
// ('In Pax8 aanpassen', dat doet de directie zelf in Pax8). Microsoft volgt Pax8 vanzelf.
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, BadgeEuro, CalendarClock, CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, CloudOff, Download, FileWarning, KeyRound, RefreshCw,
  History, Scale, Search, ShieldAlert, Undo2, Users, UserX, Wand2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn, Card, Chip, Loading, csv } from './ui.jsx';
import { openBedrijf } from './store.jsx';
import Pax8Concept from './Pax8Concept.jsx';

const SOORT = { 'pax8-at': ['Autotask ≠ Pax8', 'r'], 'pax8-ms': ['Pax8 ≠ Microsoft', 'o'], 'alleen-ms': ['Alleen in Microsoft', 'o'], 'alleen-at': ['Alleen in Autotask', 'r'], tekort: ['Tekort', 'r'],
  vrij: ['Vrij', 'mu'], ongebruikt: ['Betaald, niet gebruikt', 'o'], verlenging: ['Verlenging', 'b'], proef: ['Proef', 'mu'], anders: ['Niet op contract', 'mu'], zelf: ['Zelf controleren', 'o'], waarschuwing: ['Waarschuwing Microsoft', 'r'] };
const n0 = (x) => (x == null ? '-' : x);
const eur = (n) => (n == null ? '-' : `€ ${Number(n).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
const dmj = (s) => String(s || '').slice(0, 10).split('-').reverse().join('-');

// Filters achter de tegels (en de keuzelijst): welke klanten horen erbij
const FILTERS = {
  alle: ['Alle klanten', () => true],
  verschil: ['Klanten met verschillen', (k) => k.issues > 0],
  at: ['Autotask ≠ Pax8', (k) => k.atDiff > 0],
  pax8: ['Pax8 ≠ Microsoft', (k) => k.pax8Diff > 0],
  ongebruikt: ['Betaald maar niet gebruikt', (k) => k.waste > 0],
  tekort: ['Tekort (meer in gebruik dan ingekocht)', (k) => k.shortage > 0],
  alleenms: ['Alleen in Microsoft (niet via Pax8)', (k) => k.onlyMs > 0],
  alleenat: ['Alleen in Autotask (geen Pax8-product gevonden)', (k) => k.onlyAt > 0],
  contract: ['Contract kiezen in Autotask', (k) => k.needsContract],
  verlenging: ['Jaarlicentie verlengt binnen 45 dagen', (k) => k.renewSoon != null],
  msfout: ['Microsoft niet te lezen', (k) => k.msState === 'fout' || k.msState === 'geen'],
};

function Wie({ who }) {
  const [open, setOpen] = useState(false);
  if (!who?.length) return null;
  return (
    <div className="lv-wie">
      <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? 'Verbergen' : `Wie? (${who.length})`}</button>
      {open && <ul>{who.slice(0, 40).map((u, i) => <li key={i}><b>{u.name}</b> <small>{u.use === 'uit' ? 'account uitgeschakeld' : `${u.days ?? '>90'} dagen niet aangemeld`}{u.upn ? ` · ${u.upn}` : ''}</small></li>)}</ul>}
    </div>);
}

// Licentie met een andere naam in Microsoft of Autotask vast koppelen aan een Pax8-product (geldt voor alle klanten)
function NaamKoppel({ p, k, onKlaar }) {
  const [kies, setKies] = useState('');
  if (!p.hand || !k.pax8Products?.length) return null;
  const koppel = async () => {
    if (!kies) return;
    if (await act('mg.lic.naam', { source: p.hand, productId: kies }, { msg: 'Koppelen...' })) { toast(`${p.name} gekoppeld; geldt voor alle klanten.`, 'g'); onKlaar(); }
  };
  return (
    <div className="lv-naamkoppel" title="Heet deze licentie in Pax8 anders? Koppel hem dan vast aan het Pax8-product (voor alle klanten).">
      <select value={kies} onChange={(e) => setKies(e.target.value)}>
        <option value="">Zelfde als Pax8-product...</option>
        {k.pax8Products.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
      </select>
      <Btn s onClick={koppel} disabled={!kies}>Koppelen</Btn>
    </div>);
}

function Klant({ k, open, onOpen, onKlaar }) {
  // doel per licentie+termijn: standaard het Pax8-aantal (Pax8 factureert); de directie kan elk getal kiezen
  const start = () => Object.fromEntries(k.products.flatMap((p) => p.terms.map((t) => [`${p.key}|${t.term}`, String(t.manual ? t.at : t.pax8)])));   // manual: 2-/3-jarig contract, doet de app niet
  const [doel, setDoel] = useState(start);
  useEffect(() => { setDoel(start()); }, [k]); // eslint-disable-line react-hooks/exhaustive-deps
  // Waar komen nieuwe licenties in Autotask: bestaand Recurring Service-contract, uurtje factuurtje (T&M + 'Diensten - klant') of Full Service aanmaken
  const [con, setCon] = useState(() => (k.contractProposal ? `c:${k.contractProposal}` : ''));
  useEffect(() => { setCon(k.contractProposal ? `c:${k.contractProposal}` : ''); }, [k]);
  const keuze = con.startsWith('c:') ? { mode: 'contract', id: +con.slice(2) } : con ? { mode: con } : null;
  const regels = k.products.flatMap((p) => p.terms.map((t) => ({ p, t, d: doel[`${p.key}|${t.term}`] })));
  const wijzig = regels.filter(({ t, d }) => !t.manual && d !== '' && !Number.isNaN(+d) && (+d !== t.at || +d !== t.pax8));
  const nieuwOpContract = wijzig.some(({ t, d }) => +d !== t.at && !t.contractId);   // licentie staat nog op geen enkel contract
  const rec = (k.contracts || []).filter((x) => x.kind === 'full'), tm = (k.contracts || []).filter((x) => x.kind === 'tm');
  const corrigeer = async () => {
    const items = wijzig.map(({ p, t, d }) => ({ key: p.key, name: p.name, pax8Product: p.pax8Product, term: t.term, target: +d, at: t.at, pax8: t.pax8, serviceId: t.serviceId, contractId: t.contractId, parts: t.parts || [] }));
    const at = items.filter((x) => x.target !== x.at).length, p8 = items.filter((x) => x.target !== x.pax8).length;
    if (!await ask(`${k.name}: ${at ? `${at} aantal(len) in Autotask aanpassen (automatisch)` : ''}${at && p8 ? ' en ' : ''}${p8 ? `${p8} taak/taken voor Pax8 maken (doe je zelf in Pax8)` : ''}?`, 'Corrigeren')) return;
    const r = await act('mg.lic.corrigeer', { companyId: k.id, company: k.name, items, contract: keuze }, { msg: 'Corrigeren in Autotask...' });
    if (r) { toast(`${k.name}: ${r.contract?.length ? `${r.contract.join('; ')}; ` : ''}${r.autotask.length} aangepast in Autotask${r.pax8Tasks ? `, ${r.pax8Tasks} taak voor Pax8` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g'); onKlaar(); }
  };
  const marge = k.sell && k.cost ? k.sell - k.cost : null;
  return (
    <div className={`lv-klant${k.issues ? ' fout' : k.waste ? ' let' : ''}`}>
      <button type="button" className="lv-kop" onClick={onOpen}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <span className="lv-naam"><b>{k.name}</b>
          <small>{k.pax8Licenses} in Pax8 · {k.msAssigned} in gebruik in Microsoft{k.cost ? ` · inkoop ${eur(k.cost)} p/m` : ''}</small></span>
        <span className="lv-chips">
          {k.issues ? <Chip k="r">{k.issues} met verschil</Chip> : <Chip k="g"><CheckCircle2 size={11} /> klopt</Chip>}
          {k.waste > 0 && <Chip k="o">{k.waste} betaald, niet gebruikt{k.wasteCost ? ` · ${eur(k.wasteCost)} p/m` : ''}</Chip>}
          {k.shortage > 0 && <Chip k="r">tekort {k.shortage}</Chip>}
          {k.renewSoon != null && <Chip k="b">verlengt over {k.renewSoon} d</Chip>}
          {k.needsContract && <Chip k="o">contract kiezen</Chip>}
          {!k.pax8Id && <Chip k="mu">niet in Pax8</Chip>}
          {k.msState === 'geen' && <Chip k="mu">geen Microsoft-koppeling</Chip>}
          {k.msState === 'laden' && <Chip k="mu">Microsoft laden...</Chip>}
          {k.msState === 'fout' && <Chip k="o" title={k.msError}>Microsoft niet te lezen</Chip>}
        </span>
      </button>
      {open && <div className="lv-body">
        <div className="lv-samen">
          <div><small>Licenties in Pax8</small><b>{k.pax8Licenses}</b></div>
          <div><small>Microsoft ingekocht / in gebruik</small><b>{k.msBought} / {k.msAssigned}</b></div>
          <div className={k.waste ? 'oranje' : ''}><small>Betaald, niet gebruikt</small><b>{k.waste}</b>{k.wasteCost ? <span>{eur(k.wasteCost)} p/m</span> : null}</div>
          <div><small>Inkoop Pax8 p/m</small><b>{eur(k.cost)}</b></div>
          <div><small>Verkoop (adviesprijs) p/m</small><b>{eur(k.sell)}</b>{marge != null ? <span>marge {eur(marge)}</span> : null}</div>
          <div><small>Contract(en) in Autotask</small><b className="klein">{(k.contracts || []).filter((x) => x.kind !== 'other').map((x) => x.name).join(', ') || 'geen'}</b></div>
        </div>
        <div className="lv-tabel-wrap"><table className="lv-tabel">
          <thead><tr><th>Licentie</th><th>Termijn</th><th className="r">Pax8</th><th className="r">Microsoft<br /><small>ingekocht / in gebruik</small></th><th>Gebruik in Microsoft</th>
            <th className="r">Autotask<br /><small>(de app)</small></th><th className="r">Inkoop<br /><small>p/m (jaar-jaar omgerekend)</small></th><th>Verschil</th><th>Goed aantal</th></tr></thead>
          <tbody>{k.products.map((p) => {
            const rijen = p.terms.length ? p.terms : [{ term: '-', short: '-', pax8: 0, at: 0, none: true }];
            return (
              <Fragment key={p.key}>{rijen.map((t, i) => {
                const verschilAt = !t.none && t.pax8 !== t.at;
                const d = doel[`${p.key}|${t.term}`] ?? '';
                return (
                  <tr key={t.term} className={i === 0 ? 'eerste' : ''}>
                    {i === 0 && <td rowSpan={rijen.length}><b>{p.name}</b>{!p.pax8Product && <div className="hint" style={{ margin: 0 }}>{p.key.startsWith('at:') ? 'alleen in Autotask' : 'niet via Pax8'}</div>}
                      {p.otherNames?.length ? <div className="hint" style={{ margin: 0 }} title="Zelfde licentie, andere naam in Microsoft of Autotask">ook: {p.otherNames.join(' · ')}</div> : null}
                      <NaamKoppel p={p} k={k} onKlaar={onKlaar} />
                      {p.renew ? <div className="hint" style={{ margin: 0 }}>verlengt {dmj(p.renew)}</div> : null}</td>}
                    <td>{t.short}{t.contract ? <div className="hint" style={{ margin: 0 }}>{t.contract}</div> : null}</td>
                    <td className={`r${verschilAt ? ' rood' : ''}`}><b>{t.none ? '-' : t.pax8}</b>{i === 0 && rijen.length > 1 ? <div className="hint" style={{ margin: 0 }}>totaal {p.pax8Total}</div> : null}</td>
                    {i === 0 && <td rowSpan={rijen.length} className={`r${p.issues.some((x) => x.kind === 'pax8-ms' || x.kind === 'tekort') ? ' oranje' : ''}`}>
                      {p.ms ? <><b>{p.ms.bought}</b> / {p.ms.assigned}</> : <span className="hint" style={{ margin: 0 }}>{k.msState === 'ok' ? 'niet gevonden' : '-'}</span>}</td>}
                    {i === 0 && <td rowSpan={rijen.length} className="lv-gebruik">{p.ms ? <>
                      <div className="lv-balk" title="actief · 30-90 dagen niet aangemeld · >90 dagen niet aangemeld · uitgeschakeld · vrij">
                        {[['a', p.ms.active], ['i', p.ms.inactive], ['o', p.ms.unused], ['u', p.ms.disabled], ['v', p.ms.free]].map(([c, n]) => (n ? <i key={c} className={c} style={{ flex: n }} /> : null))}</div>
                      <small>{p.ms.active || 0} actief{p.ms.inactive ? ` · ${p.ms.inactive} 30-90 d stil` : ''}{p.ms.unused ? ` · ${p.ms.unused} >90 d stil` : ''}{p.ms.disabled ? ` · ${p.ms.disabled} uitgeschakeld` : ''}{p.ms.free ? ` · ${p.ms.free} vrij` : ''}</small>
                      <Wie who={p.ms.who} /></> : null}</td>}
                    <td className={`r${verschilAt ? ' rood' : ''}`}><b>{t.none ? '-' : t.at}</b></td>
                    {i === 0 && <td rowSpan={rijen.length} className="r">{p.cost ? eur(p.cost) : '-'}{p.costYear ? <div className="hint" style={{ margin: 0 }}>waarvan jaar-jaar: {eur(p.costYear)} per jaar</div> : null}{p.wasteCost ? <div className="hint" style={{ margin: 0, color: 'var(--or)' }}>{eur(p.wasteCost)} ongebruikt</div> : null}</td>}
                    {i === 0 && <td rowSpan={rijen.length}>{p.issues.length ? p.issues.map((x, j) => <div key={j} className="lv-issue"><Chip k={SOORT[x.kind]?.[1] || 'mu'}>{SOORT[x.kind]?.[0] || x.kind}</Chip> {x.text}</div>)
                      : <Chip k="g"><CheckCircle2 size={11} /> gelijk</Chip>}</td>}
                    <td>{t.none || t.manual || !p.pax8Product ? <span className="hint" style={{ margin: 0 }}>{t.manual ? 'meerjarig contract: controleer dit zelf in Autotask' : p.pax8Product ? '' : 'eerst in Pax8 bestellen'}</span> : <div className="lv-doel">
                      <input type="number" min={0} value={d} onChange={(e) => setDoel({ ...doel, [`${p.key}|${t.term}`]: e.target.value })} />
                      <button type="button" className="linkknop" onClick={() => setDoel({ ...doel, [`${p.key}|${t.term}`]: String(t.pax8) })} title="Zoals in Pax8">= Pax8</button>
                      {p.ms && p.terms.length === 1 && <button type="button" className="linkknop" onClick={() => setDoel({ ...doel, [`${p.key}|${t.term}`]: String(p.ms.assigned) })} title="Zoveel als er in Microsoft zijn toegewezen">= in gebruik</button>}
                      {p.ms && p.terms.length === 1 && p.waste > 0 && <button type="button" className="linkknop" onClick={() => setDoel({ ...doel, [`${p.key}|${t.term}`]: String(Math.max(0, t.pax8 - p.waste)) })}
                        title="Zonder de vrije, uitgeschakelde en >90 dagen niet gebruikte licenties">= zonder ongebruikt</button>}
                      {t.pax8Task && <Chip k="o" title={`Taak van ${t.pax8Task.by}`}>Pax8-taak: {t.pax8Task.from} → {t.pax8Task.to}</Chip>}
                    </div>}</td>
                  </tr>);
              })}</Fragment>);
          })}</tbody>
        </table></div>
        {nieuwOpContract && <div className={`lv-contract${keuze ? '' : ' leeg'}`}>
          <b>Waar komen de licenties in Autotask?</b>
          <div className="lv-opties">
            {rec.map((x) => <label key={x.id}><input type="radio" checked={con === `c:${x.id}`} onChange={() => setCon(`c:${x.id}`)} />
              <span><b>{x.name}</b><small>bestaand Recurring Service-contract{x.default ? ' · standaardcontract' : ''}</small></span></label>)}
            <label><input type="radio" checked={con === 'tm'} onChange={() => setCon('tm')} />
              <span><b>Uurtje factuurtje met losse licenties</b><small>{tm.length ? `Time & Materials staat er al (${tm[0].name})` : 'Time & Materials-contract wordt aangemaakt (tarieven L1/L2)'}; de licenties komen op 'Diensten - {k.name}' ernaast (Autotask staat geen licenties direct op Time & Materials toe)</small></span></label>
            <label><input type="radio" checked={con === 'full'} onChange={() => setCon('full')} />
              <span><b>Full Service-contract aanmaken</b><small>Het contract ontbrak of stond niet goed: nieuw 'Full Service - {k.name}' als standaardcontract, met de licenties erop</small></span></label>
          </div>
        </div>}
        <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}>
          <Btn s v="p" icon={Wand2} disabled={!wijzig.length || (nieuwOpContract && !keuze)} onClick={corrigeer}>{wijzig.length ? `Corrigeren (${wijzig.length})` : 'Alles klopt met de gekozen aantallen'}</Btn>
          <span className="hint" style={{ margin: 0 }}>Autotask wordt automatisch aangepast (vanaf vandaag). Wijkt Pax8 af van het goede aantal, dan komt er een taak om het in Pax8 te doen.</span>
          <button type="button" className="linkknop" style={{ marginLeft: 'auto' }} onClick={() => openBedrijf(k.id)}>Bedrijf openen</button>
        </div>
      </div>}
    </div>);
}

// Logboek van correcties in Autotask (gelijkzetten aan Pax8), met terugdraaien. Een correctie is historisch: nooit naar Exact.
function Correcties({ versie, onKlaar }) {
  const [runs, setRuns] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { api('mg.lic.correcties', { fresh: true }, { quiet: true }).then((r) => setRuns(r.runs || [])).catch(() => setRuns([])); }, [versie]);
  const actief = (runs || []).filter((r) => r.changes?.some((x) => !x.undone));
  if (!runs?.length) return null;
  const terug = async (r, ids) => {
    const n = ids ? ids.length : r.changes.filter((x) => !x.undone).length;
    if (!await ask(`${n} aanpassing(en) in Autotask terugdraaien (${r.title}, ${r.at})? Elk aantal gaat weer terug op hetzelfde contract. Dit komt niet bij Abonnementswijzigingen (Exact).`, 'Terugdraaien')) return;
    const x = await act('mg.lic.terugdraaien', { runId: r.id, ids }, { msg: 'Terugdraaien in Autotask...' });
    if (x) { toast(`${x.done.length} teruggedraaid${x.errors.length ? `; niet gelukt: ${x.errors.slice(0, 3).join('; ')}` : ''}.`, x.errors.length ? 'e' : 'g'); onKlaar(); }
  };
  return (
    <Card title={`Correcties in Autotask${actief.length ? ` (${actief.length} terug te draaien)` : ''}`} icon={History}>
      <div className="hint" style={{ marginTop: 0 }}>Gelijkzetten aan Pax8 is een historische correctie: wat de klant afneemt staat al in Exact. Het komt daarom nooit bij Facturatie &gt; Abonnementswijzigingen en maakt geen Ready to Invoice-ticket. Klopte een correctie niet, draai hem hier terug.</div>
      <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? 'Verbergen' : `Toon de laatste ${runs.length} correctie(s)`}</button>
      {open && runs.map((r) => (
        <div key={r.id} className="lv-taak" style={{ display: 'block' }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span style={{ flex: 1 }}><b>{r.title}</b><small> · {r.by}, {r.at}</small></span>
            {r.changes.some((x) => !x.undone) && <Btn s icon={Undo2} onClick={() => terug(r)}>Alles terugdraaien</Btn>}
          </div>
          {r.changes.map((x) => (
            <div key={x.id} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13, padding: '2px 0' }}>
              <span style={{ flex: 1, textDecoration: x.undone ? 'line-through' : 'none' }}>{x.company} · {x.name}: <b>{x.delta > 0 ? '+' : ''}{x.delta}</b></span>
              {x.undone ? <small>teruggedraaid door {x.undoneBy}, {x.undoneAt}</small>
                : <button type="button" className="linkknop" onClick={() => terug(r, [x.id])}>Terugdraaien</button>}
            </div>))}
        </div>))}
    </Card>);
}

export default function LicentieVergelijk({ tabs }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('verschil');
  const [open, setOpen] = useState(new Set());
  const lijstRef = useRef(null), takenRef = useRef(null);
  const laad = (fresh) => api('mg.lic.vergelijk', { fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, customers: [] }));
  useEffect(() => { laad(false); }, []);
  useEffect(() => {   // vult zich terwijl Pax8/Autotask en Microsoft per klant binnenkomen
    if (!d || !(d.busy || d.microsoft?.busy)) return undefined;
    const t = setTimeout(() => laad(false), 2500);
    return () => clearTimeout(t);
  }, [d]);
  const lijst = useMemo(() => (d?.customers || []).filter((k) => (!q || k.name.toLowerCase().includes(q.toLowerCase())) && (FILTERS[filter] || FILTERS.alle)[1](k)), [d, q, filter]);
  const [zonder, setZonder] = useState('');   // klanten zonder Recurring Service-contract: '' = overslaan, 'tm' of 'full'
  const alles = async () => {
    const n = (d?.customers || []).filter((k) => k.atDiff).length;
    const z = (d?.customers || []).filter((k) => k.atDiff && !k.contractProposal).length;
    if (!await ask(`Bij ${n} klant(en) Autotask gelijk zetten aan Pax8? Dit past de aantallen op de contracten aan vanaf vandaag. Het is een historische correctie: er komt niets bij Abonnementswijzigingen (Exact) en er komen geen tickets. Lukt verlagen bij een licentie niet, dan wordt die licentie ook nergens toegevoegd.${z ? ` ${z} klant(en) zonder Recurring Service-contract: ${zonder === 'tm' ? 'uurtje factuurtje (Time & Materials + Diensten-contract)' : zonder === 'full' ? 'Full Service-contract aanmaken' : 'overslaan (kies per klant)'}.` : ''}`, 'Gelijk zetten')) return;
    const r = await act('mg.lic.alles', { mode: zonder || null }, { msg: 'Autotask gelijk zetten aan Pax8...' });
    if (r) { toast(`${r.ok} klant(en) aangepast in Autotask${r.needsChoice?.length ? `; ${r.needsChoice.length} overgeslagen (kies het contract per klant)` : ''}${r.errors.length ? `; niet gelukt: ${r.errors.slice(0, 3).join('; ')}` : ''}.`, r.errors.length ? 'e' : 'g'); setD(null); laad(true); }
  };
  const taak = async (t) => { if (await act('mg.lic.taak', { id: t.id, done: true }, { msg: 'Afvinken...' })) { toast('Afgevinkt; Pax8 wordt opnieuw opgehaald.', 'g'); laad(true); } };
  const exporteer = () => csv(`licentievergelijking-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Licentie', 'Termijn', 'Pax8', 'Microsoft ingekocht', 'Microsoft in gebruik', 'Actief', '>90 dagen stil', 'Uitgeschakeld', 'Vrij', 'Autotask', 'Inkoop p/m', 'Ongebruikt p/m', 'Verschillen'],
    ...(d?.customers || []).flatMap((k) => k.products.flatMap((p) => (p.terms.length ? p.terms : [{ short: '-', pax8: '', at: '' }]).map((t, i) => [k.name, p.name, t.short, t.pax8, p.ms?.bought ?? '', p.ms?.assigned ?? '',
      p.ms?.active ?? '', p.ms?.unused ?? '', p.ms?.disabled ?? '', p.ms?.free ?? '', t.at, i === 0 ? p.cost : '', i === 0 ? p.wasteCost : '', p.issues.map((x) => x.text).join(' | ')])))]);
  const tot = d?.totals || {};
  // klik op een tegel = die klanten tonen (uitgeklapt) en ernaartoe scrollen
  const toon = (f) => {
    if (f === 'taken') { takenRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    setFilter(f); setQ('');
    const ids = (d?.customers || []).filter((k) => (FILTERS[f] || FILTERS.alle)[1](k)).map((k) => k.id);
    setOpen(new Set(ids.length <= 8 ? ids : []));
    setTimeout(() => lijstRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
  };
  const tegel = (f, I, label, n, sub, kleur) => (
    <button type="button" className={`qd-tegel mt-tegel lv-tegel${filter === f ? ' on' : ''}${kleur ? ` ${kleur}` : ''}`} onClick={() => toon(f)} title="Klik om deze klanten te tonen">
      <I size={18} /><span className="l">{label}</span><span className="n">{d ? n : '…'}</span><span className="s">{sub}</span></button>);
  return (
    <>
      {tabs}
      <div className="mt-hero lv-hero">
        <div className="mt-hero-tekst">
          <h2>Licenties: Pax8, Microsoft 365 en Autotask</h2>
          <div className="mt-hero-sub">{d?.at ? `Stand ${d.at} · ` : ''}{n0(tot.customers)} klanten · {n0(tot.pax8)} licenties in Pax8 · inkoop {eur(tot.cost)} p/m · verkoop {eur(tot.sell)} p/m
            {(d?.busy || d?.microsoft?.busy) ? ` · ${d.busy ? d.step : `Microsoft 365: ${d.microsoft.done} van ${d.microsoft.total} klanten gelezen...`}` : ''}</div>
        </div>
        <div className="mt-hero-acties">
          <Btn s icon={Download} onClick={exporteer}>CSV</Btn>
          <Btn s icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        </div>
      </div>
      {!d ? <Loading text="Licenties ophalen uit Pax8, Microsoft en Autotask..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        {d.pax8 === false && <Msg kind="info">Pax8 is niet gekoppeld (Instellingen &gt; Pax8): de vergelijking toont alleen Microsoft en Autotask.</Msg>}
        <div className="qd-tegels mt-tegels lv-tegels2">
          {tegel('verschil', Scale, 'Klanten met verschillen', n0(tot.withIssues), `van ${n0(tot.customers)} klanten`, tot.withIssues ? 'rood' : '')}
          {tegel('at', FileWarning, 'Autotask ≠ Pax8', n0(tot.atDiff), `${n0(tot.atCustomers)} klanten · automatisch te corrigeren`, tot.atDiff ? 'rood' : '')}
          {tegel('pax8', AlertTriangle, 'Pax8 ≠ Microsoft', n0(tot.pax8Diff), 'licenties nakijken in Pax8', tot.pax8Diff ? 'oranje' : '')}
          {tegel('ongebruikt', UserX, 'Betaald, niet gebruikt', n0(tot.waste), `${eur(tot.wasteCost)} p/m · ${n0(tot.wasteCustomers)} klanten`, tot.waste ? 'oranje' : '')}
          {tegel('tekort', ShieldAlert, 'Tekort in Microsoft', n0(tot.shortage), `meer toegewezen dan ingekocht · ${n0(tot.shortageCustomers)} klanten`, tot.shortage ? 'rood' : '')}
          {tegel('alleenms', CloudOff, 'Alleen in Microsoft', n0(tot.onlyMsLicenses), `niet via Pax8 · ${n0(tot.onlyMs)} klanten`, tot.onlyMs ? 'oranje' : '')}
          {tegel('alleenat', FileWarning, 'Alleen in Autotask', n0(tot.onlyAtLicenses), `geen Pax8-product gevonden · ${n0(tot.onlyAt)} klanten`, tot.onlyAt ? 'rood' : '')}
          {tegel('contract', KeyRound, 'Contract kiezen', n0(tot.needsContract), 'klanten zonder Recurring Service-contract', tot.needsContract ? 'oranje' : '')}
          {tegel('verlenging', CalendarClock, 'Verlenging binnen 45 dagen', n0(tot.renewSoon), 'jaarlicenties: nu nog aanpassen', tot.renewSoon ? 'blauw' : '')}
          {tegel('taken', ClipboardCheck, 'Taken in Pax8', n0(d.tasks?.length), 'nog aan te passen in Pax8', d.tasks?.length ? 'oranje' : '')}
          {tegel('alle', Users, 'Licenties in gebruik', n0(tot.msAssigned), `Microsoft ${n0(tot.msPax8)} ingekocht via Pax8 · Autotask ${n0(tot.at)}`)}
          {tegel('alle', BadgeEuro, 'Pax8 per maand', eur(tot.cost), `verkoop ${eur(tot.sell)} · marge ${eur((tot.sell || 0) - (tot.cost || 0))}`)}
          {tegel('msfout', AlertTriangle, 'Microsoft niet te lezen', n0((tot.msError || 0) + (tot.noMs || 0)), `${n0(tot.msError)} geen toegang · ${n0(tot.noMs)} niet gekoppeld`, tot.msError ? 'oranje' : '')}
        </div>
        <Correcties versie={d.at} onKlaar={() => { setD(null); laad(true); }} />
        {d.pax8 !== false && <Pax8Concept klaar={!d.busy} />}
        <div ref={takenRef} />
        {d.tasks?.length > 0 && <Card title={`In Pax8 aanpassen (${d.tasks.length})`} icon={ClipboardCheck}>
          <div className="hint" style={{ marginTop: 0 }}>Doe dit in het Pax8-portaal en vink het daarna af. Autotask is al aangepast.</div>
          {d.tasks.map((t) => <div key={t.id} className="lv-taak"><span><b>{t.company}</b> · {t.name} ({t.short}): <b>{t.from} → {t.to}</b><small>{t.by}, {t.at}</small></span>
            <Btn s icon={CheckCircle2} onClick={() => taak(t)}>Gedaan in Pax8</Btn></div>)}
        </Card>}
        <div ref={lijstRef} className="lv-balk-acties">
          <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant..." /></div>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: 'auto' }}>
            {Object.entries(FILTERS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
          <Btn s onClick={() => setOpen(new Set(open.size ? [] : lijst.map((k) => k.id)))}>{open.size ? 'Alles inklappen' : 'Alles uitklappen'}</Btn>
          {tot.atDiff > 0 && <select value={zonder} onChange={(e) => setZonder(e.target.value)} style={{ width: 'auto' }} title="Wat doet 'Autotask overal gelijk aan Pax8' bij klanten zonder Recurring Service-contract?">
            <option value="">Zonder contract: overslaan</option><option value="tm">Zonder contract: uurtje factuurtje (T&amp;M)</option><option value="full">Zonder contract: Full Service aanmaken</option></select>}
          {tot.atDiff > 0 && <Btn s v="p" icon={Wand2} onClick={alles}>Autotask overal gelijk aan Pax8</Btn>}
        </div>
        <div className="lv-legenda"><b>{(FILTERS[filter] || FILTERS.alle)[0]}</b>: {lijst.length} klant(en).
          <span><i className="rood" /> Autotask wijkt af van Pax8</span><span><i className="oranje" /> Pax8 wijkt af van Microsoft of niet gebruikt</span><span><i className="groen" /> klopt</span></div>
        {!lijst.length ? <Msg kind="info">{d.busy ? 'Bezig met ophalen...' : filter === 'verschil' ? 'Geen verschillen: Pax8, Microsoft en Autotask kloppen.' : 'Geen klanten in deze lijst.'}</Msg>
          : lijst.map((k) => <Klant key={k.id} k={k} open={open.has(k.id)} onOpen={() => setOpen((s) => { const n = new Set(s); if (n.has(k.id)) n.delete(k.id); else n.add(k.id); return n; })} onKlaar={() => { setD(null); laad(true); }} />)}
        {d.unmatchedPax8?.length > 0 && <Card title={`Pax8-klanten zonder Autotask-bedrijf (${d.unmatchedPax8.length})`} icon={AlertTriangle}>
          <div className="hint" style={{ marginTop: 0 }}>Deze Pax8-klanten zijn niet aan een Autotask-bedrijf gekoppeld (andere naam?). Koppel ze in het bedrijfsvenster &gt; Contracten &gt; Licenties volgens Pax8.</div>
          {d.unmatchedPax8.join(', ')}</Card>}
      </>}
    </>);
}
