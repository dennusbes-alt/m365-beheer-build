// Sales: verkoopkansen invoeren en definitief maken (sales), inzien en er een klantproject van maken (app-beheerder).
// Zo komt elk project met een volledige aanlevering vanuit sales binnen.
import { Fragment, Suspense, lazy, useEffect, useRef, useState } from 'react';
import Offertes from './Offertes.jsx';
import { ClipboardList, Scale, Trophy, Building2, BriefcaseBusiness, CheckCircle2, ChevronLeft, ChevronRight, FileText, FolderPlus, Paperclip, Pencil, Plus, Receipt, RefreshCw, Search, ShoppingCart, StickyNote, ThumbsDown, Trash2, TrendingUp, Upload } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox, SubNav, Kies } from './ui.jsx';
import { VervangKnop } from './Vervanging.jsx';
import { nl } from './Grafiek.jsx';
import { ContractKaart, FullService, STANDAARD_CFG, Samensteller, vastePrijsTicket } from './Contracten.jsx';
import { bedrijfVerwijderen } from './Bedrijven.jsx';
import { ContractDocsKaart, contractDocs, contractDocsKiezen } from './ContractDocs.jsx';
import { OfferteKaart, offerteDefinitief, offerteMaken } from './Offerte.jsx';
import { Traject, nieuwTraject, trajectStappen } from './Verkooptraject.jsx';
import { doorgeven, openTicket, startTab } from './store.jsx';
import { Avatar, Kpi, KpiRij } from './Rijk.jsx';

const ContractDocsOverzicht = lazy(() => import('./ContractDocs.jsx').then((m) => ({ default: m.ContractDocsOverzicht })));

const eur = (v) => `€ ${nl(v, Number(v) % 1 ? 2 : 0)}`;   // centen tonen als ze er zijn (bijv. € 127,50)
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');

// Sales in twee onderdelen: Verkoopkansen (pipeline, definitief, project) en Contractdocumenten (NDA, VWO, SLA: maken, laten tekenen, getekend)
export default function Sales(props) {
  const [deel, setDeel] = useState(() => { let w = 'kansen'; try { w = localStorage.getItem('sa.deel') || w; } catch { /* geen opslag */ } return doorgeven.kans ? 'kansen' : startTab('sales', w); });
  const [wacht, setWacht] = useState(null);
  const [oa, setOa] = useState(0);
  useEffect(() => { api('oa.lijst', {}, { quiet: true }).then((r) => setOa(r.myActions || 0)).catch(() => {}); }, []);
  useEffect(() => { api('sa.docs.overzicht', {}, { quiet: true }).then((r) => setWacht(r.counts?.tekenen || 0)).catch(() => {}); }, []);
  const kies = (k) => { setDeel(k); try { localStorage.setItem('sa.deel', k); } catch { /* geen opslag */ } };
  return (
    <>
      <SubNav los value={deel} onChange={kies} items={[['kansen', 'Verkoopkansen', TrendingUp, 0, 'Pipeline, definitief maken, contract en project'],
        ['offertes', 'Offerteaanvragen', ClipboardList, oa || 0, 'Aanvragen van medewerkers vanuit tickets en projecten: offerte maken, goedkeuren, versturen, akkoord'],
        ['docs', 'Contractdocumenten', FileText, wacht ? `${wacht} wacht op handtekening` : 0, 'NDA, verwerkersovereenkomst en SLA: maken, laten tekenen (Signify of e-mail) en terugvinden']]}
        extra={deel === 'offertes' ? 'Aanvragen van collega’s: wie is aan zet, offerte maken, interne goedkeuring, klant akkoord en uitvoeren.' : deel === 'docs' ? 'Van gegevens tot getekend (Go), alle versies en de stand bij Signify.' : 'Kansen uit Autotask: invoeren, definitief, contract en project.'} />
      {deel === 'offertes' ? <div className="mg klanten breed"><Offertes sales /></div> : deel === 'docs'
        ? <div className="mg klanten breed"><Suspense fallback={<Loading text="Laden..." />}><ContractDocsOverzicht onTelling={setWacht} /></Suspense></div>
        : <Verkoopkansen {...props} naarDocs={() => kies('docs')} naarOfferte={(id) => { doorgeven.offerte = id; kies('offertes'); }} />}
    </>);
}

