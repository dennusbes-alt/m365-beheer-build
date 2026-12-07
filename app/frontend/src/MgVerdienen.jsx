// Management > Financieel: waar verdienen we aan (verdienmodellen, klanten, producten en diensten, uitgaven) en Management > Sales (v2.121.11).
// Alles uit h_mgstromen (fin.streams en fin.sales); elke tabel is te sorteren, te filteren en als CSV/PDF te exporteren.
import { useState } from 'react';
import { AlertTriangle, BarChart3, Boxes, Building2, CheckCircle2, Clock, Coins, Handshake, Info, Layers, PiggyBank, ShoppingCart, Target, TrendingUp, Trophy, Truck, Users, Wallet } from 'lucide-react';
import { openBedrijf } from './store.jsx';
import { Donut, Kolommen, Staven, nl } from './Grafiek.jsx';
import { DataTabel, Hero, Kaart, Kpi, Tegel, Wacht, datumNl, eur, pc, uur, usePeriode, useCijfers } from './MgInzicht.jsx';

export const KLEUR = { producten: 'or', fullservice: 'cy', abonnementen: 'mg5', uren: 'hd', vast: 'mg6', nietdoorbelast: 'rd', intern: 'mu2' };
const kleurGetal = (v) => (v == null ? undefined : { color: v < 0 ? 'var(--rd)' : 'var(--gr)' });
const Geld = ({ v, b }) => (b ? <b style={kleurGetal(v)}>{eur(v)}</b> : <span style={kleurGetal(v)}>{eur(v)}</span>);
const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const zet = (k, v) => { try { localStorage.setItem(k, v); } catch { /* geen opslag */ } };

function Inzichten({ lijst, leeg = 'Geen bijzonderheden.' }) {
  if (!lijst?.length) return <div className="mgi-goed"><CheckCircle2 size={18} />{leeg}</div>;
  return (
    <div className="mgi-punten">{lijst.map((x, i) => (
      <div key={i} className={`mgi-punt mgi-${['warn', 'err'].includes(x.level) ? x.level : 'info'}`}>
        <div className="mgi-pkop" style={{ cursor: 'default', gridTemplateColumns: '18px 1fr' }}>{x.level === 'info' ? <Info size={16} /> : <AlertTriangle size={16} />}<span>{x.text}</span></div>
      </div>))}</div>);
}

const opties = (rijen, k) => [...new Set(rijen.map((r) => r[k]).filter((x) => x != null && x !== ''))].sort((a, b) => String(a).localeCompare(String(b), 'nl')).map((x) => [x, x]);
const fGelijk = (k) => (r, v) => String(r[k]) === v;

/** Financieel: tabbladen boven de inhoud. 'overzicht' is het bestaande scherm (children). */
export const FIN_TABS = [['overzicht', 'Overzicht', Wallet, 'omzet en resultaat'], ['modellen', 'Verdienmodellen', Layers, 'producten, Full Service, abonnementen, uren'],
  ['klanten', 'Aan wie', Building2, 'marge per klant'], ['producten', 'Waaraan', Boxes, 'producten en diensten'], ['uitgaven', 'Uitgaven', PiggyBank, 'leveranciers en personeel']];
export function useFinTab() {
  const [t, setT] = useState(() => lees('mg.fin.tab', 'overzicht'));
  return [t, (x) => { setT(x); zet('mg.fin.tab', x); }];
}
export function FinTabs({ tab, setTab, st }) {
  return (
    <div className="vr-tabs mgv-tabs" role="tablist">
      {FIN_TABS.map(([k, l, I, s]) => (
        <button key={k} type="button" role="tab" className={tab === k ? 'on' : ''} onClick={() => setTab(k)} disabled={k !== 'overzicht' && !st}>
          <I size={16} /> {l} <span>{s}</span></button>))}
    </div>);
}

export function Verdienen({ tab, st, d, c }) {
  if (!st) return <Kaart><div className="hint">Deze uitsplitsing is nog niet beschikbaar. Vernieuw de cijfers.</div></Kaart>;
  if (st.error) return <Kaart><div className="hint" style={{ color: 'var(--rd)' }}>{st.error}</div></Kaart>;
  const sub = `${datumNl(d.from)} t/m ${datumNl(d.to)}`;
  if (tab === 'modellen') return <Modellen st={st} sub={sub} />;
  if (tab === 'klanten') return <PerKlant st={st} sub={sub} />;
  if (tab === 'producten') return <Producten st={st} sub={sub} />;
  if (tab === 'uitgaven') return <Uitgaven st={st} sub={sub} c={c} />;
  return null;
}

const KOSTUITLEG = 'Bruto = omzet - inkoop. Netto = bruto - uren x kostprijs per uur (stel die in via Kostprijzen). Bedragen excl. btw.';

