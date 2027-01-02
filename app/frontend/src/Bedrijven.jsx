// Klanten (startscherm) en het bedrijfsvenster: alle gegevens per bedrijf, contactpersonen, contracten (met diensten en aantallen),
// open tickets en de Datto RMM-site. Iedereen kan alles inzien en contactpersonen bewerken; het bedrijf zelf en de contracten
// bewerken (en oude contracten opruimen, de Datto-site aanmaken) kan alleen de directie. Openen: openBedrijf(id) of event 'jd-bedrijf'.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ContactBewerken } from './Contact.jsx';
import { Network, ShieldCheck, Copy, AppWindow, Clock, UserCheck, Activity, Moon, Sparkles, MapPin, Phone, Globe, ChevronRight, SearchX } from 'lucide-react';
import { Archive, LayoutDashboard, Building2, RotateCcw, Tags, Download, CheckCircle2, ExternalLink, FileText, Lock, Minus, Pencil, Plus, RefreshCw, Save, Search, Server, Ticket, Trash2, UserPlus, Users, X } from 'lucide-react';
import { act, api, nieuwVenster, lees } from './api.js';
import { WaarschuwingKaart } from './TicketExtra.jsx';

// Bij 'op inactief': open tickets en actieve contracten noemen (zelfde controle als bij opruimen, audit B12). Leeg = niets open.
async function openWerkTekst(bedrijven) {
  const r = await act('bd.inactief.controle', { ids: bedrijven.map((x) => x.id) }, { msg: 'Open tickets en contracten controleren...' });
  if (!r) return '';
  const naam = Object.fromEntries(bedrijven.map((x) => [x.id, x.name]));
  const regels = r.items.filter((x) => x.tickets || x.contracts).map((x) => `${naam[x.id] || x.id}: ${[x.tickets ? `${x.tickets}${x.tickets >= 50 ? '+' : ''} open ticket(s)` : '', x.contracts ? `${x.contracts} actief contract(en)` : ''].filter(Boolean).join(', ')}`);
  if (!regels.length) return '';
  return `\n\nLet op, hier loopt nog werk:\n${regels.slice(0, 10).join('\n')}${regels.length > 10 ? `\nen ${regels.length - 10} meer` : ''}\nDie blijven hangen bij een bedrijf dat daarna niet meer te kiezen is. Rond ze eerst af of zet ze over.`;
}
import { Msg, ask, askType, openModal, toast } from './overlays.jsx';
import { openAgent } from './Agent.jsx';
import { AllesVink, Avatar, Btn, Card, Chip, Loading, csv, Leeg, MeerMenu, Tabs } from './ui.jsx';
import { VervangKnop } from './Vervanging.jsx';
import { BulkBalk, Hero, Kpi, relatief } from './Rijk.jsx';
import { doorgeven, naast, openBedrijf, openTicket } from './store.jsx';
import { dashboardVoor } from './KlantDashboard.jsx';
import { Pax8Kaart } from './Pax8Bedrijf.jsx';
import { ContractOpMaat, FullService } from './Contracten.jsx';
import { BlokurenNieuw } from './Blokuren.jsx';
import { contractKopie } from './ContractKopie.jsx';
import { naarDatto, naarDattoBeleid, naarM365, naarNetwerk, useM365 } from './koppelingen.js';
import { Pax8Klant } from './Pax8.jsx';
import { kaseyaOpContract } from './Kaseya.jsx';
import { ContractDocsKaart } from './ContractDocs.jsx';

const openUrl = (url) => url && act('open.url', { url }, { nobusy: true });

// Directie: alle klanten met een lopend Recurring Service-contract krijgen een nieuw, leeg Full Service-contract (standaardcontract).
// Bestaande contracten worden niet aangepast (alleen het standaard-vinkje gaat naar het nieuwe contract). Pakket, licenties en
// losse diensten zet je er daarna zelf op via de app.
function FullServiceVoorAlle({ close }) {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState([]);
  const [klaar, setKlaar] = useState(null);
  const [zeker, setZeker] = useState(false);   // bevestigen in hetzelfde venster (de app toont een venster tegelijk)
  useEffect(() => { api('bd.fullservice.nieuw', {}, { quiet: true }).then((r) => { setD(r); setKies(r.customers.filter((x) => !x.done).map((x) => x.id)); }).catch((e) => setD({ error: e.message })); }, []);
  const doe = async () => {
    const r = await act('bd.fullservice.nieuw', { apply: true, companyIds: kies }, { msg: `Contracten aanmaken (${kies.length})...` });
    if (r) setKlaar(r);
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />Nieuw Full Service-contract voor alle klanten</h3>
      <div className="hint" style={{ marginTop: 0 }}>Elke klant waarvan het huidige standaard-servicedeskcontract een Recurring Service-contract is, krijgt een nieuw, leeg contract 'Full Service - klant' vanaf vandaag (12 maanden), als standaardcontract: nieuwe tickets en tijd komen daarop.
        Er gaan geen pakketten, licenties of losse diensten op; die zet je er zelf op via de app. De bestaande contracten worden niet aangepast (alleen het standaard-vinkje verhuist naar het nieuwe contract). After hours / emergency staat buiten het contract.</div>
      {!d ? <Loading text="Contracten ophalen uit Autotask..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : klaar ? <>
        <Msg kind={klaar.errors?.length ? 'warn' : 'info'}>{klaar.created.length} contract(en) aangemaakt{klaar.errors?.length ? `; niet gelukt: ${klaar.errors.join('; ')}` : ''}.</Msg>
        <div className="list" style={{ maxHeight: '50vh' }}>{klaar.created.map((x) => (
          <div key={x.id} className="li" onClick={() => openBedrijf(x.id)}><span className="m"><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>{x.contract}</div></span></div>))}</div>
      </> : <>
        <div className="btns" style={{ alignItems: 'center', margin: '6px 0' }}><AllesVink ids={d.customers.filter((x) => !x.done).map((x) => x.id)} value={kies} onChange={setKies} style={{ margin: 0 }} />
          <span className="hint" style={{ margin: 0 }}>{d.customers.length} klant(en) met een Recurring Service-contract als standaardcontract · {d.customers.filter((x) => x.done).length} hebben het nieuwe contract al</span></div>
        <div className="list" style={{ maxHeight: '50vh' }}>{d.customers.map((x) => (
          <label key={x.id} className="li" style={{ cursor: x.done ? 'default' : 'pointer', opacity: x.done ? 0.6 : 1 }}>
            <input type="checkbox" disabled={x.done} checked={kies.includes(x.id)} onChange={() => setKies((l) => (l.includes(x.id) ? l.filter((y) => y !== x.id) : [...l, x.id]))} />
            <span className="m"><b>{x.name}</b><div className="hint" style={{ margin: 0 }}>{x.done ? `Heeft al: ${x.newContract}` : `Nu: ${x.contracts.map((k) => k.name + (k.default ? ' (standaard)' : '')).join(', ')}`}</div></span>
          </label>))}</div>
      </>}
      <div className="foot"><button className="btn" onClick={() => close()}>{klaar ? 'Sluiten' : 'Annuleren'}</button>
        {d && !d.error && !klaar && !zeker && <button className="btn p" disabled={!kies.length} onClick={() => setZeker(true)}>{kies.length} contract(en) aanmaken</button>}
        {d && !d.error && !klaar && zeker && <><span className="hint" style={{ margin: '0 8px 0 0' }}>Zeker weten? Dit maakt {kies.length} contract(en) aan in Autotask.</span>
          <button className="btn" onClick={() => setZeker(false)}>Nee</button><button className="btn p" onClick={doe}>Ja, aanmaken</button></>}</div>
    </>);
}
export { openBedrijf };   // ook hier zelf gebruikt (import hieronder)
// Bedrijf opruimen (directie): contracten, contactpersonen en het bedrijf op inactief (Autotask kan niet echt verwijderen),
// optioneel ook de site in Datto RMM. Ook gebruikt bij een verloren kans in Sales. Geeft true als het gelukt is.
export async function bedrijfVerwijderen(id, naam, heeftSite = true) {
  const datto = heeftSite ? await openModal((close) => (
    <>
      <h3>{naam} verwijderen</h3>
      <div className="pre">Autotask kan een bedrijf niet echt verwijderen: de app zet de contracten, contactpersonen en het bedrijf op inactief. Dan verdwijnt het uit alle lijsten en zoekresultaten.{'\n\n'}Datto RMM kan sites niet via de API verwijderen: de app zet 'VERWIJDEREN' voor de naam en opent de portal, waar je hem met één klik verwijdert.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn" onClick={() => close('nee')}>Alleen in Autotask</button>
        <button className="btn d" onClick={() => close('ja')}>Ook de Datto RMM-site opruimen</button></div>
    </>)) : 'nee';
  if (!datto) return false;
  if (!await askType(`${naam} opruimen${datto === 'ja' ? ' en de site in Datto RMM verwijderen' : ''}?`, 'VERWIJDER', 'Verwijderen')) return false;
  let r = await act('bd.verwijderen', { id, datto: datto === 'ja' }, { msg: 'Bedrijf opruimen...' });
  if (!r) return false;
  toast(`${naam}: ${r.done.join(', ')}.${r.errors.length ? ` Let op: ${r.errors.join('; ')}` : ''}`, r.errors.length ? 'e' : 'g');
  if (r.errors.length && r.siteUrl) act('open.url', { url: r.siteUrl }, { nobusy: true, quiet: true });
  return true;
}

