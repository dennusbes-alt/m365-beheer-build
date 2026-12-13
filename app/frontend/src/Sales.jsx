// Sales (v2.141): één werklijst met wat je nu moet doen (SalesWerk.jsx) en de contractdocumenten.
// De route is kort: offerte maken en versturen (OfferteMaken.jsx) -> wachten op de klant -> klant is akkoord, alles verwerken (Akkoord.jsx).
// Dit bestand haalt de gegevens op, voert de knoppen uit en bevat de kanspagina en de vensters voor kans, definitief, project en nieuwe klant.
import TemplateInhoud, { LEEG_PLAN, planLeeg } from './TemplateInhoud.jsx';
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { BriefcaseBusiness, Building2, CheckCircle2, ChevronLeft, FileText, FolderPlus, History, ListChecks, MonitorX, Paperclip, Pencil, Plus, Receipt, Search, StickyNote, ThumbsDown, ThumbsUp, Trash2, TrendingUp, Upload } from 'lucide-react';
import { act, api, lees } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Loading, SubNav, Kies } from './ui.jsx';
import { openVervanging } from './Vervanging.jsx';
import { nl } from './Grafiek.jsx';
import { ContractKaart, FullService, STANDAARD_CFG, Samensteller, vastePrijsTicket } from './Contracten.jsx';
import { bedrijfVerwijderen } from './Bedrijven.jsx';
import { ContractDocsKaart, contractDocs, contractDocsKiezen } from './ContractDocs.jsx';
import { OfferteKaart } from './Offerte.jsx';
import { Voorbeeld, offerteMaken, offerteNieuw } from './OfferteMaken.jsx';
import { klantAkkoord } from './Akkoord.jsx';
import { OfferteDetail } from './Offertes.jsx';
import { isKlus, klusRegels, offerteTotalen } from './OfferteRegels.jsx';
import { Traject } from './Verkooptraject.jsx';
import SalesWerk, { Meer, Voortgang, bedragTekst, herinnerKans, lopendeVerzending, volgende } from './SalesWerk.jsx';
import { Hero } from './Rijk.jsx';
import { doorgeven, openTicket, startTab } from './store.jsx';

const ContractDocsOverzicht = lazy(() => import('./ContractDocs.jsx').then((m) => ({ default: m.ContractDocsOverzicht })));

const eur = (v) => `€ ${nl(v, Number(v) % 1 ? 2 : 0)}`;   // centen tonen als ze er zijn (bijv. € 127,50)
const datum = (s) => (s ? String(s).slice(0, 10).split('-').reverse().join('-') : '-');

export default function Sales(props) {
  // 'kansen' en 'offertes' zijn de oude tabbladen (snelzoeken, Mijn dag): die staan nu samen in de werklijst
  const [begin] = useState(() => (doorgeven.kans || doorgeven.offerte ? 'werk' : startTab('sales', 'werk')));   // altijd beginnen bij de werklijst
  const [deel, setDeel] = useState(begin === 'docs' ? 'docs' : 'werk');
  const [wacht, setWacht] = useState(null);
  useEffect(() => { api('sa.docs.overzicht', {}, { quiet: true }).then((r) => setWacht(r.counts?.tekenen || 0)).catch(() => {}); }, []);

  return (
    <>
      <SubNav los value={deel} onChange={setDeel} items={[['werk', 'Werklijst', ListChecks, 0, 'Alles wat op jou wacht: kansen, offertes en aanvragen van collega’s'],
        ['docs', 'Contractdocumenten', FileText, wacht || 0, 'NDA, verwerkersovereenkomst en SLA: maken, laten tekenen en terugvinden']]}
        extra={deel === 'docs' ? 'NDA, verwerkersovereenkomst en SLA per klant.' : 'Kansen, offertes en aanvragen van collega’s in één lijst.'} />
      {deel === 'docs' ? <div className="mg klanten breed"><Suspense fallback={<Loading text="Laden..." />}><ContractDocsOverzicht onTelling={setWacht} /></Suspense></div>
        : <Werk {...props} startFilter={begin === 'offertes' ? 'aanvraag' : 'alles'} naarDocs={() => setDeel('docs')} />}
    </>);
}