function Modellen({ st, sub }) {
  const hoofd = st.streams.filter((s) => ['producten', 'fullservice', 'abonnementen', 'uren'].includes(s.key));
  const rest = st.streams.filter((s) => !['producten', 'fullservice', 'abonnementen', 'uren'].includes(s.key));
  const m = st.months || [];
  return (
    <>
      <div className="mgv-modellen">
        {hoofd.map((s) => (
          <div key={s.key} className={`mgv-model mgv-${KLEUR[s.key]}`}>
            <div className="mgv-mkop"><b>{s.label}</b><span>{pc(s.share)} van de omzet</span></div>
            <div className="mgv-mnet"><Geld v={s.net} b /><em>netto {s.netPct != null ? pc(s.netPct) : ''}</em></div>
            <table><tbody>
              <tr><td>Omzet</td><td>{eur(s.revenue)}</td></tr>
              <tr><td>Inkoop</td><td>- {eur(s.purchase)}</td></tr>
              <tr className="b"><td>Brutomarge</td><td><Geld v={s.gross} /> <em>{pc(s.grossPct)}</em></td></tr>
              <tr><td>Uren ({uur(s.hours)} u)</td><td>- {eur(s.labor)}</td></tr>
              <tr className="b"><td>Netto</td><td><Geld v={s.net} /></td></tr>
              {s.mrr != null && <tr><td>Per maand (MRR)</td><td>{eur(s.mrr)} <em>marge {eur(s.mrrGross)}</em></td></tr>}
              <tr><td>Omzet per gewerkt uur</td><td>{s.perHour != null ? eur(s.perHour, 2) : '-'}</td></tr>
              <tr><td>Klanten</td><td>{nl(s.customers)}</td></tr>
            </tbody></table>
          </div>))}
      </div>
      <div className="mg-raster-2">
        <Kaart icon={TrendingUp} titel="Wat valt op?" kleur="rood"><Inzichten lijst={st.insights} /></Kaart>
        <Kaart icon={Coins} titel="Waar komt de brutomarge vandaan?" kleur="cyaan" uitleg={KOSTUITLEG}>
          <Donut delen={hoofd.concat(rest.filter((s) => s.gross > 0)).map((s) => [s.label, Math.max(0, s.gross), KLEUR[s.key]])} midden={eur(st.streams.reduce((a, s) => a + (s.gross || 0), 0))} sub="brutomarge" />
        </Kaart>
      </div>
      <Kaart icon={BarChart3} titel="Brutomarge per maand per verdienmodel" kleur="blauw" uitleg="Beweeg over de grafiek voor de bedragen.">
        <Kolommen labels={m.map((x) => x.label)} reeksen={hoofd.concat(rest.filter((s) => s.revenue > 0)).map((s) => ({ naam: s.label, kleur: KLEUR[s.key], waarden: m.map((x) => x[`${s.key}Gross`] || 0) }))} hoogte={240} waarden={false} />
        <DataTabel titel="Verdienmodellen per maand" sub={sub} rijen={m.map((x) => ({ ...x, id: x.key }))} sort={['key', 'asc']}
          kolommen={[{ k: 'key', l: 'Maand', f: (x) => x.label },
            ...hoofd.map((s) => ({ k: `${s.key}Gross`, l: `${s.label} (bruto)`, r: 1, f: (x) => eur(x[`${s.key}Gross`]), som: 'eur' })),
            { k: 'revenue', l: 'Omzet', r: 1, f: (x) => eur(x.revenue), som: 'eur' }, { k: 'gross', l: 'Bruto', r: 1, f: (x) => <b>{eur(x.gross)}</b>, som: 'eur' },
            { k: 'labor', l: 'Uren (kosten)', r: 1, f: (x) => eur(x.labor), som: 'eur' }, { k: 'net', l: 'Netto', r: 1, f: (x) => <Geld v={x.net} b />, som: 'eur' }]} />
      </Kaart>
      <Kaart icon={Layers} titel="Alle verdienmodellen naast elkaar" kleur="paars" uitleg={`${KOSTUITLEG} 'Niet doorbelast' = klantwerk buiten contract dat niet facturabel is geboekt; 'Intern' = uren zonder klant.`}>
        <DataTabel titel="Verdienmodellen" sub={sub} rijen={st.streams.map((s) => ({ ...s, id: s.key }))} sort={['net', 'desc']} max={20}
          kolommen={[{ k: 'label', l: 'Verdienmodel', f: (s) => <b>{s.label}</b> }, { k: 'revenue', l: 'Omzet', r: 1, f: (s) => eur(s.revenue), som: 'eur' }, { k: 'purchase', l: 'Inkoop', r: 1, f: (s) => eur(s.purchase), som: 'eur' },
            { k: 'gross', l: 'Bruto', r: 1, f: (s) => eur(s.gross), som: 'eur' }, { k: 'grossPct', l: 'Bruto %', r: 1, f: (s) => pc(s.grossPct) },
            { k: 'hours', l: 'Uren', r: 1, f: (s) => uur(s.hours), som: 'uur' }, { k: 'labor', l: 'Kosten uren', r: 1, f: (s) => eur(s.labor), som: 'eur' },
            { k: 'net', l: 'Netto', r: 1, f: (s) => <Geld v={s.net} b />, som: 'eur' }, { k: 'netPct', l: 'Netto %', r: 1, f: (s) => pc(s.netPct) },
            { k: 'perHour', l: 'Omzet/uur', r: 1, f: (s) => (s.perHour != null ? eur(s.perHour, 2) : '-') }, { k: 'mrr', l: 'MRR', r: 1, f: (s) => (s.mrr != null ? eur(s.mrr) : '-'), som: 'eur' },
            { k: 'customers', l: 'Klanten', r: 1 }, { k: 'share', l: 'Aandeel omzet', r: 1, f: (s) => pc(s.share) }]} />
      </Kaart>
      {!st.hasCost && <div className="hint">Zonder kostprijs per uur is 'netto' gelijk aan bruto: stel de kostprijs in via de knop Kostprijzen.</div>}
    </>);
}