const nlDatum = (d) => (d ? d.split('-').reverse().join('-') : '');
// Datum/tijd uit Autotask (UTC) in lokale tijd
const opDatum = (d, tijd = false) => {
  if (!d) return '';
  const x = new Date(/Z$|[+-]\d\d:?\d\d$/.test(d) ? d : `${d}Z`);
  if (Number.isNaN(x.getTime())) return String(d).slice(0, 10);
  return tijd ? x.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : x.toLocaleDateString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric' });
};
const uren = (h) => (h ? `${String(Math.round(h * 100) / 100).replace('.', ',')} u` : '');

// Sorteren op elke kolom: klik op de kolomkop (nog eens = andersom); lege waarden altijd onderaan.
function useSort(start, richting = 1) {
  const [s, setS] = useState([start, richting]);
  const th = (k, l, eerst = 1, st) => (
    <th className="sorteer" style={st} onClick={() => setS(([a, r]) => [k, a === k ? -r : eerst])} title="Klik om te sorteren">{l}{s[0] === k ? (s[1] > 0 ? ' ▲' : ' ▼') : ''}</th>);
  const sorteer = (lijst, get = (x, k) => x[k]) => [...lijst].sort((a, b) => {
    const [k, r] = s;
    const va = get(a, k); const vb = get(b, k);
    const la = va == null || va === '' || va === false; const lb = vb == null || vb === '' || vb === false;
    if (la || lb) return la && lb ? 0 : la ? 1 : -1;
    return (typeof va === 'number' && typeof vb === 'number' ? va - vb : typeof va === 'boolean' ? 0 : String(va).localeCompare(String(vb), 'nl', { numeric: true, sensitivity: 'base' })) * r;
  });
  return { th, sorteer, s, setS };
}
const SorteerSelect = ({ opties, s, setS }) => (
  <select value={`${s[0]}|${s[1]}`} onChange={(e) => { const [k, r] = e.target.value.split('|'); setS([k, +r]); }} style={{ width: 'auto' }} title="Sorteren">
    {!opties.some(([k, r]) => `${k}|${r}` === `${s[0]}|${s[1]}`) && <option value={`${s[0]}|${s[1]}`}>Sorteer: kolom {s[1] > 0 ? 'oplopend' : 'aflopend'}</option>}
    {opties.map(([k, r, l]) => <option key={`${k}|${r}`} value={`${k}|${r}`}>Sorteer: {l}</option>)}
  </select>);

// ---------------------------------------------------------------- startscherm > Klanten
export default function Bedrijven() {
  const [q, setQ] = useState('');
  const [d, setD] = useState(null);
  const [status, setStatus] = useState('actief');
  const [type, setType] = useState('');
  const [sort, setSort] = useState('name');
  const [kies, setKies] = useState([]);
  const [kpi, setKpi] = useState('');
  const tm = useRef(null);
  const laad = (zoek = q.trim(), st = status, ty = type) => api('bd.lijst', { q: zoek, status: st, type: ty }, { quiet: true })
    .then((r) => { setD(r); setKies((k) => k.filter((i) => r.companies.some((x) => x.id === i))); }).catch((e) => setD({ error: e.message, companies: [] }));
  useEffect(() => { laad(''); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const zoek = (v) => { setQ(v); clearTimeout(tm.current); tm.current = setTimeout(() => laad(v.trim()), 300); };
  const lijst = useMemo(() => [...(d?.companies || [])].sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name, 'nl')
    : sort === 'city' ? (a.city || 'zzz').localeCompare(b.city || 'zzz', 'nl') || a.name.localeCompare(b.name, 'nl')
      : sort === 'last' ? String(b.last).localeCompare(String(a.last)) : sort === 'lastOud' ? String(a.last || '9').localeCompare(String(b.last || '9'))
        : sort === 'type' ? (a.type || 'zzz').localeCompare(b.type || 'zzz', 'nl') || a.name.localeCompare(b.name, 'nl')
          : sort === 'nameZa' ? b.name.localeCompare(a.name, 'nl') : sort === 'oud' ? String(a.created).localeCompare(String(b.created))
            : String(b.created).localeCompare(String(a.created)))), [d, sort]);
  const gekozen = lijst.filter((b) => kies.includes(b.id));
  const wissel = (id) => setKies((k) => (k.includes(id) ? k.filter((x) => x !== id) : [...k, id]));
  const bulk = async (actie, extra = {}) => {
    const n = gekozen.length;
    const namen = gekozen.slice(0, 8).map((b) => b.name).join(', ') + (n > 8 ? ` en ${n - 8} meer` : '');
    let opts = extra;
    if (actie === 'inactief' && !await ask(`${n} bedrijf/bedrijven op inactief zetten?\n\n${namen}\n\nAlleen het bedrijf: contracten en contactpersonen blijven staan. Weer actief maken kan altijd (filter Inactief).${await openWerkTekst(gekozen)}`, 'Inactief maken')) return;
    if (actie === 'actief' && !await ask(`${n} bedrijf/bedrijven weer actief maken?\n\n${namen}`, 'Actief maken')) return;
    if (actie === 'type') {
      const t = await openModal((close) => <TypeKiezen types={d.types} n={n} close={close} />);
      if (t == null) return;
      opts = { typeId: t };
    }
    if (actie === 'opruimen') {
      const k = await openModal((close) => <Opruimen n={n} namen={namen} close={close} />);
      if (!k) return;
      opts = k;
    }
    if (actie === 'site' && !await ask(`Site in Datto RMM aanmaken voor ${n} bedrijf/bedrijven (als die er nog niet is)?\n\n${namen}`, 'Aanmaken')) return;
    const r = await act('bd.bulk', { ids: gekozen.map((b) => b.id), actie, ...opts }, { msg: `${n} bedrijf/bedrijven bijwerken in Autotask...` });
    if (!r) return;
    const fout = r.results.filter((x) => !x.ok);
    toast(`${r.ok} van ${r.results.length} gelukt${fout.length ? `; niet: ${fout.slice(0, 4).map((x) => `${x.name} (${x.error})`).join('; ')}` : ''}.`, fout.length ? 'e' : 'g');
    const warn = r.results.filter((x) => x.warn);
    if (warn.length) toast(warn.map((x) => `${x.name}: ${x.warn}`).join(' · '), 'e');
    setKies(fout.map((x) => x.id));
    laad();
  };
  const nieuw = async () => {
    const { NieuweKlant, nieuweKlantMaken, naKlantVervolg } = await import('./Sales.jsx');
    const k = await openModal((close) => <NieuweKlant naam={q.trim()} close={close} />, { wide: true });
    if (!k) return;
    const x = await nieuweKlantMaken(k, 'Aangemaakt vanuit Bedrijven');
    if (x) { laad(); if (!await naKlantVervolg(x)) openBedrijf(x.company.id); }
  };
  const export_ = () => csv(`bedrijven-${new Date().toISOString().slice(0, 10)}.csv`, [['Bedrijf', 'Type', 'Plaats', 'Telefoon', 'Website', 'Actief', 'Laatste activiteit', 'Aangemaakt', 'Contractdocumenten op orde'],
    ...(gekozen.length ? gekozen : lijst).map((b) => [b.name, b.type, b.city, b.phone, b.web, b.active ? 'ja' : 'nee', b.last, b.created, b.docs ? (b.docs.state === 'ja' ? 'ja' : b.docs.text) : ''])]);
  const kies_ = (k, v) => { if (k === 'status') { setStatus(v); laad(q.trim(), v, type); } else { setType(v); laad(q.trim(), status, v); } };
  const nu = new Date();
  const isKlant = (b) => /customer|klant/i.test(b.type || '') && !/former|prospect|cancel|oud|lead/i.test(b.type || '');
  const KPI = {
    klant: { l: 'klanten', s: 'type Customer', f: isKlant },
    recent: { l: 'recent actief', s: 'laatste 30 dagen', f: (b) => relatief(b.last).d <= 30 },
    stil: { l: 'lang stil', s: 'meer dan een half jaar niets', f: (b) => relatief(b.last).d > 182 },
    nieuw: { l: `nieuw in ${nu.getFullYear()}`, s: 'aangemaakt dit jaar', f: (b) => String(b.created || '').startsWith(String(nu.getFullYear())) },
    docs: { l: 'klanten: contractdocumenten niet op orde', s: 'NDA, verwerkersovereenkomst of SLA niet getekend', f: (b) => isKlant(b) && b.docs && b.docs.state !== 'ja' },
  };
  const metDocs = (d?.companies || []).some((b) => b.docs);
  const getoond = kpi ? lijst.filter(KPI[kpi].f) : lijst;
  const telKpi = (k) => lijst.filter(KPI[k].f).length;
  const letters = sort === 'name' || sort === 'nameZa';
  let vorige = '';
  return (
    <div className="klanten breed">
      <Hero icon={Building2} titel="Bedrijven"
        sub={<>Alle bedrijven uit Autotask. Open een bedrijf voor gegevens, contactpersonen, contracten en tickets.{d && !d.canEdit ? ' Je kunt alles inzien; het bedrijf en de contracten bewerkt de directie.' : ''}</>}
        acties={<>{d?.canEdit && <Btn v="p" icon={Plus} onClick={nieuw}>Nieuw bedrijf</Btn>}
          <Btn icon={RefreshCw} onClick={() => laad()} title="Vernieuwen" aria-label="Vernieuwen" />
          {/* v2.158: zelden gebruikte acties onder Meer; Nieuw bedrijf is de enige hoofdknop */}
          <MeerMenu s={false} items={[
            { icon: Download, label: 'CSV exporteren', onClick: export_ },
            { icon: FileText, label: 'Full Service voor alle klanten', hidden: !d?.canEdit, onClick: () => openModal((close) => <FullServiceVoorAlle close={close} />, { wide: true }),
              title: 'Elke klant met een Recurring Service-contract als standaardcontract een nieuw, leeg Full Service-contract geven (bestaande contracten blijven zoals ze zijn)' },
          ]} /></>}>
        <Kpi icon={Building2} n={d ? lijst.length : '…'} l={status === 'inactief' ? 'inactieve bedrijven' : 'bedrijven'} s={type ? (d?.types || []).find((t) => String(t.value) === String(type))?.label : 'alle typen'} k="c" on={!kpi} onClick={() => setKpi('')} />
        <Kpi icon={UserCheck} n={d ? telKpi('klant') : '…'} l={KPI.klant.l} s={KPI.klant.s} k="b" on={kpi === 'klant'} onClick={() => setKpi(kpi === 'klant' ? '' : 'klant')} />
        <Kpi icon={Activity} n={d ? telKpi('recent') : '…'} l={KPI.recent.l} s={KPI.recent.s} k="g" on={kpi === 'recent'} onClick={() => setKpi(kpi === 'recent' ? '' : 'recent')} />
        <Kpi icon={Moon} n={d ? telKpi('stil') : '…'} l={KPI.stil.l} s={KPI.stil.s} k="o" on={kpi === 'stil'} onClick={() => setKpi(kpi === 'stil' ? '' : 'stil')} />
        <Kpi icon={Sparkles} n={d ? telKpi('nieuw') : '…'} l={KPI.nieuw.l} s={KPI.nieuw.s} k="p" on={kpi === 'nieuw'} onClick={() => setKpi(kpi === 'nieuw' ? '' : 'nieuw')} />
        {metDocs && <Kpi icon={FileText} n={telKpi('docs')} l="contractdocumenten niet op orde" s="klanten zonder getekende NDA, verwerkersovereenkomst en SLA" k={telKpi('docs') ? 'o' : 'g'} on={kpi === 'docs'} onClick={() => setKpi(kpi === 'docs' ? '' : 'docs')} />}
      </Hero>
      <div className="rk-zoekrij">
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek op bedrijfsnaam..." autoFocus /></div>
        <div className="rk-pills" style={{ margin: 0 }}>
          {[['actief', 'Actief'], ['inactief', 'Inactief'], ['alle', 'Alles']].map(([k, l]) => <button type="button" key={k} className={status === k ? 'on' : ''} onClick={() => kies_('status', k)}>{l}</button>)}
        </div>
        <select value={type} onChange={(e) => kies_('type', e.target.value)} style={{ width: 'auto' }}><option value="">Alle typen</option>{(d?.types || []).map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} style={{ width: 'auto' }}><option value="name">Sorteer: naam A-Z</option><option value="nameZa">Sorteer: naam Z-A</option><option value="city">Sorteer: plaats</option><option value="type">Sorteer: type</option>
          <option value="last">Sorteer: laatste activiteit (recent eerst)</option><option value="lastOud">Sorteer: langst geen activiteit</option><option value="created">Sorteer: nieuwste klant eerst</option><option value="oud">Sorteer: oudste klant eerst</option></select>
      </div>
      {d?.canEdit && <BulkBalk n={gekozen.length} wis={() => setKies([])}>
        {gekozen.some((b) => b.active) && <Btn s icon={Archive} onClick={() => bulk('inactief')}>Inactief maken</Btn>}
        {gekozen.some((b) => !b.active) && <Btn s icon={RotateCcw} onClick={() => bulk('actief')}>Weer actief</Btn>}
        <Btn s icon={Tags} onClick={() => bulk('type')}>Type wijzigen</Btn>
        <Btn s icon={Server} onClick={() => bulk('site')}>Datto RMM-site aanmaken</Btn>
        <Btn s icon={Download} onClick={export_}>CSV</Btn>
        <Btn s v="d" icon={Trash2} onClick={() => bulk('opruimen')}>Opruimen</Btn>
      </BulkBalk>}
      {!d ? <Loading text="Bedrijven ophalen..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        <div className="rk-lijstkop"><b>{getoond.length} bedrijven</b>{kpi && <Chip k="b">{KPI[kpi].l} <button type="button" className="chipx" onClick={() => setKpi('')} title="Filter weghalen"><X size={11} /></button></Chip>}
          <span style={{ flex: 1 }} />{d.canEdit && <AllesVink ids={getoond.map((b) => b.id)} value={kies} onChange={setKies} style={{ margin: 0 }} />}</div>
        <div className="bd-lijst">{getoond.map((b) => {
          const r = relatief(b.last);
          const l = letters ? (b.name[0] || '#').toUpperCase().replace(/[^A-Z]/, '#') : '';
          const kop = letters && l !== vorige ? (vorige = l) : null;
          return (
            <div key={b.id} style={{ display: 'contents' }}>
              {kop && <div className="bd-letter">{kop}</div>}
              <div className={`bd-rij${kies.includes(b.id) ? ' gekozen' : ''}${b.active ? '' : ' uit'}`} {...naast('bedrijf', b.id)} onClick={() => openBedrijf(b.id)}>
                {d.canEdit && <input type="checkbox" checked={kies.includes(b.id)} onClick={(e) => e.stopPropagation()} onChange={() => wissel(b.id)} />}
                <Avatar name={b.name} sq size={40} />
                <div className="bd-m">
                  <div className="bd-naam">{b.name}{!b.active && <Chip k="mu">inactief</Chip>}</div>
                  <div className="bd-chips">
                    {b.type && <span className={`bd-type${isKlant(b) ? ' klant' : ''}`}>{b.type}</span>}
                    {b.city && <span><MapPin size={12} />{b.city}</span>}
                    {b.phone && <span><Phone size={12} />{b.phone}</span>}
                    {b.web && <span><Globe size={12} />{String(b.web).replace(/^https?:\/\/(www\.)?/i, '').replace(/\/$/, '')}</span>}
                  </div>
                  {b.docs && <div style={{ marginTop: 4 }}><Chip k={b.docs.state === 'ja' ? 'g' : b.docs.state === 'bezig' ? 'b' : 'o'} title={b.docs.text}>
                    <FileText size={11} /> Contractdocumenten: {b.docs.state === 'ja' ? 'op orde' : b.docs.state === 'bezig' ? `wacht op ondertekening (${b.docs.signed} van 3)` : 'niet op orde'}</Chip></div>}
                </div>
                <div className="bd-act" title={b.last ? `Laatste activiteit ${nlDatum(b.last)}` : 'Geen activiteit bekend'}><i className={`dot ${r.k}`} /><span>{b.last ? r.t : 'geen activiteit'}</span></div>
                <div className="bd-knoppen" onClick={(e) => e.stopPropagation()}>
                  {b.phone && <button type="button" title={`Nummer kopiëren: ${b.phone}`} onClick={() => { navigator.clipboard?.writeText(b.phone); toast('Telefoonnummer gekopieerd.', 'g'); }}><Phone size={15} /></button>}
                  <button type="button" title="Openen" onClick={() => openBedrijf(b.id)}><ChevronRight size={16} /></button>
                </div>
              </div>
            </div>); })}
          {!getoond.length && <div className="dc-leeg"><Building2 size={28} /><b>Niets gevonden</b><span>Pas de zoekopdracht of de filters aan.</span></div>}</div></>}
    </div>);
}

