// v2.141: werklijst van Sales: "wat moet ik doen?" in één lijst, met per regel precies één knop voor de volgende stap.
// In de lijst staan samen: kansen (Autotask), offerteaanvragen van collega's (h_offerteaanvraag) en oude offertes zonder kans.
// `volgende(o)` en `volgendeAanvraag(r)` bepalen de ene volgende stap; de kanspagina (Sales.jsx) gebruikt dezelfde functie, zodat lijst en pagina
// nooit iets anders zeggen. De stand van de offerte komt uit process.quote (h_kansstand.py).
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { BellRing, ChevronDown, ChevronRight, ClipboardList, FilePlus2, FileSignature, FolderPlus, Hourglass, MoreHorizontal, Receipt, RefreshCw, Search, Send, ShoppingCart, ThumbsDown, ThumbsUp, Trash2, TrendingUp, Trophy, UserCheck, CheckCircle2, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { AllesVink, Btn, Chip } from './ui.jsx';
import { Avatar, Hero, Kpi } from './Rijk.jsx';
import { eur } from './OfferteRegels.jsx';
import { openTicket } from './store.jsx';

const eur0 = (n) => `€ ${Math.round(Number(n) || 0).toLocaleString('nl-NL')}`;
export const bedragTekst = (t) => [t?.eenmalig > 0 && eur(t.eenmalig), t?.maand > 0 && `${eur(t.maand)} p/m`, t?.jaar > 0 && `${eur(t.jaar)} p/j`].filter(Boolean);

// Dagen sinds een datum; leest JJJJ-MM-DD (met of zonder tijd) en DD-MM-JJJJ
export function dagenSinds(s) {
  const m = /^(\d{2})-(\d{2})-(\d{4})/.exec(String(s || ''));
  const d = new Date(m ? `${m[3]}-${m[2]}-${m[1]}` : String(s || '').slice(0, 10));
  if (Number.isNaN(d.getTime())) return null;
  return Math.max(0, Math.round((new Date(new Date().toDateString()) - new Date(d.toDateString())) / 864e5));
}
const dagenTekst = (n) => (n === null ? '' : n === 0 ? 'vandaag' : n === 1 ? 'sinds gisteren' : `al ${n} dagen`);

/** De ene volgende stap van een kans: {groep: jij|klant|gewonnen|klaar, k: actie, l: knop, t: wat er speelt, stap: 1-4}. */
export function volgende(o) {
  const q = o.process?.quote;
  const uit = (groep, k, l, t, stap) => ({ groep, k, l, t, stap });
  if (q?.done) {
    if (o.prospect) return uit('jij', 'verwerken', 'Klant afmaken', 'De offerte is verwerkt, maar dit is in Autotask nog een prospect', 4);
    const p = o.process?.next;
    if (p?.wait === 'sales' && p.title !== 'Offerte') return uit('jij', 'docs', 'Documenten openen', p.text.replace(/^Sales: /, '').replace(/^./, (x) => x.toUpperCase()), 4);
    if (o.process?.waitCustomer) return uit('klant', 'docs', 'Documenten openen', p?.text || 'De klant moet nog documenten tekenen', 4);
    return uit('klaar', 'bekijk', 'Bekijken', q.ticket?.ticketNumber ? `Loopt via ticket ${q.ticket.ticketNumber}` : q.project ? `Loopt via project ${q.project.number || q.project.name || ''}`.trim() : o.project ? `Loopt via project ${o.project.number || ''}`.trim() : 'Verwerkt', 5);
  }
  if (q?.state === 'getekend') return uit('jij', 'verwerken', 'Verwerken', 'De klant is akkoord', 3);
  if (o.final) {
    if (o.project || o.work) return uit('klaar', 'bekijk', 'Bekijken', o.project ? `Loopt via project ${o.project.number || ''}`.trim() : `Loopt via ${o.work.kind === 'ticket' ? `ticket ${o.work.number || o.work.id}` : 'project'}`, 5);
    return uit('gewonnen', 'project', 'Project maken', 'Gewonnen, er is nog geen project', 4);
  }
  if (q?.state === 'wacht') return uit('klant', 'herinneren', 'Herinneren', `Offerte ${q.via === 'signify' ? 'via Signify' : 'per e-mail'} verstuurd`, 2);
  if (q?.state === 'geweigerd') return uit('jij', 'offerte', 'Aanpassen en opnieuw', 'De klant heeft de offerte geweigerd', 1);
  if (['ingetrokken', 'verlopen'].includes(q?.state)) return uit('jij', 'offerte', 'Aanpassen en opnieuw', `De offerte is ${q.state}`, 1);
  if (q?.lines) return uit('jij', 'offerte', q.state === 'gemaakt' ? 'Versturen' : 'Afmaken en versturen', q.state === 'gemaakt' ? 'De offerte is klaar, maar nog niet verstuurd' : 'De offerte is nog niet af', 1);
  return uit('jij', 'offerte', 'Offerte maken', 'Er is nog geen offerte', 0);
}

const loopt = (x) => ['verstuurd', 'SHARED', 'DRAFT'].includes(x.status);
export const lopendeVerzending = (r) => (r.sends || []).filter(loopt).sort((a, b) => String(b.at || '').localeCompare(String(a.at || '')))[0] || null;

export function volgendeAanvraag(r) {
  const uit = (groep, k, l, t, stap) => ({ groep, k, l, t, stap });
  const bedrag = bedragTekst(r.totals).length > 0;
  if (r.status === 'aangevraagd') return uit('jij', 'oppakken', 'Offerte maken', `Aangevraagd door ${r.by}`, 0);
  if (r.status === 'in_behandeling') return uit('jij', 'open', bedrag ? 'Versturen' : 'Offerte maken', bedrag ? 'De offerte is nog niet verstuurd' : `Aangevraagd door ${r.by}`, bedrag ? 1 : 0);
  if (r.status === 'verstuurd') {
    if (r.signed) return uit('jij', 'open', 'Verwerken', 'De klant heeft getekend', 3);
    if (r.signRejected) return uit('jij', 'open', 'Aanpassen en opnieuw', 'De klant heeft de offerte geweigerd', 1);
    const x = lopendeVerzending(r);
    if (!x && (r.sends || []).length) return uit('jij', 'open', 'Opnieuw versturen', 'De offerte is ingetrokken of verlopen', 1);
    const kan = x && x.via !== 'handmatig';
    return uit('klant', kan ? 'herinneren' : 'open', kan ? 'Herinneren' : 'Bekijken', 'De offerte ligt bij de klant', 2);
  }
  if (r.status === 'in_uitvoering') return uit(r.myAction || r.execution?.errors?.length ? 'jij' : 'klaar', 'open', 'Controleren', 'Akkoord, maar niet alles is gelukt', 4);
  return uit('klaar', 'open', 'Bekijken', r.statusLabel || '', 5);
}

const ICOON = { offerte: FilePlus2, verwerken: ThumbsUp, herinneren: BellRing, docs: FileSignature, project: FolderPlus, bekijk: ChevronRight, open: ChevronRight };
const STAPPEN = ['Offerte', 'Bij de klant', 'Akkoord', 'Verwerkt'];

// Vier stappen: klein (streepjes in de lijst) of groot (bovenaan de pagina). stap = hoeveel er klaar zijn (5 = alles)
export function Voortgang({ stap, groot }) {
  if (!groot) return <span className="sw-streep" title={stap >= 5 ? 'Alles is klaar' : `Nu: ${STAPPEN[Math.min(stap, 4) - (stap >= 1 ? 1 : 0)]}`}>{STAPPEN.map((l, i) => <i key={l} className={i < stap - 1 || stap >= 5 ? 'af' : i === Math.max(0, stap - 1) ? 'nu' : ''} />)}</span>;
  return (
    <div className="sw-stappen">{STAPPEN.map((l, i) => {
      const af = i < stap - 1 || stap >= 5;
      return <div key={l} className={af ? 'af' : i === Math.max(0, stap - 1) ? 'nu' : ''}><i>{af ? <CheckCircle2 size={16} /> : i + 1}</i><b>{l}</b></div>;
    })}</div>);
}

// Menu met de minder gebruikte acties. items: [label, icoon, fn, {gevaar, uitleg}] of null
export function Meer({ items, label = 'Meer', s }) {
  const [plek, setPlek] = useState(null);
  const knop = useRef(null);
  const lijst = items.filter(Boolean);
  useEffect(() => {
    if (!plek) return undefined;
    const dicht = (e) => { if (e.type !== 'keydown' || e.key === 'Escape') setPlek(null); };
    const scroll = (e) => { if (!e.target.closest?.('.sw-menu')) setPlek(null); };
    window.addEventListener('click', dicht); window.addEventListener('keydown', dicht); window.addEventListener('scroll', scroll, true);
    return () => { window.removeEventListener('click', dicht); window.removeEventListener('keydown', dicht); window.removeEventListener('scroll', scroll, true); };
  }, [plek]);
  if (!lijst.length) return null;
  const open = (e) => {
    e.stopPropagation();
    if (plek) { setPlek(null); return; }
    const r = knop.current.getBoundingClientRect();
    const hoog = lijst.length * 52 + 16;
    setPlek({ right: Math.max(8, window.innerWidth - r.right), ...(r.bottom + hoog > window.innerHeight && r.top > hoog ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }) });
  };
  return (
    <span ref={knop} className="sw-meer">
      <button type="button" className={`btn${s ? ' s' : ''}`} aria-haspopup="menu" aria-expanded={!!plek} onClick={open} title="Meer acties"><MoreHorizontal size={15} />{label}</button>
      {plek && createPortal(<div className="sw-menu" role="menu" style={plek}>{lijst.map(([l, I, fn, x = {}]) => (
        <button key={l} type="button" role="menuitem" className={x.gevaar ? 'gevaar' : ''} onClick={() => { setPlek(null); fn(); }}>{I && <I size={16} />}<span><b>{l}</b>{x.uitleg && <small>{x.uitleg}</small>}</span></button>))}</div>, document.body)}
    </span>);
}