function PerKlant({ st, sub }) {
  const rijen = st.customers;
  const modellen = st.streams.filter((s) => s.revenue > 0 || s.labor > 0);
  const verlies = rijen.filter((r) => r.net < 0);
  return (
    <>
      <div className="mgi-tegels">
        <Tegel icon={Building2} l="Klanten met omzet of uren" n={nl(rijen.length)} s={`${rijen.filter((r) => r.revenue > 0).length} met omzet`} k="hd" />
        <Tegel icon={TrendingUp} l="Beste klant (netto)" n={rijen[0] ? eur(Math.max(...rijen.map((r) => r.net))) : '-'} s={[...rijen].sort((a, b) => b.net - a.net)[0]?.name || ''} k="gr" />
        <Tegel icon={AlertTriangle} l="Kosten meer dan ze opleveren" n={nl(verlies.length)} s={verlies.length ? `samen ${eur(verlies.reduce((a, r) => a + r.net, 0))}` : 'geen'} k={verlies.length ? 'rd' : 'gr'} />
        <Tegel icon={Clock} l="Gemiddelde omzet per uur" n={eur(rijen.reduce((a, r) => a + r.revenue, 0) / (rijen.reduce((a, r) => a + r.hours, 0) || 1), 2)} s="alle klanten samen" k="navy" />
      </div>
      <div className="mg-raster-2">
        <Kaart icon={Trophy} titel="Hier verdienen we het meest aan (netto)" kleur="groen">
          <Staven rijen={[...rijen].sort((a, b) => b.net - a.net).slice(0, 12).filter((r) => r.net > 0).map((r) => [r.name, r.net])} kleur="gr" />
        </Kaart>
        <Kaart icon={AlertTriangle} titel="Hier verdienen we het minst aan (netto)" kleur="rood" uitleg="Na inkoop en uren. Kijk of het contract, het tarief of de hoeveelheid werk klopt.">
          <Staven rijen={[...rijen].sort((a, b) => a.net - b.net).slice(0, 12).map((r) => [r.name, r.net])} kleur="rd" leeg="Geen klanten." />
        </Kaart>
      </div>
      <Kaart icon={Building2} titel="Marge per klant" kleur="blauw" uitleg={`${KOSTUITLEG} Kies bij 'Kolommen' per verdienmodel. Klik op een klant voor het bedrijf.`}>
        <DataTabel titel="Marge per klant" sub={sub} rijen={rijen} zoek={['name', 'main']} sort={['net', 'desc']} max={50} onRij={(r) => openBedrijf(r.id)}
          weergaven={[['tot', 'Totaal'], ['bruto', 'Bruto per model'], ['netto', 'Netto per model'], ['omzet', 'Omzet per model']]}
          filters={[{ k: 'main', l: 'Grootste model', opties: opties(rijen, 'main'), fn: fGelijk('main') },
            { k: 'res', l: 'Resultaat', opties: [['plus', 'Winstgevend'], ['min', 'Verliesgevend'], ['laag', 'Netto onder 20%']], fn: (r, v) => (v === 'plus' ? r.net >= 0 : v === 'min' ? r.net < 0 : (r.netPct ?? 0) < 20) },
            ...modellen.filter((s) => ['producten', 'fullservice', 'abonnementen', 'uren', 'vast'].includes(s.key)).length ? [{ k: 'heeft', l: 'Heeft', opties: modellen.map((s) => [s.key, s.label]), fn: (r, v) => (r[`${v}Rev`] || 0) > 0 || (r[`${v}Net`] || 0) !== 0 }] : []]}
          kolommen={[{ k: 'name', l: 'Klant', f: (r) => <b>{r.name}</b> }, { k: 'main', l: 'Grootste model' },
            { k: 'revenue', l: 'Omzet', r: 1, f: (r) => eur(r.revenue), som: 'eur', w: ['tot'] }, { k: 'purchase', l: 'Inkoop', r: 1, f: (r) => eur(r.purchase), som: 'eur', w: ['tot'] },
            { k: 'gross', l: 'Bruto', r: 1, f: (r) => eur(r.gross), som: 'eur', w: ['tot'] }, { k: 'grossPct', l: 'Bruto %', r: 1, f: (r) => pc(r.grossPct), w: ['tot'] },
            { k: 'hours', l: 'Uren', r: 1, f: (r) => uur(r.hours), som: 'uur', w: ['tot'] }, { k: 'labor', l: 'Kosten uren', r: 1, f: (r) => eur(r.labor), som: 'eur', w: ['tot'] },
            ...modellen.map((s) => ({ k: `${s.key}Rev`, l: s.label, r: 1, f: (r) => eur(r[`${s.key}Rev`]), som: 'eur', w: ['omzet'] })),
            ...modellen.map((s) => ({ k: `${s.key}Gross`, l: s.label, r: 1, f: (r) => eur(r[`${s.key}Gross`]), som: 'eur', w: ['bruto'] })),
            ...modellen.map((s) => ({ k: `${s.key}Net`, l: s.label, r: 1, f: (r) => <Geld v={r[`${s.key}Net`]} />, som: 'eur', w: ['netto'] })),
            { k: 'net', l: 'Netto', r: 1, f: (r) => <Geld v={r.net} b />, som: 'eur' }, { k: 'netPct', l: 'Netto %', r: 1, f: (r) => pc(r.netPct), w: ['tot'] },
            { k: 'perHour', l: 'Omzet/uur', r: 1, f: (r) => (r.perHour != null ? eur(r.perHour, 2) : '-'), w: ['tot'] }]} />
      </Kaart>
    </>);
}

