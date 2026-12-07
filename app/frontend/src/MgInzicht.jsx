// Management (directie): Financieel, Medewerkers en Klanten (v2.117). Eén periode (van-tot of snelkeuze) voor alle drie,
// sorteer- en filterbare tabellen (CSV en PDF van wat je ziet), detailvensters, klikbare aandachtspunten en nette PDF-rapporten.
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, ArrowDown, ArrowUp, BarChart3, Building2, CalendarRange, ChevronDown, ChevronRight, CheckCircle2, Coins, Download, ExternalLink,
  FileText, Gauge, Handshake, Info, PiggyBank, RefreshCw, Search, Settings2, TrendingUp, Trophy, Users, Wallet } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { openBedrijf } from './store.jsx';
import { Btn, Loading, csv } from './ui.jsx';
import { Donut, Kolommen, Staven, nl } from './Grafiek.jsx';
import { FinTabs, Verdienen, useFinTab } from './MgVerdienen.jsx';

export const eur = (v, d = 0) => (v == null ? '-' : `${v < 0 ? '-' : ''}€ ${nl(Math.abs(v), d)}`);
export const pc = (v) => (v == null ? '-' : `${nl(v, v % 1 ? 1 : 0)}%`);
export const uur = (v) => (v == null ? '-' : nl(v, v % 1 ? 1 : 0));
const duur = (h) => (h == null ? '-' : h < 1 ? `${Math.max(1, Math.round(h * 60))} min` : h < 24 ? `${nl(h, h < 10 && h % 1 ? 1 : 0)} uur` : `${nl(h / 24, 1)} dagen`);
const groei = (nu, toen) => (toen ? Math.round(((nu - toen) * 1000) / Math.abs(toen)) / 10 : null);
const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const zet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch { /* geen opslag */ } };
export const datumNl = (s) => (s ? s.split('-').reverse().join('-') : '');

// ================================================================ periode
const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const PRESETS = [
  ['maand', 'Deze maand'], ['vmaand', 'Vorige maand'], ['kwartaal', 'Dit kwartaal'], ['vkwartaal', 'Vorig kwartaal'], ['jaar', 'Dit jaar'],
  ['vjaar', 'Vorig jaar'], ['30', 'Laatste 30 dagen'], ['90', 'Laatste 90 dagen'], ['365', 'Laatste 12 maanden'], ['eigen', 'Eigen periode (van - tot)']];
