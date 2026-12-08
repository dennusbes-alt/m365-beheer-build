// Facturatie (alleen wie facturen goedkeurt), v2.124: alles wat Justdata zelf factureert, per klant per maand.
// 1. producten (ticket en project, ook onder Full Service), 2. uurtje factuurtje, 3. vaste prijs-tickets en 4. vaste prijs-projecten
// (pas als het ticket/project is afgerond, tot dan 'loopt nog'), 5. abonnementswijzigingen apart (factureert de app niet).
// Per klant één totaalfactuur, of onderdelen (ticket / project / vaste prijs) los of deels samen. Per factuur: goedkeuren ->
// in Exact -> 'Verwerkt in Exact' -> PDF. Regels: niet factureren (€ 0) of afkeuren (terug naar de medewerker).
import { Fragment, Suspense, lazy, useEffect, useState } from 'react';
import { ArrowLeftRight, Ban, CheckCircle2, Clock, Euro, Hourglass, ChevronDown, ChevronRight, Download, FileText, History, Layers, Package, Receipt, RefreshCw, Scissors, ThumbsDown, Undo2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, SubNav, csv, Kies } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { Kpi } from './Rijk.jsx';
import { openTicket } from './store.jsx';

const eur = (v) => `€ ${nl(v, 2)}`;
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');
const fouten = (x, wat) => {
  if (!x) return false;
  if (x.failed || (x.errors || []).length) toast(`${x.ok} ${wat}, ${x.failed || x.errors.length} niet gelukt: ${(x.errors || []).join('; ').slice(0, 300)}`, 'e');
  else toast(`${x.ok} ${wat}.`, 'g');
  return x.ok > 0;
};
const openProject = (id) => id && window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: id } }));
const goedF = (f) => f.approved && !f.approved.changed;

const Maandwijzigingen = lazy(() => import('./Wijzigingen.jsx'));

// Twee onderdelen: wat de app factureert (producten, uurtje factuurtje, vaste prijs) en de abonnementswijzigingen (licenties,
// telefonie, pakketten en abonnementen die op contracten zijn gewijzigd en in Exact moeten; die factureert de app niet).
export default function Facturatie() {
  const [deel, setDeel] = useState(() => { try { return localStorage.getItem('fa.deel') || 'uren'; } catch { return 'uren'; } });
  const kies = (k) => { setDeel(k); try { localStorage.setItem('fa.deel', k); } catch { /* geen opslag */ } };
  return (
    <>
      <SubNav los value={deel} onChange={kies} items={[['uren', 'Facturen: producten, uren en vaste prijs', Receipt],
        ['mw', 'Abonnementswijzigingen (Exact)', ArrowLeftRight, 0, 'Licentie-, telefonie-, pakket- en abonnementswijzigingen per maand: inzien en in Exact verwerken (de app factureert ze niet)']]} />
      {deel === 'mw' ? <div className="mg klanten breed"><div className="mg-hero" style={{ marginTop: 0 }}><div className="mg-top"><div><h2>Abonnementswijzigingen</h2>
        <div className="mg-sub">Wat er op contracten bij of af ging (licenties, telefonie, pakketten, abonnementen) en nieuwe contracten uit Sales, om in Exact te verwerken · de app factureert deze niet · afvinken als verwerkt; tickets gaan dan van Ready to Invoice naar Complete</div></div></div></div>
        <Suspense fallback={<Loading text="Laden..." />}><Maandwijzigingen /></Suspense></div> : <FacturatieUren />}
    </>);
}

