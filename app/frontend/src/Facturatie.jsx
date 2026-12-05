// Facturatie (alleen wie facturen goedkeurt): uren buiten de full-service-contracten per klant, hoogste bedrag bovenaan.
// Goedkeuren -> in Exact verwerken -> afvinken (verdwijnt uit de lijst). PDF-specificatie per klant.
// v2.77.3: alles per stuk én in bulk: klanten aanvinken (goedkeuren, intrekken, verwerkt in Exact) en regels aanvinken
// (niet factureren = € 0, of afkeuren = terug naar de medewerker met reden; komt vanzelf terug als die het corrigeert).
import { Fragment, Suspense, lazy, useEffect, useState } from 'react';
import { ArrowLeftRight, Ban, CheckCircle2, Clock, Euro, Hourglass, ChevronDown, ChevronRight, Download, ExternalLink, FileText, History, Receipt, RefreshCw, ThumbsDown, Undo2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, csv } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import { Kpi } from './Rijk.jsx';

const eur = (v) => `€ ${nl(v, 2)}`;
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');
const openUrl = (u) => u && act('open.url', { url: u }, { nobusy: true, quiet: true });
const fouten = (x, wat) => {
  if (!x) return false;
  if (x.failed || (x.errors || []).length) toast(`${x.ok} ${wat}, ${x.failed || x.errors.length} niet gelukt: ${(x.errors || []).join('; ').slice(0, 300)}`, 'e');
  else toast(`${x.ok} ${wat}.`, 'g');
  return x.ok > 0;
};

const Maandwijzigingen = lazy(() => import('./Wijzigingen.jsx'));