function TypeKiezen({ types, n, close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>Type wijzigen ({n} bedrijf/bedrijven)</h3>
      <div className="hint" style={{ marginTop: 0 }}>Bijvoorbeeld van Prospect naar Customer, of naar Former Customer / Cancellation als het geen klant meer is.</div>
      <select value={t} onChange={(e) => setT(e.target.value)}><option value="">Kies het nieuwe type...</option>{types.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}</select>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={t === ''} onClick={() => close(t)}>Wijzigen</button></div>
    </>);
}

function Opruimen({ n, namen, close }) {
  const [datto, setDatto] = useState(false);
  const [force, setForce] = useState(false);
  const [woord, setWoord] = useState('');
  return (
    <>
      <h3>{n} bedrijf/bedrijven opruimen</h3>
      <div className="pre">{namen}{'\n\n'}Contracten, contactpersonen en het bedrijf gaan op inactief (Autotask kan bedrijven niet echt verwijderen). Bedrijven met open tickets worden overgeslagen, tenzij je dat hieronder aanzet.</div>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}><input type="checkbox" checked={datto} onChange={(e) => setDatto(e.target.checked)} /> Ook de site in Datto RMM opruimen (markeren als VERWIJDEREN)</label>
      <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} /> Ook als er nog open tickets zijn</label>
      <label className="f">Typ OPRUIMEN om te bevestigen</label><input value={woord} onChange={(e) => setWoord(e.target.value)} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn d" disabled={woord.trim().toUpperCase() !== 'OPRUIMEN'} onClick={() => close({ datto, force })}>Opruimen</button></div>
    </>);
}