function FacturatieUren() {
  const [d, setD] = useState(null);
  const [periode, setPeriode] = useState('prev');   // standaard de vorige maand (op 1 november: oktober)
  const [open, setOpen] = useState({});
  const [q, setQ] = useState('');
  const [toon, setToon] = useState('alle');
  const [hist, setHist] = useState(false);
  const [kSel, setKSel] = useState([]);   // gekozen klanten
  const [lSel, setLSel] = useState([]);   // gekozen regels (over alle klanten)
  const [aSel, setASel] = useState([]);   // gekozen afgekeurde regels
  const laad = (fresh, pr = periode) => api('fa.overzicht', { period: pr, fresh: !!fresh }, { quiet: true }).then((x) => { setD(x); setKSel([]); setLSel([]); setASel([]); })
    .catch((e) => setD({ error: e.message, customers: [] }));
  useEffect(() => { laad(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const maanden = (() => {   // vorige maand, deze maand, daarna 10 maanden terug
    const NL = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december'];
    const nu = new Date(); const uit = [];
    for (let i = 0; i <= 11; i += 1) {
      const d0 = new Date(nu.getFullYear(), nu.getMonth() - i, 1);
      const code = `${d0.getFullYear()}-${String(d0.getMonth() + 1).padStart(2, '0')}`;
      uit.push([i === 1 ? 'prev' : i === 0 ? 'cur' : code, `${NL[d0.getMonth()]} ${d0.getFullYear()}${i === 1 ? ' (vorige maand)' : i === 0 ? ' (deze maand, loopt nog)' : ''}`]);
    }
    return [uit[1], uit[0], ...uit.slice(2)];
  })();

  const hero = (inhoud) => (
    <div className="mg-hero" style={{ marginTop: 0 }}>
      <div className="mg-top">
        <div><h2>Facturatie</h2><div className="mg-sub">Producten, uurtje factuurtje en vaste prijzen per klant t/m {d?.period ? d.period.label : 'de maand'}, nog niet gefactureerd · per klant één totaalfactuur of onderdelen los · goedkeuren, in Exact zetten en afvinken{d && d.at ? ` · stand ${d.at}` : ''}</div></div>
        <div className="mg-acties">
          <select value={periode} onChange={(e) => { setPeriode(e.target.value); setD(null); laad(false, e.target.value); }} style={{ width: 'auto' }}>
            {maanden.map(([v, l]) => <option key={v} value={v}>Factureren t/m {l}</option>)}
          </select>
          {d && d.customers && d.customers.length > 0 && <Btn icon={Download} onClick={() => exporteer(d)}>CSV</Btn>}
          <Btn icon={History} onClick={() => setHist(!hist)}>Verwerkt</Btn>
          <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        </div>
      </div>
      {inhoud}
    </div>);
  if (!d) return <div className="mg klanten breed">{hero(null)}<Loading text="Te factureren producten, uren en vaste prijzen ophalen uit Autotask..." /></div>;
  const t = d.totals || { customers: 0, subtotal: 0, total: 0, hours: 0, approved: 0, invoices: 0 };
  const goed = (k) => k.invoices.every(goedF);
  const lijst = (d.customers || []).filter((k) => (toon === 'alle' ? true : toon === 'goed' ? goed(k) : !goed(k)))
    .filter((k) => !q || k.name.toLowerCase().includes(q.toLowerCase()));
  const alleRegels = (d.customers || []).flatMap((k) => k.lines.map((l) => ({ ...l, company: k.name })));
  const gekozenRegels = alleRegels.filter((l) => lSel.includes(l.id));
  const gekozenKlanten = (d.customers || []).filter((k) => kSel.includes(k.id));

  const goedkeuren = async (paren, undo) => {   // paren: [{k, f}]
    const x = await act('fa.goedkeuren', { invoices: paren.map(({ k, f }) => ({ companyId: k.id, n: f.n })), period: periode, undo: !!undo },
      { msg: undo ? 'Goedkeuring intrekken...' : `${paren.length} factuur/facturen goedkeuren...` });
    if (x) { toast(undo ? `Goedkeuring van ${paren.length} factuur/facturen ingetrokken.` : `${paren.length} factuur/facturen goedgekeurd: ${eur(paren.reduce((s, p) => s + p.f.total, 0))}.`, 'g'); laad(true); }
  };
  const verwerkt = async (k, f) => {
    const r = await openModal((close) => <Verwerkt k={k} f={f} close={close} />);
    if (!r) return;
    const x = await act('fa.verwerkt', { companyId: k.id, n: f.n, period: periode, ...r }, { msg: 'Afvinken...' });
    if (x) { toast(`${k.name} (${f.label}) afgevinkt als verwerkt in Exact${x.closed ? `; ${x.closed} ticket(s) op Complete` : ''}.`, 'g'); if ((x.errors || []).length) toast(x.errors.join('; ').slice(0, 300), 'e'); laad(true); }
  };
  const verwerktBulk = async (ks) => {
    const paren = ks.flatMap((k) => k.invoices.filter(goedF).map((f) => ({ k, f })));
    if (!paren.length) { toast('Keur de facturen van de gekozen klanten eerst goed.', 'e'); return; }
    const niet = ks.reduce((s, k) => s + k.invoices.filter((f) => !goedF(f)).length, 0);
    const r = await openModal((close) => <VerwerktBulk paren={paren} niet={niet} close={close} />);
    if (!r) return;
    if (fouten(await act('fa.verwerkt', { invoices: paren.map(({ k, f }) => ({ companyId: k.id, n: f.n })), period: periode, ...r }, { msg: `${paren.length} factuur/facturen afvinken...` }), 'factuur/facturen verwerkt in Exact')) laad(true);
  };
  const pdf = (k, f) => act('fa.pdf', { companyId: k.id, period: periode, ...(f ? { n: f.n } : {}) }, { msg: 'Factuurspecificatie opstellen...' });
  const indeling = async (k, body) => {
    if (k.invoices.some((f) => f.approved) && !await ask(`De indeling van ${k.name} wijzigen? De goedkeuringen van deze klant voor deze maand vervallen (de facturen veranderen).`, 'Wijzigen')) return;
    if (await act('fa.indeling', { companyId: k.id, period: periode, ...body }, { msg: 'Facturen indelen...' })) laad(true);
  };
  const naarFactuur = (k, g, n) => indeling(k, { assign: { [g.key]: n } });
  const terug = async (b) => {
    if (!await ask(`De factuur van ${b.name}${b.label ? ` (${b.label})` : ''}, ${eur(b.total)}, verwerkt ${b.at.replace('T', ' ')}, terugzetten in de lijst?${(b.groups || []).length && String(b.label || '').includes('vaste prijs') ? ' Een vaste prijs blijft in Autotask op gefactureerd staan; zet die daar zelf terug als dat nodig is.' : ''}`, 'Terugzetten')) return;
    if (await act('fa.terug', { id: b.id }, { msg: 'Terugzetten...' })) { toast('Teruggezet in de lijst.', 'g'); laad(true); }
  };
  const nul = async (regels) => {
    const r = await openModal((close) => <Reden titel={`${regels.length} regel(s) niet factureren (€ 0)`} regels={regels} verplicht={false} mail={false}
      uitleg="De regels gaan in Autotask op niet-factureerbaar (de tijd blijft geregistreerd, het bedrag wordt € 0). Bijvoorbeeld voor testregistraties of werk dat niet gefactureerd wordt. Terug te draaien onderaan bij 'Niet gefactureerd'."
      knop="Niet factureren" close={close} />);
    if (!r) return;
    if (fouten(await act('fa.nul', { period: periode, ids: regels.map((l) => l.id), reason: r.reason }, { msg: 'Niet factureren...' }), 'regel(s) niet gefactureerd (€ 0)')) laad(true);
  };
  const afkeuren = async (regels) => {
    const tijd = regels.filter((l) => l.kind === 'hours');
    if (!tijd.length) { toast('Alleen tijdregels kun je afkeuren; een product haal je eraf met Niet factureren.', 'e'); return; }
    const r = await openModal((close) => <Reden titel={`${tijd.length} tijdregel(s) afkeuren`} regels={tijd} verplicht mail
      uitleg="De regels gaan van de factuur af en de medewerker krijgt een e-mail met de reden. Past de medewerker de tijd of de omschrijving aan, dan komen ze vanzelf terug in de lijst (gemarkeerd als gecorrigeerd)."
      knop="Afkeuren" close={close} />);
    if (!r) return;
    const x = await act('fa.afkeuren', { period: periode, ids: tijd.map((l) => l.id), reason: r.reason, mail: r.mail }, { msg: 'Afkeuren...' });
    if (x) {
      toast(`${x.ok} regel(s) afgekeurd${x.mailed ? `; ${x.mailed} medewerker(s) gemaild` : ''}.`, 'g');
      if ((x.mailErrors || []).length) toast(`E-mail niet verstuurd: ${x.mailErrors.join('; ').slice(0, 300)}`, 'e');
      laad(true);
    }
  };
  const afkeurTerug = async (ids) => { if (fouten(await act('fa.afkeuren.terug', { ids }, { msg: 'Intrekken...' }), 'regel(s) terug in de lijst')) laad(true); };
  const nulTerug = async (x) => {
    if (!await ask(`${x.ref || ''} ${x.title || ''} weer factureerbaar maken?`, 'Terugdraaien')) return;
    if (await act('fa.nul.terug', { id: x.id }, { msg: 'Terugdraaien...' })) { toast('Weer factureerbaar.', 'g'); laad(true); }
  };
  const somKlanten = gekozenKlanten.reduce((s, k) => s + k.total, 0);
  const somRegels = gekozenRegels.reduce((s, l) => s + l.amount, 0);
  const nogGoed = (t.invoices || 0) - (t.approved || 0);

  const status = (k) => {
    const n = k.invoices.length; const ok = k.invoices.filter(goedF).length;
    if (ok === n) return <Chip k="g" title={k.invoices.map((f) => `${f.label}: ${f.approved.by} ${String(f.approved.at || '').replace('T', ' ')}`).join('\n')}>{n > 1 ? `${n} facturen goedgekeurd` : `goedgekeurd · ${k.invoices[0].approved.by}`}</Chip>;
    if (k.invoices.some((f) => f.approved && f.approved.changed)) return <Chip k="o" title="Er zijn regels bijgekomen of weggevallen sinds de goedkeuring">gewijzigd na goedkeuring</Chip>;
    if (ok) return <Chip k="o">{ok} van {n} goedgekeurd</Chip>;
    return <Chip k="mu">{n > 1 ? `${n} facturen · nog goedkeuren` : 'nog goedkeuren'}</Chip>;
  };

  return (
    <div className="mg klanten breed">
      {hero(
        <div className="rk-kpis">
          <Kpi icon={Euro} n={eur(t.subtotal)} l={`Te factureren${d.period ? ` t/m ${d.period.label}` : ''}`} s={`${eur(t.total)} incl. btw · ${nl(t.invoices || 0)} factuur/facturen`} k="c" on={toon === 'alle'} onClick={() => setToon('alle')} />
          <Kpi icon={Clock} n={eur(t.hoursAmount || 0)} l="Uurtje factuurtje" s={`${nl(t.hours, 1)} uur buiten contract`} k="b" />
          <Kpi icon={Package} n={eur(t.products || 0)} l="Producten" s="ticket en project, ook onder Full Service" k="b" />
          <Kpi icon={Layers} n={eur(t.fixed || 0)} l="Vaste prijs (afgerond)" s={t.running ? `${eur(t.running)} loopt nog` : 'ticket of project klaar'} k="b" />
          <Kpi icon={Hourglass} n={nl(Math.max(0, nogGoed))} l="Nog goedkeuren" s={`van ${nl(t.invoices || 0)} factuur/facturen`} k={nogGoed > 0 ? 'o' : 'g'} on={toon === 'open'} onClick={() => setToon(toon === 'open' ? 'alle' : 'open')} />
          <Kpi icon={CheckCircle2} n={nl(t.approved)} l="Goedgekeurd" s="nog naar Exact" k="g" on={toon === 'goed'} onClick={() => setToon(toon === 'goed' ? 'alle' : 'goed')} />
          {(d.rejected || []).length > 0 && <Kpi icon={ThumbsDown} n={d.rejected.length} l="Afgekeurd" s="wacht op de medewerker" k="r" />}
        </div>)}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.postedKnown === false && <Msg kind="warn">Autotask gaf niet door welke uren al zijn goedgekeurd en geboekt (BillingItems); er kunnen al gefactureerde uren tussen staan.</Msg>}
      {d.postedKnown !== false && d.postedHours > 0 && <div className="hint" style={{ margin: '0 0 10px' }}>Niet getoond: {nl(d.postedHours, 1)} uur die in Autotask al is goedgekeurd en geboekt (Approve and Post) of gefactureerd.</div>}
      {t.earlier > 0 && <div className="hint" style={{ margin: '0 0 10px' }}>{t.earlier} regel(s) uit een eerdere maand die nog niet zijn verwerkt (open posten, tot {d.carryMonths || 3} maanden terug), gemarkeerd met 'uit &lt;maand&gt;'.</div>}
      <div className="hint" style={{ margin: '0 0 8px' }}>Werkwijze: goedkeuren, factuur in Exact maken en 'Verwerkt in Exact' afvinken. Daarna één keer per maand in Autotask Approve &amp; Post t/m het einde van die maand.</div>
      {(d.waiting || []).length > 0 && <div className="hint" style={{ margin: '0 0 10px' }}>{d.waiting.length} tijdregel(s) wachten nog op de tijdgoedkeuring en staan daarom niet op de facturen (onderaan, 'Wacht op tijdgoedkeuring'). Ze komen vanzelf op een factuur zodra de week van de medewerker is goedgekeurd.</div>}

      {hist && (
        <div className="mg-kaart">
          <h3><span><History size={17} />Verwerkt in Exact (laatste 40)</span></h3>
          {(d.history || []).length ? (
            <table style={{ width: '100%' }}>
              <thead><tr><th>Klant</th><th>Factuur</th><th>Periode</th><th>Verwerkt</th><th>Door</th><th>Factuurnummer</th><th style={{ textAlign: 'right' }}>Totaal</th><th /></tr></thead>
              <tbody>{d.history.map((b) => (
                <tr key={b.id}><td><b>{b.name}</b></td><td>{b.label || 'Totaalfactuur'}</td><td>{b.period || ''}</td><td>{b.at.replace('T', ' ')}</td><td>{b.by}</td><td>{b.ref || '-'}</td><td style={{ textAlign: 'right' }}>{eur(b.total)}</td>
                  <td style={{ textAlign: 'right' }}><Btn s icon={Undo2} onClick={() => terug(b)}>Terugzetten</Btn></td></tr>))}</tbody>
            </table>) : <div className="hint">Nog niets verwerkt.</div>}
        </div>)}

      <div className="mg-kaart">
        <div className="headrow" style={{ marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
          <div className="btns">
            {[['alle', `Alle (${(d.customers || []).length})`], ['open', 'Nog goedkeuren'], ['goed', 'Goedgekeurd, nog naar Exact']].map(([k, l]) => (
              <Kies key={k} on={toon === k} onClick={() => setToon(k)}>{l}</Kies>))}
          </div>
          <div style={{ width: 260 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /></div>
        </div>
        {kSel.length > 0 && (
          <div className="sdq-bulk"><b>{kSel.length} klant(en) · {eur(somKlanten)}</b>
            <Btn s v="p" icon={CheckCircle2} onClick={() => goedkeuren(gekozenKlanten.flatMap((k) => k.invoices.filter((f) => !goedF(f)).map((f) => ({ k, f }))))} disabled={gekozenKlanten.every(goed)}>Alle facturen goedkeuren</Btn>
            <Btn s icon={Undo2} onClick={() => goedkeuren(gekozenKlanten.flatMap((k) => k.invoices.filter((f) => f.approved).map((f) => ({ k, f }))), true)} disabled={!gekozenKlanten.some((k) => k.invoices.some((f) => f.approved))}>Goedkeuring intrekken</Btn>
            <Btn s icon={Receipt} onClick={() => verwerktBulk(gekozenKlanten)} disabled={!gekozenKlanten.some((k) => k.invoices.some(goedF))}>Verwerkt in Exact</Btn>
            <Btn s icon={X} onClick={() => setKSel([])}>Selectie opheffen</Btn></div>)}
        {lSel.length > 0 && (
          <div className="sdq-bulk"><b>{lSel.length} regel(s) · {eur(somRegels)}</b>
            <Btn s icon={Ban} onClick={() => nul(gekozenRegels.filter((l) => l.kind !== 'fixed'))} disabled={gekozenRegels.every((l) => l.kind === 'fixed')} title="Niet factureren: in Autotask niet-factureerbaar, bedrag € 0">Niet factureren (€ 0)</Btn>
            <Btn s v="d" icon={ThumbsDown} onClick={() => afkeuren(gekozenRegels)} title="Inhoud onduidelijk of klopt niet: terug naar de medewerker met de reden">Afkeuren</Btn>
            <Btn s icon={X} onClick={() => setLSel([])}>Selectie opheffen</Btn></div>)}
        <table style={{ width: '100%' }}>
          <thead><tr><th style={{ width: 26 }}><AllesVink ids={lijst.map((k) => k.id)} value={kSel} onChange={setKSel} label="" style={{ margin: 0 }} /></th><th style={{ width: 22 }} /><th>Klant</th><th style={{ textAlign: 'right' }}>Uren</th><th style={{ textAlign: 'right' }}>Excl. btw</th>
            <th style={{ textAlign: 'right' }}>Incl. btw</th><th>Status</th><th style={{ textAlign: 'right' }}>Acties</th></tr></thead>
          <tbody>{lijst.map((k) => (
            <Fragment key={k.id}>
              <tr className="klikrij" onClick={() => setOpen({ ...open, [k.id]: !open[k.id] })}>
                <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={kSel.includes(k.id)} onChange={(e) => setKSel((s) => (e.target.checked ? [...s, k.id] : s.filter((x) => x !== k.id)))} /></td>
                <td>{open[k.id] ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</td>
                <td><b>{k.name}</b><div className="hint" style={{ margin: 0 }}>{k.groups.length === 1 ? '1 onderdeel' : `${k.groups.length} onderdelen`}: {k.groups.map((g) => g.type.toLowerCase()).filter((x, i, a) => a.indexOf(x) === i).join(', ')} · {k.invoices.length > 1 ? `${k.invoices.length} facturen` : 'totaalfactuur'}
                  {k.earlierLines ? ` · ${k.earlierLines} uit eerdere maand` : ''}{k.noRate ? ` · ${k.noRate} zonder tarief` : ''}{k.lines.some((l) => l.corrected) ? ' · gecorrigeerd na afkeuren' : ''}</div></td>
                <td style={{ textAlign: 'right' }}>{nl(k.hours, 2)}</td>
                <td style={{ textAlign: 'right' }}>{eur(k.subtotal)}</td>
                <td style={{ textAlign: 'right' }}><b style={{ fontSize: 15 }}>{eur(k.total)}</b></td>
                <td>{status(k)}</td>
                <td style={{ textAlign: 'right' }} onClick={(e) => e.stopPropagation()}>
                  <div className="btns" style={{ justifyContent: 'flex-end', margin: 0 }}>
                    {k.invoices.length === 1 && <Btn s icon={FileText} onClick={() => pdf(k, k.invoices[0])} title="Factuurspecificatie als PDF">PDF</Btn>}
                    {k.invoices.length === 1 && (!goedF(k.invoices[0]) ? <Btn s v="p" icon={CheckCircle2} onClick={() => goedkeuren([{ k, f: k.invoices[0] }])}>Goedkeuren</Btn>
                      : <><Btn s icon={Undo2} onClick={() => goedkeuren([{ k, f: k.invoices[0] }], true)} title="Goedkeuring intrekken" />
                        <Btn s v="p" icon={Receipt} onClick={() => verwerkt(k, k.invoices[0])}>Verwerkt in Exact</Btn></>)}
                    {k.invoices.length > 1 && <Btn s onClick={() => setOpen({ ...open, [k.id]: true })}>{k.invoices.length} facturen bekijken</Btn>}
                  </div>
                </td>
              </tr>
              {open[k.id] && (
                <tr><td /><td colSpan={7} style={{ background: 'var(--bg)' }}>
                  <KlantFacturen k={k} lSel={lSel} setLSel={setLSel} goedkeuren={goedkeuren} verwerkt={verwerkt} pdf={pdf} indeling={indeling} naarFactuur={naarFactuur} nul={nul} afkeuren={afkeuren} />
                </td></tr>)}
            </Fragment>))}</tbody>
        </table>
        {!lijst.length && <div className="hint" style={{ padding: 10 }}>{(d.customers || []).length ? 'Geen klanten in deze selectie.' : 'Er staat niets klaar om te factureren.'}</div>}
      </div>

      {(d.running || []).length > 0 && (
        <div className="mg-kaart">
          <h3><span><Hourglass size={17} />Vaste prijs, loopt nog ({d.running.length} · {eur(d.totals.running)})</span></h3>
          <div className="hint" style={{ marginTop: 0 }}>Afspraak: een vaste prijs wordt gefactureerd als het werk klaar is. Zodra het ticket of project is afgerond, staat de vaste prijs hierboven bij de klant.</div>
          <table style={{ width: '100%' }}>
            <thead><tr><th>Klant</th><th>Via</th><th>Contract</th><th style={{ textAlign: 'right' }}>Vaste prijs</th><th>Stand</th></tr></thead>
            <tbody>{d.running.map((x) => (
              <tr key={x.id}><td><b>{x.company}</b></td>
                <td>{x.ticketId ? <button className="linkknop" onClick={() => openTicket(x.ticketId)}>{x.ref}</button> : x.projectId ? <button className="linkknop" onClick={() => openProject(x.projectId)}>Project {x.ref}</button> : x.ref}
                  <div className="hint" style={{ margin: 0 }}>{x.title}</div></td>
                <td>{x.contract}</td><td style={{ textAlign: 'right' }}>{eur(x.amount)}</td><td><Chip k="o">{x.reason}</Chip></td></tr>))}</tbody>
          </table>
        </div>)}

      {(d.waiting || []).length > 0 && (
        <div className="mg-kaart">
          <h3><span><Clock size={17} />Wacht op tijdgoedkeuring ({d.waiting.length} · {eur(d.waiting.reduce((s, x) => s + x.amount, 0))})</span></h3>
          <div className="hint" style={{ marginTop: 0 }}>De week van de medewerker is nog niet goedgekeurd (Servicedesk &gt; Tijd goedkeuren). Deze regels staan niet op de facturen hierboven en komen vanzelf terug zodra de week is goedgekeurd.</div>
          <table style={{ width: '100%' }}>
            <thead><tr><th>Datum</th><th>Klant</th><th>Ticket</th><th>Medewerker</th><th>Werkzaamheden</th><th style={{ textAlign: 'right' }}>Uren</th><th style={{ textAlign: 'right' }}>Bedrag</th></tr></thead>
            <tbody>{d.waiting.map((x) => (
              <tr key={x.id}><td>{datum(x.date)}</td><td>{x.company}</td>
                <td>{x.ticketId ? <button className="linkknop" onClick={() => openTicket(x.ticketId)}>{x.ref}</button> : x.ref} <span className="hint" style={{ margin: 0 }}>{x.title}</span></td>
                <td>{x.employee}</td><td>{x.notes}</td><td style={{ textAlign: 'right' }}>{nl(x.hours, 2)}</td><td style={{ textAlign: 'right' }}>{eur(x.amount)}</td></tr>))}</tbody>
          </table>
        </div>)}

      {(d.rejected || []).length > 0 && (
        <div className="mg-kaart">
          <h3><span><ThumbsDown size={17} />Afgekeurd, wacht op de medewerker ({d.rejected.length})</span></h3>
          <div className="hint" style={{ marginTop: 0 }}>Staan niet op de factuur. Past de medewerker tijd of omschrijving aan, dan komen ze vanzelf terug in de lijst hierboven.</div>
          {aSel.length > 0 && <div className="sdq-bulk"><b>{aSel.length} gekozen</b><Btn s icon={Undo2} onClick={() => afkeurTerug(aSel)}>Afkeuren intrekken</Btn><Btn s icon={X} onClick={() => setASel([])}>Selectie opheffen</Btn></div>}
          <table style={{ width: '100%' }}>
            <thead><tr><th style={{ width: 26 }}><AllesVink ids={d.rejected.map((a) => a.id)} value={aSel} onChange={setASel} label="" style={{ margin: 0 }} /></th><th>Datum</th><th>Klant</th><th>Ticket</th><th>Medewerker</th><th style={{ textAlign: 'right' }}>Uren</th><th>Reden</th><th /></tr></thead>
            <tbody>{d.rejected.map((a) => (
              <tr key={a.id}><td><input type="checkbox" checked={aSel.includes(a.id)} onChange={(e) => setASel((s) => (e.target.checked ? [...s, a.id] : s.filter((x) => x !== a.id)))} /></td>
                <td>{datum(a.date)}</td><td>{a.company}</td><td>{a.ref} <span className="hint" style={{ margin: 0 }}>{a.title}</span></td><td>{a.employee}</td>
                <td style={{ textAlign: 'right' }}>{nl(a.hours, 2)}</td><td>{a.reason}<div className="hint" style={{ margin: 0 }}>{a.by} · {String(a.at || '').replace('T', ' ')}</div></td>
                <td style={{ textAlign: 'right' }}><Btn s icon={Undo2} onClick={() => afkeurTerug([a.id])}>Intrekken</Btn></td></tr>))}</tbody>
          </table>
        </div>)}

      {(d.writtenOff || []).length > 0 && (
        <div className="mg-kaart">
          <h3><span><Ban size={17} />Niet gefactureerd (€ 0) deze maand ({d.writtenOff.length})</span></h3>
          <table style={{ width: '100%' }}>
            <thead><tr><th>Klant</th><th>Ticket</th><th>Medewerker</th><th style={{ textAlign: 'right' }}>Uren</th><th style={{ textAlign: 'right' }}>Was</th><th>Reden</th><th /></tr></thead>
            <tbody>{d.writtenOff.map((x) => (
              <tr key={`${x.id}${x.at}`}><td>{x.company}</td><td>{x.ref} <span className="hint" style={{ margin: 0 }}>{x.title}</span></td><td>{x.employee}</td>
                <td style={{ textAlign: 'right' }}>{nl(x.hours, 2)}</td><td style={{ textAlign: 'right' }}>{eur(x.amount)}</td><td>{x.reason || '-'}<div className="hint" style={{ margin: 0 }}>{x.by} · {String(x.at || '').replace('T', ' ')}</div></td>
                <td style={{ textAlign: 'right' }}><Btn s icon={Undo2} onClick={() => nulTerug(x)}>Terugdraaien</Btn></td></tr>))}</tbody>
          </table>
        </div>)}
    </div>);
}

// Facturen van één klant: per factuur de onderdelen (ticket / project / vaste prijs) met hun regels. Elk onderdeel kan naar een
// andere factuur of een eigen (los) factuur; 'Eén totaalfactuur' en 'Alles los' in één klik.
function KlantFacturen({ k, lSel, setLSel, goedkeuren, verwerkt, pdf, indeling, naarFactuur, nul, afkeuren }) {
  const meer = k.invoices.length > 1;
  const nieuwNr = Math.max(...k.invoices.map((f) => f.n)) + 1;
  const groep = (key) => k.groups.find((g) => g.key === key) || {};
  return (
    <div style={{ padding: '6px 0' }}>
      {k.groups.length > 1 && (
        <div className="btns" style={{ margin: '0 0 8px', alignItems: 'center' }}>
          <span className="hint" style={{ margin: 0 }}>Facturen:</span>
          <Btn s icon={Layers} onClick={() => indeling(k, { mode: 'total' })} disabled={!meer} title="Alle onderdelen op één factuur">Eén totaalfactuur</Btn>
          <Btn s icon={Scissors} onClick={() => indeling(k, { mode: 'separate' })} disabled={k.invoices.length === k.groups.length} title="Elk ticket, project en vaste prijs een eigen factuur">Alles los</Btn>
          <span className="hint" style={{ margin: 0 }}>of per onderdeel kiezen op welke factuur het komt (bijv. een paar samen en eentje los)</span>
        </div>)}
      {k.invoices.map((f) => (
        <div key={f.n} className="fa-factuur" style={{ border: '1px solid var(--line, #dde3ea)', borderRadius: 8, padding: 10, margin: '0 0 10px', background: 'var(--card, #fff)' }}>
          <div className="headrow" style={{ flexWrap: 'wrap', gap: 8, marginBottom: 6 }}>
            <div><b style={{ fontSize: 15 }}>{meer ? `Factuur ${f.n}: ` : ''}{f.label}</b>
              <div className="hint" style={{ margin: 0 }}>{f.lines.length} regel(s){f.hours ? ` · ${nl(f.hours, 2)} uur` : ''} · {eur(f.subtotal)} excl. btw · btw {eur(f.vat)} · <b>{eur(f.total)}</b> incl. btw
                {f.openLines ? ` · ${f.openLines} op een open ticket` : ''}</div></div>
            <div className="btns" style={{ margin: 0 }}>
              {goedF(f) ? <Chip k="g" title={String(f.approved.at || '').replace('T', ' ')}>goedgekeurd · {f.approved.by}</Chip>
                : f.approved ? <Chip k="o" title="Er zijn regels bijgekomen of weggevallen">gewijzigd na goedkeuring</Chip> : <Chip k="mu">nog goedkeuren</Chip>}
              <Btn s icon={FileText} onClick={() => pdf(k, f)} title="Factuurspecificatie van deze factuur als PDF">PDF</Btn>
              {!goedF(f) ? <Btn s v="p" icon={CheckCircle2} onClick={() => goedkeuren([{ k, f }])}>Goedkeuren</Btn>
                : <><Btn s icon={Undo2} onClick={() => goedkeuren([{ k, f }], true)} title="Goedkeuring intrekken" />
                  <Btn s v="p" icon={Receipt} onClick={() => verwerkt(k, f)}>Verwerkt in Exact</Btn></>}
            </div>
          </div>
          {f.groups.map((key) => {
            const g = groep(key);
            const ls = f.lines.filter((l) => l.group === key);
            return (
              <div key={key} style={{ margin: '8px 0 4px' }}>
                <div className="headrow" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <div>
                    {g.kind === 'ticket' ? <button className="linkknop" onClick={() => openTicket(g.ticketId)}><b>{g.ref}</b></button>
                      : g.kind === 'project' ? <button className="linkknop" onClick={() => openProject(g.projectId)}><b>Project {g.ref}</b></button> : <b>{g.title}</b>}
                    {g.kind === 'ticket' && <span> · {g.title}</span>}
                    {' '}<Chip k={g.fixed ? 'b' : g.type === 'Producten' ? '' : 'g'}>{g.type.toLowerCase()}</Chip>
                    {g.open && <> <Chip k="o" title="Het ticket of project staat nog open in Autotask">nog open</Chip></>}
                    <span className="hint" style={{ margin: '0 0 0 6px' }}>{eur(g.subtotal)}</span>
                  </div>
                  {k.groups.length > 1 && (
                    <div className="btns" style={{ margin: 0 }}>
                      <select value={f.n} onChange={(e) => naarFactuur(k, g, Number(e.target.value))} style={{ width: 'auto', padding: '2px 6px' }} title="Op welke factuur komt dit onderdeel?">
                        {k.invoices.map((x) => <option key={x.n} value={x.n}>Op factuur {x.n}</option>)}
                        <option value={nieuwNr}>Eigen factuur (los)</option>
                      </select>
                    </div>)}
                </div>
                <table style={{ width: '100%', margin: '4px 0' }}>
                  <thead><tr><th style={{ width: 26 }}><AllesVink ids={ls.map((l) => l.id)} value={lSel} onChange={setLSel} label="" style={{ margin: 0 }} /></th><th>Datum</th><th>Werkzaamheden</th><th>Medewerker</th><th style={{ textAlign: 'right' }}>Aantal</th>
                    <th style={{ textAlign: 'right' }}>Tarief</th><th style={{ textAlign: 'right' }}>Bedrag</th><th style={{ width: 80 }} /></tr></thead>
                  <tbody>{ls.map((l) => (
                    <tr key={l.id} className={lSel.includes(l.id) ? 'fa-kies' : ''}>
                      <td><input type="checkbox" checked={lSel.includes(l.id)} onChange={(e) => setLSel((s) => (e.target.checked ? [...s, l.id] : s.filter((x) => x !== l.id)))} /></td>
                      <td>{datum(l.date)}{l.earlier && <div><Chip k="o" title="Nog niet verwerkt uit een eerdere maand">uit {l.fromMonth}</Chip></div>}</td>
                      <td>{l.kind === 'product' ? <b>{l.notes.replace(/^Product: /, '')}</b> : l.kind === 'fixed' ? <b>{l.notes}</b> : <>{l.notes || <i>(geen omschrijving)</i>}</>}
                        {l.kind === 'hours' && g.kind === 'project' && l.title && <div className="hint" style={{ margin: 0 }}>Taak: {l.title}</div>}
                        {l.afterHours && <> <Chip k="o">after hours</Chip></>}
                        {l.productOnContract && <> <Chip k="b" title={`Het ticket valt onder ${l.contract}: de uren zitten in het contract, het product wordt wel gefactureerd`}>uren onder contract</Chip></>}
                        {l.kind === 'fixed' && <> <Chip k="b" title="Na 'Verwerkt in Exact' staat de mijlpaal in Autotask op gefactureerd">vaste prijs · klaar</Chip></>}
                        {l.noCarrier && <> <Chip k="o" title="Bij dit vaste prijs-contract is geen ticket of project gevonden: controleer zelf of het werk klaar is">geen ticket/project</Chip></>}
                        {l.corrected && <> <Chip k="g" title={`Eerder afgekeurd: ${l.rejectReason || ''}`}>gecorrigeerd na afkeuren</Chip></>}</td>
                      <td>{l.employee}{l.level && <> <Chip k={l.level === 'L1' ? 'g' : ''}>{l.level}</Chip></>}</td>
                      <td style={{ textAlign: 'right' }}>{l.kind === 'product' ? `${nl(l.qty, 0)} st` : l.kind === 'fixed' ? 'vast' : `${nl(l.hours, 2)} u`}</td>
                      <td style={{ textAlign: 'right' }}>{l.rate ? eur(l.rate) : <Chip k="o">geen tarief</Chip>}</td>
                      <td style={{ textAlign: 'right' }}>{eur(l.amount)}</td>
                      <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                        {l.kind !== 'fixed' && <Btn s icon={Ban} onClick={() => nul([{ ...l, company: k.name }])} title="Niet factureren (€ 0)" />}
                        {l.kind === 'hours' && <Btn s icon={ThumbsDown} onClick={() => afkeuren([{ ...l, company: k.name }])} title="Afkeuren: terug naar de medewerker met de reden" />}</td></tr>))}</tbody>
                </table>
              </div>);
          })}
        </div>))}
      <div className="hint" style={{ margin: '2px 0 0' }}>Klant totaal: {eur(k.subtotal)} excl. btw · btw 21% {eur(k.vat)} · {eur(k.total)} incl. btw</div>
    </div>);
}

function Reden({ titel, regels, uitleg, verplicht, mail: mail0, knop, close }) {
  const [reden, setReden] = useState('');
  const [mail, setMail] = useState(!!mail0);
  const som = regels.reduce((s, l) => s + (l.amount || 0), 0);
  return (
    <>
      <h3>{titel}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{uitleg}</div>
      <div style={{ maxHeight: 180, overflow: 'auto', margin: '8px 0', fontSize: 13 }}>
        {regels.map((l) => <div key={l.id}>{datum(l.date)} · {l.company} · {l.ref} {l.title} · {l.employee || ''} · <b>{eur(l.amount)}</b></div>)}</div>
      <div className="hint">Samen {eur(som)} excl. btw.</div>
      <label className="f">Reden {verplicht ? '(komt in de e-mail aan de medewerker)' : '(optioneel)'}</label>
      <textarea rows={3} autoFocus value={reden} onChange={(e) => setReden(e.target.value)} placeholder={verplicht ? 'Bijv.: omschrijving is onduidelijk, schrijf wat er is gedaan; of: tijd klopt niet (test)' : 'Bijv.: testregistratie'} />
      {mail0 && <label className="chk" style={{ marginTop: 8 }}><input type="checkbox" checked={mail} onChange={(e) => setMail(e.target.checked)} /><span>De medewerker(s) een e-mail sturen met de regels en de reden</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className={`btn ${verplicht ? 'd' : 'p'}`} disabled={verplicht && reden.trim().length < 5} onClick={() => close({ reason: reden.trim(), mail })}>{knop}</button></div>
    </>);
}

function Verwerkt({ k, f, close }) {
  const [ref, setRef] = useState('');
  const [sluit, setSluit] = useState(true);
  const rti = f.tickets.filter((t) => t.rti).length;
  const vast = f.lines.filter((l) => l.kind === 'fixed').length;
  return (
    <>
      <h3>Verwerkt in Exact · {k.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{f.label} · {eur(f.total)} incl. btw · {f.lines.length} regel(s). Na afvinken verdwijnt deze factuur uit de lijst (terugzetten kan via Verwerkt).
        Op elk ticket{f.projects && f.projects.length ? ' en project' : ''} komt een notitie 'Gefactureerd in Exact'.{vast ? ` ${vast} vaste prijs gaat in Autotask op gefactureerd (Billed).` : ''}</div>
      <label className="f">Factuurnummer in Exact (optioneel)</label>
      <input value={ref} onChange={(e) => setRef(e.target.value)} autoFocus placeholder="Bijv. 2026-00123" />
      {rti > 0 && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={sluit} onChange={(e) => setSluit(e.target.checked)} />
        <span>{rti} ticket(s) op Ready to Invoice in Autotask op Complete zetten (open tickets blijven open)</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ ref: ref.trim(), closeTickets: sluit })}>Afvinken</button></div>
    </>);
}

function VerwerktBulk({ paren, niet, close }) {
  const [sluit, setSluit] = useState(true);
  const [refs, setRefs] = useState({});
  const rti = paren.reduce((s, { f }) => s + f.tickets.filter((x) => x.rti).length, 0);
  return (
    <>
      <h3>{paren.length} factuur/facturen verwerkt in Exact</h3>
      <div className="hint" style={{ marginTop: 0 }}>Samen {eur(paren.reduce((s, { f }) => s + f.total, 0))} incl. btw. Ze verdwijnen uit de lijst (terugzetten kan via Verwerkt).
        {niet > 0 && <> {niet} factuur/facturen van deze klanten zijn nog niet goedgekeurd en worden overgeslagen.</>}</div>
      <div style={{ maxHeight: 260, overflow: 'auto', margin: '8px 0' }}>
        {paren.map(({ k, f }) => (
          <div key={`${k.id}#${f.n}`} style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '3px 0' }}>
            <span style={{ flex: 1 }}><b>{k.name}</b> · {f.label} · {eur(f.total)}</span>
            <input style={{ width: 150 }} placeholder="Factuurnummer" value={refs[`${k.id}#${f.n}`] || ''} onChange={(e) => setRefs({ ...refs, [`${k.id}#${f.n}`]: e.target.value })} />
          </div>))}</div>
      {rti > 0 && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={sluit} onChange={(e) => setSluit(e.target.checked)} />
        <span>{rti} ticket(s) op Ready to Invoice in Autotask op Complete zetten</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ closeTickets: sluit, refs: Object.fromEntries(Object.entries(refs).map(([a, b]) => [a, b.trim()]).filter(([, b]) => b)) })}>Afvinken</button></div>
    </>);
}

function exporteer(d) {
  const rijen = [['Klant', 'Factuur', 'Onderdeel', 'Soort', 'Datum', 'Ticket/project', 'Werkzaamheden', 'Medewerker', 'Niveau', 'Aantal', 'Tarief', 'Bedrag excl. btw', 'Uit eerdere maand', 'Goedgekeurd door']];
  const s = (v) => String(v).replace('.', ',');
  d.customers.forEach((k) => k.invoices.forEach((f) => f.lines.forEach((l) => {
    const g = k.groups.find((x) => x.key === l.group) || {};
    rijen.push([k.name, f.label, g.ref || g.title || '', l.kind === 'hours' ? 'uren' : l.kind === 'product' ? 'product' : 'vaste prijs', datum(l.date), l.ref, `${l.title}${l.notes ? ': ' + l.notes : ''}`, l.employee, l.level,
      l.kind === 'product' ? s(l.qty) : l.kind === 'fixed' ? '1' : s(l.hours), s(l.rate), s(l.amount), l.earlier ? l.fromMonth : '', f.approved ? f.approved.by : '']);
  })));
  csv('facturatie.csv', rijen);
}