function Producten({ st, sub }) {
  const [w, setW] = useState(() => lees('mg.fin.waar', 'producten'));
  const kies = (x) => { setW(x); zet('mg.fin.waar', x); };
  const p = st.products; const l = st.productLines || []; const s = st.services;
  const onder = l.filter((x) => x.below); const zonder = l.filter((x) => x.noCost);
  return (
    <>
      <div className="mgi-tegels">
        <Tegel icon={Boxes} l="Producten verkocht" n={eur(p.reduce((a, x) => a + x.revenue, 0))} s={`marge ${eur(p.reduce((a, x) => a + x.gross, 0))} · ${nl(l.length)} regels`} k="or" />
        <Tegel icon={Layers} l="Diensten en pakketten" n={eur(s.reduce((a, x) => a + x.revenue, 0))} s={`marge ${eur(s.reduce((a, x) => a + x.gross, 0))} · ${eur(s.reduce((a, x) => a + (x.mrr || 0), 0))} per maand`} k="cy" />
        <Tegel icon={AlertTriangle} l="Onder of op inkoopprijs" n={nl(onder.length)} s={onder.length ? `regels, samen ${eur(onder.reduce((a, x) => a + x.gross, 0))}` : 'geen'} k={onder.length ? 'rd' : 'gr'} />
        <Tegel icon={Info} l="Zonder inkoopprijs" n={nl(zonder.length)} s={zonder.length ? `regels, ${eur(zonder.reduce((a, x) => a + x.revenue, 0))} omzet` : 'alles heeft een inkoopprijs'} k={zonder.length ? 'or' : 'gr'} />
      </div>
      <div className="vr-tabs mgv-sub" role="tablist">
        <button type="button" className={w === 'producten' ? 'on' : ''} onClick={() => kies('producten')}><Boxes size={16} /> Producten <span>{p.length}</span></button>
        <button type="button" className={w === 'regels' ? 'on' : ''} onClick={() => kies('regels')}><ShoppingCart size={16} /> Alle verkoopregels <span>{l.length}</span></button>
        <button type="button" className={w === 'diensten' ? 'on' : ''} onClick={() => kies('diensten')}><Layers size={16} /> Diensten en pakketten <span>{s.length}</span></button>
      </div>
      {w === 'producten' && <Kaart icon={Boxes} titel="Marge per product" kleur="oranje" uitleg="Hardware en software op tickets (Charges). Brutomarge = verkoop - inkoop.">
        <DataTabel titel="Marge per product" sub={sub} rijen={p} zoek={['name', 'brand', 'vendor']} sort={['gross', 'desc']} max={50}
          filters={[{ k: 'brand', l: 'Merk', opties: opties(p, 'brand'), fn: fGelijk('brand') }, { k: 'vendor', l: 'Leverancier', opties: opties(p, 'vendor'), fn: fGelijk('vendor') },
            { k: 'm', l: 'Marge', opties: [['min', 'Verlies'], ['laag', 'Onder 15%'], ['goed', '15% of meer']], fn: (r, v) => (v === 'min' ? r.gross < 0 : v === 'laag' ? (r.grossPct ?? 0) < 15 : (r.grossPct ?? 0) >= 15) }]}
          kolommen={[{ k: 'name', l: 'Product', f: (r) => <b>{r.name}</b> }, { k: 'brand', l: 'Merk' }, { k: 'vendor', l: 'Leverancier' }, { k: 'qty', l: 'Aantal', r: 1, f: (r) => nl(r.qty), som: 'n' },
            { k: 'customers', l: 'Klanten', r: 1 }, { k: 'avgPrice', l: 'Gem. verkoop', r: 1, f: (r) => eur(r.avgPrice, 2) }, { k: 'avgCost', l: 'Gem. inkoop', r: 1, f: (r) => eur(r.avgCost, 2) },
            { k: 'revenue', l: 'Omzet', r: 1, f: (r) => eur(r.revenue), som: 'eur' }, { k: 'purchase', l: 'Inkoop', r: 1, f: (r) => eur(r.purchase), som: 'eur' },
            { k: 'gross', l: 'Marge', r: 1, f: (r) => <Geld v={r.gross} b />, som: 'eur' }, { k: 'grossPct', l: 'Marge %', r: 1, f: (r) => pc(r.grossPct) },
            { k: 'below', l: 'Onder inkoop', r: 1, f: (r) => (r.below ? <b style={{ color: 'var(--rd)' }}>{r.below}</b> : '-') }]} />
      </Kaart>}
      {w === 'regels' && <Kaart icon={ShoppingCart} titel="Alle verkoopregels" kleur="oranje" uitleg="Elke productregel met klant, prijs en marge. Filter op 'onder inkoop' of 'zonder inkoopprijs' om fouten te vinden.">
        <DataTabel titel="Verkoopregels" sub={sub} rijen={l.map((x, i) => ({ ...x, id: i }))} zoek={['product', 'customer', 'vendor']} sort={['date', 'desc']} max={60}
          filters={[{ k: 'customer', l: 'Klant', opties: opties(l, 'customer'), fn: fGelijk('customer') }, { k: 'vendor', l: 'Leverancier', opties: opties(l, 'vendor'), fn: fGelijk('vendor') },
            { k: 'x', l: 'Controle', opties: [['below', 'Onder of op inkoop'], ['noCost', 'Zonder inkoopprijs']], fn: (r, v) => !!r[v] }]}
          kolommen={[{ k: 'date', l: 'Datum', f: (r) => datumNl(r.date) }, { k: 'customer', l: 'Klant' }, { k: 'product', l: 'Product', f: (r) => <b>{r.product}</b> }, { k: 'vendor', l: 'Leverancier' },
            { k: 'qty', l: 'Aantal', r: 1, f: (r) => nl(r.qty), som: 'n' }, { k: 'price', l: 'Prijs', r: 1, f: (r) => eur(r.price, 2) }, { k: 'cost', l: 'Inkoop', r: 1, f: (r) => (r.noCost ? <span style={{ color: 'var(--or)' }}>ontbreekt</span> : eur(r.cost, 2)) },
            { k: 'revenue', l: 'Omzet', r: 1, f: (r) => eur(r.revenue), som: 'eur' }, { k: 'gross', l: 'Marge', r: 1, f: (r) => <Geld v={r.gross} b />, som: 'eur' }, { k: 'grossPct', l: 'Marge %', r: 1, f: (r) => pc(r.grossPct) }]} />
      </Kaart>}
      {w === 'diensten' && <Kaart icon={Layers} titel="Marge per dienst en pakket" kleur="cyaan" uitleg="Terugkerende diensten op contracten (naar rato in de periode): pakketten, licenties en losse diensten.">
        <DataTabel titel="Marge per dienst" sub={sub} rijen={s.map((x, i) => ({ ...x, id: i }))} zoek={['name', 'vendor', 'streamLabel']} sort={['gross', 'desc']} max={50}
          filters={[{ k: 'streamLabel', l: 'Verdienmodel', opties: opties(s, 'streamLabel'), fn: fGelijk('streamLabel') }, { k: 'kind', l: 'Soort', opties: opties(s, 'kind'), fn: fGelijk('kind') },
            { k: 'vendor', l: 'Leverancier', opties: opties(s, 'vendor'), fn: fGelijk('vendor') }]}
          kolommen={[{ k: 'name', l: 'Dienst / pakket', f: (r) => <b>{r.name}</b> }, { k: 'kind', l: 'Soort' }, { k: 'streamLabel', l: 'Verdienmodel' }, { k: 'vendor', l: 'Leverancier' },
            { k: 'customers', l: 'Klanten', r: 1 }, { k: 'units', l: 'Eenheden', r: 1, f: (r) => nl(r.units) }, { k: 'mrr', l: 'Per maand', r: 1, f: (r) => eur(r.mrr), som: 'eur' },
            { k: 'mrrGross', l: 'Marge p/m', r: 1, f: (r) => eur(r.mrrGross), som: 'eur' }, { k: 'revenue', l: 'Omzet periode', r: 1, f: (r) => eur(r.revenue), som: 'eur' },
            { k: 'purchase', l: 'Inkoop', r: 1, f: (r) => eur(r.purchase), som: 'eur' }, { k: 'gross', l: 'Marge', r: 1, f: (r) => <Geld v={r.gross} b />, som: 'eur' }, { k: 'grossPct', l: 'Marge %', r: 1, f: (r) => pc(r.grossPct) }]} />
      </Kaart>}
    </>);
}