// ---------------------------------------------------------------- bedrijfsvenster
export function BedrijfVenster({ id, tab: tab0, onClose, onMin, onInfo }) {
  const [d, setD] = useState(null);
  const [tab, setTab] = useState(['gegevens', 'contacten', 'contracten', 'documenten', 'tickets'].includes(tab0) ? tab0 : 'gegevens');
  const [fout, setFout] = useState('');
  const laad = () => lees('bd.detail', { id }, (r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  const [kds, setKds] = useState([]);
  const m365 = useM365({ companyId: id, company: d?.company?.companyName || '' });
  const [net, setNet] = useState(null);   // UniFi-locaties van dit bedrijf
  useEffect(() => { api('un.klant', { companyId: id }, { quiet: true }).then(setNet).catch(() => setNet(null)); }, [id]);
  useEffect(() => { api('kd.lijst', {}, { quiet: true }).then((r) => setKds(r.dashboards || [])).catch(() => {}); }, []);
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (onMin) return undefined; const esc = (e) => { if (e.key === 'Escape' && !document.querySelector('.modal')) onClose(); }; window.addEventListener('keydown', esc); return () => window.removeEventListener('keydown', esc); }, [onClose, onMin]);
  useEffect(() => { if (d?.company && onInfo) onInfo({ number: '', title: d.company.companyName }); }, [d?.company?.companyName]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="tv" style={{ zIndex: 67 }}><div className="tv-balk"><span style={{ flex: 1 }} />{!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten (Esc)" aria-label="Sluiten" />}</div><div className="tv-body">{fout ? <Msg kind="warn">{fout}</Msg> : <Loading text="Bedrijf openen..." />}</div></div>;
  const b = d.company;
  const oud = d.contracts.filter((k) => k.old);
  return (
    <div className="tv" style={{ zIndex: 67 }}>
      {/* v2.158: zelfde opbouw als het ticketvenster: blauwe balk met de vensterknoppen, daaronder een witte kop met naam en acties.
          v2.159: in een venster doet de titelbalk minimaliseren en sluiten; hier dan geen Terug/Minimaliseren/Sluiten meer. Schermvullend één kruisje. */}
      <div className="tv-balk">
        <div className="tv-nr">{b.type || 'Bedrijf'}{b.city ? ` · ${b.city}` : ''}{!d.canEdit && <> · <Lock size={11} /> alleen inzien (bedrijf en contracten bewerkt de directie)</>}</div>
        <span style={{ flex: 1 }} />
        <Btn s icon={RefreshCw} onClick={laad} title="Vernieuwen" aria-label="Vernieuwen" />
        <Btn s icon={AppWindow} onClick={() => nieuwVenster(`bedrijf:${b.id}:${tab}`)} title="Deze klantkaart in een nieuw venster (naast je ticket); zelfde login" aria-label="In een nieuw venster" />
        {!onMin && <Btn s icon={X} onClick={onClose} title="Sluiten (Esc)" aria-label="Sluiten" />}
      </div>
      <div className="tv-kop">
        <div style={{ flex: 1, minWidth: 0 }}>
          <h2 className="tv-titel" style={{ cursor: 'default' }}>{b.companyName}</h2>
          {!b.active && <div style={{ display: 'flex', gap: 5, marginTop: 4, flexWrap: 'wrap' }}><Chip k="mu">inactief</Chip></div>}
        </div>
        <div className="btns">
          {(() => { const k = dashboardVoor(kds, b); return k ? <Btn s icon={LayoutDashboard} onClick={() => { doorgeven.klantdashboard = k.id; window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'klant' } })); onClose(); }}
            title="Overzicht van de hele organisatie: tickets en blokuren">Klantdashboard {k.name}</Btn> : null; })()}
          <Btn s icon={Users} disabled={!m365?.ok} onClick={() => naarM365({ companyId: b.id, company: b.companyName, view: 'users' })} title={m365?.ok ? 'De Microsoft 365-omgeving van deze klant openen' : m365?.reason || 'Controleren...'}>Microsoft 365</Btn>
          {d.site && <Btn s icon={Server} disabled={!d.site.uid} onClick={() => naarDatto(d.site.name)} title={d.site.uid ? 'Apparaten van deze klant in Datto RMM' : 'Deze klant staat niet in Datto RMM'}>Apparaten (Datto)</Btn>}
          {d.canSales && <VervangKnop s klant={{ companyId: b.id, company: b.companyName }} />}</div>
        <div className="rk-kpis">
          <Kpi icon={Building2} n={b.active ? 'Actief' : 'Inactief'} l="Gegevens" s={[b.phone, b.city].filter(Boolean).join(' · ') || 'adres en telefoon'} k={b.active ? 'c' : 'o'} on={tab === 'gegevens'} onClick={() => setTab('gegevens')} />
          <Kpi icon={Users} n={d.contacts.filter((c) => c.active).length} l="Contactpersonen" s={`${d.contacts.filter((c) => !c.active).length} inactief`} k="b" on={tab === 'contacten'} onClick={() => setTab('contacten')} />
          <Kpi icon={FileText} n={d.contracts.filter((k) => k.active).length} l="Actieve contracten" s={oud.length ? `${oud.length} verlopen` : 'niets verlopen'} k={oud.length ? 'o' : 'g'} on={tab === 'contracten'} onClick={() => setTab('contracten')} />
          <Kpi icon={Ticket} n={d.tickets.length} l="Open tickets" s={d.tickets.filter((x) => x.overdue).length ? `${d.tickets.filter((x) => x.overdue).length} over de deadline` : 'niets te laat'} k={d.tickets.some((x) => x.overdue) ? 'r' : 'c'} on={tab === 'tickets'} onClick={() => setTab('tickets')} />
          {d.canSales && <Kpi icon={FileText} n={!d.docs ? '?' : d.docs.state === 'ja' ? 'Op orde' : d.docs.state === 'bezig' ? 'Wacht op klant' : 'Niet op orde'} l="Contractdocumenten"
            s={d.docs?.state === 'ja' ? 'NDA, verwerkersovereenkomst, SLA getekend' : d.docs?.text || 'NDA, verwerkersovereenkomst, SLA'}
            k={d.docs?.state === 'ja' ? 'g' : d.docs?.state === 'bezig' ? 'b' : 'o'} on={tab === 'documenten'} onClick={() => setTab('documenten')} />}
          {net?.sites?.length > 0 && (() => { const off = net.sites.reduce((a, s) => a + s.counts.offline, 0); const st = net.sites.some((s) => s.state === 'err') ? 'err' : net.sites.some((s) => s.state === 'warn') ? 'warn' : net.sites.every((s) => s.state === 'rust') ? 'rust' : 'ok';
            return <Kpi icon={Network} n={st === 'ok' ? 'Werkt' : st === 'err' ? 'Geen verbinding' : st === 'rust' ? 'Niet in gebruik' : 'Internet niet goed'} l="Netwerk (UniFi)" s={`${net.sites.length} locatie(s)${off ? ` · ${off} uit` : ''} · klik: netwerk`} k={st === 'ok' ? 'g' : st === 'err' ? 'r' : st === 'rust' ? 'b' : 'o'} onClick={() => { naarNetwerk(b.id); onClose(); }} />; })()}
          {d.site && <Kpi icon={Server} n={d.site.uid ? 'Gekoppeld' : 'Ontbreekt'} l="Datto RMM" s={d.site.uid ? `${d.site.name} · klik: apparaten` : 'niet in Datto RMM'} k={d.site.uid ? 'g' : 'o'} onClick={d.site.uid ? () => naarDatto(d.site.name) : undefined} />}
        </div>
      </div>
      <div className="bv-tabs">
        <Tabs value={tab} onChange={setTab} naast={(k) => `bedrijf:${b.id}:${k}`}
          tabs={[['gegevens', 'Gegevens'], ['contacten', 'Contactpersonen'], ['contracten', 'Contracten'], ...(d.canSales ? [['documenten', 'Contractdocumenten']] : []), ['tickets', 'Tickets']]} />
      </div>
      <div className="tv-body" style={{ gridTemplateColumns: '1fr' }}>
        {tab === 'gegevens' ? <Gegevens d={d} laad={laad} />
          : tab === 'contacten' ? <Contacten d={d} laad={laad} />
            : tab === 'contracten' ? <Contracten d={d} laad={laad} />
              : tab === 'documenten' && d.canSales ? <Card title="Contractdocumenten" icon={FileText}><ContractDocsKaart o={{ companyId: d.company.id, company: d.company.companyName }} /></Card>
                : <Tickets d={d} />}
      </div>
    </div>);
}

const VELDEN = [['companyName', 'Bedrijfsnaam'], ['phone', 'Telefoon'], ['webAddress', 'Website'], ['address1', 'Adres'], ['address2', 'Adres (2)'],
  ['postalCode', 'Postcode'], ['city', 'Plaats'], ['companyNumber', 'Klantnummer'], ['taxID', 'Btw-nummer'], ['fax', 'Fax']];

function Gegevens({ d, laad }) {
  const b = d.company;
  const [v, setV] = useState(() => Object.fromEntries(VELDEN.map(([k]) => [k, b[k] || ''])));
  const [typ, setTyp] = useState(b.typeId ?? '');
  const gewijzigd = VELDEN.some(([k]) => (v[k] || '') !== (b[k] || '')) || String(typ) !== String(b.typeId ?? '');
  const bewaar = async () => { const r = await act('bd.opslaan', { id: b.id, fields: v, typeId: typ }, { msg: 'Opslaan in Autotask...' }); if (r) { toast(r.changed ? 'Bedrijf bijgewerkt.' : 'Niets gewijzigd.', 'g'); laad(); } };
  const actief = async () => { const extra = b.active ? await openWerkTekst([{ id: b.id, name: b.companyName }]) : ''; if (await ask(b.active ? `${b.companyName} op inactief zetten?${extra}` : `${b.companyName} weer actief maken?`) && await act('bd.opslaan', { id: b.id, active: !b.active }, { msg: 'Opslaan...' })) laad(); };
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(260px, 340px)', gap: 16, alignItems: 'start', minWidth: 0 }}>
      <Card title="Bedrijfsgegevens" icon={Building2} right={!d.canEdit && <Chip k="mu"><Lock size={11} /> alleen inzien</Chip>}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '4px 14px' }}>
          {VELDEN.map(([k, l]) => <div key={k}><label className="f">{l}</label><input value={v[k]} disabled={!d.canEdit} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} /></div>)}
          <div><label className="f">Soort</label><select value={typ} disabled={!d.canEdit} onChange={(e) => setTyp(e.target.value)} style={{ width: '100%' }}>{d.types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>
        </div>
        {d.canEdit && <div className="btns" style={{ marginTop: 10 }}><Btn s v="p" icon={Save} disabled={!gewijzigd} onClick={bewaar}>Opslaan</Btn>
          <Btn s onClick={actief}>{b.active ? 'Op inactief zetten' : 'Weer actief maken'}</Btn>
          <Btn s v="d" icon={Trash2} onClick={async () => { if (await bedrijfVerwijderen(b.id, b.companyName, !!d.site?.uid)) laad(); }}>Bedrijf verwijderen</Btn></div>}
      </Card>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
        <WaarschuwingKaart companyId={d.company.id} />
        <DattoKaart d={d} laad={laad} />
        <Pax8Kaart companyId={d.company.id} naam={d.company.companyName} />
      </div>
    </div>);
}