// Twee onderdelen: uren en producten (uurtje-factuurtje, vaste prijs) en de maandwijzigingen (licenties, telefonie, pakketten en
// abonnementen die op contracten zijn gewijzigd en in Exact moeten; Ready to Invoice in Autotask).
export default function Facturatie() {
  const [deel, setDeel] = useState(() => { try { return localStorage.getItem('fa.deel') || 'uren'; } catch { return 'uren'; } });
  const kies = (k) => { setDeel(k); try { localStorage.setItem('fa.deel', k); } catch { /* geen opslag */ } };
  return (
    <>
      <div className="seg" style={{ display: 'flex', gap: 6, marginBottom: 10 }}>
        <button type="button" className={`btn s${deel === 'uren' ? ' p' : ''}`} onClick={() => kies('uren')}><Receipt size={14} /> Uurtje factuurtje en vaste prijs</button>
        <button type="button" className={`btn s${deel === 'mw' ? ' p' : ''}`} onClick={() => kies('mw')} title="Licentie-, telefonie-, pakket- en abonnementswijzigingen die nog in Exact moeten (Ready to Invoice)"><ArrowLeftRight size={14} /> Abonnementswijzigingen (Exact)</button>
      </div>
      {deel === 'mw' ? <div className="mg klanten breed"><div className="mg-hero" style={{ marginTop: 0 }}><div className="mg-top"><div><h2>Abonnementswijzigingen</h2>
        <div className="mg-sub">Wat er op contracten bij of af ging (licenties, telefonie, pakketten, abonnementen) en nieuwe contracten uit Sales, die nog in Exact moeten · afvinken als verwerkt; tickets gaan dan van Ready to Invoice naar Complete</div></div></div></div>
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
        <div><h2>Facturatie</h2><div className="mg-sub">Uurtje factuurtje (uren buiten contracten), producten en vaste prijzen per klant{d?.period ? ` over ${d.period.label}` : ''}, nog niet via Autotask gefactureerd · in Exact zetten en afvinken{d && d.at ? ` · stand ${d.at}` : ''}</div></div>
        <div className="mg-acties">
          <select value={periode} onChange={(e) => { setPeriode(e.target.value); setD(null); laad(false, e.target.value); }} style={{ width: 'auto' }}>
            {maanden.map(([v, l]) => <option key={v} value={v}>Werk van {l}</option>)}
          </select>
          {d && d.customers && d.customers.length > 0 && <Btn icon={Download} onClick={() => exporteer(d)}>CSV</Btn>}
          <Btn icon={History} onClick={() => setHist(!hist)}>Verwerkt</Btn>
          <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        </div>
      </div>
      {inhoud}
    </div>);
  if (!d) return <div className="mg klanten breed">{hero(null)}<Loading text="Factureerbare uren ophalen uit Autotask..." /></div>;
  const t = d.totals || { customers: 0, subtotal: 0, total: 0, hours: 0, approved: 0 };
  const goed = (k) => k.approved && !k.approved.changed;
  const lijst = (d.customers || []).filter((k) => (toon === 'alle' ? true : toon === 'goed' ? goed(k) : !goed(k)))
    .filter((k) => !q || k.name.toLowerCase().includes(q.toLowerCase()));
  const alleRegels = (d.customers || []).flatMap((k) => k.lines.map((l) => ({ ...l, company: k.name })));
  const gekozenRegels = alleRegels.filter((l) => lSel.includes(l.id));
  const gekozenKlanten = (d.customers || []).filter((k) => kSel.includes(k.id));

  const goedkeuren = async (ks, undo) => {
    const ids = ks.map((k) => k.id);
    const x = await act('fa.goedkeuren', { companyIds: ids, period: periode, undo: !!undo }, { msg: undo ? 'Goedkeuring intrekken...' : `${ids.length} klant(en) goedkeuren...` });
    if (x) { toast(undo ? `Goedkeuring van ${ks.length === 1 ? ks[0].name : `${ks.length} klanten`} ingetrokken.` : `${ks.length === 1 ? ks[0].name : `${ks.length} klanten`} goedgekeurd: ${eur(ks.reduce((s, k) => s + k.total, 0))}.`, 'g'); laad(true); }
  };
  const verwerkt = async (k) => {
    const r = await openModal((close) => <Verwerkt k={k} close={close} />);
    if (!r) return;
    const x = await act('fa.verwerkt', { companyId: k.id, period: periode, ...r }, { msg: 'Afvinken...' });
    if (x) { toast(`${k.name} afgevinkt als verwerkt in Exact${x.closed ? `; ${x.closed} ticket(s) op Complete` : ''}.`, 'g'); laad(true); }
  };
  const verwerktBulk = async (ks) => {
    const klaar = ks.filter(goed);
    if (!klaar.length) { toast('Keur de gekozen klanten eerst goed.', 'e'); return; }
    const rti = klaar.reduce((s, k) => s + k.tickets.filter((x) => x.rti).length, 0);
    const r = await openModal((close) => <VerwerktBulk ks={klaar} niet={ks.length - klaar.length} rti={rti} close={close} />);
    if (!r) return;
    if (fouten(await act('fa.verwerkt', { companyIds: klaar.map((k) => k.id), period: periode, ...r }, { msg: `${klaar.length} klant(en) afvinken...` }), 'klant(en) verwerkt in Exact')) laad(true);
  };
  const pdf = (k) => act('fa.pdf', { companyId: k.id, period: periode }, { msg: 'Factuurspecificatie opstellen...' });
  const terug = async (b) => {
    if (!await ask(`De factuur van ${b.name} (${eur(b.total)}, ${b.at.replace('T', ' ')}) terugzetten in de lijst?`, 'Terugzetten')) return;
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
    const tijd = regels.filter((l) => !['product', 'fixed'].includes(l.kind));
    if (!tijd.length) { toast('Een product haal je eraf met Niet factureren.', 'e'); return; }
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

  return (
    <div className="mg klanten breed">
      {hero(
        <div className="rk-kpis">
          <Kpi icon={Euro} n={eur(t.subtotal)} l={`Te factureren${d.period ? ` (${d.period.label})` : ''}`} s={`${eur(t.total)} incl. btw · klik: alle klanten`} k="c" on={toon === 'alle'} onClick={() => setToon('alle')} />
          <Kpi icon={Hourglass} n={nl(Math.max(0, (t.customers || 0) - (t.approved || 0)))} l="Nog goedkeuren" s={`van ${nl(t.customers)} klant(en)`} k={(t.customers || 0) > (t.approved || 0) ? 'o' : 'g'} on={toon === 'open'} onClick={() => setToon(toon === 'open' ? 'alle' : 'open')} />
          <Kpi icon={CheckCircle2} n={nl(t.approved)} l="Goedgekeurd" s="nog naar Exact" k="g" on={toon === 'goed'} onClick={() => setToon(toon === 'goed' ? 'alle' : 'goed')} />
          <Kpi icon={Clock} n={nl(t.hours, 1)} l="Uren" s="buiten contract" k="b" />
          {(d.rejected || []).length > 0 && <Kpi icon={ThumbsDown} n={d.rejected.length} l="Afgekeurd" s="wacht op de medewerker" k="r" />}
        </div>)}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.postedKnown === false && <Msg kind="warn">Autotask gaf niet door welke uren al zijn goedgekeurd en geboekt (BillingItems); er kunnen al gefactureerde uren tussen staan.</Msg>}
      {d.postedKnown !== false && d.postedHours > 0 && <div className="hint" style={{ margin: '0 0 10px' }}>Niet getoond: {nl(d.postedHours, 1)} uur die in Autotask al is goedgekeurd en geboekt (Approve and Post) of gefactureerd.</div>}
      {d.rtiTotal > 0 && <div className="hint" style={{ margin: '0 0 10px' }}>Ready to Invoice (licentie-/telefoniewijzigingen, niet factureren; overzicht in Servicedesk &gt; Licenties &gt; Wijzigingen per maand): <b>{d.rtiTotal}</b> ticket(s), per klant zichtbaar bij het uitklappen.</div>}
      <div className="hint" style={{ margin: '0 0 8px' }}>Keur uren pas goed als de timesheets van die week in Autotask zijn goedgekeurd (Servicedesk &gt; Tijd goedkeuren).</div>
      {d.waitingTime > 0 && <Msg kind="warn">{d.waitingTime} tijdregel(s) wachten nog op de tijdgoedkeuring (Servicedesk &gt; Tijd goedkeuren). Klanten met zulke regels kun je pas goedkeuren (Approve &amp; Post) als de week van de medewerker is goedgekeurd.</Msg>}
      {d.invoiceStatus === false && <Msg kind="info">In Autotask is geen status 'Ready to Invoice' gevonden; alleen uren buiten contract worden getoond.</Msg>}

      {hist && (
        <div className="mg-kaart">
          <h3><span><History size={17} />Verwerkt in Exact (laatste 30)</span></h3>
          {(d.history || []).length ? (
            <table style={{ width: '100%' }}>
              <thead><tr><th>Klant</th><th>Verwerkt</th><th>Door</th><th>Referentie</th><th style={{ textAlign: 'right' }}>Totaal</th><th /></tr></thead>
              <tbody>{d.history.map((b) => (
                <tr key={b.id}><td><b>{b.name}</b></td><td>{b.at.replace('T', ' ')}</td><td>{b.by}</td><td>{b.ref || '-'}</td><td style={{ textAlign: 'right' }}>{eur(b.total)}</td>
                  <td style={{ textAlign: 'right' }}><Btn s icon={Undo2} onClick={() => terug(b)}>Terugzetten</Btn></td></tr>))}</tbody>
            </table>) : <div className="hint">Nog niets verwerkt.</div>}
        </div>)}

      <div className="mg-kaart">
        <div className="headrow" style={{ marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
          <div className="btns">
            {[['alle', `Alle (${(d.customers || []).length})`], ['open', 'Nog goedkeuren'], ['goed', 'Goedgekeurd, nog naar Exact']].map(([k, l]) => (
              <Btn key={k} s v={toon === k ? 'p' : ''} onClick={() => setToon(k)}>{l}</Btn>))}
          </div>
          <div style={{ width: 260 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek klant..." /></div>
        </div>
        {kSel.length > 0 && (
          <div className="sdq-bulk"><b>{kSel.length} klant(en) · {eur(somKlanten)}</b>
            <Btn s v="p" icon={CheckCircle2} onClick={() => goedkeuren(gekozenKlanten.filter((k) => !goed(k)).length ? gekozenKlanten.filter((k) => !goed(k)) : gekozenKlanten)}>Goedkeuren</Btn>
            <Btn s icon={Undo2} onClick={() => goedkeuren(gekozenKlanten.filter((k) => k.approved), true)} disabled={!gekozenKlanten.some((k) => k.approved)}>Goedkeuring intrekken</Btn>
            <Btn s icon={Receipt} onClick={() => verwerktBulk(gekozenKlanten)} disabled={!gekozenKlanten.some(goed)}>Verwerkt in Exact</Btn>
            <Btn s icon={X} onClick={() => setKSel([])}>Selectie opheffen</Btn></div>)}
        {lSel.length > 0 && (
          <div className="sdq-bulk"><b>{lSel.length} regel(s) · {eur(somRegels)}</b>
            <Btn s icon={Ban} onClick={() => nul(gekozenRegels)} title="Niet factureren: in Autotask niet-factureerbaar, bedrag € 0">Niet factureren (€ 0)</Btn>
            <Btn s v="d" icon={ThumbsDown} onClick={() => afkeuren(gekozenRegels)} title="Inhoud onduidelijk of klopt niet: terug naar de medewerker met de reden">Afkeuren</Btn>
            <Btn s icon={X} onClick={() => setLSel([])}>Selectie opheffen</Btn></div>)}
        <table style={{ width: '100%' }}>
          <thead><tr><th style={{ width: 26 }}><AllesVink ids={lijst.map((k) => k.id)} value={kSel} onChange={setKSel} label="" style={{ margin: 0 }} /></th><th style={{ width: 22 }} /><th>Klant</th><th style={{ textAlign: 'right' }}>Uren</th><th style={{ textAlign: 'right' }}>Excl. btw</th>
            <th style={{ textAlign: 'right' }}>Totaal factuur</th><th>Status</th><th style={{ textAlign: 'right' }}>Acties</th></tr></thead>
          <tbody>{lijst.map((k) => (
            <Fragment key={k.id}>
              <tr className="klikrij" onClick={() => setOpen({ ...open, [k.id]: !open[k.id] })}>
                <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={kSel.includes(k.id)} onChange={(e) => setKSel((s) => (e.target.checked ? [...s, k.id] : s.filter((x) => x !== k.id)))} /></td>
                <td>{open[k.id] ? <ChevronDown size={16} /> : <ChevronRight size={16} />}</td>
                <td><b>{k.name}</b><div className="hint" style={{ margin: 0 }}>{k.lines.length} regel(s) · {k.tickets.length} ticket(s){k.rtiCount ? ` · ${k.rtiCount} op Ready to Invoice` : ''}{k.noRate ? ` · ${k.noRate} zonder tarief` : ''}{k.waitingTime ? ` · ${k.waitingTime} wacht op tijdgoedkeuring` : ''}{k.lines.some((l) => l.corrected) ? ' · gecorrigeerd na afkeuren' : ''}</div></td>
                <td style={{ textAlign: 'right' }}>{nl(k.hours, 2)}</td>
                <td style={{ textAlign: 'right' }}>{eur(k.subtotal)}</td>
                <td style={{ textAlign: 'right' }}><b style={{ fontSize: 15 }}>{eur(k.total)}</b></td>
                <td>{goed(k) ? <Chip k="g" title={`Door ${k.approved.by} op ${k.approved.at.replace('T', ' ')}`}>goedgekeurd · {k.approved.by}</Chip>
                  : k.approved ? <Chip k="o" title="Er zijn regels bijgekomen of weggevallen">gewijzigd na goedkeuring</Chip> : <Chip k="mu">nog goedkeuren</Chip>}</td>
                <td style={{ textAlign: 'right' }} onClick={(e) => e.stopPropagation()}>
                  <div className="btns" style={{ justifyContent: 'flex-end', margin: 0 }}>
                    <Btn s icon={FileText} onClick={() => pdf(k)} title="Factuurspecificatie als PDF">PDF</Btn>
                    {!goed(k) ? <Btn s v="p" icon={CheckCircle2} onClick={() => goedkeuren([k])}>Goedkeuren</Btn>
                      : <><Btn s icon={Undo2} onClick={() => goedkeuren([k], true)} title="Goedkeuring intrekken" />
                        <Btn s v="p" icon={Receipt} onClick={() => verwerkt(k)}>Verwerkt in Exact</Btn></>}
                  </div>
                </td>
              </tr>
              {open[k.id] && (
                <tr><td /><td colSpan={7} style={{ background: 'var(--bg)' }}>
                  {k.lines.length > 0 && (
                    <table style={{ width: '100%', margin: '6px 0' }}>
                      <thead><tr><th style={{ width: 26 }}><AllesVink ids={k.lines.map((l) => l.id)} value={lSel} onChange={setLSel} label="" style={{ margin: 0 }} /></th><th>Datum</th><th>Ticket</th><th>Werkzaamheden</th><th>Medewerker</th><th style={{ textAlign: 'right' }}>Uren</th>
                        <th style={{ textAlign: 'right' }}>Tarief</th><th style={{ textAlign: 'right' }}>Bedrag</th><th style={{ width: 80 }} /></tr></thead>
                      <tbody>{k.lines.map((l) => (
                        <tr key={l.id} className={lSel.includes(l.id) ? 'fa-kies' : ''}>
                          <td><input type="checkbox" checked={lSel.includes(l.id)} onChange={(e) => setLSel((s) => (e.target.checked ? [...s, l.id] : s.filter((x) => x !== l.id)))} /></td>
                          <td>{datum(l.date)}</td><td>{l.ref}</td><td><b>{l.title}</b>{l.open && <> <Chip k="o" title="Het ticket staat nog open in Autotask">ticket nog open</Chip></>}
                            {l.kind === 'fixed' && <> <Chip k="b" title={`Vaste prijs volgens ${l.contract || 'het contract'}; na 'Verwerkt in Exact' staat de mijlpaal in Autotask op gefactureerd`}>vaste prijs</Chip></>}
                            {l.productOnContract && <> <Chip k="b" title={`Het ticket valt onder ${l.contract}: de uren zitten in het contract, het product wordt wel gefactureerd`}>product · uren onder contract</Chip></>}
                            {l.corrected && <> <Chip k="g" title={`Eerder afgekeurd: ${l.rejectReason || ''}`}>gecorrigeerd na afkeuren</Chip></>}{l.notes && <div className="hint" style={{ margin: 0 }}>{l.notes}</div>}</td>
                          <td>{l.employee}{l.level && <> <Chip k={l.level === 'L1' ? 'g' : ''}>{l.level}</Chip></>}</td>
                          <td style={{ textAlign: 'right' }}>{l.kind === 'product' ? `${nl(l.qty, 0)} st` : l.kind === 'fixed' ? 'vast' : nl(l.hours, 2)}</td><td style={{ textAlign: 'right' }}>{l.rate ? eur(l.rate) : <Chip k="o">geen tarief</Chip>}</td>
                          <td style={{ textAlign: 'right' }}>{eur(l.amount)}</td>
                          <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                            <Btn s icon={Ban} onClick={() => nul([{ ...l, company: k.name }])} title="Niet factureren (€ 0)" />
                            {!['product', 'fixed'].includes(l.kind) && <Btn s icon={ThumbsDown} onClick={() => afkeuren([{ ...l, company: k.name }])} title="Afkeuren: terug naar de medewerker met de reden" />}</td></tr>))}</tbody>
                    </table>)}
                  {k.tickets.filter((x) => x.rti).length > 0 && (
                    <div style={{ margin: '6px 0' }}><b>Op Ready to Invoice</b> (licentie- of telefoniewijziging; niet factureren, alleen de uren hieronder):
                      {k.tickets.filter((x) => x.rti).map((x) => <div key={x.id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                        <span>{x.number} · {x.title}</span>{x.url && <Btn s icon={ExternalLink} onClick={() => openUrl(x.url)} title="Openen in Autotask" />}</div>)}</div>)}
                  <div className="hint" style={{ margin: '6px 0 0' }}>Subtotaal {eur(k.subtotal)} · btw 21% {eur(k.vat)} · totaal {eur(k.total)}</div>
                </td></tr>)}
            </Fragment>))}</tbody>
        </table>
        {!lijst.length && <div className="hint" style={{ padding: 10 }}>{(d.customers || []).length ? 'Geen klanten in deze selectie.' : 'Er staat niets klaar om te factureren.'}</div>}
      </div>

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

function Verwerkt({ k, close }) {
  const [ref, setRef] = useState('');
  const [sluit, setSluit] = useState(true);
  const rti = k.tickets.filter((t) => t.rti).length;
  return (
    <>
      <h3>Verwerkt in Exact · {k.name}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{eur(k.total)} incl. btw · {k.lines.length} regel(s). Na afvinken verdwijnt deze klant uit de lijst (terugzetten kan via Verwerkt).</div>
      <label className="f">Factuurnummer in Exact (optioneel)</label>
      <input value={ref} onChange={(e) => setRef(e.target.value)} autoFocus placeholder="Bijv. 2026-00123" />
      {rti > 0 && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={sluit} onChange={(e) => setSluit(e.target.checked)} />
        <span>{rti} ticket(s) op Ready to Invoice in Autotask op Complete zetten</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ ref: ref.trim(), closeTickets: sluit })}>Afvinken</button></div>
    </>);
}

function VerwerktBulk({ ks, niet, rti, close }) {
  const [sluit, setSluit] = useState(true);
  return (
    <>
      <h3>{ks.length} klant(en) verwerkt in Exact</h3>
      <div className="hint" style={{ marginTop: 0 }}>{ks.map((k) => k.name).join(', ')} · samen {eur(ks.reduce((s, k) => s + k.total, 0))} incl. btw. Ze verdwijnen uit de lijst (terugzetten kan via Verwerkt).
        {niet > 0 && <> {niet} gekozen klant(en) zijn nog niet goedgekeurd en worden overgeslagen.</>}</div>
      {rti > 0 && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={sluit} onChange={(e) => setSluit(e.target.checked)} />
        <span>{rti} ticket(s) op Ready to Invoice in Autotask op Complete zetten</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ closeTickets: sluit })}>Afvinken</button></div>
    </>);
}

function exporteer(d) {
  const rijen = [['Klant', 'Datum', 'Ticket', 'Werkzaamheden', 'Medewerker', 'Niveau', 'Uren', 'Tarief', 'Bedrag excl. btw', 'Goedgekeurd door']];
  d.customers.forEach((k) => k.lines.forEach((l) => rijen.push([k.name, datum(l.date), l.ref, `${l.title}${l.notes ? ': ' + l.notes : ''}`, l.employee, l.level,
    String(l.hours).replace('.', ','), String(l.rate).replace('.', ','), String(l.amount).replace('.', ','), k.approved ? k.approved.by : ''])));
  csv('facturatie.csv', rijen);
}