function Verkoopkansen({ beheerder, onProject, onVoorraad, naarDocs, naarOfferte }) {
  const [d, setD] = useState(null);
  const [opt, setOpt] = useState(null);
  const [toon, setToon] = useState('open');
  const [q, setQ] = useState('');
  const [sel, setSel] = useState([]);
  const [open, setOpen] = useState(() => { const x = doorgeven.kans; delete doorgeven.kans; return x || null; });   // id van de opengeklikte kans (ook vanuit Mijn dag)
  const [startOfferte, setStartOfferte] = useState(null);   // nieuwe kans: kanspagina opent meteen de offerte ({id, soort})
  const [bestel, setBestel] = useState(null);   // aantal te bestellen producten (bestellijst Voorraad)
  const [los, setLos] = useState([]);   // v2.123.2: lopende offertes zonder kans (oude losse Offerte-knop)
  const laadLos = () => api('sa.offertes.los', { fresh: true }, { quiet: true }).then((r) => setLos(r.offers || [])).catch(() => {});
  useEffect(() => { laadLos(); }, []);
  const laad = (fresh) => lees('sa.overzicht', { fresh: !!fresh }, (x) => setD(x)).catch((e) => setD({ error: e.message, opportunities: [], totals: {} }));
  useEffect(() => { api('vr.overzicht', {}, { quiet: true }).then((r) => setBestel(r.totals?.toOrder || 0)).catch(() => {}); }, []);
  useEffect(() => { laad(false); api('sa.opties', {}, { quiet: true }).then(setOpt).catch(() => setOpt({ stages: [], ratings: [], sources: [], canEdit: false })); }, []);
  if (!d) return <div className="mg klanten breed"><Loading text="Saleskansen ophalen uit Autotask..." /></div>;
  const bulk = async (actie, ids) => {
    const tekst = { final: 'definitief maken (gewonnen)', lost: 'op verloren zetten', delete: 'verwijderen (in Autotask op Inactief; ze verdwijnen uit de lijst)' }[actie];
    const uitleg = actie === 'lost' ? '\n\nWas het een nieuwe klant die alleen voor deze kans bestond (geen andere kansen, geen actief contract, geen open tickets), '
      + 'dan zet de app het bedrijf en de contactpersonen in Autotask op inactief en ruimt de lege site in Datto RMM op. Bestaande klanten blijven staan.' : '';
    if (!await ask(`${ids.length} kans(en) ${tekst}?${uitleg}`, actie === 'lost' ? 'Verloren' : 'Doorgaan', actie === 'lost')) return false;
    const x = await act('sa.status', { action: actie, ids }, { msg: actie === 'lost' ? 'Op verloren zetten en opruimen...' : 'Bijwerken in Autotask...' });
    if (x) {
      toast(`${x.ok} kans(en) bijgewerkt.${x.cleaned?.length ? ` Opgeruimd: ${x.cleaned.join('; ')}.` : ''}${x.kept?.length ? ` ${x.kept.join('; ')}.` : ''}`, 'g');
      setSel([]); laad(true);
      return true;
    }
    return false;
  };
  const t = d.totals || {};
  const lijst = (d.opportunities || []).filter((o) => (toon === 'open' ? !o.final : toon === 'final' ? o.final && !o.project && !o.work : toon === 'project' ? !!o.project || !!o.work
    : toon === 'klant' ? !!o.process?.waitCustomer : toon === 'sales' ? !!o.process?.action : true))
    .filter((o) => !q || `${o.title} ${o.company} ${o.contact}`.toLowerCase().includes(q.toLowerCase()));

  const bewerk = async (o) => {
    const r = await openModal((close) => <KansVenster o={o} opt={opt} close={close} />, { wide: true });
    if (!r) return;
    const { offerte, ...kans } = r;
    const x = await act('sa.opslaan', kans, { msg: o ? 'Kans opslaan...' : 'Kans invoeren in Autotask...' });
    if (!x) return;
    toast(o ? 'Kans bijgewerkt.' : 'Kans ingevoerd.', 'g');
    await laad(true);
    // Nieuwe kans met offerte: kanspagina openen en meteen het offertevenster (pakket, licenties, producten, arbeid)
    if (!o && offerte && x.id) { setStartOfferte({ id: x.id }); setOpen(x.id); }
  };
  // v2.123: nieuw verkooptraject: klant (bestaand/prospect) -> wat verkoop je -> kans -> meteen de offerte met de gekozen soort
  // Losse offerte -> verkooptraject: kans aanmaken; de kans neemt de offerte (met alle versies) vanzelf over
  const vanOfferte = async (x) => {
    const r = await act('sa.opslaan', { title: x.titel ? `${x.titel}` : `Offerte ${x.nummer || x.company}`, companyId: x.companyId, probability: 50, onetime: 0,
      description: `Verkooptraject bij offerte ${x.nummer || ''} (${x.soort === 'klus' ? 'eenmalige opdracht' : 'servicecontract'}).`.replace('  ', ' ') }, { msg: 'Kans aanmaken in Autotask...' });
    if (!r?.id) return;
    await act('sa.offerte.koppel', { companyId: x.companyId, opportunityId: r.id }, { msg: 'Offerte aan de kans koppelen...' });
    toast(`Verkooptraject gemaakt voor ${x.company}; de offerte hoort er nu bij.`, 'g');
    await laad(true); laadLos(); setOpen(r.id);
  };
  const traject = async () => {
    const r = await nieuwTraject();
    if (!r?.id) return;
    await laad(true);
    setStartOfferte({ id: r.id, soort: r.soort }); setOpen(r.id);
  };
  // Definitief: definitief (eenmalig) bedrag, daarna het contract voor de maandabonnementen (Full Service of Time & Materials)
  const definitief = async (o) => {
    const r = await openModal((close) => <DefinitiefVenster o={o} close={close} />, { wide: true });
    if (!r) return false;
    if (!await act('sa.definitief', { id: o.id, amount: r.amount }, { msg: 'Definitief maken...' })) return false;
    toast(`Kans definitief voor ${eur(r.amount)}.`, 'g');
    laad(true);
    if (r.contract === 'offerte') await offerteDefinitief({ o: { ...o, final: true }, s: r.docs });   // contract volgens de getekende offerte
    if (r.contract === 'full' || r.contract === 'tm') {
      await openModal((close) => (<>
        <h3>{r.contract === 'full' ? 'Full Service-contract' : 'Time & Materials-contract'} · {o.company}</h3>
        <div className="hint" style={{ marginTop: 0 }}>Maandabonnementen (pakket, licenties, losse diensten) komen op dit contract. Tarieven altijd: Level 1 € 75, Level 2 € 127,50 per uur (excl. btw).
          {r.contract === 'full' ? ' Uren binnen Full Service worden nooit gefactureerd.' : ' Uurtje factuurtje: de uren komen in Facturatie.'}</div>
        <FullService o={{ companyId: o.companyId, company: o.company }} pakket={r.contract === 'full'} close={(ok) => close(ok)} />
      </>), { wide: true });
    }
    if (r.project) project({ ...o, final: true });
    return true;
  };
  const verloren = async (o) => {
    if (!await ask(`"${o.title}" op verloren zetten?

Was het een nieuwe klant die alleen voor deze kans bestond, dan zet de app het bedrijf in Autotask op inactief en ruimt de lege site in Datto RMM op.`, 'Verloren', true)) return;
    const x = await act('sa.verloren', { id: o.id }, { msg: 'Op verloren zetten en opruimen...' });
    if (x) { toast(`Kans op verloren gezet.${x.cleaned?.length ? ` Opgeruimd: ${x.cleaned.join('; ')}.` : ''}${x.kept?.length ? ` ${x.kept.join('; ')}.` : ''}`, 'g'); laad(true); }
  };
  const details = (o) => openModal((close) => <KansDetail o={o} mag={d.canStatus} close={close} />, { wide: true });
  const project = async (o) => {
    if (!o.final) { await definitief({ ...o, _naarProject: true }); return; }
    const r = await openModal((close) => <ProjectVenster o={o} close={close} />, { wide: true });
    if (!r) return;
    const x = await act('pr.vankans', { opportunityId: o.id, ...r }, { msg: r.templateId ? 'Project aanmaken en fasen/taken uit het template kopiëren...' : 'Project aanmaken...' });
    if (x) {
      toast(`Project aangemaakt${r.templateId ? ` met ${x.phases} fase(n) en ${x.tasks} taak/taken` : ''}.${x.errors && x.errors.length ? ` ${x.errors.length} onderdeel/onderdelen niet gekopieerd.` : ''}`, x.errors && x.errors.length ? 'e' : 'g');
      laad(true);
      if (onProject) onProject(x.id);
    }
  };

  const geopend = open && (d.opportunities || []).find((o) => o.id === open);
  if (geopend) {
    return <KansPagina o={geopend} opt={opt} d={d} beheerder={beheerder} naarOfferte={naarOfferte} onTerug={() => setOpen(null)} onOpslaan={() => laad(true)}
      startOfferte={startOfferte?.id === geopend.id ? startOfferte : null} onOfferteGestart={() => setStartOfferte(null)}
      onBulk={async (a) => { if (a === 'final') { await definitief(geopend); return; } if (await bulk(a, [geopend.id]) && a === 'delete') setOpen(null); }} onProjectMaken={() => project(geopend)} onProject={onProject} />;
  }

  const stapVan = (o) => (o.project || o.work ? 'project' : o.final ? 'final' : o.process?.waitCustomer ? 'klant' : o.process?.action ? 'sales' : 'open');
  const STAP_TEKST = { project: 'Project of ticket loopt', final: 'Definitief, nog geen project', klant: 'Wacht op klant', sales: 'Sales aan zet', open: 'Open kans' };
  const STAP_NR = { open: 1, sales: 2, klant: 2, final: 3, project: 4 };
  const WERK = [['Klant', 'bestaande klant of nieuwe (prospect)', Building2], ['Wat verkoop je?', 'servicecontract of eenmalige opdracht', Plus], ['Offerte', 'maken, versturen, akkoord', FileText],
    ['Na akkoord', 'klant, contract of opdracht, bestellen, licenties', CheckCircle2], ['Uitvoering', 'werkticket of project', FolderPlus]];
  const FILTERS = [['open', 'Open', (d.opportunities || []).filter((o) => !o.final).length, TrendingUp], ['sales', 'Sales aan zet', t.action || 0, Pencil],
    ['klant', 'Wacht op klant', t.waitCustomer || 0, Building2], ['final', 'Nog geen project', t.noProject || 0, FolderPlus], ['project', 'Project of ticket', null, BriefcaseBusiness], ['alle', 'Alle', (d.opportunities || []).length, null]];
  return (
    <div className="mg klanten breed sa-kansen">
      <KpiRij>
        <Kpi icon={TrendingUp} n={eur(t.pipeline || 0)} l="Open pipeline" s={`${t.open || 0} open kans(en)`} k="c" on={toon === 'open'} onClick={() => setToon('open')} />
        <Kpi icon={Scale} n={eur(t.weighted || 0)} l="Gewogen" s="bedrag x slagingskans" k="b" />
        <Kpi icon={Pencil} n={t.action || 0} l="Sales aan zet" s="offerte of document klaarzetten" k={t.action ? 'o' : 'n'} on={toon === 'sales'} onClick={() => setToon(toon === 'sales' ? 'open' : 'sales')} />
        <Kpi icon={Building2} n={t.waitCustomer || 0} l="Wacht op klant" s="akkoord of handtekening" k="b" on={toon === 'klant'} onClick={() => setToon(toon === 'klant' ? 'open' : 'klant')} />
        <Kpi icon={Trophy} n={eur(t.wonAmount || 0)} l="Definitief (12 mnd)" s={`${t.won || 0} kans(en) gewonnen`} k="g" on={toon === 'project'} onClick={() => setToon(toon === 'project' ? 'open' : 'project')} />
        <Kpi icon={FolderPlus} n={t.noProject || 0} l="Nog geen project" s="definitief, wacht op project" k={t.noProject ? 'r' : 'g'} on={toon === 'final'} onClick={() => setToon(toon === 'final' ? 'open' : 'final')} />
      </KpiRij>
      <div className="cd-werk">
        {WERK.map(([l, s2, I], i) => <div key={l} className="cd-werkstap"><span className="cd-werknr">{i + 1}</span><I size={18} /><span><b>{l}</b><small>{s2}</small></span></div>)}
      </div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {bestel > 0 && <div className="msg warn" style={{ display: 'flex', gap: 10, alignItems: 'center' }}><ShoppingCart size={16} /><span style={{ flex: 1 }}><b>{bestel} product(en) te bestellen</b> op de bestellijst (niet op voorraad, aangevraagd door collega's).</span>
        {onVoorraad && <Btn s v="p" onClick={onVoorraad}>Naar de bestellijst</Btn>}</div>}
      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek kans of klant..." /></div>
        <span className="hint" style={{ margin: 0, flex: 1 }}>Stand {d.at} · {d.canEdit ? 'invoeren en definitief maken' : 'inzien en er een project van maken'}</span>
        <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>
        <VervangKnop />
        {d.canEdit && <Btn v="p" icon={Plus} onClick={traject} title="Klant, wat je verkoopt, kans en offerte in vaste stappen">Nieuw verkooptraject</Btn>}
      </div>
      {d.canEdit && (
        <div className="sa-snel">
          <span className="sa-snel-l">Zonder verkooptraject</span>
          <button type="button" onClick={() => vastePrijsTicket()} title="Klant is al akkoord, bijv. nieuwe computer: product uit de voorraad + vaste prijs installatie"><Receipt size={15} />Vaste prijs-ticket</button>
          <button type="button" onClick={async () => { await contractDocsKiezen(); naarDocs(); }} title="Alleen NDA, verwerkersovereenkomst en SLA (bijv. vernieuwen voor een bestaande klant)"><FileText size={15} />Alleen contractdocumenten</button>
          <button type="button" onClick={losseKlant} title="Alleen een klant aanmaken in Autotask, met Datto RMM-site, zonder kans"><Building2 size={15} />Alleen klant aanmaken</button>
          <button type="button" onClick={() => bewerk(null)} title="Losse kans zonder stappen (oude werkwijze)"><Plus size={15} />Losse kans</button>
        </div>)}
      {d.canEdit && los.length > 0 && (
        <div className="mg-kaart" style={{ marginBottom: 12, borderLeft: '4px solid var(--or, #f59e0b)' }}>
          <b style={{ color: 'var(--navy)' }}>Offertes zonder verkooptraject ({los.length})</b>
          <div className="hint" style={{ margin: '2px 0 6px' }}>Gemaakt met de oude losse Offerte-knop, nog niet getekend of definitief. Maak er met één klik een verkooptraject van: de kans neemt de offerte met alle versies over, daarna zie je de volgende stappen.</div>
          {los.map((x) => (
            <div key={x.companyId} className="sdq-rij" style={{ alignItems: 'center', gap: 10 }}>
              <Avatar t={x.company} />
              <span style={{ flex: 1, minWidth: 0 }}><b>{x.company}</b> <span className="hint" style={{ margin: 0 }}>{[x.nummer, x.titel].filter(Boolean).join(' · ')} · {x.regels} regel(s) · {x.soort === 'klus' ? `eenmalige opdracht, ${eur(x.totals.eenmalig)}${x.totals.maand ? ` + ${eur(x.totals.maand)} p/m` : ''}${x.totals.jaar ? ` + ${eur(x.totals.jaar)} per jaar` : ''}` : `servicecontract, ${eur(x.totals.maand)} p/m${x.totals.eenmalig ? ` + ${eur(x.totals.eenmalig)} eenmalig` : ''}`}{x.last ? ` · gemaakt ${datum(x.last)}` : ' · nog niet gemaakt'}</span></span>
              <Btn s v="p" onClick={() => vanOfferte(x)}>Verkooptraject maken</Btn>
            </div>))}
        </div>)}
      <div className="rk-pills sa-filter">{FILTERS.map(([k, l, n, I]) => <button type="button" key={k} className={toon === k ? 'on' : ''} onClick={() => setToon(k)}>{I && <I size={14} />}{l}{n != null && <span>{n}</span>}</button>)}</div>
      {d.canStatus && lijst.length > 0 && (
        <div className="sdq-bulk">
          <AllesVink ids={lijst.map((o) => o.id)} value={sel} onChange={setSel} label={`Alles selecteren (${lijst.length})`} />
          {sel.length > 0 && <>
            <b>{sel.length} gekozen</b>
            <Btn s v="p" icon={CheckCircle2} onClick={() => bulk('final', sel)}>Definitief</Btn>
            <Btn s icon={ThumbsDown} onClick={() => bulk('lost', sel)}>Verloren</Btn>
            <Btn s icon={Trash2} onClick={() => bulk('delete', sel)}>Verwijderen</Btn>
          </>}
        </div>)}
      <div className="cd-lijst">
        {!lijst.length && <div className="rk-leeg"><TrendingUp size={34} /><b>{(d.opportunities || []).length ? 'Geen kansen in deze selectie' : 'Nog geen verkoopkansen'}</b>
          <span>{(d.opportunities || []).length ? 'Kies een andere tegel of filter, of wis het zoeken.' : d.canEdit ? 'Begin met Nieuwe kans.' : 'Sales voert de kansen in.'}</span></div>}
        {lijst.map((o) => {
          const st = stapVan(o);
          return (
            <div key={o.id} className={`cd-kaart sa-kaart s-${st}${sel.includes(o.id) ? ' gekozen' : ''}`}>
              <div className="cd-rij" onClick={() => setOpen(o.id)} title="Openklikken: alles zien en bewerken">
                {d.canStatus && <input type="checkbox" checked={sel.includes(o.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel((x) => (e.target.checked ? [...x, o.id] : x.filter((y) => y !== o.id)))} />}
                <Avatar t={o.company || o.title} />
                <span className="cd-naam"><b>{o.title}</b><small>{o.company}{o.contact ? ` · ${o.contact}` : ''}{o.stageLabel ? ` · ${o.stageLabel}` : ''}</small></span>
                <span className="sa-chips">
                  {o.prospect && <Chip k="o" title="Nieuwe klant: wordt klant na akkoord">prospect</Chip>}
                  {o.project ? <Chip k="g" title={o.project.name}>project {o.project.number}</Chip> : o.work ? <WerkChip w={o.work} /> : o.final ? <Chip k="o">definitief</Chip> : <Chip>{o.status || 'open'}</Chip>}
                </span>
                <span className="sa-bedrag"><b>{eur(o.amount)}</b><small>{o.monthly ? `${eur(o.monthly)} p/m · ` : ''}{o.final ? `definitief ${datum(o.closed)}` : `verwacht ${datum(o.close)}`}</small></span>
                <span className="sa-kans" title={`Slagingskans ${o.probability}%`}><i style={{ width: `${Math.max(0, Math.min(100, Number(o.probability) || 0))}%` }} /><small>{o.probability}%</small></span>
                <span className="cd-stand"><span className="cd-stappen">{[1, 2, 3, 4].map((n) => <i key={n} className={n <= STAP_NR[st] ? 'a' : ''} />)}</span><small>{STAP_TEKST[st]}</small></span>
                <span className="sa-acties" onClick={(e) => e.stopPropagation()}>
                  {d.canStatus && !o.final && <Btn s icon={CheckCircle2} onClick={() => definitief(o)}>Definitief</Btn>}
                  {d.canStatus && !o.final && <Btn s icon={ThumbsDown} onClick={() => bulk('lost', [o.id])} title="Kans verloren: op verloren zetten (nieuwe klant wordt opgeruimd)">Verloren</Btn>}
                  {o.work?.kind === 'ticket' && <Btn s icon={BriefcaseBusiness} onClick={() => openTicket(o.work.id)} title="Het werk van deze werkofferte loopt in dit ticket">Ticket</Btn>}
                  {!o.project && !o.offer && (d.canProject ?? beheerder) && <Btn s v="p" icon={FolderPlus} onClick={() => project(o)}
                    title={o.final ? 'Klantproject maken' : 'Definitief maken en er meteen een klantproject van maken'}>Project maken</Btn>}
                  {o.project && onProject && <Btn s icon={BriefcaseBusiness} onClick={() => onProject(o.project.id)}>Project</Btn>}
                  <ChevronRight size={17} className="sa-pijl" onClick={() => setOpen(o.id)} />
                </span>
              </div>
              {o.description && <div className="sa-omschr" onClick={() => setOpen(o.id)}>{o.description}</div>}
              {o.process && <div className="sa-proces" onClick={() => setOpen(o.id)}><StandKort p={o.process} /></div>}
            </div>);
        })}
      </div>
    </div>);
}

const heeftKlant = (id) => id !== null && id !== undefined && id !== '';   // Autotask-bedrijf 0 = Justdata zelf, ook een klant

function KansVenster({ o, opt, close }) {
  const [v, setV] = useState(o ? { title: o.title, companyId: o.companyId, company: o.company, contactId: o.contactId || '', amount: o.amount, monthly: o.monthly || '', months: '',
    onetime: '', cost: o.cost || '', probability: o.probability, close: o.close, stage: o.stage || '', description: o.description }
    : { title: '', companyId: null, company: '', contactId: '', amount: '', onetime: '', monthly: '', months: 12, cost: '', probability: 50, close: '', stage: '', description: '' });
  const [zoek, setZoek] = useState('');
  const [nieuwK, setNieuwK] = useState(false);
  const [metOfferte, setMetOfferte] = useState(true);   // nieuwe kans: daarna direct de offerte maken
  const [klaarK, setKlaarK] = useState(null);   // na een nieuwe klant: wat er allemaal is geregeld (Autotask, Datto RMM, Full Service)
  const [bedr, setBedr] = useState([]);
  const [contacten, setContacten] = useState([]);
  const t = useRef(null);
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  useEffect(() => {
    clearTimeout(t.current);
    if (zoek.trim().length < 2) { setBedr([]); return undefined; }
    t.current = setTimeout(() => api('sd.bedrijven', { q: zoek.trim() }, { quiet: true }).then((r) => setBedr(r.companies)).catch(() => {}), 300);
    return () => clearTimeout(t.current);
  }, [zoek]);
  // Contactpersonen van de klant; een net aangemaakte contactpersoon blijft erin, ook als Autotask hem nog niet teruggeeft
  useEffect(() => {
    if (!heeftKlant(v.companyId)) return;
    api('at.contacten', { companyId: v.companyId, fresh: true }, { quiet: true })
      .then((r) => setContacten((oud) => [...(r.contacts || []), ...oud.filter((c) => c.id && !(r.contacts || []).some((x) => x.id === c.id))]))
      .catch(() => {});
  }, [v.companyId]);
  const totaal = o ? Number(v.amount || 0) : Number(v.onetime || 0);
  const ok = v.title.trim().length >= 3 && heeftKlant(v.companyId) && totaal >= 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><TrendingUp size={18} />{o ? 'Kans wijzigen' : 'Nieuwe saleskans'}</h3>
      <label className="f">Klant</label>
      {heeftKlant(v.companyId) ? <div className="btns" style={{ alignItems: 'center' }}><b>{v.company}</b>{!o && <button className="linkknop" onClick={() => { setContacten([]); setV({ ...v, companyId: null, company: '', contactId: '' }); }}>andere klant</button>}</div> : (
        <>
          <div className="btns" style={{ alignItems: 'center', margin: 0 }}>
            <div className="ts-zoek" style={{ flex: 1 }}><Search size={14} /><input autoFocus value={zoek} onChange={(e) => setZoek(e.target.value)} placeholder="Zoek klant in Autotask..." /></div>
            <Btn s icon={Building2} onClick={() => setNieuwK(true)}>Nieuwe klant</Btn>
          </div>
          {nieuwK && <div className="card" style={{ padding: 12, marginTop: 8 }}><NieuweKlant naam={zoek} vervolgKeuze={false} close={async (r) => {
            if (!r) { setNieuwK(false); return; }
            const x = await nieuweKlantMaken(r, v.title);
            if (x) {
              setNieuwK(false); setContacten([{ id: x.contact.id, name: x.contact.name }]); setV({ ...v, companyId: x.company.id, company: x.company.name, contactId: x.contact.id || '' });
              setKlaarK(x.done);
            }
          }} /></div>}
          <div style={{ display: 'grid', gap: 4, marginTop: 6 }}>{bedr.map((b) => <button key={b.id} type="button" className="ts-proj" onClick={() => setV({ ...v, companyId: b.id, company: b.name })}><b>{b.name}</b></button>)}</div>
        </>)}
      {klaarK && <KlantKlaar done={klaarK} />}
      {heeftKlant(v.companyId) && <>
        <label className="f">Contactpersoon</label>
        <select value={v.contactId || ''} onChange={z('contactId')} style={{ width: 'auto', minWidth: 260 }}>
          <option value="">Geen</option>{contacten.map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ''}</option>)}
        </select></>}
      <label className="f">Titel (wat wordt er verkocht?)</label>
      <input value={v.title} onChange={z('title')} placeholder="Bijv. Nieuwe inrichting Microsoft 365 + IMAP-migratie" style={{ width: '100%' }} />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Eenmalige projectprijs (excl. btw)</label><input type="number" min={0} step="0.01" value={o ? v.amount : v.onetime} onChange={z(o ? 'amount' : 'onetime')} style={{ width: 190 }} placeholder="bijv. migratie, inrichting" /></div>
        <div><label className="f">Kosten (optioneel)</label><input type="number" min={0} step="0.01" value={v.cost} onChange={z('cost')} style={{ width: 150 }} placeholder="inkoop / uren derden" /></div>
        {Number(v.cost) > 0 && totaal > 0 && <div style={{ alignSelf: 'flex-end', paddingBottom: 8 }} className="hint">marge {eur(totaal - Number(v.cost))} ({Math.round(((totaal - Number(v.cost)) / totaal) * 100)}%)</div>}
      </div>
      <div className="hint" style={{ marginTop: 4 }}>Een los bedrag (bijv. migratie of inrichting) vul je hier in. Pakket, licenties, abonnementen, producten en arbeid zet je in de offerte bij deze kans; maandabonnementen komen na Definitief op het Full Service- of Time &amp; Materials-contract van de klant (Level 1 € 75, Level 2 € 127,50 per uur).</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div><label className="f">Slagingskans (%)</label><input type="number" min={0} max={100} value={v.probability} onChange={z('probability')} style={{ width: 110 }} /></div>
        <div><label className="f">Verwachte afsluitdatum</label><input type="date" value={v.close} onChange={z('close')} style={{ width: 170 }} /></div>
        <div><label className="f">Fase</label><select value={v.stage || ''} onChange={z('stage')} style={{ width: 'auto', minWidth: 180 }}>
          <option value="">Standaard</option>{(opt?.stages || []).map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>
        {(opt?.sources || []).length > 0 && <div><label className="f">Bron</label><select value={v.source || ''} onChange={z('source')} style={{ width: 'auto', minWidth: 160 }}>
          <option value="">-</option>{opt.sources.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>}
        {(opt?.ratings || []).length > 0 && <div><label className="f">Beoordeling</label><select value={v.rating || ''} onChange={z('rating')} style={{ width: 'auto', minWidth: 140 }}>
          <option value="">-</option>{opt.ratings.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}</select></div>}
      </div>
      <label className="f">Aanlevering voor het project (wat is er afgesproken, scope, wensen, contactmomenten)</label>
      <textarea rows={5} value={v.description} onChange={z('description')} placeholder="Dit wordt de projectomschrijving als er een project van wordt gemaakt." />
      {!o && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={metOfferte} onChange={(e) => setMetOfferte(e.target.checked)} />
        <span><b>Daarna direct de offerte maken</b> (pakket, licenties, producten, arbeid; als PDF om te laten tekenen). Kan ook later op de kanspagina.</span></label>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ ...(!o ? { offerte: metOfferte, company: v.company } : {}), ...(o ? { id: o.id, amount: Number(v.amount || 0) } : { onetime: Number(v.onetime || 0) }), source: v.source ? +v.source : null, rating: v.rating ? +v.rating : null,
          title: v.title.trim(), companyId: v.companyId, contactId: v.contactId ? +v.contactId : null, cost: Number(v.cost || 0), probability: Number(v.probability || 0),
          close: v.close || null, stage: v.stage ? +v.stage : null, description: v.description })}>{o ? 'Opslaan' : metOfferte ? 'Invoeren en offerte maken' : 'Invoeren'}</button></div>
    </>);
}