function DattoKaart({ d, laad }) {
  const s = d.site;
  const maak = async () => {
    if (!await ask(`Site '${d.company.companyName}' aanmaken in Datto RMM?`, 'Aanmaken')) return;
    const r = await act('rmm.site.nieuw', { name: d.company.companyName, notes: 'Aangemaakt vanuit Justdata beheer (bedrijfsvenster)' }, { msg: 'Site aanmaken in Datto RMM...' });
    if (r) { toast(r.exists ? 'Deze site bestond al in Datto RMM.' : 'Site aangemaakt in Datto RMM. Koppel hem in Datto aan het Autotask-bedrijf (PSA-koppeling).', 'g'); laad(); }
  };
  return (
    <Card title="Datto RMM" icon={Server}>
      {s === null ? <div className="hint" style={{ margin: 0 }}>Datto RMM is nog niet gekoppeld (Instellingen &gt; Datto RMM).</div>
        : s?.error ? <Msg kind="warn">{s.error}</Msg>
          : s?.uid ? <><div><b>{s.name}</b>{s.devices != null ? ` · ${s.devices} apparaten` : ''}</div><div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={Download} onClick={() => openAgent(s.uid, s.name)} title="Agent downloaden, link delen of installatieopdracht kopiëren (Windows, macOS, Linux)">Agent installeren</Btn><Btn s icon={ShieldCheck} onClick={() => naarDattoBeleid({ uid: s.uid, name: s.name })} title="Beleid, dekking, instellingen en variabelen van deze klant in Datto">Beleid en dekking</Btn>{s.url && <Btn s icon={ExternalLink} onClick={() => openUrl(s.url)}>Openen in Datto RMM</Btn>}</div></>
            : <><div className="hint" style={{ marginTop: 0 }}>Dit bedrijf heeft nog geen site in Datto RMM.</div>
              {d.canEdit ? <Btn s icon={Plus} onClick={maak}>Aanmaken in Datto RMM</Btn> : <div className="hint" style={{ margin: 0 }}>De directie kan de site aanmaken.</div>}</>}
    </Card>);
}