// Herinnering voor de offerte van een kans: via Signify in één klik, per e-mail eerst het bericht bekijken
export async function herinnerKans(o) {
  const q = o.process?.quote || {};
  if (q.via === 'signify' && q.envelope) {
    const r = await act('sa.sign.herinneren', { documentId: q.envelope }, { msg: 'Herinnering sturen...' });
    if (r) toast(`Herinnering gestuurd naar ${r.to}.`, 'g');
    return !!r;
  }
  const s = await api('sa.docs.lees', { companyId: o.companyId, opportunityId: o.id }).catch((e) => { toast(e.message, 'e'); return null; });
  if (!s) return false;
  const { MailVersturen } = await import('./ContractDocs.jsx');
  return openModal((close) => <MailVersturen companyId={o.companyId} company={o.company} opportunityId={o.id} data={s.data} docs={['offerte']} docNamen={{ offerte: 'Offerte' }} reminder close={close} />, { xl: true });
}

const GROEPEN = [
  ['jij', 'Jij bent aan zet', UserCheck, 'Doe eerst dit'],
  ['klant', 'Wacht op de klant', Hourglass, 'Je hoeft nu niets te doen'],
  ['gewonnen', 'Gewonnen, nog geen project', Trophy, 'Maak er een project van als er iets uitgevoerd moet worden'],
  ['klaar', 'Lopend en afgerond', CheckCircle2, 'Verwerkt of afgesloten'],
];
const DICHT = { gewonnen: true, klaar: true };
const MAX = 60;