export function bereik(p) {
  const n = new Date(); const j = n.getFullYear(); const m = n.getMonth();
  const q = Math.floor(m / 3) * 3;
  switch (p.preset) {
    case 'maand': return [ymd(new Date(j, m, 1)), ymd(n)];
    case 'vmaand': return [ymd(new Date(j, m - 1, 1)), ymd(new Date(j, m, 0))];
    case 'kwartaal': return [ymd(new Date(j, q, 1)), ymd(n)];
    case 'vkwartaal': return [ymd(new Date(j, q - 3, 1)), ymd(new Date(j, q, 0))];
    case 'jaar': return [ymd(new Date(j, 0, 1)), ymd(n)];
    case 'vjaar': return [ymd(new Date(j - 1, 0, 1)), ymd(new Date(j - 1, 11, 31))];
    case 'eigen': return [p.from || ymd(new Date(j, m, 1)), p.to || ymd(n)];
    default: { const d = new Date(n); d.setDate(d.getDate() - (+p.preset || 30) + 1); return [ymd(d), ymd(n)]; }
  }
}
export function usePeriode() {
  const [p, setP] = useState(() => { try { return JSON.parse(lees('mg.periode', '')) || { preset: 'kwartaal' }; } catch { return { preset: 'kwartaal' }; } });
  const kies = (x) => { setP(x); zet('mg.periode', JSON.stringify(x)); };
  return [p, kies];
}
export function PeriodeKiezer({ p, setP }) {
  const [van, tot] = bereik(p);
  return (
    <div className="mgi-periode">
      <CalendarRange size={16} />
      <select value={p.preset} onChange={(e) => setP(e.target.value === 'eigen' ? { preset: 'eigen', from: van, to: tot } : { preset: e.target.value })}>
        {PRESETS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <input type="date" value={van} max={tot} onChange={(e) => e.target.value && setP({ preset: 'eigen', from: e.target.value, to: tot })} title="Van" />
      <span>t/m</span>
      <input type="date" value={tot} min={van} onChange={(e) => e.target.value && setP({ preset: 'eigen', from: van, to: e.target.value })} title="Tot en met" />
    </div>);
}

// ================================================================ gegevens
export function useCijfers(p) {
  const [s, setS] = useState(null);
  const tm = useRef(null);
  const [van, tot] = bereik(p);
  const laad = async (fresh) => {
    clearTimeout(tm.current);
    try {
      const x = await api('mg.cijfers', { from: van, to: tot, fresh: !!fresh }, { quiet: true });
      setS((o) => (x.data || !o ? x : { ...o, busy: x.busy, error: x.error }));
      if (x.busy) tm.current = setTimeout(() => laad(false), 1500);
    } catch (e) { toast(e.message, 'e'); setS((o) => ({ ...(o || {}), busy: false, error: e.message })); }
  };
  useEffect(() => { setS((o) => (o ? { ...o, busy: true } : o)); laad(false); return () => clearTimeout(tm.current); }, [van, tot]); // eslint-disable-line react-hooks/exhaustive-deps
  const klopt = s?.data && s.data.from === van && s.data.to === tot;
  return { s, d: klopt ? s.data : s?.data || null, oud: s?.data && !klopt, laad, van, tot };
}

// ================================================================ bouwstenen
export function Kaart({ icon: I, titel, uitleg, extra, children, kleur, style }) {
  return (
    <div className={`mg-kaart mgi-kaart ${kleur ? `mgi-${kleur}` : ''}`} style={style}>
      {titel && <h3><span>{I && <I size={17} />}{titel}</span>{extra}</h3>}
      {uitleg && <p className="mg-uitleg">{uitleg}</p>}
      {!uitleg && titel && <div style={{ height: 10 }} />}
      {children}
    </div>);
}
export const Kpi = ({ l, n, s, delta, kleur, onClick }) => (
  <div className={`mg-kpi ${onClick ? 'klik' : ''}`} onClick={onClick} role={onClick ? 'button' : undefined}>
    <div className="l">{l}</div><div className="n" style={kleur ? { color: kleur } : undefined}>{n}</div>
    <div className="s"><span>{s}{delta != null && <> <em className={delta >= 0 ? 'op' : 'af'}>{delta >= 0 ? '+' : ''}{nl(delta, 0)}%</em></>}</span></div>
  </div>);
export const Tegel = ({ l, n, s, k = 'hd', icon: I }) => (
  <div className={`mgi-tegel mgi-t-${k}`}>{I && <I size={18} />}<div><div className="l">{l}</div><div className="n">{n}</div>{s && <div className="s">{s}</div>}</div></div>);

/** Sorteerbare en filterbare tabel. kolommen: [{k, l, v(r) (sorteren/export), f(r) (tonen), r (rechts), som (totaalregel: 'eur'|'uur'|'n')}] */
export function DataTabel({ kolommen, rijen, zoek = [], filters = [], sort, onRij, titel = 'Tabel', sub = '', max = 40, leeg = 'Niets gevonden.', weergaven }) {
  const [q, setQ] = useState('');
  const [fv, setFv] = useState({});
  const [sk, setSk] = useState(sort?.[0] || kolommen[0].k);
  const [sd, setSd] = useState(sort?.[1] || 'desc');
  const [alles, setAlles] = useState(false);
  const [wg, setWg] = useState(weergaven ? weergaven[0][0] : '');
  const kols = weergaven ? kolommen.filter((c) => !c.w || c.w.includes(wg)) : kolommen;
  const waarde = (c, r) => (c.v ? c.v(r) : r[c.k]);
  const zicht = useMemo(() => {
    const qq = q.trim().toLowerCase();
    let x = rijen.filter((r) => !qq || zoek.some((z) => String(r[z] ?? '').toLowerCase().includes(qq)));
    filters.forEach((f) => { if (fv[f.k] != null && fv[f.k] !== '') x = x.filter((r) => f.fn(r, fv[f.k])); });
    const c = kolommen.find((y) => y.k === sk);
    if (c) {
      x = [...x].sort((a, b) => {
        const va = waarde(c, a); const vb = waarde(c, b);
        if (va == null || va === '') return 1;
        if (vb == null || vb === '') return -1;
        const u = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb), 'nl');
        return sd === 'asc' ? u : -u;
      });
    }
    return x;
  }, [rijen, q, fv, sk, sd]); // eslint-disable-line react-hooks/exhaustive-deps
  const tekst = (c, r) => { const v = c.f ? c.f(r) : waarde(c, r); return typeof v === 'string' || typeof v === 'number' ? String(v) : String(waarde(c, r) ?? ''); };
  const somFmt = { eur, uur, n: (v) => nl(v), pc };
  const totaal = kols.some((c) => c.som) ? kols.map((c, i) => (i === 0 ? `Totaal (${zicht.length})` : c.som ? somFmt[c.som](zicht.reduce((s, r) => s + (Number(waarde(c, r)) || 0), 0)) : '')) : null;
  const kies = (k) => { if (k === sk) setSd(sd === 'asc' ? 'desc' : 'asc'); else { setSk(k); setSd(typeof waarde(kolommen.find((c) => c.k === k), rijen[0] || {}) === 'number' ? 'desc' : 'asc'); } };
  const exportCsv = () => csv(`${titel.replace(/\s+/g, '-').toLowerCase()}-${new Date().toISOString().slice(0, 10)}.csv`, [kols.map((c) => c.l), ...zicht.map((r) => kols.map((c) => { const v = waarde(c, r); return typeof v === 'number' ? String(v).replace('.', ',') : tekst(c, r); }))]);
  const pdf = () => {
    const c = kolommen.find((y) => y.k === sk);
    const num = c && typeof waarde(c, zicht[0] || {}) === 'number';
    act('mg.deel.pdf', { title: titel, subtitle: `Justdata · ${sub}${q ? ` · zoekterm '${q}'` : ''} · gesorteerd op ${c?.l || ''}`,
      bars: num ? zicht.slice(0, 15).map((r) => [tekst(kols[0], r), Number(waarde(c, r)) || 0]) : [],
      columns: kols.map((y) => [y.l, y.r ? 'R' : 'L']), rows: [...zicht.map((r) => kols.map((y) => tekst(y, r))), ...(totaal ? [totaal] : [])] }, { msg: 'PDF maken...' });
  };
  const toon = alles ? zicht : zicht.slice(0, max);
  return (
    <div className="mgi-tabel">
      <div className="mgi-balk">
        <label className="mgi-zoek"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoeken..." /></label>
        {weergaven && <select value={wg} onChange={(e) => setWg(e.target.value)} title="Welke kolommen">{weergaven.map(([k, l]) => <option key={k} value={k}>Kolommen: {l}</option>)}</select>}
        {filters.map((f) => (
          <select key={f.k} value={fv[f.k] ?? ''} onChange={(e) => setFv({ ...fv, [f.k]: e.target.value })} className={fv[f.k] ? 'aan' : ''}>
            <option value="">{f.l}: alle</option>{f.opties.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>))}
        <span className="mgi-telling">{zicht.length === rijen.length ? `${rijen.length}` : `${zicht.length} van ${rijen.length}`}</span>
        <Btn s icon={Download} onClick={exportCsv} title="Wat je ziet als CSV (Excel)">CSV</Btn>
        <Btn s icon={FileText} onClick={pdf} title="Wat je ziet als PDF (zelfde sortering en filters)">PDF</Btn>
      </div>
      <div className="mgi-scroll">
        <table>
          <thead><tr>{kols.map((c) => (
            <th key={c.k} className={`${c.r ? 'r' : ''} ${sk === c.k ? 'aan' : ''}`} onClick={() => kies(c.k)} title={c.t || `Sorteren op ${c.l}`}>
              {c.l}{sk === c.k && (sd === 'asc' ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}</th>))}</tr></thead>
          <tbody>
            {toon.map((r, i) => <tr key={r.id ?? i} className={onRij ? 'klik' : ''} onClick={onRij ? () => onRij(r) : undefined}>
              {kols.map((c) => <td key={c.k} className={c.r ? 'r' : ''}>{c.f ? c.f(r) : (waarde(c, r) ?? '-')}</td>)}</tr>)}
            {!zicht.length && <tr><td colSpan={kols.length} className="hint">{leeg}</td></tr>}
          </tbody>
          {totaal && zicht.length > 1 && <tfoot><tr>{totaal.map((t, i) => <td key={i} className={kols[i].r ? 'r' : ''}>{t}</td>)}</tr></tfoot>}
        </table>
      </div>
      {zicht.length > max && <button type="button" className="linkknop" style={{ marginTop: 8 }} onClick={() => setAlles(!alles)}>{alles ? 'Minder tonen' : `Alle ${zicht.length} tonen`}</button>}
    </div>);
}

/** Aandachtspunten: klik = uitklappen met de betrokken klanten/medewerkers/domeinen; item of knop = naar het juiste onderdeel. */
export function Punten({ punten, onItem, onGo, leeg = 'Geen aandachtspunten.' }) {
  const [open, setOpen] = useState(null);
  if (!punten?.length) return <div className="mgi-goed"><CheckCircle2 size={18} />{leeg}</div>;
  return (
    <div className="mgi-punten">{punten.map((p, i) => {
      const uit = open === i;
      return (
        <div key={i} className={`mgi-punt mgi-${p.level} ${uit ? 'open' : ''}`}>
          <button type="button" className="mgi-pkop" onClick={() => setOpen(uit ? null : i)}>
            {p.items?.length ? (uit ? <ChevronDown size={16} /> : <ChevronRight size={16} />) : <Info size={16} />}
            <b>{p.area}</b><span>{p.text}</span>
            {!!p.items?.length && <em>{p.items.length}</em>}
          </button>
          {uit && (
            <div className="mgi-pitems">
              {p.items?.map((x, j) => (
                <button type="button" key={j} className={onItem && (x.customer != null || x.employee != null) ? 'klik' : ''} onClick={() => onItem && onItem(x, p)}>
                  <b>{x.label}</b><span>{x.sub}</span>{onItem && (x.customer != null || x.employee != null) && <ChevronRight size={14} />}</button>))}
              {(p.go || p.tab) && onGo && <div className="btns" style={{ margin: '8px 0 0' }}><Btn s v="p" icon={ExternalLink} onClick={() => onGo(p)}>{GA_NAAR[p.go || p.tab] || 'Openen'}</Btn></div>}
            </div>)}
        </div>);
    })}</div>);
}
const GA_NAAR = { backup: 'Naar Back-up', dmarc: 'Naar E-mailbeveiliging', servicedesk: 'Naar Servicedesk', technisch: 'Naar Microsoft 365 beheer',
  klanten: 'Naar Klanten', medewerkers: 'Naar Medewerkers', financieel: 'Naar Financieel', instellingen: 'Kostprijzen instellen' };

// ================================================================ hero met periode en export
export function Hero({ titel, sub, tabs, p, setP, c, deel, kpis, extra }) {
  const pdf = (part) => act('mg.cijfers.pdf', { from: c.van, to: c.tot, part }, { msg: part === 'alles' ? 'Managementrapport opstellen...' : 'Rapport opstellen...' });
  return (
    <div className="mg-hero">
      <div className="mg-top">
        <div><h2>{titel}</h2><div className="mg-sub">{c.s?.busy ? 'Cijfers ophalen uit Autotask...' : c.d ? `${sub} · ${datumNl(c.d.from)} t/m ${datumNl(c.d.to)} · vergeleken met ${datumNl(c.d.prevFrom)} t/m ${datumNl(c.d.prevTo)}` : sub}</div></div>
        <div className="mg-acties">
          <PeriodeKiezer p={p} setP={setP} />
          {extra}
          <Btn icon={Settings2} onClick={() => instellingenVenster(c)} title="Kostprijs per uur, contracturen en norm">Kostprijzen</Btn>
          <Btn icon={FileText} onClick={() => pdf(deel)} disabled={!c.d}>Rapport {deel}</Btn>
          <Btn v="p" icon={FileText} onClick={() => pdf('alles')} disabled={!c.d} title="Financieel, medewerkers, klanten en operationeel in één rapport">Totaalrapport</Btn>
          <Btn icon={RefreshCw} onClick={() => c.laad(true)} disabled={c.s?.busy}>{c.s?.busy ? 'Bezig...' : 'Vernieuwen'}</Btn>
        </div>
      </div>
      {tabs}
      {kpis && <div className="mg-kpis">{kpis}</div>}
    </div>);
}

export function Wacht({ c }) {
  if (c.s?.configured === false) return <Kaart><div className="hint">Autotask is niet gekoppeld.</div></Kaart>;
  if (c.s?.error && !c.d) return <Kaart><div className="hint" style={{ color: 'var(--rd)' }}>{c.s.error}</div></Kaart>;
  return <Loading text="Cijfers ophalen uit Autotask (tijdregels, tickets, contracten, producten, kansen)..." />;
}

// ================================================================ instellingen (kostprijzen)
async function instellingenVenster(c) {
  const st = await api('mg.instellingen', {}, { quiet: true }).catch(() => null);
  if (!st) return;
  const mw = c.d?.employees || [];
  const r = await openModal((close) => <InstVenster st={st} mw={mw} close={close} />, { wide: true });
  if (r) c.laad(true);
}
function InstVenster({ st, mw, close }) {
  const [k, setK] = useState(st.kostUur ?? '');
  const [doel, setDoel] = useState(st.doelFact ?? 70);
  const [per, setPer] = useState(st.kostPer || {});
  const [norm, setNorm] = useState(st.normPer || {});
  const opslaan = async () => { if (await act('mg.instellingen.set', { kostUur: k, doelFact: doel, kostPer: per, normPer: norm }, { msg: 'Opslaan...' })) close(true); };
  return (
    <div style={{ minWidth: 560 }}>
      <h3 style={{ marginTop: 0, display: 'flex', gap: 8, alignItems: 'center' }}><Settings2 size={18} />Kostprijzen en normen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Nodig voor marge, resultaat en toegevoegde waarde. Kostprijs per uur = loon, werkgeverslasten en overhead per beschikbaar uur (excl. btw). Alleen zichtbaar voor de directie.</div>
      <div className="row" style={{ gap: 12, alignItems: 'flex-end' }}>
        <div><label className="f">Kostprijs per uur (algemeen)</label><input value={k} onChange={(e) => setK(e.target.value)} placeholder="bijv. 48" style={{ width: 140 }} /></div>
        <div><label className="f">Norm klantgebonden uren</label><input value={doel} onChange={(e) => setDoel(e.target.value)} style={{ width: 90 }} /> %</div>
      </div>
      {!!mw.length && <>
        <label className="f" style={{ marginTop: 14 }}>Per medewerker (leeg = algemeen / contracturen uit de timesheet)</label>
        <table style={{ width: '100%' }}><thead><tr><th>Medewerker</th><th>Kostprijs per uur</th><th>Contracturen per week</th></tr></thead>
          <tbody>{mw.map((m) => <tr key={m.id}><td>{m.name}</td>
            <td><input value={per[m.id] ?? ''} onChange={(e) => setPer({ ...per, [m.id]: e.target.value })} placeholder={k ? String(k) : '-'} style={{ width: 110 }} /></td>
            <td><input value={norm[m.id] ?? ''} onChange={(e) => setNorm({ ...norm, [m.id]: e.target.value })} placeholder={String(m.norm)} style={{ width: 90 }} /></td></tr>)}</tbody></table></>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" onClick={opslaan}>Opslaan</button></div>
    </div>);
}

// ================================================================ detailvensters
export function medewerkerVenster(m, c) {
  openModal((close) => (
    <div style={{ minWidth: 720 }} className="mgi-detail">
      <h3 style={{ marginTop: 0 }}><Users size={18} /> {m.name} <span className="hint" style={{ margin: 0 }}>{m.level !== '-' ? `${m.level} · ` : ''}{nl(m.norm)} uur per week</span></h3>
      <div className="mgi-tegels">
        <Tegel l="Gewerkt" n={`${uur(m.hours)} u`} s={`van ${uur(m.available)} beschikbaar (${pc(m.occupancy)})`} k="hd" />
        <Tegel l="Klantgebonden" n={pc(m.productivity)} s={`${pc(m.billablePct)} facturabel buiten contract`} k="cy" />
        <Tegel l="Geleverde waarde" n={eur(m.value)} s={`${eur(m.valuePerHour, 2)} per gewerkt uur`} k="gr" />
        <Tegel l="Toegevoegde waarde" n={eur(m.added)} s={m.cost ? `kosten ${eur(m.cost)} · rendement ${pc(m.roi)}` : 'kostprijs niet ingesteld'} k={m.added == null || m.added >= 0 ? 'gr' : 'rd'} />
        <Tegel l="Tickets opgelost" n={nl(m.resolved)} s={`doorloop ${duur(m.leadMedian)} · 1e reactie ${duur(m.firstMedian)}`} k="navy" />
        <Tegel l="SLA gehaald" n={pc(m.slaPct)} s={`${m.openNow} open · ${m.overdueNow} te laat`} k={m.overdueNow ? 'or' : 'navy'} />
        <Tegel l="Projecttaken af" n={nl(m.tasksDone)} s={`${uur(m.project)} uur op projecten`} k="pa" />
        <Tegel l="Verkocht" n={eur(m.won)} s={`${m.wonN} kans(en) gewonnen`} k="pa" />
      </div>
      <div className="mg-raster-2" style={{ marginTop: 12 }}>
        <Kaart titel="Uren per week">{m.weeks.length ? <Kolommen labels={m.weeks.map((w) => `wk ${+w.week.slice(-2)}`)} reeksen={[{ naam: 'Uren', kleur: 'hd', waarden: m.weeks.map((w) => w.hours) }]} dec={1} hoogte={180} waarden={m.weeks.length <= 10} /> : <div className="hint">Geen uren.</div>}</Kaart>
        <Kaart titel="Waar gaan de uren heen?">
          <Donut delen={[['Facturabel', m.billable, 'gr'], ['Binnen contract', m.contract, 'cy'], ['Niet facturabel', m.nonBillable, 'or'], ['Intern', m.internal, 'mu2']]} midden={uur(m.hours)} sub="uur" maat={140} />
          <div style={{ height: 10 }} /><b style={{ fontSize: 13, color: 'var(--navy)' }}>Meeste uren bij</b>
          <Staven rijen={m.topCustomers.map((x) => [x.name, x.hours])} eenheid=" u" dec={1} leeg="Geen klanturen." />
        </Kaart>
      </div>
      {m.prevHours != null && <div className="hint">Vorige periode: {uur(m.prevHours)} uur, geleverde waarde {eur(m.prevValue)}.</div>}
      <div className="foot">
        <Btn icon={FileText} onClick={() => act('mg.cijfers.pdf', { from: c.van, to: c.tot, part: 'medewerkers', employees: [m.id] }, { msg: 'Rapport opstellen...' })}>PDF van {m.name.split(' ')[0]}</Btn>
        <button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </div>), { wide: true });
}
export function klantVenster(k, c) {
  openModal((close) => (
    <div style={{ minWidth: 720 }} className="mgi-detail">
      <h3 style={{ marginTop: 0 }}><Building2 size={18} /> {k.name} <span className={`mgi-abc mgi-abc-${k.abc}`}>{k.abc}</span> <span className="hint" style={{ margin: 0 }}>{k.contract}{k.owner ? ` · accountmanager ${k.owner}` : ''}{k.since ? ` · klant sinds ${datumNl(k.since)}` : ''}</span></h3>
      <div className="mgi-tegels">
        <Tegel l="Omzet" n={eur(k.revenue)} s={k.growth != null ? `${k.growth >= 0 ? '+' : ''}${nl(k.growth, 0)}% t.o.v. vorige periode (${eur(k.prevRevenue)})` : `${pc(k.share)} van de totale omzet`} k="hd" />
        <Tegel l="Brutomarge" n={eur(k.gross)} s={`${pc(k.grossPct)} · inkoop ${eur(k.purchase)}`} k="gr" />
        <Tegel l="Dekking" n={eur(k.margin)} s={k.margin != null ? `${pc(k.marginPct)} na uren (${eur(k.laborCost)})` : 'kostprijs niet ingesteld'} k={k.margin == null || k.margin >= 0 ? 'gr' : 'rd'} />
        <Tegel l="Terugkerend" n={eur(k.mrr)} s={`per maand · ${eur(k.arr)} per jaar`} k="cy" />
        <Tegel l="Uren" n={uur(k.hours)} s={`${uur(k.hoursBillable)} facturabel · ${uur(k.hoursContract)} binnen contract`} k="navy" />
        <Tegel l="Omzet per uur" n={eur(k.revPerHour, 2)} s="totale omzet / gewerkte uren" k="navy" />
        <Tegel l="Tickets" n={nl(k.created)} s={`${k.completed} opgelost · ${k.open} open · doorloop ${duur(k.leadMedian)}`} k={k.open > 10 ? 'or' : 'navy'} />
        <Tegel l="Sales" n={eur(k.pipeline)} s={`open (gewogen ${eur(k.pipelineWeighted)}) · gewonnen ${eur(k.won)}`} k="pa" />
      </div>
      <div className="mg-raster-2" style={{ marginTop: 12 }}>
        <Kaart titel="Opbouw omzet">
          <Donut delen={[['Uren', k.revHours, 'hd'], ['Producten', k.revProducts, 'or'], ['Terugkerend', k.revRecurring, 'cy'], ['Vast / blokuren', k.revFixed, 'mg6']]} midden={eur(k.revenue)} sub="omzet" maat={140} />
        </Kaart>
        <Kaart titel="Wie werkt voor deze klant?"><Staven rijen={k.employees.map((x) => [x.name, x.hours])} eenheid=" u" dec={1} leeg="Geen uren in deze periode." /></Kaart>
      </div>
      {k.unbilled > 0 && <div className="hint" style={{ color: 'var(--or)' }}>{eur(k.unbilled)} aan facturabele uren is nog niet geboekt in Autotask.</div>}
      <div className="foot">
        <Btn icon={Building2} onClick={() => { close(); openBedrijf(k.id); }}>Bedrijf openen</Btn>
        <Btn icon={FileText} onClick={() => act('mg.cijfers.pdf', { from: c.van, to: c.tot, part: 'klanten', customers: [k.id] }, { msg: 'Rapport opstellen...' })}>PDF van deze klant</Btn>
        <button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </div>), { wide: true });
}

// ================================================================ Financieel
export function Financieel({ tabs, ga }) {
  const [p, setP] = usePeriode();
  const c = { ...useCijfers(p) };
  c.instellingen = () => instellingenVenster(c);
  const [ft, setFt] = useFinTab();
  const d = c.d; const f = d?.financial; const v = f?.prev || {};
  const kpis = f && <>
    <Kpi l="Omzet" n={eur(f.revenue)} s={`vorige periode ${eur(v.revenue)}`} delta={groei(f.revenue, v.revenue)} />
    <Kpi l="Brutomarge" n={eur(f.gross)} s={`${pc(f.grossPct)} van de omzet`} delta={groei(f.gross, v.gross)} />
    <Kpi l="Resultaat (indicatief)" n={eur(f.result)} s={f.staff ? `na ${eur(f.staff)} personeel` : 'stel de kostprijs in'} kleur={f.result < 0 ? '#ffb3a7' : undefined} onClick={f.staff ? undefined : () => instellingenVenster(c)} />
    <Kpi l="Terugkerend (MRR)" n={eur(f.mrr)} s={`${eur(f.arr)} per jaar · ${f.contractCustomers} klanten`} />
    <Kpi l="Nog niet geboekt" n={eur(f.unbilled)} s="facturabele uren zonder Approve & Post" kleur={f.unbilled ? '#ffd08a' : undefined} />
    <Kpi l="Pipeline (gewogen)" n={eur(f.pipelineWeighted)} s={`${f.pipelineN} open kansen · ${eur(f.pipeline)}`} />
  </>;
  const vgl = f ? [['Omzet', f.revenue, v.revenue, eur], ['Uren (omzet)', f.revHours, v.revHours, eur], ['Producten', f.revProducts, v.revProducts, eur], ['Terugkerend', f.revRecurring, v.revRecurring, eur],
    ['Vaste prijs en blokuren', f.revFixed, v.revFixed, eur], ['Inkoop', f.purchase, v.purchase, eur], ['Brutomarge', f.gross, v.gross, eur], ['Resultaat', f.result, v.result, eur],
    ['Uren geregistreerd', f.hours, v.hours, uur], ['Facturabele uren', f.billableHours, v.billableHours, uur], ['Effectief uurtarief', f.effectiveRate, v.effectiveRate, (x) => eur(x, 2)],
    ['Gewonnen (sales)', f.won, v.won, eur], ['Klanten met omzet', f.customers, v.customers, (x) => nl(x)]].map(([l, a, b, fm]) => ({ id: l, l, a, b, fm, g: a != null && b ? groei(a, b) : null })) : [];
  return (
    <>
      <Hero titel="Financieel" sub="omzet, marge, terugkerende omzet en sales" tabs={tabs} p={p} setP={setP} c={c} deel="financieel" kpis={kpis} />
      {f && <FinTabs tab={ft} setTab={setFt} st={f.streams} />}
      {!f ? <Wacht c={c} /> : ft !== 'overzicht' ? (
        <div style={{ opacity: c.oud || c.s?.busy ? 0.6 : 1, transition: 'opacity .2s' }}><Verdienen tab={ft} st={f.streams} d={d} c={c} /></div>) : (
        <div style={{ opacity: c.oud || c.s?.busy ? 0.6 : 1, transition: 'opacity .2s' }}>
          {d.points.some((x) => ['Financieel', 'Instellingen'].includes(x.area)) && <Kaart icon={AlertTriangle} titel="Wat vraagt aandacht?" kleur="rood">
            <Punten punten={d.points.filter((x) => ['Financieel', 'Instellingen'].includes(x.area))} onItem={(x) => ga('klanten', x)} onGo={(x) => (x.tab === 'instellingen' ? instellingenVenster(c) : ga(x.tab))} /></Kaart>}
          <div className="mgi-tegels mgi-tegels-6">
            <Tegel icon={Wallet} l="Omzet uren" n={eur(f.revHours)} s={`${uur(f.billableHours)} facturabele uren · ${eur(f.effectiveRate, 2)}/uur`} k="hd" />
            <Tegel icon={Coins} l="Producten" n={eur(f.revProducts)} s="verkoop hardware/software" k="or" />
            <Tegel icon={RefreshCw} l="Terugkerend" n={eur(f.revRecurring)} s="contracten naar rato" k="cy" />
            <Tegel icon={Handshake} l="Vast en blokuren" n={eur(f.revFixed)} s="mijlpalen en ingekochte blokken" k="pa" />
            <Tegel icon={PiggyBank} l="Inkoop" n={eur(f.purchase)} s="producten en contractdiensten" k="rd" />
            <Tegel icon={FileText} l="Geboekt in Autotask" n={eur(f.posted)} s={`gefactureerd ${eur(f.invoiced)}`} k="navy" />
          </div>
          <Kaart icon={BarChart3} titel="Omzet per maand" kleur="blauw" uitleg="Per soort; beweeg over de grafiek voor de bedragen. Resultaat = omzet - inkoop - personeelskosten.">
            <Kolommen labels={f.months.map((m) => m.label)} reeksen={[{ naam: 'Uren', kleur: 'hd', waarden: f.months.map((m) => m.revHours) }, { naam: 'Producten', kleur: 'or', waarden: f.months.map((m) => m.revProducts) },
              { naam: 'Terugkerend', kleur: 'cy', waarden: f.months.map((m) => m.revRecurring) }, { naam: 'Vast/blok', kleur: 'mg6', waarden: f.months.map((m) => m.revFixed) }]} eenheid="" hoogte={240} waarden={false} />
            <DataTabel titel="Omzet per maand" sub={`${datumNl(d.from)} t/m ${datumNl(d.to)}`} rijen={f.months.map((m) => ({ ...m, id: m.key }))} sort={['key', 'asc']}
              kolommen={[{ k: 'key', l: 'Maand', f: (m) => m.label }, { k: 'revHours', l: 'Uren', r: 1, f: (m) => eur(m.revHours), som: 'eur' }, { k: 'revProducts', l: 'Producten', r: 1, f: (m) => eur(m.revProducts), som: 'eur' },
                { k: 'revRecurring', l: 'Terugkerend', r: 1, f: (m) => eur(m.revRecurring), som: 'eur' }, { k: 'revFixed', l: 'Vast/blok', r: 1, f: (m) => eur(m.revFixed), som: 'eur' },
                { k: 'revenue', l: 'Omzet', r: 1, f: (m) => <b>{eur(m.revenue)}</b>, som: 'eur' }, { k: 'purchase', l: 'Inkoop', r: 1, f: (m) => eur(m.purchase), som: 'eur' },
                { k: 'staff', l: 'Personeel', r: 1, f: (m) => (f.staff ? eur(m.staff) : '-'), som: f.staff ? 'eur' : undefined },
                { k: 'result', l: 'Resultaat', r: 1, f: (m) => <b style={{ color: m.result < 0 ? 'var(--rd)' : 'var(--gr)' }}>{eur(m.result)}</b>, som: f.staff ? 'eur' : undefined }, { k: 'hours', l: 'Uren gewerkt', r: 1, f: (m) => uur(m.hours), som: 'uur' }]} />
          </Kaart>
          <div className="mg-raster-2">
            <Kaart icon={Gauge} titel="Opbouw van de omzet" kleur="cyaan">
              <Donut delen={[['Uren', f.revHours, 'hd'], ['Producten', f.revProducts, 'or'], ['Terugkerend', f.revRecurring, 'cy'], ['Vast en blokuren', f.revFixed, 'mg6']]} midden={eur(f.revenue)} sub="omzet" />
              <div style={{ height: 12 }} /><b style={{ fontSize: 13, color: 'var(--navy)' }}>Per contractsoort</b>
              <Staven rijen={f.byKind.map((x) => [x.label, x.revenue])} kleur="cy" eenheid="" />
            </Kaart>
            <Kaart icon={Building2} titel="Grootste klanten" kleur="paars" uitleg={`De 5 grootste klanten zijn samen ${pc(f.top5Share)} van de omzet. Klik voor de klant.`}>
              <div className="mgi-ranglijst">{d.customers.slice(0, 10).map((k, i) => (
                <button type="button" key={k.id} onClick={() => klantVenster(k, c)}><i>{i + 1}</i><span>{k.name}</span><em>{pc(k.share)}</em><b>{eur(k.revenue)}</b></button>))}</div>
              <button type="button" className="linkknop" onClick={() => ga('klanten')}>Alle klanten</button>
            </Kaart>
          </div>
          <Kaart icon={TrendingUp} titel="Vergeleken met de vorige periode" kleur="groen" uitleg={`${datumNl(d.from)} t/m ${datumNl(d.to)} tegenover ${datumNl(d.prevFrom)} t/m ${datumNl(d.prevTo)}.`}>
            <DataTabel titel="Vergelijking vorige periode" sub={`${datumNl(d.from)} t/m ${datumNl(d.to)}`} rijen={vgl} sort={['l', 'asc']} max={20}
              kolommen={[{ k: 'l', l: 'Kengetal', v: (r) => vgl.indexOf(r) }, { k: 'a', l: 'Deze periode', r: 1, f: (r) => <b>{r.fm(r.a)}</b> }, { k: 'b', l: 'Vorige periode', r: 1, f: (r) => r.fm(r.b) },
                { k: 'g', l: 'Verschil', r: 1, f: (r) => (r.g == null ? '-' : <b style={{ color: r.g >= 0 ? 'var(--gr)' : 'var(--rd)' }}>{r.g >= 0 ? '+' : ''}{nl(r.g, 1)}%</b>) }]} />
          </Kaart>
          <div className="mgi-sectie"><Trophy size={18} />Sales</div>
          <div className="mgi-tegels">
            <Tegel l="Gewonnen" n={eur(f.won)} s={`${f.wonN} kans(en)`} k="gr" />
            <Tegel l="Verloren" n={eur(f.lost)} s={`${f.lostN} kans(en)`} k="rd" />
            <Tegel l="Winratio" n={pc(f.winRate)} s="gewonnen van de beslisten" k="pa" />
            <Tegel l="Open pipeline" n={eur(f.pipeline)} s={`gewogen ${eur(f.pipelineWeighted)}`} k="cy" />
          </div>
          <div className="mg-raster-2">
            <Kaart icon={Trophy} titel="Gewonnen in de periode" kleur="groen">
              <DataTabel titel="Gewonnen kansen" sub={`${datumNl(d.from)} t/m ${datumNl(d.to)}`} rijen={f.wonList.map((x, i) => ({ ...x, id: i }))} zoek={['title', 'company', 'owner']} sort={['amount', 'desc']} max={10} leeg="Geen gewonnen kansen."
                kolommen={[{ k: 'title', l: 'Kans' }, { k: 'company', l: 'Klant' }, { k: 'owner', l: 'Eigenaar' }, { k: 'date', l: 'Datum', f: (x) => datumNl(x.date) }, { k: 'amount', l: 'Bedrag', r: 1, f: (x) => eur(x.amount), som: 'eur' }]} />
            </Kaart>
            <Kaart icon={Handshake} titel="Open kansen" kleur="cyaan">
              <DataTabel titel="Open kansen" sub="stand van nu" rijen={f.openList.map((x, i) => ({ ...x, id: i, w: (x.amount * x.probability) / 100 }))} zoek={['title', 'company', 'owner']} sort={['amount', 'desc']} max={10} leeg="Geen open kansen."
                kolommen={[{ k: 'title', l: 'Kans' }, { k: 'company', l: 'Klant' }, { k: 'owner', l: 'Eigenaar' }, { k: 'probability', l: 'Kans %', r: 1, f: (x) => pc(x.probability) }, { k: 'amount', l: 'Bedrag', r: 1, f: (x) => eur(x.amount), som: 'eur' }, { k: 'w', l: 'Gewogen', r: 1, f: (x) => eur(x.w), som: 'eur' }]} />
            </Kaart>
          </div>
          <Uitleg billing={d.billing} />
        </div>)}
    </>);
}
const Uitleg = ({ billing }) => (
  <div className="hint" style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}><Info size={14} style={{ flexShrink: 0, marginTop: 2 }} />
    <span>Alleen lezen uit Autotask; bedragen excl. btw. Omzet = facturabele uren buiten contracten (tarief L1/L2, anders het roltarief) + producten + terugkerende contractomzet (eenheden x prijs, naar rato) + vaste-prijsmijlpalen en blokuren. {billing ? '' : 'Geboekte regels (BillingItems) konden niet worden gelezen.'}</span></div>);

// ================================================================ Medewerkers
export function Medewerkers({ tabs, ga, focus }) {
  const [p, setP] = usePeriode();
  const c = { ...useCijfers(p) };
  const d = c.d; const mw = d?.employees || [];
  useEffect(() => { if (focus?.employee != null && d) { const m = mw.find((x) => x.id === focus.employee); if (m) medewerkerVenster(m, c); } }, [focus, !!d]); // eslint-disable-line react-hooks/exhaustive-deps
  const som = (k) => mw.reduce((s, m) => s + (m[k] || 0), 0);
  const kpis = d && <>
    <Kpi l="Medewerkers" n={nl(mw.length)} s={`${d.workdays} werkdagen`} />
    <Kpi l="Uren gewerkt" n={uur(Math.round(som('hours')))} s={`van ${uur(Math.round(som('available')))} beschikbaar (${pc(Math.round((som('hours') * 1000) / (som('available') || 1)) / 10)})`} />
    <Kpi l="Klantgebonden" n={pc(Math.round(((som('billable') + som('contract') + som('nonBillable')) * 1000) / (som('available') || 1)) / 10)} s={`norm ${pc(d.settings.doelFact)}`} />
    <Kpi l="Geleverde waarde" n={eur(som('value'))} s="facturabel + binnen contracten" />
    <Kpi l="Toegevoegde waarde" n={mw.some((m) => m.added != null) ? eur(som('added')) : '-'} s={mw.some((m) => m.added != null) ? `na ${eur(som('cost'))} kosten` : 'stel de kostprijs in'} onClick={mw.some((m) => m.added != null) ? undefined : () => instellingenVenster(c)} />
    <Kpi l="Tickets opgelost" n={nl(som('resolved'))} s={`${nl(som('overdueNow'))} open over de deadline`} />
  </>;
  const W = (w) => ({ w });
  return (
    <>
      <Hero titel="Medewerkers" sub="productiviteit, toegevoegde waarde en servicedesk" tabs={tabs} p={p} setP={setP} c={c} deel="medewerkers" kpis={kpis} />
      {!d ? <Wacht c={c} /> : (
        <div style={{ opacity: c.oud || c.s?.busy ? 0.6 : 1, transition: 'opacity .2s' }}>
          {d.points.some((x) => x.area === 'Medewerkers') && <Kaart icon={AlertTriangle} titel="Wat vraagt aandacht?" kleur="rood">
            <Punten punten={d.points.filter((x) => x.area === 'Medewerkers')} onItem={(x) => { const m = mw.find((y) => y.id === x.employee); if (m) medewerkerVenster(m, c); }} /></Kaart>}
          <div className="mg-raster-2">
            <Kaart icon={Trophy} titel="Toegevoegde waarde per medewerker" kleur="groen" uitleg="Geleverde waarde (facturabele uren + uren binnen contracten, tegen tarief) tegenover de kosten. Klik op een medewerker voor alles.">
              <Kolommen labels={mw.map((m) => m.name.split(' ')[0])} reeksen={[{ naam: 'Geleverde waarde', kleur: 'gr', waarden: mw.map((m) => m.value) }, { naam: 'Kosten', kleur: 'or', waarden: mw.map((m) => m.cost) }]} hoogte={220} waarden={mw.length <= 6} />
              <div className="mgi-ranglijst">{mw.map((m, i) => (
                <button type="button" key={m.id} onClick={() => medewerkerVenster(m, c)}><i>{i + 1}</i><span>{m.name}</span><em>{eur(m.valuePerHour, 2)}/u</em><b style={{ color: m.added < 0 ? 'var(--rd)' : undefined }}>{m.added != null ? eur(m.added) : eur(m.value)}</b></button>))}</div>
            </Kaart>
            <Kaart icon={Gauge} titel="Waar gaan de uren heen?" kleur="blauw" uitleg="Per medewerker: facturabel, binnen contracten, niet facturabel en intern.">
              <Kolommen labels={mw.map((m) => m.name.split(' ')[0])} reeksen={[{ naam: 'Facturabel', kleur: 'gr', waarden: mw.map((m) => m.billable) }, { naam: 'Contract', kleur: 'cy', waarden: mw.map((m) => m.contract) },
                { naam: 'Niet fact.', kleur: 'or', waarden: mw.map((m) => m.nonBillable) }, { naam: 'Intern', kleur: 'mu2', waarden: mw.map((m) => m.internal) }]} dec={0} hoogte={220} waarden={false} />
              <div className="mgi-meters">{mw.map((m) => (
                <div key={m.id}><span>{m.name.split(' ')[0]}</span><div className="mgi-mbar"><i style={{ width: `${Math.min(100, m.productivity || 0)}%`, background: (m.productivity || 0) >= d.settings.doelFact ? 'var(--gr)' : 'var(--or)' }} /><u style={{ left: `${d.settings.doelFact}%` }} /></div><b>{pc(m.productivity)}</b></div>))}</div>
            </Kaart>
          </div>
          <Kaart icon={Users} titel="Alle medewerkers" kleur="navy" uitleg="Klik op een kolomkop om te sorteren, op een regel voor het volledige overzicht van die medewerker. Kies hierboven welke kolommen je ziet.">
            <DataTabel titel="Medewerkers" sub={`${datumNl(d.from)} t/m ${datumNl(d.to)}`} rijen={mw} zoek={['name']} sort={['value', 'desc']} onRij={(m) => medewerkerVenster(m, c)}
              weergaven={[['prod', 'Productiviteit'], ['waarde', 'Waarde en resultaat'], ['sd', 'Servicedesk en projecten'], ['alles', 'Alles']]}
              filters={[{ k: 'lv', l: 'Niveau', opties: [['L1', 'Level 1'], ['L2', 'Level 2'], ['-', 'Overig']], fn: (m, v) => m.level === v },
                { k: 'nm', l: 'Norm', opties: [['onder', 'Onder de norm'], ['boven', 'Op of boven de norm']], fn: (m, v) => (v === 'onder' ? (m.productivity || 0) < d.settings.doelFact : (m.productivity || 0) >= d.settings.doelFact) }]}
              kolommen={[{ k: 'name', l: 'Medewerker', f: (m) => <b>{m.name}</b> }, { k: 'level', l: 'Niveau' },
                { k: 'available', l: 'Beschikbaar', r: 1, f: (m) => uur(m.available), som: 'uur', ...W(['prod', 'alles']) }, { k: 'hours', l: 'Gewerkt', r: 1, f: (m) => uur(m.hours), som: 'uur' },
                { k: 'occupancy', l: 'Bezetting', r: 1, f: (m) => pc(m.occupancy), ...W(['prod', 'alles']) }, { k: 'billable', l: 'Facturabel', r: 1, f: (m) => uur(m.billable), som: 'uur', ...W(['prod', 'alles']) },
                { k: 'contract', l: 'Contract', r: 1, f: (m) => uur(m.contract), som: 'uur', ...W(['prod', 'alles']) }, { k: 'nonBillable', l: 'Niet fact.', r: 1, f: (m) => uur(m.nonBillable), som: 'uur', ...W(['prod', 'alles']) },
                { k: 'internal', l: 'Intern', r: 1, f: (m) => uur(m.internal), som: 'uur', ...W(['prod', 'alles']) },
                { k: 'productivity', l: 'Klantgebonden', r: 1, f: (m) => <b style={{ color: (m.productivity || 0) >= d.settings.doelFact ? 'var(--gr)' : 'var(--or)' }}>{pc(m.productivity)}</b>, ...W(['prod', 'waarde', 'alles']) },
                { k: 'revenue', l: 'Omzet uren', r: 1, f: (m) => eur(m.revenue), som: 'eur', ...W(['waarde', 'alles']) }, { k: 'valueContract', l: 'Waarde contract', r: 1, f: (m) => eur(m.valueContract), som: 'eur', ...W(['waarde', 'alles']) },
                { k: 'value', l: 'Geleverd', r: 1, f: (m) => <b>{eur(m.value)}</b>, som: 'eur', ...W(['prod', 'waarde', 'alles']) }, { k: 'cost', l: 'Kosten', r: 1, f: (m) => (m.cost ? eur(m.cost) : '-'), som: 'eur', ...W(['waarde', 'alles']) },
                { k: 'added', l: 'Toegevoegd', r: 1, f: (m) => <b style={{ color: m.added < 0 ? 'var(--rd)' : 'var(--gr)' }}>{eur(m.added)}</b>, som: 'eur', ...W(['waarde', 'alles']) },
                { k: 'valuePerHour', l: 'Per uur', r: 1, f: (m) => eur(m.valuePerHour, 2), ...W(['waarde', 'alles']) }, { k: 'roi', l: 'Rendement', r: 1, f: (m) => pc(m.roi), ...W(['waarde', 'alles']) },
                { k: 'resolved', l: 'Opgelost', r: 1, som: 'n', ...W(['sd', 'alles']) }, { k: 'leadMedian', l: 'Doorloop', r: 1, f: (m) => duur(m.leadMedian), ...W(['sd', 'alles']) },
                { k: 'firstMedian', l: '1e reactie', r: 1, f: (m) => duur(m.firstMedian), ...W(['sd', 'alles']) }, { k: 'slaPct', l: 'SLA', r: 1, f: (m) => pc(m.slaPct), ...W(['sd', 'alles']) },
                { k: 'hoursPerTicket', l: 'Uur/ticket', r: 1, f: (m) => uur(m.hoursPerTicket), ...W(['sd', 'alles']) }, { k: 'openNow', l: 'Open', r: 1, som: 'n', ...W(['sd', 'alles']) },
                { k: 'overdueNow', l: 'Te laat', r: 1, f: (m) => <b style={{ color: m.overdueNow ? 'var(--rd)' : undefined }}>{m.overdueNow}</b>, som: 'n', ...W(['sd', 'alles']) },
                { k: 'tasksDone', l: 'Taken af', r: 1, som: 'n', ...W(['sd', 'alles']) }, { k: 'customers', l: 'Klanten', r: 1, ...W(['sd', 'alles']) },
                { k: 'won', l: 'Verkocht', r: 1, f: (m) => eur(m.won), som: 'eur', ...W(['waarde', 'alles']) }]} />
          </Kaart>
          <div className="mg-raster-3">
            <Kaart icon={CheckCircle2} titel="Meeste tickets opgelost" kleur="blauw"><Staven rijen={[...mw].sort((a, b) => b.resolved - a.resolved).map((m) => [m.name, m.resolved])} /></Kaart>
            <Kaart icon={Wallet} titel="Waarde per gewerkt uur (€)" kleur="groen"><Staven rijen={[...mw].sort((a, b) => (b.valuePerHour || 0) - (a.valuePerHour || 0)).map((m) => [m.name, Math.round(m.valuePerHour || 0)])} kleur="gr" eenheid="" /></Kaart>
            <Kaart icon={Gauge} titel="Snelst opgelost (mediaan)" kleur="cyaan"><Staven rijen={[...mw].filter((m) => m.leadMedian != null).sort((a, b) => a.leadMedian - b.leadMedian).map((m) => [m.name, m.leadMedian])} eenheid=" u" dec={1} kleur="cy" /></Kaart>
          </div>
          <div className="hint" style={{ display: 'flex', gap: 6 }}><Info size={14} />Beschikbaar = werkdagen x contracturen (timesheet of instelling). Klantgebonden = uren voor klanten / beschikbare uren. Geleverde waarde = facturabele uren + uren binnen contracten, tegen tarief L1/L2. Toegevoegde waarde = geleverde waarde - beschikbare uren x kostprijs.</div>
        </div>)}
    </>);
}

// ================================================================ Klanten
export function Klanten({ tabs, ga, focus }) {
  const [p, setP] = usePeriode();
  const c = { ...useCijfers(p) };
  const d = c.d; const kl = d?.customers || [];
  useEffect(() => { if (focus?.customer != null && d) { const k = kl.find((x) => x.id === focus.customer); if (k) klantVenster(k, c); } }, [focus, !!d]); // eslint-disable-line react-hooks/exhaustive-deps
  const som = (k) => kl.reduce((s, x) => s + (x[k] || 0), 0);
  const verlies = kl.filter((k) => k.margin != null && k.margin < 0);
  const kpis = d && <>
    <Kpi l="Klanten" n={nl(kl.length)} s={`${kl.filter((k) => k.abc === 'A').length} A · ${kl.filter((k) => k.abc === 'B').length} B · ${kl.filter((k) => k.abc === 'C').length} C`} />
    <Kpi l="Omzet" n={eur(som('revenue'))} s={`vorige periode ${eur(som('prevRevenue'))}`} delta={groei(som('revenue'), som('prevRevenue'))} />
    <Kpi l="Terugkerend (MRR)" n={eur(som('mrr'))} s={`${kl.filter((k) => k.mrr).length} klanten met contract`} />
    <Kpi l="Omzet per uur" n={eur(som('revenue') / (som('hours') || 1), 2)} s={`${uur(Math.round(som('hours')))} uur voor klanten`} />
    <Kpi l="Verlieslatend" n={nl(verlies.length)} s={verlies.length ? `samen ${eur(verlies.reduce((s, k) => s + k.margin, 0))}` : 'geen'} kleur={verlies.length ? '#ffb3a7' : undefined} />
    <Kpi l="Open pipeline" n={eur(som('pipeline'))} s={`gewogen ${eur(som('pipelineWeighted'))}`} />
  </>;
  const owners = [...new Set(kl.map((k) => k.owner).filter(Boolean))].sort();
  const soorten = [...new Set(kl.map((k) => k.contract))].sort();
  const W = (w) => ({ w });
  const metDekking = kl.filter((k) => k.margin != null);
  return (
    <>
      <Hero titel="Klanten" sub="omzet, dekking en toegevoegde waarde per klant" tabs={tabs} p={p} setP={setP} c={c} deel="klanten" kpis={kpis} />
      {!d ? <Wacht c={c} /> : (
        <div style={{ opacity: c.oud || c.s?.busy ? 0.6 : 1, transition: 'opacity .2s' }}>
          {d.points.some((x) => ['Klanten', 'Contracten'].includes(x.area)) && <Kaart icon={AlertTriangle} titel="Wat vraagt aandacht?" kleur="rood">
            <Punten punten={d.points.filter((x) => ['Klanten', 'Contracten'].includes(x.area))} onItem={(x) => { const k = kl.find((y) => y.id === x.customer); if (k) klantVenster(k, c); }} /></Kaart>}
          <div className="mg-raster-2">
            <Kaart icon={TrendingUp} titel="Omzet per klant" kleur="blauw" uitleg="Top 12; klik op een klant voor alle cijfers.">
              <div className="mgi-ranglijst">{kl.slice(0, 12).map((k, i) => (
                <button type="button" key={k.id} onClick={() => klantVenster(k, c)}><i className={`mgi-abc-${k.abc}`}>{k.abc}</i><span>{k.name}</span>
                  <em style={{ color: k.growth == null ? undefined : k.growth >= 0 ? 'var(--gr)' : 'var(--rd)' }}>{k.growth == null ? '' : `${k.growth >= 0 ? '+' : ''}${nl(k.growth, 0)}%`}</em><b>{eur(k.revenue)}</b>
                  <u style={{ width: `${(k.revenue * 100) / (kl[0]?.revenue || 1)}%` }} /></button>))}</div>
            </Kaart>
            <Kaart icon={Wallet} titel="Dekking per klant" kleur="groen" uitleg={metDekking.length ? 'Omzet - inkoop - uren x kostprijs. Groen draagt bij, rood kost geld.' : 'Stel de kostprijs per uur in om de dekking te zien.'}>
              {metDekking.length ? <div className="mgi-ranglijst">{[...metDekking].sort((a, b) => b.margin - a.margin).slice(0, 6).concat([...metDekking].sort((a, b) => a.margin - b.margin).filter((k) => k.margin < 0).slice(0, 6).reverse())
                .filter((k, i, a) => a.findIndex((x) => x.id === k.id) === i).map((k) => (
                  <button type="button" key={k.id} onClick={() => klantVenster(k, c)}><i className={k.margin < 0 ? 'rd' : 'gr'}>{k.margin < 0 ? '-' : '+'}</i><span>{k.name}</span><em>{pc(k.marginPct)}</em>
                    <b style={{ color: k.margin < 0 ? 'var(--rd)' : 'var(--gr)' }}>{eur(k.margin)}</b></button>))}</div>
                : <Btn icon={Settings2} onClick={() => instellingenVenster(c)}>Kostprijs instellen</Btn>}
            </Kaart>
          </div>
          <div className="mg-raster-3">
            <Kaart icon={BarChart3} titel="ABC-verdeling" kleur="paars" uitleg="A = samen 80% van de omzet, B = volgende 15%, C = de rest.">
              <Donut delen={['A', 'B', 'C'].map((x, i) => [`${x}-klanten (${kl.filter((k) => k.abc === x).length})`, kl.filter((k) => k.abc === x).reduce((s, k) => s + k.revenue, 0), ['navy', 'hd', 'mg8'][i]])} midden={nl(kl.length)} sub="klanten" maat={140} />
            </Kaart>
            <Kaart icon={Handshake} titel="Omzet per contractsoort" kleur="cyaan"><Staven rijen={soorten.map((s) => [s, kl.filter((k) => k.contract === s).reduce((t, k) => t + k.revenue, 0)]).sort((a, b) => b[1] - a[1])} kleur="cy" /></Kaart>
            <Kaart icon={Users} titel="Meeste uren" kleur="navy"><Staven rijen={[...kl].sort((a, b) => b.hours - a.hours).slice(0, 8).map((k) => [k.name, k.hours])} eenheid=" u" dec={1} kleur="navy" /></Kaart>
          </div>
          <Kaart icon={Building2} titel="Alle klanten" kleur="navy" uitleg="Sorteer op elke kolom, filter op ABC, contract, accountmanager of signaal en klik op een klant voor het volledige beeld.">
            <DataTabel titel="Klanten" sub={`${datumNl(d.from)} t/m ${datumNl(d.to)}`} rijen={kl} zoek={['name', 'owner', 'contract']} sort={['revenue', 'desc']} onRij={(k) => klantVenster(k, c)}
              weergaven={[['fin', 'Financieel'], ['srv', 'Service en uren'], ['com', 'Commercieel'], ['alles', 'Alles']]}
              filters={[{ k: 'abc', l: 'ABC', opties: [['A', 'A-klanten'], ['B', 'B-klanten'], ['C', 'C-klanten']], fn: (k, v) => k.abc === v },
                { k: 'ct', l: 'Contract', opties: soorten.map((s) => [s, s]), fn: (k, v) => k.contract === v },
                ...(owners.length ? [{ k: 'ow', l: 'Accountmanager', opties: owners.map((o) => [o, o]), fn: (k, v) => k.owner === v }] : []),
                { k: 'sig', l: 'Signaal', opties: [['verlies', 'Verlieslatend'], ['groei', 'Groeiend'], ['daal', 'Dalend'], ['open', 'Nog niet geboekt'], ['mrr', 'Met contract (MRR)'], ['geenmrr', 'Zonder contract']],
                  fn: (k, v) => ({ verlies: k.margin != null && k.margin < 0, groei: (k.growth || 0) > 0, daal: (k.growth || 0) < 0, open: k.unbilled > 0, mrr: k.mrr > 0, geenmrr: !k.mrr })[v] }]}
              kolommen={[{ k: 'name', l: 'Klant', f: (k) => <b>{k.name}</b> }, { k: 'abc', l: 'ABC', f: (k) => <span className={`mgi-abc mgi-abc-${k.abc}`}>{k.abc}</span> },
                { k: 'contract', l: 'Contract', ...W(['fin', 'com', 'alles']) },
                { k: 'revenue', l: 'Omzet', r: 1, f: (k) => <b>{eur(k.revenue)}</b>, som: 'eur' },
                { k: 'growth', l: 'Groei', r: 1, f: (k) => (k.growth == null ? '-' : <span style={{ color: k.growth >= 0 ? 'var(--gr)' : 'var(--rd)' }}>{k.growth >= 0 ? '+' : ''}{nl(k.growth, 0)}%</span>), ...W(['fin', 'com', 'alles']) },
                { k: 'share', l: 'Aandeel', r: 1, f: (k) => pc(k.share), ...W(['fin', 'alles']) },
                { k: 'revHours', l: 'Uren', r: 1, f: (k) => eur(k.revHours), som: 'eur', ...W(['fin', 'alles']), t: 'Omzet facturabele uren' },
                { k: 'revProducts', l: 'Producten', r: 1, f: (k) => eur(k.revProducts), som: 'eur', ...W(['fin', 'alles']) },
                { k: 'revRecurring', l: 'Terugkerend', r: 1, f: (k) => eur(k.revRecurring), som: 'eur', ...W(['fin', 'alles']) },
                { k: 'revFixed', l: 'Vast/blok', r: 1, f: (k) => eur(k.revFixed), som: 'eur', ...W(['alles']) },
                { k: 'purchase', l: 'Inkoop', r: 1, f: (k) => eur(k.purchase), som: 'eur', ...W(['fin', 'alles']) },
                { k: 'margin', l: 'Dekking', r: 1, f: (k) => <b style={{ color: k.margin < 0 ? 'var(--rd)' : 'var(--gr)' }}>{eur(k.margin)}</b>, som: 'eur', ...W(['fin', 'alles']) },
                { k: 'marginPct', l: 'Dekking %', r: 1, f: (k) => pc(k.marginPct), ...W(['fin', 'alles']) },
                { k: 'revPerHour', l: 'Omzet/uur', r: 1, f: (k) => eur(k.revPerHour, 2), ...W(['fin', 'srv', 'alles']) },
                { k: 'hours', l: 'Uren', r: 1, f: (k) => uur(k.hours), som: 'uur', ...W(['srv', 'alles']) },
                { k: 'hoursBillable', l: 'Fact. uren', r: 1, f: (k) => uur(k.hoursBillable), som: 'uur', ...W(['srv', 'alles']) },
                { k: 'hoursContract', l: 'Contr. uren', r: 1, f: (k) => uur(k.hoursContract), som: 'uur', ...W(['srv', 'alles']) },
                { k: 'created', l: 'Tickets', r: 1, som: 'n', ...W(['srv', 'alles']) }, { k: 'open', l: 'Open', r: 1, som: 'n', ...W(['srv', 'alles']) },
                { k: 'leadMedian', l: 'Doorloop', r: 1, f: (k) => duur(k.leadMedian), ...W(['srv', 'alles']) },
                { k: 'unbilled', l: 'Niet geboekt', r: 1, f: (k) => (k.unbilled ? <span style={{ color: 'var(--or)' }}>{eur(k.unbilled)}</span> : '-'), som: 'eur', ...W(['fin', 'alles']) },
                { k: 'mrr', l: 'MRR', r: 1, f: (k) => eur(k.mrr), som: 'eur', ...W(['com', 'alles']) }, { k: 'arr', l: 'ARR', r: 1, f: (k) => eur(k.arr), som: 'eur', ...W(['com']) },
                { k: 'pipeline', l: 'Pipeline', r: 1, f: (k) => eur(k.pipeline), som: 'eur', ...W(['com', 'alles']) }, { k: 'won', l: 'Gewonnen', r: 1, f: (k) => eur(k.won), som: 'eur', ...W(['com', 'alles']) },
                { k: 'owner', l: 'Accountmanager', ...W(['com', 'alles']) }, { k: 'since', l: 'Klant sinds', f: (k) => datumNl(k.since), ...W(['com']) }]} />
          </Kaart>
          <Uitleg billing={d.billing} />
        </div>)}
    </>);
}