function Uitgaven({ st, sub, c }) {
  const v = st.vendors; const mw = st.employees || [];
  const inkoop = v.reduce((a, x) => a + x.total, 0);
  const delen = [...v.slice(0, 6).map((x, i) => [x.name, x.total, ['or', 'cy', 'mg5', 'mg6', 'mg7', 'mg8'][i]]), ...(v.length > 6 ? [['Overige leveranciers', v.slice(6).reduce((a, x) => a + x.total, 0), 'mu2']] : []),
    ...(st.staff ? [['Personeel (uren x kostprijs)', st.staff, 'navy']] : [])];
  const modellen = st.streams.filter((s) => mw.some((m) => m[s.key] > 0));
  return (
    <>
      <div className="mgi-tegels">
        <Tegel icon={PiggyBank} l="Totale uitgaven" n={eur(st.spend)} s={`${pc(st.revenue ? (st.spend * 100) / st.revenue : null)} van de omzet`} k="rd" />
        <Tegel icon={Truck} l="Inkoop bij leveranciers" n={eur(inkoop)} s={`${v.length} leveranciers`} k="or" />
        <Tegel icon={Users} l="Personeel" n={st.staff ? eur(st.staff) : '-'} s={st.staff ? `${nl(mw.length)} medewerkers, uren x kostprijs` : 'stel de kostprijs in (Kostprijzen)'} k="navy" />
        <Tegel icon={Wallet} l="Wat overblijft" n={eur(st.revenue - st.spend)} s="omzet - inkoop - personeel (indicatief)" k={st.revenue - st.spend >= 0 ? 'gr' : 'rd'} />
      </div>
      <div className="mg-raster-2">
        <Kaart icon={PiggyBank} titel="Waar gaat het geld heen?" kleur="rood" uitleg="Inkoop per leverancier (producten en diensten op contracten) en personeelskosten. Vaste lasten (huur, auto's e.d.) staan niet in Autotask.">
          <Donut delen={delen} midden={eur(st.spend)} sub="uitgaven" />
        </Kaart>
        <Kaart icon={Truck} titel="Grootste leveranciers" kleur="oranje"><Staven rijen={v.slice(0, 12).map((x) => [x.name, x.total])} kleur="or" leeg="Geen inkoop in deze periode." /></Kaart>
      </div>
      <Kaart icon={Truck} titel="Inkoop per leverancier" kleur="oranje" uitleg="Producten = inkoop van verkochte producten; diensten = inkoop van terugkerende diensten (naar rato). 'Onbekende leverancier' = geen leverancier in Autotask ingevuld.">
        <DataTabel titel="Inkoop per leverancier" sub={sub} rijen={v.map((x, i) => ({ ...x, id: x.id ?? `v${i}`, top: (x.topItems || []).map((t) => t[0] || t.name || t).join(', ') }))} zoek={['name', 'top']} sort={['total', 'desc']} max={40}
          kolommen={[{ k: 'name', l: 'Leverancier', f: (r) => <b>{r.name}</b> }, { k: 'products', l: 'Producten', r: 1, f: (r) => eur(r.products), som: 'eur' }, { k: 'services', l: 'Diensten', r: 1, f: (r) => eur(r.services), som: 'eur' },
            { k: 'total', l: 'Totaal', r: 1, f: (r) => <b>{eur(r.total)}</b>, som: 'eur' }, { k: 'share', l: 'Aandeel uitgaven', r: 1, f: (r) => pc(r.share) },
            { k: 'customers', l: 'Voor klanten', r: 1 }, { k: 'items', l: 'Artikelen', r: 1 }, { k: 'top', l: 'Meeste inkoop' }]} />
      </Kaart>
      <Kaart icon={Users} titel="Waar gaan de uren van medewerkers heen?" kleur="blauw" uitleg="Uren per verdienmodel; kosten = uren x kostprijs; opbrengst = facturabele uren x tarief.">
        <DataTabel titel="Uren per medewerker per verdienmodel" sub={sub} rijen={mw} zoek={['name']} sort={['hours', 'desc']} max={40}
          kolommen={[{ k: 'name', l: 'Medewerker', f: (r) => <b>{r.name}</b> }, { k: 'hours', l: 'Uren', r: 1, f: (r) => uur(r.hours), som: 'uur' },
            ...modellen.map((s) => ({ k: s.key, l: s.label, r: 1, f: (r) => uur(r[s.key]), som: 'uur' })),
            { k: 'billablePct', l: 'Facturabel %', r: 1, f: (r) => pc(r.billablePct) }, { k: 'revenue', l: 'Opbrengst uren', r: 1, f: (r) => eur(r.revenue), som: 'eur' },
            { k: 'cost', l: 'Kosten', r: 1, f: (r) => (st.hasCost ? eur(r.cost) : '-'), som: st.hasCost ? 'eur' : undefined }]} />
      </Kaart>
      {!st.hasCost && <div className="hint">Personeelskosten ontbreken: <button type="button" className="linkknop" onClick={() => c.instellingen?.()}>stel de kostprijs per uur in</button>.</div>}
    </>);
}