// ---------------------------------------------------------------- contactpersonen (iedereen mag bewerken)
function Contacten({ d, laad }) {
  const [alle, setAlle] = useState(false);
  const bewerk = async (c) => {
    const r = await openModal((close) => <ContactBewerken c={c} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('bd.contact.opslaan', { companyId: d.company.id, id: c?.id, fields: r.fields, active: r.active, primary: r.primary }, { msg: 'Opslaan in Autotask...' });
    if (x) { toast(c ? 'Contactpersoon bijgewerkt.' : 'Contactpersoon aangemaakt.', 'g'); laad(); }
  };
  const [q, setQ] = useState('');
  const so = useSort('standaard');
  const zicht = so.sorteer(d.contacts.filter((c) => (alle || c.active) && (!q || `${c.name} ${c.title} ${c.emailAddress} ${c.mobilePhone} ${c.phone}`.toLowerCase().includes(q.toLowerCase()))),
    (c, k) => (k === 'standaard' ? `${c.active ? 0 : 1}${c.primary ? 0 : 1}${c.name.toLowerCase()}` : k === 'telefoon' ? (c.phone || c.mobilePhone) : k === 'actief' ? (c.active ? 0 : 1) : k === 'primair' ? (c.primary ? 0 : 1) : c[k]));
  return (
    <Card title={`Contactpersonen (${d.contacts.filter((c) => c.active).length} actief)`} icon={Users}
      right={<div className="btns" style={{ margin: 0 }}><label className="chk"><input type="checkbox" checked={alle} onChange={(e) => setAlle(e.target.checked)} /><span>Ook inactieve</span></label>
        <Btn s v="p" icon={UserPlus} onClick={() => bewerk(null)}>Nieuwe contactpersoon</Btn></div>}>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek op naam, functie, e-mail of telefoon..." /></div>
        <SorteerSelect s={so.s} setS={so.setS} opties={[['standaard', 1, 'primair en actief eerst'], ['firstName', 1, 'voornaam A-Z'], ['firstName', -1, 'voornaam Z-A'], ['lastName', 1, 'achternaam A-Z'], ['lastName', -1, 'achternaam Z-A'],
          ['title', 1, 'functie'], ['emailAddress', 1, 'e-mail'], ['telefoon', 1, 'telefoon'], ['actief', -1, 'inactief eerst']]} />
        <span className="hint" style={{ margin: 0, whiteSpace: 'nowrap' }}>{zicht.length} getoond</span></div>
      <table style={{ width: '100%' }}><thead><tr>{so.th('firstName', 'Naam')}{so.th('lastName', 'Achternaam')}{so.th('title', 'Functie')}{so.th('emailAddress', 'E-mail')}{so.th('mobilePhone', 'Mobiel')}{so.th('telefoon', 'Telefoon')}<th /></tr></thead>
        <tbody>{zicht.map((c) => (
          <tr key={c.id} style={{ opacity: c.active ? 1 : 0.55, cursor: 'pointer' }} onClick={() => bewerk(c)}>
            <td><b>{c.firstName || c.name}</b>{c.primary && <Chip k="g">primair</Chip>}{!c.active && <Chip k="mu">inactief</Chip>}</td><td>{c.lastName}</td><td>{c.title}</td><td>{c.emailAddress}</td><td>{c.mobilePhone}</td>
            <td>{c.phone}{c.extension ? ` (${c.extension})` : ''}</td><td style={{ whiteSpace: 'nowrap' }}>
              {c.emailAddress && <AccountKnop bedrijf={d.company} mail={c.emailAddress} />}
              <Btn s icon={Pencil} onClick={(e) => { e.stopPropagation(); bewerk(c); }} title="Bewerken" /></td></tr>))}</tbody></table>
      {!zicht.length && (q ? <Leeg klein icon={SearchX} titel={`Geen contactpersoon gevonden voor '${q}'`} uitleg="Zoek op naam, functie, e-mailadres of telefoonnummer."><Btn s onClick={() => setQ('')}>Zoekterm wissen</Btn></Leeg>
        : <Leeg klein icon={UserPlus} titel={alle ? 'Nog geen contactpersonen' : 'Geen actieve contactpersonen'} uitleg="Contactpersonen heb je nodig voor tickets, to-do's en het informeren van de klant.">
            <Btn s v="p" icon={UserPlus} onClick={() => bewerk(null)}>Nieuwe contactpersoon</Btn>{!alle && <Btn s onClick={() => setAlle(true)}>Ook inactieve tonen</Btn>}</Leeg>)}
    </Card>);
}

// Microsoft 365-account van een contactpersoon: gecontroleerd zodra je de knop aanwijst; bestaat het niet, dan grijs met de reden
function AccountKnop({ bedrijf, mail }) {
  const klant = useM365({ companyId: bedrijf.id, company: bedrijf.companyName });
  const [r, setR] = useState(null);
  const vraag = () => (r ? Promise.resolve(r) : api('omg.m365', { companyId: bedrijf.id, company: bedrijf.companyName, email: mail }, { quiet: true }).then((x) => { setR(x); return x; }).catch(() => ({ tid: 'x' })));
  const uit = !klant?.ok || r?.user === false;
  return <span onMouseEnter={() => klant?.ok && vraag()} onClick={(e) => e.stopPropagation()}><Btn s icon={Users} disabled={uit}
    onClick={async () => { const x = await vraag(); if (x.tid && x.user !== false) naarM365({ companyId: bedrijf.id, company: bedrijf.companyName, view: 'users', zoek: { soort: 'user', q: mail } }); }}
    title={uit ? (r?.user === false ? r.reason : klant?.reason) || 'Controleren...' : 'Microsoft 365-account van deze persoon'} /></span>;
}

// ---------------------------------------------------------------- contracten (directie bewerkt, de rest ziet)
function Contracten({ d, laad }) {
  const [sel, setSel] = useState([]);
  const [alle, setAlle] = useState(false);
  const [nieuw, setNieuw] = useState(null);   // 'full' | 'tm'
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState('');
  const so = useSort('standaard');
  const soorten = [...new Set(d.contracts.map((k) => k.type).filter(Boolean))].sort();
  const zicht = so.sorteer(d.contracts.filter((k) => (alle || k.active) && (!soort || k.type === soort) && (!q || `${k.name} ${k.type} ${k.number} ${k.status}`.toLowerCase().includes(q.toLowerCase()))),
    (k, veld) => (veld === 'standaard' ? `${k.active ? 0 : 1}${k.default ? 0 : 1}${k.end || '9999'}` : veld === 'default' ? (k.default ? 0 : 1) : veld === 'end' ? (k.end || '9999-12-31') : k[veld]));
  const opruimen = async (ids) => {
    if (!ids.length || !await ask(`${ids.length} contract(en) op inactief zetten? (Autotask kan contracten niet verwijderen; inactief = opgeruimd en niet meer te kiezen.)`, 'Opruimen', true)) return;
    const r = await act('bd.contracten.opruimen', { ids }, { msg: 'Contracten opruimen...' });
    if (r) { toast(r.failed ? `${r.ok} opgeruimd, ${r.failed} niet: ${r.results.filter((x) => !x.ok).map((x) => x.error).join('; ')}` : `${r.ok} contract(en) opgeruimd.`, r.failed ? 'e' : 'g'); setSel([]); laad(); }
  };
  const oud = d.contracts.filter((k) => k.old).map((k) => k.id);
  return (
    <Card title="Contracten" icon={FileText} right={<div className="btns" style={{ margin: 0 }}>
      <label className="chk"><input type="checkbox" checked={alle} onChange={(e) => setAlle(e.target.checked)} /><span>Ook inactieve</span></label>
      {d.canEdit && oud.length > 0 && <Btn s icon={Trash2} onClick={() => opruimen(oud)}>{oud.length} verlopen opruimen</Btn>}
      {d.canEdit && !nieuw && <Btn s v="p" icon={Plus} onClick={() => setNieuw('keuze')}>Nieuw contract</Btn>}
      {d.canEdit && <Btn s onClick={async () => { if (await kaseyaOpContract(d.contracts.filter((k) => k.active && !k.old && !/fixed|vaste|block|blok/i.test(k.type || '')).map((k) => ({ id: k.id, name: k.name, default: k.default, type: k.type })), { id: d.company.id, name: d.company.companyName })) laad(); }} title="Losse Kaseya-diensten (Datto RMM, Datto EDR, Inky, alleen back-up) op een contract">Kaseya-diensten</Btn>}</div>}>
      <Pax8Klant companyId={d.company.id} companyName={d.company.companyName} />
      {nieuw === 'keuze' && <div className="contract-keuze">
        <button type="button" onClick={() => setNieuw('full')}><b>Volgens het aanbod</b><span>Full Service met pakket, of Time &amp; Materials (uurtje factuurtje), met de prijzen van nu</span></button>
        <button type="button" onClick={() => setNieuw('maat')}><b>Op maat (Recurring Service)</b><span>Eigen diensten en eigen prijzen per regel: voor historische klanten met oude tarieven of maatwerk</span></button>
        <button type="button" onClick={() => setNieuw('blok')}><b>Blokuren</b><span>Vooraf ingekochte uren: nieuw contract voor dit jaar, of uren bijkopen</span></button>
        <button type="button" className="annuleer" onClick={() => setNieuw(null)}>Annuleren</button>
      </div>}
      {nieuw === 'maat' && <div style={{ marginBottom: 12 }}><ContractOpMaat o={{ companyId: d.company.id, company: d.company.companyName }} close={(ok) => { setNieuw(null); if (ok) laad(); }} /></div>}
      {nieuw === 'blok' && <div style={{ marginBottom: 12 }}><BlokurenNieuw companyId={d.company.id} company={d.company.companyName} close={(ok) => { setNieuw(null); if (ok) laad(); }} /></div>}
      {nieuw && !['keuze', 'maat', 'blok'].includes(nieuw) && <div style={{ marginBottom: 12 }}>
        <FullService key={nieuw} huidig={d.contracts.find((k) => k.active && k.default)?.name || ''} o={{ companyId: d.company.id, company: d.company.companyName }} pakket={nieuw === 'full'} close={(ok) => { setNieuw(null); if (ok) laad(); }} />
      </div>}
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek op contractnaam, soort of nummer..." /></div>
        {soorten.length > 1 && <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}><option value="">Alle soorten</option>{soorten.map((x) => <option key={x}>{x}</option>)}</select>}
        <SorteerSelect s={so.s} setS={so.setS} opties={[['standaard', 1, 'actief en standaard eerst'], ['name', 1, 'naam A-Z'], ['name', -1, 'naam Z-A'], ['type', 1, 'soort'], ['status', 1, 'status'],
          ['start', -1, 'nieuwste begin eerst'], ['start', 1, 'oudste begin eerst'], ['end', 1, 'loopt het eerst af'], ['end', -1, 'loopt het laatst af'], ['number', 1, 'contractnummer']]} /></div>
      {d.canEdit && sel.length > 0 && <div className="sdq-bulk"><b>{sel.length} gekozen</b><Btn s icon={Trash2} onClick={() => opruimen(sel)}>Geselecteerde opruimen ({sel.length})</Btn><Btn s onClick={() => setSel([])}>Selectie opheffen</Btn></div>}
      <table style={{ width: '100%' }}><thead><tr>{d.canEdit && <th style={{ width: 28 }}><AllesVink ids={zicht.map((k) => k.id)} value={sel} onChange={setSel} label="" /></th>}
        {so.th('name', 'Contract')}{so.th('type', 'Soort')}{so.th('status', 'Status')}{so.th('start', 'Begin', -1)}{so.th('end', 'Einde')}{so.th('number', 'Nummer')}{so.th('default', 'Standaard')}{d.canEdit && <th />}</tr></thead>
        <tbody>{zicht.map((k) => (
          <tr key={k.id} onClick={() => openModal((close) => <ContractVenster id={k.id} close={close} />, { wide: true }).then(laad)} style={{ opacity: k.active ? 1 : 0.55, cursor: 'pointer' }}>
            {d.canEdit && <td><input type="checkbox" checked={sel.includes(k.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, k.id] : sel.filter((x) => x !== k.id))} /></td>}
            <td><b>{k.name}</b>{k.old && <Chip k="o">verlopen</Chip>}</td><td>{k.type}</td><td><Chip k={k.active ? '' : 'mu'}>{k.status}</Chip></td>
            <td>{nlDatum(k.start)}</td><td>{nlDatum(k.end) || 'doorlopend'}</td><td>{k.number}</td><td>{k.default && <Chip k="g" title="Nieuwe tickets en tijd komen op dit contract">standaard</Chip>}</td>
            {d.canEdit && <td onClick={(e) => e.stopPropagation()}><Btn s icon={Copy} onClick={async () => { if (await contractKopie(k.id)) laad(); }} title="Nieuw contract met alles van dit contract: diensten, pakketten, aantallen, prijzen, uitsluitingen en tarieven">{k.old ? 'Verlengen' : 'Kopie'}</Btn></td>}</tr>))}</tbody></table>
      {!zicht.length && (q || soort ? <Leeg klein icon={SearchX} titel="Geen contracten die passen bij je zoekopdracht"><Btn s onClick={() => { setQ(''); setSoort(''); }}>Alle contracten tonen</Btn></Leeg>
        : <Leeg klein icon={FileText} titel={alle ? 'Nog geen contracten' : 'Geen actieve contracten'} uitleg={d.canEdit ? 'Maak er een met Nieuw contract (Full Service, Time & Materials, op maat of blokuren).' : 'Contracten maakt de directie aan.'}>
            {!alle && <Btn s onClick={() => setAlle(true)}>Ook oude contracten tonen</Btn>}</Leeg>)}
    </Card>);
}