function Werk({ beheerder, onProject, onVoorraad, naarDocs, startFilter }) {
  const [d, setD] = useState(null);
  const [oa, setOa] = useState(null);   // offerteaanvragen van collega's
  const [los, setLos] = useState([]);   // lopende offertes zonder kans
  const [opt, setOpt] = useState(null);
  const [bestel, setBestel] = useState(null);   // aantal te bestellen producten (bestellijst Voorraad)
  const [open, setOpen] = useState(() => { const x = doorgeven.kans; delete doorgeven.kans; return x || null; });   // kans (ook vanuit Mijn dag)
  const [vraag, setVraag] = useState(() => { const x = doorgeven.offerte; delete doorgeven.offerte; return x || null; });   // offerteaanvraag
  const laad = (fresh) => Promise.all([
    lees('sa.overzicht', { fresh: !!fresh }, setD).catch((e) => setD((w) => ({ opportunities: [], totals: {}, ...(w || {}), error: e.message }))),
    lees('oa.lijst', { fresh: !!fresh }, setOa).catch(() => setOa((w) => w || { requests: [] })),
    api('sa.offertes.los', { fresh: !!fresh }, { quiet: true }).then((r) => setLos(r.offers || [])).catch(() => {}),
  ]);
  useEffect(() => {
    laad(false);
    api('sa.opties', {}, { quiet: true }).then(setOpt).catch(() => setOpt({ stages: [], ratings: [], sources: [], canEdit: false }));
    api('vr.overzicht', {}, { quiet: true }).then((r) => setBestel(r.totals?.toOrder || 0)).catch(() => {});
    const naar = () => { if (doorgeven.offerte) { setVraag(doorgeven.offerte); delete doorgeven.offerte; } };
    window.addEventListener('jd-naar', naar);
    return () => window.removeEventListener('jd-naar', naar);
  }, []);
  if (!d || !oa) return <div className="mg klanten breed"><Loading text="Werklijst ophalen uit Autotask..." /></div>;

  // ---- kansen: gewonnen, verloren, verwijderen
  const bulk = async (actie, ids) => {
    const tekst = { final: 'op gewonnen zetten', lost: 'op verloren zetten', delete: 'verwijderen (in Autotask op Inactief; ze verdwijnen uit de lijst)' }[actie];
    const uitleg = actie === 'lost' ? '\n\nWas het een nieuwe klant die alleen voor deze kans bestond (geen andere kansen, geen actief contract, geen open tickets), '
      + 'dan zet de app het bedrijf en de contactpersonen in Autotask op inactief en ruimt de lege site in Datto RMM op. Bestaande klanten blijven staan.' : '';
    const knop = { final: 'Gewonnen', lost: 'Verloren', delete: 'Verwijderen' }[actie];
    if (!await ask(`${ids.length === 1 ? 'Deze kans' : `${ids.length} kansen`} ${tekst}?${uitleg}`, knop, actie !== 'final')) return false;
    const x = await act('sa.status', { action: actie, ids }, { msg: actie === 'lost' ? 'Op verloren zetten en opruimen...' : 'Bijwerken in Autotask...' });
    if (!x) return false;
    const mis = x.errors || [];   // audit C11: een fout bij één kans houdt de rest niet tegen
    toast(`${x.ok} kans(en) bijgewerkt.${mis.length ? ` Niet gelukt (${mis.length}): ${mis.join('; ')}.` : ''}${x.cleaned?.length ? ` Opgeruimd: ${x.cleaned.join('; ')}.` : ''}${x.kept?.length ? ` ${x.kept.join('; ')}.` : ''}`, mis.length ? 'w' : 'g');
    laad(true);
    return true;
  };
  const losseKans = async () => {
    const r = await openModal((close) => <KansVenster o={null} opt={opt} close={close} />, { wide: true });
    if (!r) return;
    const { offerte, ...kans } = r;
    const x = await act('sa.opslaan', kans, { msg: 'Kans invoeren in Autotask...' });
    if (!x) return;
    toast('Kans ingevoerd.', 'g');
    if (offerte && x.id) await offerteMaken({ companyId: kans.companyId, company: kans.company, opportunityId: x.id });
    await laad(true);
    if (x.id) setOpen(x.id);
  };
  // Gewonnen zonder offerte in de app: bedrag vastleggen, daarna zo nodig het contract en het project
  const definitief = async (o) => {
    const r = await openModal((close) => <DefinitiefVenster o={o} close={close} />, { wide: true });
    if (!r) return false;
    if (!await act('sa.definitief', { id: o.id, amount: r.amount }, { msg: 'Op gewonnen zetten...' })) return false;
    toast(`Kans gewonnen voor ${eur(r.amount)}.`, 'g');
    laad(true);
    if (r.contract === 'offerte') await klantAkkoord({ o: { ...o, final: true }, s: r.docs, onProject });   // contract volgens de offerte
    if (r.contract === 'full' || r.contract === 'tm') {
      await openModal((close) => (<>
        <h3>{r.contract === 'full' ? 'Full Service-contract' : 'Time & Materials-contract'} · {o.company}</h3>
        <div className="hint" style={{ marginTop: 0 }}>Maandabonnementen (pakket, licenties, losse diensten) komen op dit contract. Tarieven altijd: Level 1 € 75, Level 2 € 127,50 per uur (excl. btw).
          {r.contract === 'full' ? ' Uren binnen Full Service worden nooit gefactureerd.' : ' Uurtje factuurtje: de uren komen in Facturatie.'}</div>
        <FullService o={{ companyId: o.companyId, company: o.company }} pakket={r.contract === 'full'} close={(ok) => close(ok)} />
      </>), { wide: true });
    }
    if (r.project) await project({ ...o, final: true });
    laad(true);
    return true;
  };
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

  // ---- de knop van een regel
  const doe = async (o, k) => {
    const wie = { companyId: o.companyId, company: o.company, opportunityId: o.id };
    if (k === 'bekijk') { setOpen(o.id); return; }
    if (k === 'project') { project(o); return; }
    if (!heeftKlant(o.companyId)) { toast('Bij deze kans staat geen klant. Vul die eerst in.', 'o'); setOpen(o.id); return; }
    if (k === 'offerte') await offerteMaken(wie);
    else if (k === 'herinneren') { if (!await herinnerKans(o)) return; } else if (k === 'verwerken') await klantAkkoord({ o, onProject }); else if (k === 'docs') await contractDocs(wie);
    laad(true);
  };
  const doeAanvraag = async (r, k) => {
    if (k === 'oppakken') {   // 'Offerte maken' bij een nieuwe aanvraag: meteen oppakken (de aanvrager krijgt bericht), geen aparte klik
      if (await act('oa.oppakken', { id: r.id }, { msg: 'Aanvraag oppakken...' })) { toast('Aanvraag opgepakt: de aanvrager krijgt bericht.', 'g'); await laad(true); }
      setVraag(r.id);
      return;
    }
    const x = lopendeVerzending(r);
    if (k !== 'herinneren' || !x) { setVraag(r.id); return; }
    const u = await act('oa.verzend.herinneren', { id: r.id, sendId: x.id }, { msg: 'Herinnering sturen...' });
    if (u) { toast(`Herinnering gestuurd naar ${u.to?.name || u.to || 'de klant'}.`, 'g'); laad(true); }
  };
  const nieuweOfferte = async () => { await offerteNieuw(); setTimeout(() => laad(true), 400); };

  const aanvraag = vraag && (oa.requests || []).find((r) => r.id === vraag);
  if (aanvraag) {
    return (
      <div className="mg klanten breed sw">
        <div className="sw-terug"><Btn icon={ChevronLeft} onClick={() => { setVraag(null); laad(true); }}>Terug naar de werklijst</Btn></div>
        <OfferteDetail key={aanvraag.id} o={aanvraag} d={oa} onWijzig={() => laad(true)} sluit={() => { setVraag(null); laad(true); }} />
      </div>);
  }
  const geopend = open && (d.opportunities || []).find((o) => o.id === open);
  if (geopend) {
    return <KansPagina key={geopend.id} o={geopend} opt={opt} d={d} beheerder={beheerder} naarOfferte={(id) => setVraag(id)} onTerug={() => setOpen(null)} herlaad={() => laad(true)} doe={doe}
      onDefinitief={() => definitief(geopend)} onBulk={async (a) => { if (await bulk(a, [geopend.id])) setOpen(null); }} onProjectMaken={() => project(geopend)} onProject={onProject} />;
  }
  return <SalesWerk d={d} aanvragen={oa.requests} los={los} bestel={bestel} beheerder={beheerder} onVoorraad={onVoorraad} startFilter={startFilter} verversen={() => { setD(null); laad(true); }} onBulk={bulk}
    doe={doe} doeAanvraag={doeAanvraag} doeLos={async (x) => { await offerteMaken({ companyId: x.companyId, company: x.company }); setTimeout(() => laad(true), 400); }} nieuweOfferte={nieuweOfferte}
    meer={[d.canEdit && ['Vaste prijs-ticket', Receipt, () => vastePrijsTicket(), { uitleg: 'Klant is al akkoord, bijvoorbeeld een pc met installatie' }],
      d.canEdit && ['Kans zonder offerte', Plus, losseKans, { uitleg: 'Alvast vastleggen dat er iets speelt' }],
      d.canEdit && ['Alleen een klant aanmaken', Building2, losseKlant, { uitleg: 'In Autotask, met Datto RMM en Pax8' }],
      d.canEdit && ['Alleen contractdocumenten', FileText, async () => { await contractDocsKiezen(); naarDocs(); }, { uitleg: 'NDA, verwerkersovereenkomst en SLA' }],
      ['Vervangingsrapport', MonitorX, () => openVervanging(), { uitleg: 'Verouderde computers van een klant, als PDF' }]]} />;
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
      <div className="hint" style={{ marginTop: 4 }}>Een los bedrag (bijv. migratie of inrichting) vul je hier in. Pakket, licenties, abonnementen, producten en arbeid zet je in de offerte bij deze kans; maandabonnementen komen na akkoord op het Full Service- of Time &amp; Materials-contract van de klant (Level 1 € 75, Level 2 € 127,50 per uur).</div>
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
  const [plan, setPlan] = useState(LEEG_PLAN);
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
        <TemplateInhoud templateId={v.templateId} plan={plan} onPlan={setPlan} />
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
          onClick={() => close({ name: v.name.trim(), templateId: v.templateId || null, plan: planLeeg(plan) ? null : plan, start: v.start, end: v.end, leadId: v.leadId ? +v.leadId : null, description: v.description,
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

// Een kans op de hele breedte: bovenaan de ene volgende stap, daaronder de offerte, gegevens, contracten, notities en alle stappen
function KansPagina({ o, opt, d, beheerder, naarOfferte, onTerug, herlaad, doe, onDefinitief, onBulk, onProjectMaken, onProject }) {
  const [tab, setTab] = useState('offerte');
  const [sleutel, setSleutel] = useState(0);   // formulier opnieuw opbouwen na opslaan
  const [docs, setDocs] = useState(null);   // gegevens van offerte en contractdocumenten
  const [gen, setGen] = useState(0);
  const klant = heeftKlant(o.companyId);
  const laadDocs = () => { setGen((g) => g + 1); if (klant && !o.offer) api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }, { quiet: true }).then(setDocs).catch((e) => setDocs({ error: true, tekst: e.message })); };
  useEffect(laadDocs, [o.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const ververs = () => { laadDocs(); herlaad(); };
  const opslaan = async (r) => {
    if (!r) { setTab('offerte'); return; }
    if (await act('sa.opslaan', r, { msg: 'Kans opslaan in Autotask...' })) { toast('Kans bijgewerkt.', 'g'); ververs(); setSleutel((x) => x + 1); }
  };
  const v = volgende(o);
  const q = o.process?.quote;
  const magProject = d.canProject ?? beheerder;
  const nu = async (k) => { await doe(o, k); laadDocs(); };
  const bedrag = bedragTekst(q?.totals).length ? bedragTekst(q.totals).join(' + ') : Number(o.amount) > 0 ? eur(o.amount) : '';
  const off = docs?.data?.offerte || {};
  const regels = (off.regels || []).filter((r) => String(r.naam || '').trim());
  const klus = isKlus(off);
  const geldend = klus ? klusRegels(regels) : regels;
  const knop = v.k === 'bekijk' || (v.k === 'project' && !magProject) ? null : v;
  const ticket = q?.ticket || (o.work?.kind === 'ticket' ? o.work : null);
  const proj = o.project || q?.project;
  const TABS = [['offerte', 'Offerte', Receipt], ['gegevens', 'Gegevens', Pencil], !o.offer && ['contract', 'Contract en documenten', FileText], ['notities', 'Notities en bijlagen', StickyNote], !o.offer && ['stappen', 'Alle stappen', History]].filter(Boolean);
  return (
    <div className="mg klanten breed sw">
      <div className="sw-terug"><Btn icon={ChevronLeft} onClick={onTerug}>Terug naar de werklijst</Btn></div>
      <Hero icon={TrendingUp} titel={o.title} sub={[o.company, o.contact, bedrag].filter(Boolean).join(' · ')}
        acties={<>
          {!o.offer && knop && <Btn v="p" icon={v.k === 'verwerken' ? ThumbsUp : undefined} onClick={() => nu(v.k)}>{v.l}</Btn>}
          {!o.offer && v.stap === 2 && <Btn icon={ThumbsUp} onClick={() => nu('verwerken')}>Klant is akkoord</Btn>}
          {o.offer && <Btn v="p" icon={FileText} onClick={() => naarOfferte(o.offer.id)}>Naar de offerteaanvraag</Btn>}
          {ticket && <Btn icon={BriefcaseBusiness} onClick={() => openTicket(ticket.id)}>Ticket openen</Btn>}
          {proj && onProject && <Btn icon={BriefcaseBusiness} onClick={() => onProject(proj.id)}>Project openen</Btn>}
          <Meer items={[
            !o.offer && klant && q?.lines && v.k !== 'offerte' && ['Offerte aanpassen of opnieuw sturen', Receipt, () => nu('offerte'), { uitleg: 'Opent de offerte met alle eerdere versies' }],
            !o.offer && d.canStatus && !o.final && !q?.lines && ['Gewonnen zonder offerte', CheckCircle2, onDefinitief, { uitleg: 'De afspraak is buiten de app gemaakt' }],
            !o.offer && magProject && !proj && v.k !== 'project' && ['Project maken', FolderPlus, onProjectMaken, { uitleg: 'Voor groter werk met fasen en taken' }],
            d.canStatus && !o.final && !o.offer && ['Verloren', ThumbsDown, () => onBulk('lost'), { uitleg: 'De klant gaat niet door' }],
            d.canStatus && /lost|verloren/i.test(o.status || '') && klant && ['Klant verwijderen', Trash2, () => bedrijfVerwijderen(o.companyId, o.company), { gevaar: true, uitleg: 'Opruimen in Autotask en Datto RMM' }],
            d.canStatus && ['Kans verwijderen', Trash2, () => onBulk('delete'), { gevaar: true, uitleg: 'Verdwijnt uit de lijst, in Autotask inactief' }]]} />
        </>}>
      </Hero>
      {!o.offer && <div className="sw-nubalk"><Voortgang stap={v.stap} groot /><div className={`sw-nutekst g-${v.groep}`}><small>{v.groep === 'jij' ? 'Jij bent aan zet' : v.groep === 'klant' ? 'Wacht op de klant' : 'Stand'}</small><b>{v.t}</b></div></div>}
      <div className="sw-filter sw-tabs" role="tablist">{TABS.map(([k, l, I]) => <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}><I size={15} />{l}</button>)}</div>

      {tab === 'offerte' && (o.offer ? <WerkofferteKans o={o} naarOfferte={naarOfferte} />
        : !klant ? <Msg kind="warn">Bij deze kans staat geen klant. Vul die in bij Gegevens, dan kun je een offerte maken.</Msg>
          : !docs ? <Loading text="Offerte ophalen..." /> : docs.error ? <Msg kind="warn">De offerte kon niet worden opgehaald. {docs.tekst}</Msg>
            : !docs.saved || !regels.length ? <div className="rk-leeg"><Receipt size={34} /><b>Er is nog geen offerte</b><span>Maken en versturen gaat in één scherm. De app vult de gegevens van de klant alvast in.</span>
              {d.canEdit && <Btn v="p" icon={Receipt} onClick={() => nu('offerte')}>Offerte maken</Btn>}</div>
              : <div className="sw-twee"><Voorbeeld v={docs.data} o={off} regels={geldend} klus={klus} tot={offerteTotalen(geldend)} aan={{ name: docs.data.ondertekenaar || '' }} titel={off.titel || 'Offerte'} />
                <div className="mg-kaart"><OfferteKaart o={o} s={docs} herlaad={ververs} /></div></div>)}
      {tab === 'gegevens' && <div className="mg-kaart sw-smal">
        <div className="hint" style={{ marginTop: 0 }}>{o.company} · {eur(o.amount)} · {o.probability}% kans · verwacht {datum(o.close)}{o.owner ? ` · eigenaar ${o.owner}` : ''}. Het bedrag volgt vanzelf uit de offerte.</div>
        {d.canEdit ? <KansVenster key={sleutel} o={o} opt={opt} close={opslaan} inline /> : <div className="pr-omschrijving">{o.description || 'Geen omschrijving.'}</div>}</div>}
      {tab === 'contract' && <div className="sw-twee gelijk">
        {klant && <div className="mg-kaart"><ContractDocsKaart key={gen} o={o} /></div>}
        <div className="mg-kaart"><ContractKaart o={o} mag={d.canEdit} /></div></div>}
      {tab === 'notities' && <div className="mg-kaart sw-smal"><KansDetail o={o} mag={d.canStatus} inline close={() => {}} /></div>}
      {tab === 'stappen' && <Traject o={o} s={docs} herlaad={ververs} onOpslaan={herlaad} onProjectMaken={onProjectMaken} onProject={onProject} magProject={magProject} />}
    </div>);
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