// Definitief maken: definitief eenmalig bedrag + wat er daarna moet gebeuren (contract voor de maandabonnementen, project)
function DefinitiefVenster({ o, close }) {
  const [bedrag, setBedrag] = useState(o.amount || 0);
  const [contract, setContract] = useState('full');
  const [proj, setProj] = useState(!!o._naarProject);
  const [docs, setDocs] = useState(null);   // offerte van deze klant: contract volgens de offerte (v2.105)
  useEffect(() => {
    if (!heeftKlant(o.companyId)) return;
    api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then((x) => {
      setDocs(x);
      const off = x?.data?.offerte || {};
      if (off.contract) setContract('bestaand');
      else if ((off.regels || []).some((r) => String(r.naam || '').trim()) && x.saved) setContract('offerte');
    }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const off = docs?.data?.offerte || {};
  const metOfferte = !off.contract && (off.regels || []).some((r) => String(r.naam || '').trim()) && docs?.saved;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Definitief: {o.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{o.company}. De kans gaat in Autotask op gewonnen (Closed) met het definitieve bedrag.</div>
      <label className="f">Definitieve eenmalige projectprijs (excl. btw)</label>
      <input type="number" min={0} step="0.01" value={bedrag} onChange={(e) => setBedrag(e.target.value)} style={{ width: 200 }} autoFocus />
      <label className="f">Maandabonnementen van de klant (pakket, licenties)</label>
      <div style={{ display: 'grid', gap: 6 }}>
        {off.contract && <div className="hint" style={{ margin: 0 }}>Volgens de offerte is al een contract gemaakt: <b>{(off.contract.contracts || []).map((x) => x.name).join(', ')}</b>.</div>}
        {metOfferte && <label className="chk"><input type="radio" checked={contract === 'offerte'} onChange={() => setContract('offerte')} /><span><b>Contract volgens de offerte {off.nummer || ''}</b> (aanbevolen): dezelfde regels en prijzen, Full Service of Time &amp; Materials</span></label>}
        <label className="chk"><input type="radio" checked={contract === 'full'} onChange={() => setContract('full')} /><span><b>Full Service-contract samenstellen</b>: pakket + licenties per maand, uren vallen binnen het contract (nooit gefactureerd)</span></label>
        <label className="chk"><input type="radio" checked={contract === 'tm'} onChange={() => setContract('tm')} /><span><b>Time &amp; Materials-contract</b>: uurtje factuurtje (Level 1 € 75, Level 2 € 127,50), licenties los erop</span></label>
        <label className="chk"><input type="radio" checked={contract === 'bestaand'} onChange={() => setContract('bestaand')} /><span>De klant heeft al een contract (niets aanmaken)</span></label>
      </div>
      <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={proj} onChange={(e) => setProj(e.target.checked)} /><span>Daarna meteen het project aanmaken (bijv. de migratie)</span></label>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={bedrag === '' || Number(bedrag) < 0} onClick={() => close({ amount: Number(bedrag), contract, project: proj, docs })}><CheckCircle2 size={14} /> Definitief maken</button></div>
    </>);
}

function ProjectVenster({ o, close }) {
  const [t, setT] = useState(null);
  const vandaag = new Date().toISOString().slice(0, 10);
  const [v, setV] = useState({ name: o.title, templateId: '', start: vandaag, end: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10), leadId: '', description: o.description || '',
    vast: false, contractId: null, amount: '', hours: '' });
  useEffect(() => { api('pr.templates', { opportunityId: o.id }, { quiet: true }).then(setT).catch((e) => setT({ templates: [], people: [], error: e.message })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FolderPlus size={18} />Klantproject maken</h3>
      <div className="hint" style={{ marginTop: 0 }}>Van de definitieve kans <b>{o.title}</b> voor <b>{o.company}</b> ({eur(o.amount)}). Het project wordt aan de kans gekoppeld.</div>
      {!t ? <Loading text="Templates ophalen..." /> : <>
        {t.error && <Msg kind="warn">{t.error}</Msg>}
        <label className="f">Projectnaam</label><input value={v.name} onChange={z('name')} style={{ width: '100%' }} />
        <label className="f">Template (fasen en taken worden gekopieerd)</label>
        <select value={v.templateId} onChange={z('templateId')} style={{ width: 'auto', minWidth: 320 }}>
          <option value="">Geen template (leeg project)</option>{t.templates.map((x) => <option key={x.id} value={x.id}>{x.name}{x.std ? ' (wordt aangemaakt)' : ''}</option>)}
        </select>
        <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div><label className="f">Start</label><input type="date" value={v.start} onChange={z('start')} style={{ width: 170 }} /></div>
          <div><label className="f">Gepland klaar</label><input type="date" value={v.end} onChange={z('end')} style={{ width: 170 }} /></div>
          <div><label className="f">Projectleider (voert het project uit) *</label><select value={v.leadId} onChange={z('leadId')} style={{ width: 'auto', minWidth: 220 }}>
            <option value="">Kies de projectleider...</option>{t.people.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
        </div>
        <label className="f">Projectomschrijving (aanlevering van sales)</label>
        <textarea rows={5} value={v.description} onChange={z('description')} />
        <label className="f"><b>Contract voor dit project</b></label>
        {t.fixedContract ? <Msg kind="ok">De vaste prijs is al vastgelegd: <b>{t.fixed?.linked?.name}</b>{t.fixed?.linked?.amount ? ` (${eur(t.fixed.linked.amount)})` : ''}. Het project krijgt dat contract; je hoeft hier niets te kiezen.</Msg> : <>
          <div className="btns">
            <Kies on={!v.vast && !v.contractId} onClick={() => setV({ ...v, vast: false, contractId: null })}>Geen (uren volgens nacalculatie)</Kies>
            {(t.fixed?.others || []).map((k) => <Btn key={k.id} s v={v.contractId === k.id ? 'p' : ''} onClick={() => setV({ ...v, vast: false, contractId: k.id })} title="Bestaand vaste prijs-contract van deze klant">{k.name}{k.amount ? ` (${eur(k.amount)})` : ''}</Btn>)}
            <Kies on={v.vast} onClick={() => setV({ ...v, vast: true, contractId: null })}>Nieuwe vaste prijs (fixed price-contract)</Kies>
          </div>
          {v.vast && <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
            <div><label className="f">Vaste prijs (excl. btw)</label><input type="number" step="0.01" autoFocus value={v.amount} onChange={z('amount')} style={{ width: 160 }} placeholder="bijv. migratieprijs" /></div>
            <div><label className="f">Geschatte uren</label><input type="number" step="0.5" value={v.hours} onChange={z('hours')} style={{ width: 120 }} /></div>
            <div className="hint" style={{ alignSelf: 'flex-end' }}>Fixed Price-contract, nooit het standaardcontract, gekoppeld aan het project.</div>
          </div>}
        </>}
      </>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        {t && !v.leadId && <span className="hint" style={{ marginRight: 'auto' }}>Kies eerst de projectleider: die krijgt een e-mail en ziet het project bij Mijn projecten.</span>}
        <button className="btn p" disabled={!t || !v.leadId || !v.name.trim() || !v.start || !v.end || v.end < v.start || (v.vast && !(Number(v.amount) > 0))}
          onClick={() => close({ name: v.name.trim(), templateId: v.templateId || null, start: v.start, end: v.end, leadId: v.leadId ? +v.leadId : null, description: v.description,
            contractId: v.contractId || null, fixedAmount: v.vast ? Number(v.amount) : null, fixedHours: v.vast ? Number(v.hours || 0) : null })}>Project maken</button></div>
    </>);
}

// Notities en bijlagen bij een kans (offerte, afspraken). Notities = Autotask-notities bij de kans; bijlagen tot ~6 MB.
function KansDetail({ o, mag, close, inline }) {
  const [d, setD] = useState(null);
  const [bewerk, setBewerk] = useState(null);   // {noteId?, title, text}
  const bestand = useRef(null);
  const laad = () => api('sa.notities', { id: o.id }, { quiet: true }).then(setD).catch((e) => setD({ notes: [], files: [], error: e.message }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const bewaar = async () => {
    if (await act('sa.notitie', { id: o.id, noteId: bewerk.noteId, title: bewerk.title, text: bewerk.text }, { msg: 'Notitie opslaan...' })) { setBewerk(null); laad(); }
  };
  const weg = async (n) => {
    if (!await ask(`Notitie "${n.title}" verwijderen?`, 'Verwijderen')) return;
    if (await act('sa.notitie', { id: o.id, noteId: n.id, title: n.title, remove: true }, { msg: 'Verwijderen...' })) laad();
  };
  const upload = async (f) => {
    if (!f) return;
    if (f.size > 6 * 1024 * 1024) { toast('Dit bestand is groter dan 6 MB; Autotask accepteert via de API ongeveer 6 MB per bestand.', 'e'); return; }
    const data = await new Promise((ok, mis) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = mis; r.readAsDataURL(f); });
    if (await act('sa.bijlage', { id: o.id, name: f.name, data }, { msg: `${f.name} toevoegen...` })) { toast(`${f.name} toegevoegd.`, 'g'); laad(); }
  };
  const bestandWeg = async (b) => {
    if (!await ask(`Bijlage "${b.name}" verwijderen uit Autotask?`, 'Verwijderen')) return;
    if (await act('sa.bijlage', { id: o.id, fileId: b.id, remove: true }, { msg: 'Verwijderen...' })) laad();
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Paperclip size={18} />{o.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{o.company}{o.contact ? ` · ${o.contact}` : ''} · {eur(o.amount)}</div>
      {o.description && <div className="pr-omschrijving" style={{ marginBottom: 10 }}>{o.description}</div>}
      {!d ? <Loading text="Notities en bijlagen ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        <div className="headrow" style={{ margin: '6px 0' }}><b><FileText size={15} /> Bijlagen</b>
          {mag && <><input ref={bestand} type="file" hidden onChange={(e) => { upload(e.target.files[0]); e.target.value = ''; }} />
            <Btn s icon={Upload} onClick={() => bestand.current.click()}>Bestand toevoegen</Btn></>}</div>
        {d.files.length ? d.files.map((b) => (
          <div key={b.id} className="sdq-rij" style={{ alignItems: 'center' }}>
            <FileText size={16} /><div className="sdq-hoofd" onClick={() => act('sa.bijlage', { id: o.id, fileId: b.id, open: true }, { msg: 'Bijlage openen...' })}>
              <div className="sdq-titel">{b.name}</div><div className="sdq-meta"><span>{b.at}</span><span>klik om te openen</span></div></div>
            {mag && <Btn s icon={Trash2} onClick={() => bestandWeg(b)} title="Verwijderen" />}
          </div>)) : <div className="hint">Nog geen bijlagen (bijvoorbeeld de offerte).</div>}
        <div className="headrow" style={{ margin: '14px 0 6px' }}><b><StickyNote size={15} /> Notities</b>
          {mag && !bewerk && <Btn s icon={Plus} onClick={() => setBewerk({ title: 'Notitie', text: '' })}>Notitie</Btn>}</div>
        {bewerk && (
          <div className="card" style={{ padding: 10, marginBottom: 8 }}>
            <input value={bewerk.title} onChange={(e) => setBewerk({ ...bewerk, title: e.target.value })} style={{ width: '100%' }} placeholder="Titel" />
            <textarea rows={5} autoFocus value={bewerk.text} onChange={(e) => setBewerk({ ...bewerk, text: e.target.value })} style={{ marginTop: 6 }} placeholder="Wat is er besproken of afgesproken?" />
            <div className="btns" style={{ marginTop: 6 }}><Btn s onClick={() => setBewerk(null)}>Annuleren</Btn><Btn s v="p" disabled={!bewerk.text.trim()} onClick={bewaar}>Opslaan</Btn></div>
          </div>)}
        {d.notes.length ? d.notes.map((n) => (
          <div key={n.id} style={{ borderTop: '1px solid var(--bd)', padding: '8px 0' }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}><b>{n.title}</b><span className="hint" style={{ margin: 0 }}>{n.at}{n.by ? ` · ${n.by}` : ''}</span>
              {mag && <span style={{ marginLeft: 'auto', display: 'flex', gap: 4 }}><Btn s icon={Pencil} onClick={() => setBewerk({ noteId: n.id, title: n.title, text: n.text })} title="Bewerken" />
                <Btn s icon={Trash2} onClick={() => weg(n)} title="Verwijderen" /></span>}</div>
            <div style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{n.text}</div>
          </div>)) : !bewerk && <div className="hint">Nog geen notities.</div>}
      </>}
      {!inline && <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div>}
    </>);
}

// Nieuwe klant (altijd type Customer) met primaire contactpersoon, vanuit een saleskans
export function NieuweKlant({ naam, close, rmmStandaard = true, vervolgKeuze = true, prospect = false }) {
  const [v, setV] = useState({ name: naam || '', phone: '', address: '', postalCode: '', city: '', web: '', firstName: '', lastName: '', email: '', contactPhone: '', title: '' });
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  // Direct mee regelen: site in Datto RMM en (optioneel) Full Service-contract als standaardcontract voor tickets
  const [rmm, setRmm] = useState(null);       // {configured}
  const eerste = new Date(); eerste.setDate(1);
  const [x, setX] = useState({ rmm: rmmStandaard, pax8: true, full: false, vervolg: vervolgKeuze ? 'offerte' : '' });
  const [px, setPx] = useState(null);   // {allowed}: Pax8-bedrijf mee aanmaken (inkoop, sales, directie)
  const [cfg, setCfg] = useState(STANDAARD_CFG);
  const [per, setPer] = useState({ start: eerste.toISOString().slice(0, 10), months: 12 });
  useEffect(() => { api('rmm.status', {}, { quiet: true }).then((s) => setRmm({ configured: !!s.configured })).catch(() => setRmm({ configured: false })); }, []);
  useEffect(() => { api('px.inkoop.bedrijf.stand', {}, { quiet: true }).then((s) => setPx({ allowed: !!s.allowed })).catch(() => setPx({ allowed: false })); }, []);
  // Pax8 eist deze velden; zolang 'Bedrijf aanmaken in Pax8' aan staat zijn ze verplicht en rood zolang ze leeg zijn
  const PAX8_EIS = [['address', 'adres'], ['postalCode', 'postcode'], ['city', 'plaats'], ['email', 'e-mail contactpersoon']];
  const pax8Mist = PAX8_EIS.filter(([k]) => (k === 'email' ? !/@.+\./.test(v.email) : !v[k].trim())).map(([, l]) => l);
  const metPax8 = x.pax8 && !!px?.allowed && !prospect;
  const pax8Klaar = !pax8Mist.length;
  const ok = v.name.trim().length >= 2 && v.phone.trim() && v.firstName.trim() && v.lastName.trim() && (!metPax8 || pax8Klaar);
  const verplicht = (k) => (k === 'name' || k === 'phone' || k === 'firstName' || k === 'lastName') || (metPax8 && PAX8_EIS.some(([e]) => e === k));
  const leegVeld = (k) => verplicht(k) && (k === 'email' ? !/@.+\./.test(v.email) : !String(v[k]).trim());
  const veld = (k, l, w = 220, type = 'text') => <div><label className="f">{l}{verplicht(k) && <span className="verplicht-ster" title={metPax8 && PAX8_EIS.some(([e]) => e === k) ? 'Verplicht voor Pax8' : 'Verplicht'}> *</span>}</label>
    <input type={type} value={v[k]} onChange={z(k)} style={{ width: w }} className={leegVeld(k) ? 'veld-leeg' : ''}
      placeholder={k === 'web' && /@.+\./.test(v.email) ? `bijv. ${v.email.split('@')[1]}` : ''} /></div>;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Building2 size={18} />{prospect ? 'Nieuwe klant (prospect)' : 'Nieuwe klant'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{prospect
        ? <>Wordt in Autotask aangemaakt als <b>Prospect</b> met de contactpersoon als primaire contactpersoon. Na akkoord op de offerte wordt het een klant, met site in Datto RMM en bedrijf in Pax8.</>
        : <>Wordt in Autotask aangemaakt als <b>Customer</b>, met de contactpersoon als <b>primaire contactpersoon</b>. Het project komt daarna meteen op deze klant.</>}</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('name', 'Bedrijfsnaam', 320)}{veld('phone', 'Telefoon (verplicht)', 180)}{veld('web', 'Website', 220)}</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('address', 'Adres', 260)}{veld('postalCode', 'Postcode', 120)}{veld('city', 'Plaats', 200)}</div>
      <label className="f" style={{ marginTop: 12 }}><b>Primaire contactpersoon</b></label>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('firstName', 'Voornaam', 180)}{veld('lastName', 'Achternaam', 200)}{veld('title', 'Functie', 180)}</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>{veld('email', 'E-mail', 260, 'email')}{veld('contactPhone', 'Telefoon', 180)}</div>
      {!prospect && <>
      <label className="f" style={{ marginTop: 12 }}><b>Direct mee regelen</b></label>
      <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}><input type="checkbox" checked={x.rmm && !!rmm?.configured} disabled={!rmm?.configured} onChange={(e) => setX({ ...x, rmm: e.target.checked })} />
        <span><b>Site aanmaken in Datto RMM</b>{rmm && !rmm.configured && <span className="hint" style={{ margin: 0 }}> (Datto RMM is nog niet gekoppeld: Servicedesk &gt; Instellingen)</span>}</span></label>
      {px?.allowed && <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer', marginTop: 4 }}><input type="checkbox" checked={x.pax8} onChange={(e) => setX({ ...x, pax8: e.target.checked })} />
        <span><b>Bedrijf aanmaken in Pax8</b> <span className="hint" style={{ margin: 0 }}>(om licenties te kunnen bestellen; de contactpersoon wordt Admin, Billing en Technical. Velden met * zijn verplicht voor Pax8. Geen website? Dan neemt de app het domein van het e-mailadres.)</span></span></label>}
      {metPax8 && !pax8Klaar && <div className="px-eis"><b>Nog nodig voor Pax8:</b> {pax8Mist.join(', ')}. Of zet het vinkje uit en maak het bedrijf later aan in Pax8.</div>}
      <div style={{ marginTop: 8 }}><b>Dienstverlening</b></div>
      <div className="btns" style={{ marginTop: 4 }}>
        <Kies on={x.full && cfg.pakket !== false} onClick={() => { setX({ ...x, full: true }); setCfg({ ...cfg, pakket: true }); }}>Full Service (pakket)</Kies>
        <Kies on={x.full && cfg.pakket === false} onClick={() => { setX({ ...x, full: true }); setCfg({ ...cfg, pakket: false }); }}>Geen pakket: uurtje factuurtje + losse diensten</Kies>
        <Kies on={!x.full} onClick={() => setX({ ...x, full: false })}>Nog geen contract</Kies>
      </div>
      {x.full && (
        <div className="card" style={{ padding: 10, marginTop: 6 }}>
          <div className="hint" style={{ marginTop: 0 }}>{cfg.pakket !== false
            ? <>Recurring Service-contract <b>Full Service - {v.name.trim() || 'klantnaam'}</b> wordt het <b>standaardcontract</b>: alle servicedesktickets vallen eronder, behalve after hours / emergency. Het pakket komt als Service Bundle met het aantal gebruikers.</>
            : <><b>Time &amp; Materials - {v.name.trim() || 'klantnaam'}</b> wordt het standaardcontract (uurtje factuurtje, tarief Level 1 en Level 2). Losse diensten (bijv. alleen EasyDMARC of een licentie) komen op een apart contract <b>Diensten - {v.name.trim() || 'klantnaam'}</b>.</>}</div>
          <Samensteller cfg={cfg} onChange={setCfg} periode={per} onPeriode={setPer} />
        </div>)}
      </>}
      {vervolgKeuze && <>
        <div style={{ marginTop: 10 }}><b>Daarna verder met</b> <span className="hint" style={{ margin: 0 }}>(salestraject: offerte, dan NDA, verwerkersovereenkomst en SLA)</span></div>
        <div className="btns" style={{ marginTop: 4 }}>
          {[['offerte', 'Offerte maken'], ['docs', 'Contractdocumenten maken (NDA, VWO, SLA)'], ['beide', 'Offerte en daarna contractdocumenten'], ['', 'Niets, alleen de klant']].map(([k, l]) => (
            <Kies key={k} on={x.vervolg === k} onClick={() => setX({ ...x, vervolg: k })}>{l}</Kies>))}
        </div></>}
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!ok} onClick={() => close({ ...Object.fromEntries(Object.entries(v).map(([k, w]) => [k, w.trim()])), rmm: !prospect && x.rmm && !!rmm?.configured, pax8: metPax8,
          full: !prospect && x.full ? { cfg, ...per } : null, vervolg: x.vervolg, prospect })}>{prospect ? 'Prospect aanmaken' : `Klant aanmaken${x.vervolg ? ' en verder' : ''}`}</button></div>
    </>);
}

// Klant aanmaken in Autotask, daarna (als gekozen) de site in Datto RMM en het Full Service-contract. Geeft {company, contact, done}.
export async function nieuweKlantMaken(r, omschrijving = '') {
  const { rmm, pax8, full, vervolg, ...klant } = r;
  const x = await act('sa.bedrijf.nieuw', klant, { msg: 'Klant en contactpersoon aanmaken in Autotask...' });
  if (!x) return null;
  const done = [{ ok: true, t: `Klant ${x.company.name} met primaire contactpersoon ${x.contact.name} in Autotask` }];
  if (rmm) {
    const s = await act('rmm.site.nieuw', { name: x.company.name, description: omschrijving }, { msg: 'Site aanmaken in Datto RMM...' });
    done.push(s ? { ok: true, t: `Site ${s.site.name} ${s.exists ? 'bestond al' : 'aangemaakt'} in Datto RMM`, url: s.site.url } : { ok: false, t: 'Site in Datto RMM niet aangemaakt (zie melding)' });
  }
  if (pax8) {
    const p = await act('px.inkoop.bedrijf.nieuw', { autotaskCompanyId: x.company.id, company: { name: x.company.name, street: klant.address || '', postalCode: klant.postalCode || '', city: klant.city || '', country: 'NL', phone: klant.phone || '', website: klant.web || '' },
      contact: { firstName: klant.firstName, lastName: klant.lastName, email: klant.email || '', phone: klant.contactPhone || klant.phone || '' } }, { msg: 'Bedrijf aanmaken in Pax8...' });
    done.push(p ? { ok: true, t: `Bedrijf ${p.name} aangemaakt in Pax8${p.status ? ` (${p.status})` : ''}` } : { ok: false, t: 'Bedrijf niet aangemaakt in Pax8 (zie melding); kan later via het bedrijfsvenster > Pax8' });
  }
  if (full) {
    const c = await act('sa.contract.samenstellen', { companyId: x.company.id, companyName: x.company.name, ...full }, { msg: 'Full Service-contract samenstellen in Autotask...' });
    done.push(c ? { ok: !c.errors.length, t: `${c.contracts.map((k) => k.name).join(' en ')}: € ${c.calc.monthly.toFixed(2)} per maand${c.calc.setup ? `, setup € ${c.calc.setup.toFixed(2)}` : ''}${c.excluded.length ? `, buiten het contract: ${c.excluded.join(', ')}` : ''}${c.errors.length ? `; let op: ${c.errors.join('; ')}` : ''}` }
      : { ok: false, t: 'Contract niet aangemaakt (zie melding)' });
  }
  toast(`Klant ${x.company.name} aangemaakt.`, 'g');
  return { ...x, done, vervolg: vervolg || '' };
}

// v2.109: na een nieuwe klant meteen door met de offerte en/of de contractdocumenten (keuze in NieuweKlant). Geeft true als er iets geopend is.
export async function naKlantVervolg(x) {
  if (!x?.vervolg) return false;
  const k = { companyId: x.company.id, company: x.company.name };
  if (x.vervolg === 'offerte' || x.vervolg === 'beide') {
    const { offerteMaken } = await import('./Offerte.jsx');
    await offerteMaken(k);
  }
  if (x.vervolg === 'docs' || x.vervolg === 'beide') await contractDocs(k);
  return true;
}

function KlantKlaar({ done }) {
  return (
    <div className="card" style={{ padding: 10, marginTop: 8, background: 'var(--acl)' }}>
      {done.map((d, i) => <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>{d.ok ? <CheckCircle2 size={14} color="var(--gr)" /> : <ThumbsDown size={14} color="var(--or)" />}<span>{d.t}</span>
        {d.url && <button className="linkknop" onClick={() => act('open.url', { url: d.url }, { nobusy: true, quiet: true })}>Openen</button>}</div>)}
    </div>);
}

async function losseKlant() {
  const r = await openModal((close) => <NieuweKlant naam="" close={close} />, { wide: true });
  if (!r) return;
  const x = await nieuweKlantMaken(r);
  if (!x) return;
  if (await naKlantVervolg(x)) return;
  const docs = await openModal((close) => <><h3>Klant aangemaakt</h3><KlantKlaar done={x.done} />
    <div className="hint">Volgende stap in het salesproces: de NDA, verwerkersovereenkomst en SLA op naam van {x.company.name}.</div>
    <div className="foot"><button className="btn" onClick={() => close(false)}>Sluiten</button><Btn icon={Receipt} onClick={() => close('offerte')}>Offerte maken</Btn><Btn v="p" icon={FileText} onClick={() => close(true)}>Contractdocumenten maken</Btn></div></>);
  if (docs === 'offerte') naKlantVervolg({ ...x, vervolg: 'offerte' });
  else if (docs) contractDocs({ companyId: x.company.id, company: x.company.name });
}

// Een opengeklikte kans: alles zien en bewerken (gegevens, status, notities, bijlagen) en het project maken
function KansPagina({ o, opt, d, beheerder, naarOfferte, onTerug, onOpslaan, onBulk, onProjectMaken, onProject, startOfferte, onOfferteGestart }) {
  const [sleutel, setSleutel] = useState(0);   // formulier opnieuw opbouwen na opslaan
  const [docs, setDocs] = useState(null);   // stand van offerte en contractdocumenten (salesstappen)
  const [docsGen, setDocsGen] = useState(0);
  const laadDocs = () => { setDocsGen((g) => g + 1); if (heeftKlant(o.companyId)) api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setDocs).catch(() => setDocs({ error: true })); };
  useEffect(() => { if (!o.offer) laadDocs(); }, [o.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  // Net ingevoerde kans met 'daarna direct de offerte maken'
  useEffect(() => {
    if (!startOfferte || !heeftKlant(o.companyId)) return;
    onOfferteGestart();
    offerteMaken({ companyId: o.companyId, company: o.company, opportunityId: o.id, soort: startOfferte.soort }).then(() => laadDocs());
  }, [startOfferte]); // eslint-disable-line react-hooks/exhaustive-deps
  const opslaan = async (r) => {
    if (!r) { onTerug(); return; }
    if (await act('sa.opslaan', r, { msg: 'Kans opslaan in Autotask...' })) { toast('Kans bijgewerkt.', 'g'); onOpslaan(); setSleutel((x) => x + 1); }
  };
  // v2.123.5: met een offerte loopt definitief via de offerte (eenmalige opdracht = vaste prijs + werkticket, geen project nodig);
  // de knoppen bovenin volgen dat, zodat niemand denkt dat er een project moet komen.
  const tr = docs && !docs.error && !o.offer && heeftKlant(o.companyId) ? trajectStappen({ o, s: docs }) : null;
  const metOfferte = !!tr && ['gemaakt', 'verstuurd', 'akkoord'].includes(tr.st.k);
  const klus = metOfferte && tr.soort === 'klus';
  const viaOfferte = async () => { if (await offerteDefinitief({ o, s: docs })) { laadDocs(); onOpslaan(); } };
  return (
    <div className="mg klanten breed">
      <div className="btns" style={{ alignItems: 'center', marginBottom: 10 }}>
        <Btn s icon={ChevronLeft} onClick={onTerug}>Alle kansen</Btn>
        <h2 style={{ margin: '0 0 0 6px', flex: 1, minWidth: 0 }}>{o.title}</h2>
        {o.project ? <Chip k="g">project {o.project.number}</Chip> : o.work ? <WerkChip w={o.work} /> : o.final ? <Chip k="o">definitief</Chip> : <Chip>{o.status || 'open'}</Chip>}
        {d.canStatus && !o.final && !o.offer && <><Btn s icon={ThumbsDown} onClick={() => onBulk('lost')}>Verloren</Btn>
          {metOfferte ? !tr.def && <Btn s v="p" icon={CheckCircle2} onClick={viaOfferte} title={klus ? 'Vaste prijs-opdracht met werkticket (en hardware op de bestellijst); geen project nodig' : 'Contract in Autotask volgens de offerte'}>{klus ? 'Definitief: werkticket maken' : 'Definitief: contract maken'}</Btn>
            : <Btn s icon={CheckCircle2} onClick={() => onBulk('final')}>Definitief</Btn>}</>}
        {d.canStatus && <Btn s icon={Trash2} onClick={() => onBulk('delete')}>Verwijderen</Btn>}
        {d.canStatus && heeftKlant(o.companyId) && /lost|verloren/i.test(o.status || '') && <Btn s v="d" icon={Trash2} onClick={() => bedrijfVerwijderen(o.companyId, o.company)}
          title="Verloren kans: de klant (prospect) opruimen in Autotask en eventueel in Datto RMM">Klant verwijderen</Btn>}
        {o.work?.kind === 'ticket' && <Btn s icon={BriefcaseBusiness} onClick={() => openTicket(o.work.id)}>Ticket openen</Btn>}
        {!o.project && !o.offer && (d.canProject ?? beheerder) && <Btn s v={metOfferte ? undefined : 'p'} icon={FolderPlus} onClick={onProjectMaken}
          title={klus ? 'Alleen bij groter werk met meerdere fasen; het werk loopt anders via het werkticket' : undefined}>{klus ? 'Toch een project' : 'Project maken'}</Btn>}
        {o.project && onProject && <Btn s icon={BriefcaseBusiness} onClick={() => onProject(o.project.id)}>Naar project</Btn>}
      </div>
      {o.offer ? <WerkofferteKans o={o} naarOfferte={naarOfferte} /> : <Traject o={o} s={docs} herlaad={laadDocs} onOpslaan={onOpslaan} onProjectMaken={onProjectMaken} onProject={onProject} magProject={d.canProject ?? beheerder} />}
      <KansStand p={o.process} naarOfferte={naarOfferte} />
      <div className="sa-pagina">
        <div className="mg-kaart">
          <div className="hint" style={{ marginTop: 0 }}>{o.company}{o.contact ? ` · ${o.contact}` : ''} · {eur(o.amount)} · {o.probability}% · verwacht {datum(o.close)}{o.owner ? ` · eigenaar ${o.owner}` : ''}</div>
          {d.canEdit ? <KansVenster key={sleutel} o={o} opt={opt} close={opslaan} inline /> : <div className="pr-omschrijving">{o.description || 'Geen omschrijving.'}</div>}
        </div>
        <div>{heeftKlant(o.companyId) && !o.offer && <div className="mg-kaart" style={{ marginBottom: 12 }}><OfferteKaart o={o} s={docs} herlaad={laadDocs} /></div>}
          {heeftKlant(o.companyId) && !o.offer && <div className="mg-kaart" style={{ marginBottom: 12 }}><ContractDocsKaart key={docsGen} o={o} /></div>}<div className="mg-kaart" style={{ marginBottom: 12 }}><ContractKaart o={o} mag={d.canEdit} /></div><div className="mg-kaart"><KansDetail o={o} mag={d.canStatus} inline close={() => {}} /></div></div>
      </div>
    </div>);
}
// ---------------------------------------------------------------- stand van werkoffertes en contractdocumenten per kans (h_kansstand.py)
const WACHT = { sales: ['Sales aan zet', 'o'], klant: ['Wacht op klant', 'b'], intern: ['Wacht op interne goedkeuring', 'o'], klaar: ['Klaar', 'g'] };

function StandKort({ p }) {
  const w = WACHT[p.next?.wait];
  return (
    <div className="sa-stand">
      {w && <Chip k={w[1]}>{w[0]}</Chip>}
      <span className="sa-nu">{p.next?.text}</span>{p.items.length > 1 && <span className="hint" style={{ margin: 0 }}>verder:</span>}
      {p.items.slice(1).map((x, i) => <span key={i} className={`sa-punt ${x.color || 'mu'}`} title={x.who || ''}><b>{x.title}</b> {x.label}</span>)}
    </div>);
}

function WerkChip({ w }) {
  return <Chip k="g" title={w.title}>{w.kind === 'ticket' ? `ticket ${w.number || w.id}` : `project ${w.title || ''}`.trim()}</Chip>;
}

// Kans uit een werkofferte (bijv. één telefoon vanuit een ticket): alleen die offerte hoort erbij. Geen NDA, verwerkersovereenkomst of SLA
// (dat zijn losse contractdocumenten voor nieuwe klanten of een vernieuwing) en geen project: het werk loopt in het ticket of project.
function WerkofferteKans({ o, naarOfferte }) {
  const w = o.work;
  return (
    <div className="card" style={{ padding: 12, marginBottom: 12, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
      <FileText size={18} color="var(--ac)" />
      <div style={{ flex: 1, minWidth: 240 }}>
        <b>Werkofferte {o.offer.nr}</b>
        <div className="hint" style={{ margin: 0 }}>Deze kans hoort bij een offerteaanvraag. {w ? `Het werk loopt in ${w.kind === 'ticket' ? `ticket ${w.number || w.id}${w.title ? ` (${w.title})` : ''}` : `project ${w.title || ''}`}; daar wordt het uitgevoerd en afgerond, er is geen apart project nodig.` : 'Het werk loopt in het project van deze kans.'} Contractdocumenten (NDA, verwerkersovereenkomst, SLA) staan hier los van.</div>
      </div>
      {naarOfferte && <Btn s icon={FileText} onClick={() => naarOfferte(o.offer.id)}>Naar de offerte</Btn>}
      {w?.kind === 'ticket' && <Btn s v="p" icon={BriefcaseBusiness} onClick={() => openTicket(w.id)}>Ticket openen</Btn>}
    </div>);
}

function KansStand({ p, naarOfferte }) {
  if (!p?.items?.length) return null;
  return (
    <div className="mg-kaart sa-standkaart">
      <b style={{ color: 'var(--navy)' }}>Waar staat deze kans?</b>
      <span className="hint" style={{ margin: '0 0 0 8px' }}>Werkoffertes en contractdocumenten, wie aan zet is en wat er bij de klant ligt.</span>
      <table style={{ width: '100%', marginTop: 6 }}><tbody>{p.items.map((x, i) => (
        <tr key={i}>
          <td style={{ width: 210 }}><b>{x.title}</b></td>
          <td><Chip k={x.color || ''}>{x.label}</Chip></td>
          <td>{WACHT[x.wait] && <Chip k={WACHT[x.wait][1]}>{WACHT[x.wait][0]}</Chip>}</td>
          <td className="hint" style={{ margin: 0 }}>{x.who}</td>
          <td style={{ textAlign: 'right' }}>{x.kind === 'offerte' && naarOfferte && <Btn s onClick={() => naarOfferte(x.id)}>Offerte openen</Btn>}</td>
        </tr>))}</tbody></table>
    </div>);
}