function ContractVenster({ id, close }) {
  const [d, setD] = useState(null);
  const [v, setV] = useState(null);
  const laad = () => api('bd.contract', { id }, { quiet: true }).then((r) => { setD(r); setV({ ...r.contract }); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Contract openen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  const k = d.contract;
  const ro = !d.canEdit;
  const z = (veld) => (e) => setV({ ...v, [veld]: e.target.value });
  const bewaar = async () => {
    const r = await act('bd.contract.opslaan', { id, fields: { contractName: v.contractName, description: v.description, startDate: v.startDate, endDate: v.endDate, contractNumber: v.contractNumber,
      purchaseOrderNumber: v.purchaseOrderNumber, setupFee: v.setupFee, estimatedRevenue: v.estimatedRevenue, estimatedHours: v.estimatedHours }, status: v.statusId, default: v.default }, { msg: 'Contract opslaan...' });
    if (r) { toast((r.changed ? 'Contract bijgewerkt.' : 'Niets gewijzigd.') + (r.errors?.length ? ` Let op: ${r.errors.join('; ')}` : ''), r.errors?.length ? 'e' : 'g'); laad(); }
  };
  const aantal = async (s, delta) => {
    if (!await ask(`${delta > 0 ? '+' : ''}${delta} ${s.name} op dit contract (vanaf vandaag)?`)) return;
    const r = await act('bd.contract.aantal', { contractId: id, kind: s.kind, itemId: s.itemId, delta }, { msg: 'Aantal aanpassen...' });
    if (r) { toast(`Aantal aangepast (${r.result}).`, 'g'); laad(); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />{k.contractName}{ro && <Chip k="mu"><Lock size={11} /> alleen inzien</Chip>}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{k.type} · {k.status}{k.default ? ' · standaardcontract (nieuwe tickets komen hierop)' : ''}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '2px 12px' }}>
        <div style={{ gridColumn: '1 / -1' }}><label className="f">Naam</label><input value={v.contractName} disabled={ro} onChange={z('contractName')} style={{ width: '100%' }} /></div>
        <div><label className="f">Begin</label><input type="date" value={v.startDate} disabled={ro} onChange={z('startDate')} /></div>
        <div><label className="f">Einde</label><input type="date" value={v.endDate} disabled={ro} onChange={z('endDate')} /></div>
        <div><label className="f">Status</label><select value={v.statusId ?? ''} disabled={ro} onChange={z('statusId')}>{d.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
        <div><label className="f">Contractnummer</label><input value={v.contractNumber} disabled={ro} onChange={z('contractNumber')} /></div>
        <div><label className="f">Inkoopordernummer</label><input value={v.purchaseOrderNumber} disabled={ro} onChange={z('purchaseOrderNumber')} /></div>
        <div><label className="f">Setupkosten (EUR)</label><input type="number" value={v.setupFee ?? ''} disabled={ro} onChange={z('setupFee')} /></div>
        <div><label className="f">Verwachte omzet (EUR)</label><input type="number" value={v.estimatedRevenue ?? ''} disabled={ro} onChange={z('estimatedRevenue')} /></div>
        <div><label className="f">Verwachte uren</label><input type="number" value={v.estimatedHours ?? ''} disabled={ro} onChange={z('estimatedHours')} /></div>
        <div style={{ gridColumn: '1 / -1' }}><label className="f">Omschrijving</label><textarea rows={3} value={v.description} disabled={ro} onChange={z('description')} style={{ width: '100%' }} /></div>
      </div>
      {!ro && <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={!!v.default} onChange={(e) => setV({ ...v, default: e.target.checked })} /><span><b>Standaardcontract van de servicedesk</b>: nieuwe tickets en tijd komen hierop (bij een ander contract van deze klant gaat het vinkje eraf)</span></label>}
      <label className="f" style={{ marginTop: 12 }}>Diensten en pakketten</label>
      {!d.services.length ? <div className="hint">Geen diensten op dit contract.</div> : (
        <table style={{ width: '100%' }}><thead><tr><th>Dienst / pakket</th><th>Prijs per eenheid</th><th>Aantal nu</th>{!ro && <th />}</tr></thead>
          <tbody>{d.services.map((s) => (
            <tr key={`${s.kind}${s.id}`}><td><b>{s.name}</b>{s.kind === 'bundle' && <Chip k="mu">pakket</Chip>}{s.text && <div className="hint" style={{ margin: 0 }}>{s.text}</div>}</td>
              <td>{s.price != null ? `€ ${Number(s.price).toFixed(2)}` : ''}</td><td>{s.units ?? '?'}</td>
              {!ro && <td><div className="btns" style={{ margin: 0 }}><Btn s icon={Plus} onClick={() => aantal(s, 1)} title="+1" /><Btn s icon={Minus} onClick={() => aantal(s, -1)} title="-1" /></div></td>}</tr>))}</tbody></table>)}
      {!ro && <DienstToevoegen contractId={id} klaar={laad} />}
      <div className="foot"><button className="btn" onClick={() => close(true)}>Sluiten</button>{!ro && <button className="btn" onClick={() => { close(true); setTimeout(() => contractKopie(id), 60); }}><Copy size={14} /> Kopie / verlengen</button>}{!ro && <button className="btn p" onClick={bewaar}><Save size={14} /> Opslaan</button>}</div>
    </>);
}

// Diensten (bijv. licenties, EasyDMARC, Kaseya) en pakketten (Service Bundles: Basis, Extra Veilig, ...) op dit contract zetten
function DienstToevoegen({ contractId, klaar }) {
  const [open, setOpen] = useState(false);
  const [cat, setCat] = useState(null);
  const [q, setQ] = useState('');
  const [soort, setSoort] = useState('');
  const [mand, setMand] = useState([]);   // [{kind, itemId, name, qty, price}]
  const [onderdelen, setOnderdelen] = useState(false);
  useEffect(() => { if (open && !cat) api('bd.contract.catalogus', {}, { quiet: true }).then(setCat).catch((e) => setCat({ items: [], error: e.message })); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!open) return <div className="btns" style={{ marginTop: 10 }}><Btn s v="p" icon={Plus} onClick={() => setOpen(true)}>Dienst of pakket toevoegen</Btn></div>;
  const ql = q.trim().toLowerCase();
  const lijst = (cat?.items || []).filter((x) => (!soort || x.kind === soort) && (onderdelen || !x.part) && (!ql || x.name.toLowerCase().includes(ql))).slice(0, 80);
  const inMand = (x) => mand.some((m) => m.kind === x.kind && m.itemId === x.id);
  const zet = (x) => setMand((m) => (inMand(x) ? m.filter((y) => !(y.kind === x.kind && y.itemId === x.id)) : [...m, { kind: x.kind, itemId: x.id, name: x.name, qty: 1, price: x.price ?? '' }]));
  const wijzig = (i, k, v) => setMand((m) => m.map((y, j) => (j === i ? { ...y, [k]: v } : y)));
  const totaal = mand.reduce((n, m) => n + (Number(m.qty) || 0) * (Number(m.price) || 0), 0);
  const opslaan = async () => {
    const r = await act('bd.contract.toevoegen', { contractId, items: mand.map((m) => ({ ...m, qty: +m.qty, price: m.price === '' ? null : +m.price })) }, { msg: 'Op het contract zetten in Autotask...' });
    if (!r) return;
    const fout = r.results.filter((x) => !x.ok);
    toast(fout.length ? `${r.ok} gelukt; niet: ${fout.map((x) => `${x.name} (${x.error})`).join('; ')}` : `${r.ok} dienst(en)/pakket(ten) op het contract gezet.`, fout.length ? 'e' : 'g');
    setMand(fout.map((x) => mand.find((m) => m.name === x.name)).filter(Boolean));
    klaar();
  };
  return (
    <div className="card" style={{ marginTop: 12, padding: 12 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}><b style={{ flex: 1 }}>Dienst of pakket toevoegen</b><Btn s icon={X} onClick={() => { setOpen(false); setMand([]); }}>Sluiten</Btn></div>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center', flexWrap: 'nowrap' }}>
        <div className="ts-zoek" style={{ margin: 0, flex: 1 }}><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek dienst of pakket, bijv. Business Premium, Extra Veilig, EasyDMARC..." /></div>
        <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}><option value="">Diensten en pakketten</option><option value="bundle">Alleen pakketten (Service Bundles)</option><option value="service">Alleen diensten (Services)</option></select>
        <label className="chk" style={{ margin: 0, whiteSpace: 'nowrap' }}><input type="checkbox" checked={onderdelen} onChange={(e) => setOnderdelen(e.target.checked)} /><span>ook pakketonderdelen</span></label>
      </div>
      {!cat ? <Loading text="Diensten en pakketten ophalen..." /> : cat.error ? <Msg kind="warn">{cat.error}</Msg> : (
        <div className="list" style={{ maxHeight: 220 }}>{lijst.map((x) => (
          <div key={`${x.kind}${x.id}`} className={`li${inMand(x) ? ' on' : ''}`} onClick={() => zet(x)}>
            <input type="checkbox" readOnly checked={inMand(x)} style={{ flex: 'none' }} />
            <span className="m"><b>{x.name}</b><small>{x.kind === 'bundle' ? 'Pakket (Service Bundle)' : 'Dienst'}{x.price != null ? ` · € ${Number(x.price).toFixed(2).replace('.', ',')} per eenheid` : ''}</small></span>
            {x.kind === 'bundle' && <Chip k="b">pakket</Chip>}</div>))}
          {!lijst.length && <div className="li empty">Niets gevonden.</div>}</div>)}
      {mand.length > 0 && <>
        <table style={{ width: '100%', marginTop: 8 }}><thead><tr><th>Op het contract</th><th style={{ width: 90 }}>Aantal</th><th style={{ width: 130 }}>Prijs per eenheid</th><th style={{ width: 110, textAlign: 'right' }}>Per periode</th><th /></tr></thead>
          <tbody>{mand.map((m, i) => (
            <tr key={`${m.kind}${m.itemId}`}><td><b>{m.name}</b>{m.kind === 'bundle' && <Chip k="b">pakket</Chip>}</td>
              <td><input type="number" min={1} value={m.qty} onChange={(e) => wijzig(i, 'qty', e.target.value)} style={{ width: 70 }} /></td>
              <td><input type="number" step="0.01" value={m.price} onChange={(e) => wijzig(i, 'price', e.target.value)} style={{ width: 110 }} /></td>
              <td style={{ textAlign: 'right' }}>€ {((Number(m.qty) || 0) * (Number(m.price) || 0)).toFixed(2).replace('.', ',')}</td>
              <td><Btn s icon={X} onClick={() => setMand((x) => x.filter((_, j) => j !== i))} title="Weghalen" /></td></tr>))}</tbody></table>
        <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}><span className="hint" style={{ margin: 0, flex: 1 }}>Staat het er al op, dan komt het aantal erbij (vanaf vandaag). Totaal € {totaal.toFixed(2).replace('.', ',')} per periode.</span>
          <Btn s v="p" icon={Plus} disabled={mand.some((m) => !(+m.qty >= 1))} onClick={opslaan}>Op het contract zetten ({mand.length})</Btn></div>
      </>}
    </div>);
}

const STATUS_KEUZE = [['open', 'Open'], ['klaar', 'Afgerond / gesloten'], ['alle', 'Alle']];
const TIJD_KEUZE = [['', 'Alle tijd'], ['geen', 'Zonder geboekte tijd'], ['nietmij', 'Zonder mijn tijd'], ['mij', 'Met mijn tijd'], ['wel', 'Met geboekte tijd']];
const PERIODE = { 90: 'laatste 3 maanden', 365: 'laatste jaar', 1095: 'laatste 3 jaar', 0: 'alles' };
const PER_PAGINA = 100;

function Tickets({ d }) {
  const cid = d.company.id;
  const [status, setStatus] = useState('open');
  const [dagen, setDagen] = useState(90);
  const [q, setQ] = useState('');
  const [zoekServer, setZoekServer] = useState('');
  const [r, setR] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [tijd, setTijd] = useState('');
  const [wie, setWie] = useState('');
  const [soort, setSoort] = useState('');
  const [prio, setPrio] = useState('');
  const [toon, setToon] = useState(PER_PAGINA);
  const so = useSort('created', -1);
  const tm = useRef(null);
  useEffect(() => {
    let weg = false;
    setBezig(true);
    api('bd.tickets', { id: cid, status, dagen, q: zoekServer }, { quiet: true })
      .then((x) => { if (!weg) { setR(x); setToon(PER_PAGINA); } }).catch((e) => !weg && setR({ error: e.message, tickets: [] })).finally(() => !weg && setBezig(false));
    return () => { weg = true; };
  }, [cid, status, dagen, zoekServer]);
  const zoek = (v) => { setQ(v); clearTimeout(tm.current); tm.current = setTimeout(() => setZoekServer(v.trim().length >= 3 ? v.trim() : ''), 450); };
  const alle = r?.tickets || [];
  const ql = q.trim().toLowerCase();
  const lijst = so.sorteer(alle.filter((t) => (!ql || `${t.number} ${t.title} ${t.contact} ${t.assigned}`.toLowerCase().includes(ql))
    && (!tijd || (tijd === 'geen' ? !t.hours : tijd === 'nietmij' ? !t.mine : tijd === 'mij' ? t.mine > 0 : t.hours > 0))
    && (!wie || (wie === '-' ? !t.assigned : t.assigned === wie)) && (!soort || t.type === soort) && (!prio || t.priority === prio)),
  (t, k) => (k === 'geenTijd' ? (t.hours ? 1 : 0) : k === 'activiteit' ? (t.last || t.created) : t[k]));
  const mensen = [...new Set(alle.map((t) => t.assigned).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'nl'));
  const soorten = [...new Set(alle.map((t) => t.type).filter(Boolean))].sort();
  const prios = [...new Set(alle.map((t) => t.priority).filter(Boolean))];
  const som = (k) => lijst.reduce((n, t) => n + (t[k] || 0), 0);
  const zonder = lijst.filter((t) => !t.hours).length;
  const export_ = () => csv(`tickets-${d.company.companyName.replace(/[^\w-]+/g, '-')}.csv`, [['Ticket', 'Onderwerp', 'Status', 'Soort', 'Prioriteit', 'Aangemaakt', 'Afgerond', 'Laatste activiteit', 'Behandelaar', 'Contactpersoon', 'Uren totaal', 'Mijn uren', 'Wie boekte'],
    ...lijst.map((t) => [t.number, t.title, t.status, t.type, t.priority, opDatum(t.created, true), opDatum(t.completed, true), opDatum(t.last, true), t.assigned, t.contact, String(t.hours || 0).replace('.', ','), String(t.mine || 0).replace('.', ','), (t.workers || []).join(', ')])]);
  return (
    <Card title={`Tickets van ${d.company.companyName}`} icon={Ticket}
      right={<div className="btns" style={{ margin: 0 }}><Btn s icon={Download} onClick={export_} disabled={!lijst.length}>CSV</Btn></div>}>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <div className="tv-filter" style={{ margin: 0 }}>{STATUS_KEUZE.map(([k, l]) => <button key={k} className={status === k ? 'on' : ''} onClick={() => { setStatus(k); setDagen(90); }}>{l}{k === 'open' ? ` (${d.tickets.length})` : ''}</button>)}</div>
        <div className="ts-zoek" style={{ margin: 0, flex: 1, minWidth: 220 }}><Search size={14} /><input value={q} onChange={(e) => zoek(e.target.value)} placeholder="Zoek op ticketnummer of onderwerp (vanaf 3 tekens in alle tickets)..." /></div>
      </div>
      <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
        <select value={tijd} onChange={(e) => setTijd(e.target.value)} style={{ width: 'auto' }}>{TIJD_KEUZE.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select value={wie} onChange={(e) => setWie(e.target.value)} style={{ width: 'auto' }}><option value="">Alle behandelaars</option><option value="-">Zonder behandelaar</option>{mensen.map((m) => <option key={m}>{m}</option>)}</select>
        {soorten.length > 1 && <select value={soort} onChange={(e) => setSoort(e.target.value)} style={{ width: 'auto' }}><option value="">Alle soorten</option>{soorten.map((x) => <option key={x}>{x}</option>)}</select>}
        {prios.length > 1 && <select value={prio} onChange={(e) => setPrio(e.target.value)} style={{ width: 'auto' }}><option value="">Alle prioriteiten</option>{prios.map((x) => <option key={x}>{x}</option>)}</select>}
        <SorteerSelect s={so.s} setS={so.setS} opties={[['created', -1, 'nieuwste eerst'], ['created', 1, 'oudste eerst'], ['activiteit', -1, 'laatste activiteit'], ['completed', -1, 'laatst afgerond'],
          ['hours', -1, 'meeste uren'], ['hours', 1, 'minste uren'], ['geenTijd', 1, 'zonder tijd eerst'], ['mine', -1, 'mijn uren (meeste)'], ['number', -1, 'ticketnummer'], ['title', 1, 'onderwerp A-Z'],
          ['status', 1, 'status'], ['assigned', 1, 'behandelaar'], ['contact', 1, 'contactpersoon'], ['priority', 1, 'prioriteit'], ['type', 1, 'soort']]} />
        {(tijd || wie || soort || prio) && <Btn s icon={X} onClick={() => { setTijd(''); setWie(''); setSoort(''); setPrio(''); }}>Filters wissen</Btn>}
      </div>
      {r?.error && <Msg kind="warn">{r.error}</Msg>}
      {!r ? <Loading text="Tickets ophalen..." /> : <>
        <div className="bd-tk-som">
          <span><b>{lijst.length}</b> ticket(s){status !== 'open' && !zoekServer ? ` · ${PERIODE[dagen] ?? `${dagen} dagen`}` : ''}{bezig ? ' · bijwerken...' : ''}</span>
          <span><Clock size={13} /> <b>{uren(som('hours')) || '0 u'}</b> geboekt</span>
          {r.me && <span><UserCheck size={13} /> <b>{uren(som('mine')) || '0 u'}</b> door jou</span>}
          {zonder > 0 && <button type="button" className="chipknop" onClick={() => setTijd(tijd === 'geen' ? '' : 'geen')} title="Alleen tickets zonder geboekte tijd tonen"><Chip k="o">{zonder} zonder tijd</Chip></button>}
          {r.vol && <Chip k="o">maximaal 500 per keer: zoek of filter om de rest te zien</Chip>}
        </div>
        <div className="bd-tk-tabel">
          <table className="vastkop" style={{ width: '100%' }}>
            <thead><tr>{so.th('number', 'Ticket', -1)}{so.th('title', 'Onderwerp')}{so.th('status', 'Status')}{so.th('created', 'Aangemaakt', -1)}{so.th('completed', 'Afgerond', -1)}
              {so.th('assigned', 'Behandelaar')}{so.th('contact', 'Contact')}{so.th('hours', 'Uren', -1, { textAlign: 'right' })}{r.me && so.th('mine', 'Mijn uren', -1, { textAlign: 'right' })}</tr></thead>
            <tbody>{lijst.slice(0, toon).map((t) => (
              <tr key={t.id} {...naast('ticket', t.id)} onClick={() => openTicket(t.id)} style={{ cursor: 'pointer' }} className={!t.hours ? 'bd-tk-leeg' : ''}>
                <td><small>{t.number}</small></td>
                <td><b className="bd-tk-titel">{t.title}</b>{t.type && <small className="hint" style={{ margin: 0, display: 'block' }}>{[t.type, t.priority].filter(Boolean).join(' · ')}</small>}</td>
                <td><Chip k={t.done ? 'g' : /new|nieuw/i.test(t.status) ? 'o' : ''}>{t.status || '?'}</Chip></td>
                <td><small>{opDatum(t.created)}</small></td><td><small>{opDatum(t.completed)}</small></td>
                <td><small>{t.assigned || <i className="hint" style={{ margin: 0 }}>niemand</i>}</small></td><td><small>{t.contact}</small></td>
                <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }} title={(t.workers || []).length ? `Geboekt door: ${t.workers.join(', ')}` : 'Nog geen tijd geboekt'}>{t.hours ? <b>{uren(t.hours)}</b> : <Chip k="o">geen tijd</Chip>}</td>
                {r.me && <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>{t.mine ? <b style={{ color: 'var(--hd)' }}>{uren(t.mine)}</b> : <span className="hint" style={{ margin: 0 }}>-</span>}</td>}
              </tr>))}</tbody>
          </table>
          {!lijst.length && !bezig && <div className="hint" style={{ padding: 10 }}>{alle.length ? <>Geen tickets met deze filters. <button type="button" className="linkknop" onClick={() => { setQ(''); setTijd(''); setWie(''); setSoort(''); setPrio(''); }}>Filters wissen</button></> : status === 'open' ? 'Geen open tickets.' : `Geen tickets in de ${PERIODE[dagen] || 'gekozen periode'}.`}</div>}
        </div>
        <div className="btns" style={{ marginTop: 8, alignItems: 'center' }}>
          {lijst.length > toon && <Btn s onClick={() => setToon((n) => n + PER_PAGINA)}>Volgende {Math.min(PER_PAGINA, lijst.length - toon)} tonen ({toon} van {lijst.length})</Btn>}
          {r.volgende != null && !zoekServer && <Btn s icon={RefreshCw} disabled={bezig} onClick={() => setDagen(r.volgende)}>Oudere tickets laden ({PERIODE[r.volgende]})</Btn>}
          <span className="hint" style={{ margin: 0 }}>Middenklik of Ctrl+klik op een ticket = openen in een nieuw venster.</span>
        </div>
      </>}
    </Card>);
}