/** d = sa.overzicht, aanvragen = oa.lijst, los = offertes zonder kans. doe(o, actie) en doeAanvraag(r, actie) voeren de knop uit. */
export default function SalesWerk({ d, aanvragen, los, bestel, beheerder, doe, doeAanvraag, doeLos, nieuweOfferte, meer, onVoorraad, onBulk, verversen, startFilter }) {
  const [filter, setFilter] = useState(startFilter || 'alles');
  const [groep, setGroep] = useState('');
  const [q, setQ] = useState('');
  const [dicht, setDicht] = useState(DICHT);
  const [alle, setAlle] = useState({});
  const [kies, setKies] = useState(false);   // meerdere kansen tegelijk bijwerken
  const [sel, setSel] = useState([]);
  const magProject = d.canProject ?? beheerder;
  const vraagIds = new Set((aanvragen || []).map((r) => r.id));
  const regels = [
    ...(aanvragen || []).map((r) => {
      const v = volgendeAanvraag(r);
      const send = lopendeVerzending(r);
      return { id: `a${r.id}`, soort: 'aanvraag', bron: r, v, titel: r.title, klant: r.company, nr: r.nr, bedrag: bedragTekst(r.totals), dagen: v.groep === 'klant' ? dagenSinds(send?.at) : null,
        extra: [r.ticketNumber && `ticket ${r.ticketNumber}`, r.projectName && `project ${r.projectName}`].filter(Boolean).join(' · '), zoek: `${r.by} ${r.ticketNumber || ''} ${r.projectName || ''}` };
    }),
    ...(d.opportunities || []).filter((o) => !(o.offer && vraagIds.has(o.offer.id))).map((o) => {
      const v = volgende(o);
      const qt = o.process?.quote;
      return { id: `k${o.id}`, soort: 'kans', bron: o, v, titel: qt?.lines && qt.title ? o.title || qt.title : o.title, klant: o.company, nr: qt?.number || '', dagen: v.groep === 'klant' && qt?.state === 'wacht' ? dagenSinds(qt.at) : null,
        bedrag: bedragTekst(qt?.totals).length ? bedragTekst(qt.totals) : [Number(o.amount) > 0 && eur(o.amount)].filter(Boolean), extra: o.contact || '', zoek: `${o.contact || ''} ${qt?.title || ''}` };
    }),
    ...(los || []).map((x) => ({ id: `l${x.companyId}`, soort: 'los', bron: x, v: { groep: 'jij', k: 'offerte', l: 'Verder met offerte', t: 'Deze offerte is nog niet verstuurd', stap: 1 }, titel: x.titel || 'Offerte', klant: x.company,
      nr: x.nummer, bedrag: bedragTekst(x.totals), dagen: null, extra: '', zoek: '' })),
  ];
  const zoek = q.trim().toLowerCase();
  const past = (r) => (filter === 'alles' || (filter === 'aanvraag' ? r.soort === 'aanvraag' : r.soort !== 'aanvraag')) && (!zoek || `${r.titel} ${r.klant} ${r.nr} ${r.zoek}`.toLowerCase().includes(zoek));
  const lijst = regels.filter(past);
  const openRegels = regels.filter((r) => r.v.groep !== 'klaar');   // wat nog openstaat (telt in de filterknoppen)
  const tel = (g) => regels.filter((r) => r.v.groep === g).length;
  // Bovenaan wat het verst is (akkoord eerst verwerken), daarna nieuwe aanvragen; bij de klant: wie het langst wacht
  const volgorde = (a, b) => (a.v.groep === 'klant' ? (b.dagen ?? -1) - (a.dagen ?? -1) : a.v.groep === 'jij' ? b.v.stap - a.v.stap || (b.soort === 'aanvraag') - (a.soort === 'aanvraag') : 0);
  const t = d.totals || {};
  const kaart = (g) => { setGroep(groep === g ? '' : g); if (g) setDicht({ ...dicht, [g]: false }); };
  const uitvoeren = (r, k) => (r.soort === 'aanvraag' ? doeAanvraag(r.bron, k) : r.soort === 'los' ? doeLos(r.bron) : doe(r.bron, k));
  const kansIds = lijst.filter((r) => r.soort === 'kans' && !r.bron.offer).map((r) => r.bron.id);

  const rij = (r) => {
    const v = r.v.k === 'project' && !magProject ? { ...r.v, k: 'bekijk', l: 'Bekijken' } : r.v;
    const I = v.l === 'Versturen' ? Send : v.l === 'Verwerken' ? ThumbsUp : v.l === 'Controleren' ? Wrench : v.l === 'Offerte maken' ? FilePlus2 : ICOON[v.k] || ChevronRight;
    const lang = r.dagen !== null && r.dagen >= 7;
    const openen = () => uitvoeren(r, r.soort === 'aanvraag' ? 'open' : 'bekijk');
    const b = r.bron;
    return (
      <div key={r.id} className={`sw-rij g-${v.groep}${sel.includes(b.id) && r.soort === 'kans' ? ' gekozen' : ''}`} onClick={openen}>
        {kies && (r.soort === 'kans' && !b.offer ? <input type="checkbox" aria-label={`${r.titel} kiezen`} checked={sel.includes(b.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setSel(e.target.checked ? [...sel, b.id] : sel.filter((x) => x !== b.id))} /> : <span className="sw-leegvink" />)}
        <Avatar t={r.klant || r.titel} />
        <div className="sw-wat">
          <button type="button" className="sw-titel" onClick={(e) => { e.stopPropagation(); openen(); }}>{r.titel}</button>
          <small><b>{r.klant}</b>{r.extra ? ` · ${r.extra}` : ''}{r.nr ? ` · ${r.nr}` : ''}</small>
        </div>
        <span className="sw-chips">{r.soort === 'aanvraag' && <Chip k="b">aanvraag</Chip>}{b.prospect && r.soort === 'kans' && <Chip k="o">nieuwe klant</Chip>}</span>
        <span className="sw-nu"><span className={lang ? 'lang' : ''}>{v.t}{r.dagen !== null ? `, ${dagenTekst(r.dagen)}` : ''}</span><Voortgang stap={v.stap} /></span>
        <span className="sw-bedrag">{r.bedrag.length ? r.bedrag.map((x, i) => <b key={x} className={i ? 'klein' : ''}>{x}</b>) : <small>nog geen bedrag</small>}</span>
        <span className="sw-doe" onClick={(e) => e.stopPropagation()}>
          <Btn icon={I} onClick={() => uitvoeren(r, v.k)}>{v.l}</Btn>
          {v.groep === 'klant' && v.stap === 2 && <button type="button" className="linkknop" onClick={() => uitvoeren(r, r.soort === 'aanvraag' ? 'open' : 'verwerken')}>Klant is akkoord</button>}
          {v.groep === 'klaar' && (b.process?.quote?.ticket || b.work?.kind === 'ticket') && <button type="button" className="linkknop" onClick={() => openTicket((b.process?.quote?.ticket || b.work).id)}>Ticket openen</button>}
        </span>
      </div>);
  };

  return (
    <div className="mg klanten breed sw">
      <Hero icon={TrendingUp} titel="Sales" sub="Wat moet ik doen? Bovenaan staat wat op jou wacht, met per regel één knop voor de volgende stap."
        acties={<>{d.canEdit && <Btn v="p" icon={Receipt} onClick={nieuweOfferte}>Nieuwe offerte</Btn>}
          <Meer items={[...(meer || []), d.canStatus && [kies ? 'Stoppen met selecteren' : 'Meerdere kansen bijwerken', CheckCircle2, () => { setKies(!kies); setSel([]); }, { uitleg: 'Kansen aanvinken en samen op gewonnen, verloren of verwijderd zetten' }], ['Vernieuwen', RefreshCw, verversen, { uitleg: `Stand van ${d.at || 'nu'}` }]]} /></>}>
        <Kpi icon={UserCheck} n={tel('jij')} l="Aan jou" s={tel('jij') ? 'hier kun je nu iets mee' : 'alles is bij'} k={tel('jij') ? 'o' : 'g'} on={groep === 'jij'} onClick={() => kaart('jij')} />
        <Kpi icon={Hourglass} n={tel('klant')} l="Bij de klant" s="wacht op antwoord" k="b" on={groep === 'klant'} onClick={() => kaart('klant')} />
        <Kpi icon={TrendingUp} n={eur0(t.pipeline)} l="Open kansen" s={`${t.open || 0} ${t.open === 1 ? 'kans' : 'kansen'}, gewogen ${eur0(t.weighted)}`} k="c" />
        <Kpi icon={Trophy} n={eur0(t.wonAmount)} l="Gewonnen (12 maanden)" s={`${t.won || 0} ${t.won === 1 ? 'kans' : 'kansen'}`} k="g" on={groep === 'klaar'} onClick={() => kaart('klaar')} />
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {bestel > 0 && <div className="sw-bestel"><ShoppingCart size={17} /><span><b>{bestel} {bestel === 1 ? 'product' : 'producten'} te bestellen</b> voor klanten of de voorraad.</span>{onVoorraad && <Btn s onClick={onVoorraad}>Naar de bestellijst</Btn>}</div>}
      <div className="sw-balk">
        {/* v2.159: de getallen tellen alleen wat nog openstaat ('Lopend en afgerond' staat onderaan met een eigen getal); telde eerst alles mee */}
        <div className="sw-filter" role="tablist">{[['alles', 'Alles', openRegels.length], ['kans', 'Mijn kansen en offertes', openRegels.filter((r) => r.soort !== 'aanvraag').length], ['aanvraag', 'Aanvragen van collega’s', openRegels.filter((r) => r.soort === 'aanvraag').length]].map(([k, l, n]) => (
          <button key={k} type="button" role="tab" aria-selected={filter === k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)} title="Aantal dat nog openstaat; lopend en afgerond staat onderaan">{l}<em>{n}</em></button>))}</div>
        <div className="ts-zoek sw-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek op klant, titel of offertenummer..." /></div>
      </div>
      {filter !== 'alles' && (() => {   // v2.159: een filter zegt wat je ziet en waar het staat (de lijst kan er hetzelfde uitzien als alles al aanvragen zijn)
        const n = (g) => lijst.filter((r) => r.v.groep === g).length;
        const delen = [['jij', 'aan jou'], ['klant', 'bij de klant'], ['gewonnen', 'gewonnen, nog geen project'], ['klaar', 'lopend of afgerond (onderaan)']].filter(([g]) => n(g)).map(([g, w]) => `${n(g)} ${w}`);
        return <div className="hint sw-filteruitleg">Je ziet alleen {filter === 'aanvraag' ? 'aanvragen van collega’s' : 'je eigen kansen en offertes'}{delen.length ? `: ${delen.join(', ')}` : ''}.{' '}
          <button type="button" className="linkknop" onClick={() => setFilter('alles')}>Alles tonen</button></div>;
      })()}
      {kies && <div className="sdq-bulk">
        <AllesVink ids={kansIds} value={sel} onChange={setSel} label={`Alle kansen selecteren (${kansIds.length})`} />
        {sel.length > 0 && <><b>{sel.length} gekozen</b>
          <Btn s v="p" icon={CheckCircle2} onClick={async () => { if (await onBulk('final', sel)) setSel([]); }}>Gewonnen</Btn>
          <Btn s icon={ThumbsDown} onClick={async () => { if (await onBulk('lost', sel)) setSel([]); }}>Verloren</Btn>
          <Btn s icon={Trash2} onClick={async () => { if (await onBulk('delete', sel)) setSel([]); }}>Verwijderen</Btn></>}
        <button type="button" className="linkknop" onClick={() => { setKies(false); setSel([]); }}>Stoppen</button>
      </div>}
      {GROEPEN.filter(([g]) => !groep || groep === g).map(([g, l, I, u]) => {
        const rs = lijst.filter((r) => r.v.groep === g).sort(volgorde);
        if (!rs.length && (g !== 'jij' || groep) && groep !== g) return null;
        const isDicht = dicht[g] && !zoek;
        const toon = alle[g] || zoek ? rs : rs.slice(0, MAX);
        return (
          <section key={g} className={`sw-groep g-${g}`}>
            <button type="button" className="sw-kop" aria-expanded={!isDicht} onClick={() => setDicht({ ...dicht, [g]: !dicht[g] })}><I size={17} /><b>{l}</b><em>{rs.length}</em><small>{u}</small>{isDicht ? <ChevronRight size={17} /> : <ChevronDown size={17} />}</button>
            {!isDicht && <div className="sw-lijst">
              {toon.map(rij)}
              {!rs.length && <div className="sw-niets"><CheckCircle2 size={20} /><span>{zoek ? 'Niets gevonden met deze zoekterm.' : g === 'jij' ? 'Er wacht niets op jou.' : 'Hier staat nu niets.'}</span>{g === 'jij' && !zoek && d.canEdit && <Btn s icon={Receipt} onClick={nieuweOfferte}>Nieuwe offerte</Btn>}</div>}
              {toon.length < rs.length && <button type="button" className="sw-alles" onClick={() => setAlle({ ...alle, [g]: true })}>Alle {rs.length} tonen</button>}
            </div>}
          </section>);
      })}
      {filter === 'aanvraag' && !lijst.length && <div className="rk-leeg"><ClipboardList size={34} /><b>Geen aanvragen</b><span>Collega’s vragen een offerte aan vanuit een ticket of project; die komt dan hier.</span></div>}
    </div>);
}