// ================================================================ Sales
export function MgSales({ tabs }) {
  const [p, setP] = usePeriode();
  const c = { ...useCijfers(p) };
  const d = c.d; const sa = d?.financial?.sales; const k = sa?.kpi;
  const [w, setW] = useState(() => lees('mg.sales.tab', 'kansen'));
  const kies = (x) => { setW(x); zet('mg.sales.tab', x); };
  const kpis = k && <>
    <Kpi l="Open pipeline" n={eur(k.pipeline)} s={`${k.open} kansen · gewogen ${eur(k.weighted)}`} />
    <Kpi l="Gewonnen" n={eur(k.wonAmount)} s={`${k.won} kans(en) · marge ${eur(k.wonMargin)}`} />
    <Kpi l="Verloren" n={eur(k.lostAmount)} s={`${k.lost} kans(en)`} kleur={k.lostAmount > k.wonAmount ? '#ffb3a7' : undefined} />
    <Kpi l="Winratio" n={pc(k.winRate)} s={`op bedrag ${pc(k.winRateAmount)}`} />
    <Kpi l="Gem. deal / doorloop" n={eur(k.avgDeal)} s={k.cycle != null ? `${k.cycle} dagen (mediaan)` : 'nog niets gewonnen'} />
    <Kpi l="Nieuw ingevoerd" n={eur(k.createdAmount)} s={`${k.created} kansen in de periode`} />
  </>;
  const sub = d ? `${datumNl(d.from)} t/m ${datumNl(d.to)}` : '';
  const groep = (titel, rijen, extra = []) => (
    <DataTabel titel={titel} sub={sub} rijen={rijen.map((x, i) => ({ ...x, id: x.name ?? i }))} zoek={['name']} sort={['wonAmount', 'desc']} max={30}
      kolommen={[{ k: 'name', l: titel.replace('Sales per ', '').replace(/^./, (x) => x.toUpperCase()), f: (r) => <b>{r.name}</b> }, ...extra,
        { k: 'open', l: 'Open', r: 1, som: 'n' }, { k: 'openAmount', l: 'Open bedrag', r: 1, f: (r) => eur(r.openAmount), som: 'eur' }, { k: 'weighted', l: 'Gewogen', r: 1, f: (r) => eur(r.weighted), som: 'eur' },
        { k: 'created', l: 'Ingevoerd', r: 1, som: 'n' }, { k: 'won', l: 'Gewonnen', r: 1, som: 'n' }, { k: 'wonAmount', l: 'Gewonnen bedrag', r: 1, f: (r) => <b>{eur(r.wonAmount)}</b>, som: 'eur' },
        { k: 'lost', l: 'Verloren', r: 1, som: 'n' }, { k: 'lostAmount', l: 'Verloren bedrag', r: 1, f: (r) => eur(r.lostAmount), som: 'eur' },
        { k: 'winRate', l: 'Winratio', r: 1, f: (r) => pc(r.winRate) }, { k: 'avgDeal', l: 'Gem. deal', r: 1, f: (r) => (r.avgDeal != null ? eur(r.avgDeal) : '-') },
        { k: 'cycle', l: 'Doorloop', r: 1, f: (r) => (r.cycle != null ? `${r.cycle} d` : '-') }]} />);
  const SUB = [['kansen', 'Alle kansen', Handshake, sa?.rows?.length], ['wie', 'Per verkoper', Users, sa?.owners?.length], ['fase', 'Per fase en bron', Target, sa?.stages?.length],
    ['klant', 'Per klant', Building2, sa?.companies?.length], ['tijd', 'Verloop en verwachting', BarChart3, sa?.forecast?.length]];
  return (
    <>
      <Hero titel="Sales" sub="pipeline, gewonnen en verloren kansen, verkopers en verwachting" tabs={tabs} p={p} setP={setP} c={c} deel="financieel" kpis={kpis} />
      {!sa ? <Wacht c={c} /> : sa.error ? <Kaart><div className="hint" style={{ color: 'var(--rd)' }}>{sa.error}</div></Kaart> : (
        <div style={{ opacity: c.oud || c.s?.busy ? 0.6 : 1, transition: 'opacity .2s' }}>
          <div className="mgi-tegels mgi-tegels-6">
            <Tegel icon={Clock} l="Over de sluitdatum" n={nl(k.overdue)} s={k.overdue ? eur(k.overdueAmount) : 'alles op tijd'} k={k.overdue ? 'or' : 'gr'} />
            <Tegel icon={AlertTriangle} l="Langer dan 90 dagen open" n={nl(k.stale)} s="bijwerken of afsluiten" k={k.stale ? 'or' : 'gr'} />
            <Tegel icon={Handshake} l="Sales aan zet" n={nl(k.actionSales)} s="offerte maken, versturen, opvolgen" k={k.actionSales ? 'pa' : 'gr'} />
            <Tegel icon={Users} l="Wacht op de klant" n={nl(k.waitCustomer)} s="bijv. offerte ter ondertekening" k="cy" />
            <Tegel icon={Trophy} l="Nieuwe klanten gewonnen" n={nl(k.newCustomersWon)} s={eur(k.newCustomersAmount)} k="gr" />
            <Tegel icon={TrendingUp} l="Verwacht komend kwartaal" n={eur(k.nextQuarter)} s="gewogen, op verwachte sluitdatum" k="navy" />
          </div>
          <Kaart icon={TrendingUp} titel="Wat valt op?" kleur="rood"><Inzichten lijst={sa.insights} /></Kaart>
          <div className="vr-tabs mgv-sub" role="tablist">
            {SUB.map(([x, l, I, n]) => <button key={x} type="button" className={w === x ? 'on' : ''} onClick={() => kies(x)}><I size={16} /> {l} <span>{n ?? ''}</span></button>)}
          </div>
          {w === 'kansen' && <Kaart icon={Handshake} titel="Alle kansen" kleur="blauw" uitleg="Open kansen (stand van nu) en kansen die in de periode zijn ingevoerd, gewonnen of verloren. Klik op een regel voor het bedrijf.">
            <DataTabel titel="Saleskansen" sub={sub} rijen={sa.rows} zoek={['title', 'company', 'owner', 'next']} sort={['amount', 'desc']} max={50} onRij={(r) => r.companyId != null && openBedrijf(r.companyId)}
              weergaven={[['std', 'Standaard'], ['geld', 'Bedragen'], ['tijd', 'Datums en doorloop']]}
              filters={[{ k: 'status', l: 'Status', opties: opties(sa.rows, 'status'), fn: fGelijk('status') }, { k: 'owner', l: 'Verkoper', opties: opties(sa.rows, 'owner'), fn: fGelijk('owner') },
                { k: 'stage', l: 'Fase', opties: opties(sa.rows, 'stage'), fn: fGelijk('stage') }, { k: 'source', l: 'Bron', opties: opties(sa.rows, 'source'), fn: fGelijk('source') },
                { k: 'customerType', l: 'Klant', opties: opties(sa.rows, 'customerType'), fn: fGelijk('customerType') },
                { k: 'x', l: 'Aandacht', opties: [['overdue', 'Over de sluitdatum'], ['sales', 'Sales aan zet'], ['klant', 'Wacht op klant'], ['oud', 'Langer dan 90 dagen open'], ['nieuw', 'Ingevoerd in periode']],
                  fn: (r, v) => (v === 'overdue' ? r.overdue : v === 'sales' ? r.wait === 'sales' : v === 'klant' ? r.wait === 'klant' : v === 'oud' ? r.kind === 'open' && r.age > 90 : r.createdInPeriod) }]}
              kolommen={[{ k: 'title', l: 'Kans', f: (r) => <b>{r.title}</b> }, { k: 'company', l: 'Klant' }, { k: 'owner', l: 'Verkoper', w: ['std', 'tijd'] },
                { k: 'status', l: 'Status', f: (r) => <span className={`mgv-st mgv-st-${r.kind}`}>{r.status}</span> }, { k: 'stage', l: 'Fase', w: ['std'] }, { k: 'source', l: 'Bron', w: ['std'] },
                { k: 'next', l: 'Volgende stap', f: (r) => (r.next ? <span style={r.wait === 'sales' ? { color: 'var(--pa, #7a4fd6)', fontWeight: 700 } : undefined}>{r.next}</span> : '-'), w: ['std'] },
                { k: 'amount', l: 'Bedrag', r: 1, f: (r) => eur(r.amount), som: 'eur' }, { k: 'cost', l: 'Kosten', r: 1, f: (r) => eur(r.cost), som: 'eur', w: ['geld'] },
                { k: 'margin', l: 'Marge', r: 1, f: (r) => <Geld v={r.margin} />, som: 'eur', w: ['geld'] }, { k: 'probability', l: 'Kans %', r: 1, f: (r) => pc(r.probability), w: ['std', 'geld'] },
                { k: 'weighted', l: 'Gewogen', r: 1, f: (r) => eur(r.weighted), som: 'eur', w: ['std', 'geld'] },
                { k: 'created', l: 'Ingevoerd', f: (r) => datumNl(r.created), w: ['tijd'] }, { k: 'expected', l: 'Verwacht', f: (r) => <span style={r.overdue ? { color: 'var(--rd)', fontWeight: 700 } : undefined}>{datumNl(r.expected)}</span>, w: ['std', 'tijd'] },
                { k: 'closed', l: 'Gesloten', f: (r) => datumNl(r.closed), w: ['tijd'] }, { k: 'age', l: 'Leeftijd', r: 1, f: (r) => (r.age != null ? `${r.age} d` : '-'), w: ['tijd'] },
                { k: 'cycle', l: 'Doorloop', r: 1, f: (r) => (r.cycle != null ? `${r.cycle} d` : '-'), w: ['tijd'] }]} />
          </Kaart>}
          {w === 'wie' && <>
            <div className="mg-raster-2">
              <Kaart icon={Trophy} titel="Gewonnen per verkoper" kleur="groen"><Staven rijen={sa.owners.map((x) => [x.name, x.wonAmount])} kleur="gr" /></Kaart>
              <Kaart icon={Handshake} titel="Open pipeline per verkoper (gewogen)" kleur="cyaan"><Staven rijen={sa.owners.map((x) => [x.name, x.weighted])} kleur="cy" /></Kaart>
            </div>
            <Kaart icon={Users} titel="Per verkoper" kleur="blauw">{groep('Sales per verkoper', sa.owners)}</Kaart>
          </>}
          {w === 'fase' && <>
            <div className="mg-raster-2">
              <Kaart icon={Target} titel="Open pipeline per fase" kleur="cyaan"><Staven rijen={sa.stages.map((x) => [x.name, x.openAmount])} kleur="cy" /></Kaart>
              <Kaart icon={Trophy} titel="Gewonnen per bron" kleur="groen"><Staven rijen={sa.sources.map((x) => [x.name, x.wonAmount])} kleur="gr" /></Kaart>
            </div>
            <Kaart icon={Target} titel="Per fase" kleur="blauw">{groep('Sales per fase', sa.stages)}</Kaart>
            <Kaart icon={TrendingUp} titel="Per bron (waar komen de kansen vandaan?)" kleur="paars">{groep('Sales per bron', sa.sources)}</Kaart>
            <Kaart icon={Building2} titel="Nieuwe en bestaande klanten" kleur="cyaan">{groep('Sales per soort klant', sa.customerTypes)}</Kaart>
          </>}
          {w === 'klant' && <Kaart icon={Building2} titel="Per klant" kleur="blauw">{groep('Sales per klant', sa.companies)}</Kaart>}
          {w === 'tijd' && <>
            <Kaart icon={BarChart3} titel="Ingevoerd, gewonnen en verloren per maand" kleur="blauw">
              <Kolommen labels={sa.months.map((x) => x.label)} reeksen={[{ naam: 'Ingevoerd', kleur: 'cy', waarden: sa.months.map((x) => x.createdAmount) }, { naam: 'Gewonnen', kleur: 'gr', waarden: sa.months.map((x) => x.wonAmount) },
                { naam: 'Verloren', kleur: 'rd', waarden: sa.months.map((x) => x.lostAmount) }]} hoogte={230} waarden={false} />
              <DataTabel titel="Sales per maand" sub={sub} rijen={sa.months.map((x) => ({ ...x, id: x.key }))} sort={['key', 'asc']}
                kolommen={[{ k: 'key', l: 'Maand', f: (x) => x.label }, { k: 'created', l: 'Ingevoerd', r: 1, som: 'n' }, { k: 'createdAmount', l: 'Bedrag ingevoerd', r: 1, f: (x) => eur(x.createdAmount), som: 'eur' },
                  { k: 'won', l: 'Gewonnen', r: 1, som: 'n' }, { k: 'wonAmount', l: 'Bedrag gewonnen', r: 1, f: (x) => <b>{eur(x.wonAmount)}</b>, som: 'eur' },
                  { k: 'lost', l: 'Verloren', r: 1, som: 'n' }, { k: 'lostAmount', l: 'Bedrag verloren', r: 1, f: (x) => eur(x.lostAmount), som: 'eur' }]} />
            </Kaart>
            <Kaart icon={TrendingUp} titel="Verwachting: open kansen per verwachte sluitmaand" kleur="groen" uitleg="Gewogen = bedrag x kans %. Kansen zonder sluitdatum tellen niet mee.">
              <Kolommen labels={sa.forecast.map((x) => x.label)} reeksen={[{ naam: 'Bedrag', kleur: 'cy', waarden: sa.forecast.map((x) => x.amount) }, { naam: 'Gewogen', kleur: 'navy', waarden: sa.forecast.map((x) => x.weighted) }]} hoogte={210} />
              <DataTabel titel="Verwachting sales" sub="stand van nu" rijen={sa.forecast.map((x) => ({ ...x, id: x.key }))} sort={['key', 'asc']}
                kolommen={[{ k: 'key', l: 'Maand', f: (x) => x.label }, { k: 'n', l: 'Kansen', r: 1, som: 'n' }, { k: 'amount', l: 'Bedrag', r: 1, f: (x) => eur(x.amount), som: 'eur' }, { k: 'weighted', l: 'Gewogen', r: 1, f: (x) => <b>{eur(x.weighted)}</b>, som: 'eur' }]} />
            </Kaart>
          </>}
        </div>)}
    </>);
}
