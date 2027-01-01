// Vaste procedure bij nieuwe medewerker / uit dienst (backend h_telproc.py en h_svproc.py). Drie varianten: 'tel' (Microsoft 365 + telefonie), 'server'
// (Microsoft 365, serveraccount, thuiswerken, gegevens mailen; stappen in ServerProc.jsx) en 'm365' (alle andere klanten: aangeboden, niet verplicht).
// - TelProcKaart: kaart in het ticket (stand per medewerker, of de twee startknoppen als het ticket erover gaat)
// - telefonieWerkwijze: het stappenvenster; één stap tegelijk, voortgang gedeeld, een collega kan verder waar je was
// - VrijeExtensies: overzicht voor de directie (Servicedesk > Licenties), eind van de maand nalopen
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Check as Vink, ChevronRight, Cloud, Copy, ExternalLink, FileUp, Laptop, ListChecks, Loader2, Lock, Mail, Phone, PhoneOff, Plus, RefreshCw, Send, Server, Smartphone, Ticket, Trash2, UserMinus, UserPlus, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { doorgeven, openTicket } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import { GegevensStap, ServerStap, ThuisStap, VpnWegStap } from './ServerProc.jsx';
import ProcKlaar from './ProcKlaar.jsx';
import { LicentiesNu, useLicentiesNu } from './LicentiesNu.jsx';
import { ZelfInPax8, useMagPax8 } from './Pax8Zelf.jsx';
import { Btn, Card, Check, Chip, Loading } from './ui.jsx';

const PORTAAL = 'Kubus';
const dag = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : '');
const moment = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)} ${s.slice(11, 16)}` : '');
const opent = (url) => act('open.url', { url }, { nobusy: true });
const haalInfo = (t, fresh) => api('tel.proc.info', { companyId: t.companyId, company: t.company || '', ticketId: t.id || null, title: t.title || '', fresh: !!fresh }, { quiet: true });

export function useTelProc(t, gen = 0) {
  const [d, setD] = useState(null);
  const [tel, setTel] = useState(0);
  useEffect(() => {
    let weg = false;
    let tm;
    const loopt = tel > 0 && d?.runs?.find((x) => x.status === 'open' && x.server?.bezig);
    (loopt ? api('tel.proc.server.kijk', { id: loopt.id, ticketId: loopt.ticketId }, { quiet: true }).catch(() => {}) : Promise.resolve()).then(() => haalInfo(t, gen > 0 || tel > 0)).then((r) => {
      if (weg) return;
      setD(r);
      if ((r.runs || []).some((x) => x.status === 'open' && (x.m365?.bezig || x.server?.bezig))) tm = setTimeout(() => setTel((n) => n + 1), 6000);   // de app controleert Microsoft 365
    }).catch(() => {});
    return () => { weg = true; clearTimeout(tm); };
  }, [t.id, t.companyId, t.company, gen, tel]); // eslint-disable-line react-hooks/exhaustive-deps
  return d;
}

// Geldt de vaste procedure voor dit bedrijf? Voor de schermen van Microsoft 365 (daar is geen ticket nodig)
// ('' = nee, anders de variant 'tel' of 'server')
export function useProcedure(company) {
  const [aan, setAan] = useState('');
  useEffect(() => {
    let weg = false;
    if (company) api('tel.proc.info', { company, kort: true }, { quiet: true }).then((r) => { if (!weg) setAan(r.active ? r.variant : ''); }).catch(() => {});
    return () => { weg = true; };
  }, [company]);
  return aan;
}

// Nieuwe gebruiker / Medewerker uit dienst, waar je ook klikt: bij een klant met de vaste procedure altijd via de procedure
export async function viaProcedure(t, soort, naam = '') {
  if (!t.id) return null;
  const d = await api('tel.proc.info', { company: t.company || '', kort: true }, { quiet: true }).catch(() => null);
  return d?.active ? { uit: await telefonieWerkwijze(t, { soort, naam }) } : null;
}

// Vanuit 'Nieuwe gebruiker' en 'Medewerker uit dienst': de procedure staat op het ticket; geeft het id terug
export async function telStart(tp, t, soort, naam, email = '') {
  if (!tp?.active || tp.vast === false || !t.id || !naam) return '';
  const r = await act('tel.proc.start', { soort, naam, email: String(email || '').trim(), ticketId: t.id, ticketNumber: t.number, companyId: t.companyId, company: t.company }, { nobusy: true });
  return r?.run?.id || '';
}

export function TelProcHint({ tp }) {
  if (!tp?.active || tp.vast === false) return null;
  if (tp.variant === 'server') return <Msg kind="info"><b>Dit is een stap van de vaste procedure.</b> Daarna ga je in het ticket vanzelf verder met de volgende stap.</Msg>;
  return <Msg kind="info"><b>Dit is stap 1 van 2: Microsoft 365.</b> Stap 2, telefonie, gaat daarna vanzelf open in het ticket. Vraag telefonie niet apart aan en zeg niets op.</Msg>;
}

// Terug uit Microsoft 365: het ticket opent en de procedure gaat verder waar je was
export function verderMetProcedure(ticketId, runId) {
  doorgeven.procedure = { ticketId, runId: runId || '' };
  openTicket(ticketId);
  setTimeout(() => window.dispatchEvent(new CustomEvent('jd-procedure')), 600);
}

// ---------------------------------------------------------------- Kaart in het ticket
const GAAT_OVER = /uit ?dienst|nieuwe? (medewerker|collega|gebruiker|werknemer)|in ?dienst|on-?boarding|off-?boarding|telefo|extensie|toestel|e-?sim|simkaart|mobiel|webgebruiker|kubus|vertrek|laatste werkdag|eerste werkdag|account (aanmaken|verwijderen)/i;
const GAAT_UIT = /uit ?dienst|off-?boarding|vertrek|laatste werkdag|verwijderen|opzeg/i;
const ICOON = { m365: Cloud, tel: Phone, server: Server, thuis: Laptop, mail: Mail };
const WAT = { nieuw: 'Nieuwe medewerker', uit: 'Medewerker uit dienst' };

// 'Nieuwe medewerker: Anna de Vries per maandag' -> 'Anna de Vries' (voorstel; de medewerker kijkt het na)
export function naamUitTitel(titel) {
  const s = String(titel || '').replace(/^.*?(uit ?dienst( melden)?|nieuwe? (medewerker|collega|werknemer|gebruiker)|in ?dienst|on-?boarding|off-?boarding)\s*[:\-–]?\s*/i, '')
    .split(/\s+(?:per|vanaf|met ingang|m\.?i\.?v\.?|start|begint|op|in|is|gaat|uit|kan|heeft)\b|[,;(\d|]|\s[-–]\s/i)[0].trim();
  const w = s.split(/\s+/);
  return w.length >= 2 && w.length <= 6 && /^\p{Lu}/u.test(w[0]) && /^\p{Lu}/u.test(w[w.length - 1]) ? s : '';
}

// De onderdelen van de procedure, altijd in deze volgorde (uit de backend; zonder lopende procedure is het eerste aan de beurt)
function Fasen({ run, soort, d }) {
  const l = run?.fasen || (d?.fasen?.[soort] || []).map((x, i) => ({ ...x, stand: i ? 'slot' : 'nu' }));
  return (
    <ol className={`telp-fasen n${l.length}`}>
      {l.map((x, i) => { const I = ICOON[x.icoon] || Cloud; return (
        <li key={x.deel} className={x.stand} aria-current={x.stand === 'nu' ? 'step' : undefined}><span className="telp-nr">{x.stand === 'af' ? <Vink size={15} /> : x.stand === 'slot' ? <Lock size={13} /> : i + 1}</span>
          <span className="telp-fase-t"><b><I size={15} /> {l.length > 1 ? `Stap ${i + 1}: ` : ''}{x.titel}</b><small>{x.tekst}</small></span></li>); })}
    </ol>);
}

export function TelProcKaart({ t, gen, klaar, omg }) {
  const [keer, setKeer] = useState(0);   // na elk sluiten van het stappenvenster opnieuw lezen, ook via de knop Sluiten rechtsboven
  const d = useTelProc(t, gen + keer);
  const [niet, setNiet] = useState(null);
  const open = (o) => telefonieWerkwijze(t, { omg, ...o }).then((x) => { setKeer((n) => n + 1); if (x) klaar(); });
  useEffect(() => {   // terug uit Microsoft 365: meteen verder
    const op = () => { const p = doorgeven.procedure; if (p && String(p.ticketId) === String(t.id)) { delete doorgeven.procedure; open(p.runId ? { runId: p.runId } : { verder: true }); } };
    op();
    window.addEventListener('jd-procedure', op);
    return () => window.removeEventListener('jd-procedure', op);
  }, [t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const tekst = `${t.title} ${t.description || ''}`;
  if (!d?.active || (!d.runs.length && (d.skipped || (!d.expects && (d.variant !== 'tel' || !GAAT_OVER.test(tekst)))))) return null;
  const uit = d.expects ? d.expects === 'uit' : GAAT_UIT.test(t.title);
  const bezig = d.runs.some((r) => r.status === 'open');
  const naam = naamUitTitel(t.title);
  const afronden = d.runs.length > 0 && !bezig && !d.runs.some((r) => r.ticketKlaar) && !/complete|afgerond|gesloten|invoice/i.test(t.status || '');   // alles klaar: klant inlichten en ticket dicht
  const nietNodig = async () => { if (await act('tel.proc.niet', { ticketId: t.id, reden: niet }, { msg: 'Vastleggen...' })) { setNiet(null); klaar(); } };
  return (
    <Card title={d.runs.length || d.expects ? `Procedure: ${d.runs.length ? 'in dienst en uit dienst' : WAT[uit ? 'uit' : 'nieuw'].toLowerCase()}` : 'Gaat iemand in of uit dienst?'} icon={ListChecks} className={`telp-kaart${bezig || (d.expects && !d.runs.length) ? ' bezig' : ''}`}
      right={d.runs.length > 0 && <Btn s icon={Plus} onClick={() => open({ soort: uit ? 'uit' : 'nieuw', nieuw: true })}>Nog een medewerker</Btn>}>
      {!d.runs.length && (d.expects ? <>
        <p className="telp-intro">{d.vast ? `Bij ${t.company} doe je altijd deze onderdelen, in deze volgorde.` : 'Dit moet er gebeuren.'} De app leidt je er stap voor stap doorheen.</p>
        <Fasen soort={uit ? 'uit' : 'nieuw'} d={d} />
        <div className="btns telp-knop"><Btn v="p" icon={uit ? UserMinus : UserPlus} onClick={() => open({ soort: uit ? 'uit' : 'nieuw', naam })}>{uit ? 'Uit dienst starten' : 'Nieuwe medewerker starten'}{naam ? `: ${naam}` : ''}</Btn>
          <button type="button" className="linkknop" onClick={() => open({ soort: uit ? 'nieuw' : 'uit', naam })}>Het is juist {uit ? 'een nieuwe medewerker' : 'iemand die uit dienst gaat'}</button>
          <button type="button" className="linkknop" onClick={() => setNiet('')}>Dit ticket gaat hier niet over</button></div>
        {niet !== null && <div className="telp-stop"><label className="f" htmlFor="telp-niet">Waarom is de procedure hier niet nodig?</label>
          <input type="text" id="telp-niet" value={niet} onChange={(e) => setNiet(e.target.value)} autoFocus placeholder="Bijv. het gaat alleen om een printerprobleem" />
          <div className="btns"><Btn s onClick={() => setNiet(null)}>Toch starten</Btn><Btn s v="p" disabled={niet.trim().length < 5} onClick={nietNodig}>Vastleggen</Btn></div></div>}
      </> : <>
        <p className="telp-intro">Bij {t.company} horen Microsoft 365 en telefonie altijd bij elkaar. Start hier; de app wijst je stap voor stap de weg.</p>
        <div className="telp-start">
          <button type="button" className={uit ? '' : 'on'} onClick={() => open({ soort: 'nieuw' })}><UserPlus size={20} /><span><b>Nieuwe medewerker</b><small>1. Microsoft 365-account, 2. telefonie</small></span><ArrowRight size={16} /></button>
          <button type="button" className={uit ? 'on' : ''} onClick={() => open({ soort: 'uit' })}><UserMinus size={20} /><span><b>Medewerker uit dienst</b><small>1. Microsoft 365 uit dienst, 2. telefonie</small></span><ArrowRight size={16} /></button>
        </div>
      </>)}
      {d.runs.map((r) => {
        const s = r.stappen.find((x) => x.key === r.nu);
        return (
          <div key={r.id} className="telp-blok">
            <div className="telp-run">
              {r.soort === 'uit' ? <UserMinus size={18} /> : <UserPlus size={18} />}
              <span className="telp-run-t"><b>{r.naam}</b><small>{WAT[r.soort]}{r.status === 'klaar' ? ` · klaar op ${moment(r.doneAt)}` : s ? ` · nu: ${s.titel}` : ''}{r.server?.bezig && r.nu !== 'server' ? ' · de server werkt nog aan het account' : ''}</small></span>
              {r.status === 'klaar' && <Chip k="g">Helemaal geregeld</Chip>}
              <Btn s={r.status === 'klaar'} v={r.status === 'klaar' ? '' : 'p'} onClick={() => open({ runId: r.id })}>{r.status === 'klaar' ? 'Bekijken' : r.nu === 'm365' ? 'Verder met Microsoft 365' : r.variant === 'tel' ? 'Verder met telefonie' : 'Verder met de volgende stap'}</Btn>
            </div>
            {r.status !== 'klaar' && <Fasen run={r} />}
          </div>);
      })}
      {afronden && <div className="telp-run pkl-kaart"><span className="telp-run-t"><b>Alles is gedaan. Nu het ticket nog.</b><small>Het bericht aan de klant staat al klaar.</small></span>
        <Btn v="p" icon={Mail} onClick={() => open({ runId: d.runs[d.runs.length - 1].id })}>Klant inlichten en afronden</Btn></div>}
      {(bezig || (d.vast && d.expects && !d.runs.length)) && <div className="hint" style={{ margin: '8px 0 0' }}>Het ticket kan pas worden afgerond als alle stappen klaar zijn.</div>}
    </Card>);
}

// ---------------------------------------------------------------- Stappenvenster
export const telefonieWerkwijze = (t, o = {}) => openModal((close) => <Werkwijze t={t} o={o} close={close} />, { xl: true });

function Werkwijze({ t, o, close }) {
  const [d, setD] = useState(null);
  const [run, setRun] = useState(null);
  const [nieuw, setNieuw] = useState(!o.runId);
  const [dc, setDc] = useState(null);   // is de server online, zolang hij met het account bezig is
  const gewijzigd = useRef(false);
  const laad = () => haalInfo(t, true).then((r) => {
    setD(r);
    const id = run?.id || o.runId;
    // zonder keuze: loopt er al precies een procedure (van deze soort), dan daarmee verder
    const lopend = r.runs.filter((x) => x.status === 'open' && (!o.soort || x.soort === o.soort));
    const x = id ? r.runs.find((y) => y.id === id) : !o.nieuw && lopend.length === 1 ? lopend[0] : null;
    setRun(x || null); if (x) setNieuw(false);
  }).catch((e) => setD({ error: e.message }));
  const kijk = () => api('tel.proc.server.kijk', { id: run.id, ticketId: run.ticketId }, { quiet: true }).then((r) => { setDc(r.dc); setRun(r.run); if (r.run.status !== 'open') gewijzigd.current = true; }).catch(laad);
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // de app controleert Microsoft 365 op de achtergrond: meekijken tot het klaar is
    if (run?.status !== 'open' || !((run.nu === 'm365' && run.m365?.bezig) || run.server?.bezig)) return undefined;
    const tm = run.server?.bezig ? setTimeout(kijk, dc ? 4000 : 800) : setTimeout(laad, 5000);
    return () => clearTimeout(tm);
  }, [run, d]); // eslint-disable-line react-hooks/exhaustive-deps
  const zet = (r) => { gewijzigd.current = true; setRun(r); setNieuw(false); };
  const dicht = () => close(gewijzigd.current || null);
  if (!d) return <Loading text="Procedure openen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn p" onClick={dicht}>Sluiten</button></div></>;
  if (nieuw || !run) return <Starten t={t} d={d} soort0={o.soort} naam0={o.naam} zet={zet} close={close} dicht={dicht} />;
  return <Stappen t={t} d={d} run={run} omg={o.omg} zet={zet} opnieuw={laad} kijk={kijk} dc={dc} dicht={dicht} close={close} naarRun={(id) => setRun(d.runs.find((x) => x.id === id) || run)} />;
}

function Starten({ t, d, soort0, naam0, zet, close, dicht }) {
  const [soort, setSoort] = useState(soort0 || '');
  const [naam, setNaam] = useState(naam0 || '');
  const [email, setEmail] = useState('');
  const start = async () => {
    const r = await act('tel.proc.start', { soort, naam, email: email.trim(), ticketId: t.id, ticketNumber: t.number, companyId: t.companyId, company: t.company, kort: !d.vast }, { msg: 'Stappen klaarzetten...' });
    if (r) zet(r.run);
  };
  const anders = async () => {
    close(null);
    const m = await import('./Licenties.jsx');
    m.telefonieAanvragen(t, 1, true);
  };
  const lopend = d.runs.filter((r) => r.status === 'open');
  return (
    <div className="telp" data-geen-concept>
      <h3><ListChecks size={18} /> Procedure in dienst en uit dienst bij {t.company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Ticket {t.number}. De app leidt je er stap voor stap doorheen.</div>
      {lopend.length > 0 && <Msg kind="info">Op dit ticket loopt al een procedure voor {lopend.map((r) => r.naam).join(' en ')}. Start hier alleen als het om een andere medewerker gaat.</Msg>}
      <label className="f">Wat is er aan de hand?</label>
      <div className="telp-start">
        <button type="button" className={soort === 'nieuw' ? 'on' : ''} onClick={() => setSoort('nieuw')}><UserPlus size={20} /><span><b>Nieuwe medewerker</b><small>{(d.fasen?.nieuw || []).map((x) => x.titel).join(', ')}</small></span></button>
        <button type="button" className={soort === 'uit' ? 'on' : ''} onClick={() => setSoort('uit')}><UserMinus size={20} /><span><b>Medewerker uit dienst</b><small>{(d.fasen?.uit || []).map((x) => x.titel).join(', ')}</small></span></button>
      </div>
      {soort && <div className="telp-velden">
        <div><label className="f">Voor- en achternaam</label><input type="text" value={naam} onChange={(e) => setNaam(e.target.value)} autoFocus placeholder="Bijv. Anna de Vries" /></div>
        <div><label className="f">{soort === 'nieuw' ? 'Nieuw e-mailadres (alleen als het al bestaat)' : 'E-mailadres (als je het weet)'}</label><input type="text" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="naam@bedrijf.nl" /></div>
      </div>}
      <div className="foot">{d.variant === 'tel' && <button type="button" className="linkknop" style={{ marginRight: 'auto' }} onClick={anders}>Alleen iets voor telefonie nodig, bijvoorbeeld een extra nummer</button>}
        <button className="btn" onClick={dicht}>Annuleren</button>
        <button className="btn p" disabled={!soort || naam.trim().length < 3} onClick={start}>Beginnen <ArrowRight size={14} /></button></div>
    </div>);
}

function Kopie({ label, tekst }) {
  const [ok, setOk] = useState(false);
  if (!tekst) return null;
  const k = async () => { try { await navigator.clipboard.writeText(tekst); setOk(true); setTimeout(() => setOk(false), 1800); } catch { toast('Kopiëren lukt niet; selecteer de tekst.', 'e'); } };
  return <div className="telp-kopie"><small>{label}</small><b>{tekst}</b><Btn s icon={ok ? Vink : Copy} onClick={k}>{ok ? 'Gekopieerd' : 'Kopiëren'}</Btn></div>;
}

const SERVERSTAP = { server: ServerStap, thuis: ThuisStap, vpn: VpnWegStap, gegevens: GegevensStap };

// Klaar: de stappen ingeklapt, zodat inlichten en afronden in beeld staat
const Omhulsel = ({ klaar, children }) => (klaar ? <details className="pkl-stappen"><summary>Bekijk wat er per stap is gedaan</summary>{children}</details> : children);

function Stappen({ t, d, run, omg, zet, opnieuw, kijk, dc, dicht, close, naarRun }) {
  const [stop, setStop] = useState(null);
  const klaar = run.status === 'klaar';
  const tel = run.variant === 'tel';
  const v = run.velden || {};
  const besteld = run.stappen.findIndex((s) => s.key === 'afronden' && s.klaar);   // na de bestelling niet meer terug tot daarvoor
  const doe = async (naam, body, msg) => {
    const r = await act(naam, { id: run.id, ticketId: run.ticketId, ...body }, { msg });
    if (r?.run) zet(r.run); else opnieuw();
    return r;
  };
  const stoppen = async () => { if (await act('tel.proc.stoppen', { id: run.id, ticketId: run.ticketId, reden: stop }, { msg: 'Stoppen...' })) { zet(null); dicht(); } };
  return (
    <div className="telp" data-geen-concept>
      <h3>{run.soort === 'uit' ? <UserMinus size={18} /> : <UserPlus size={18} />} {WAT[run.soort]}: {run.naam}</h3>
      <Fasen run={run} />
      <div className="telp-feiten">
        <span>Ticket {run.ticketNumber}</span>{v.ext && <span>Extensie <b>{v.ext}</b></span>}{v.nummer && <span>Mobiel <b>{v.nummer}</b></span>}{run.email && <span>{run.email}</span>}
        {run.server?.sam && <span>Server <b>{run.server.sam}</b></span>}{run.thuis?.user && <span>VPN <b>{run.thuis.user}</b></span>}
        {tel && run.nu !== 'm365' && <Btn s icon={ExternalLink} onClick={() => opent(d.portal)}>{PORTAAL} openen</Btn>}
      </div>
      {klaar && !tel && <Msg kind="ok"><b>Alles is geregeld voor {run.naam}.</b> De samenvatting staat als notitie op het ticket.</Msg>}
      {klaar && tel && <Msg kind="ok"><b>Microsoft 365 en telefonie zijn allebei geregeld.</b> {run.soort === 'uit' ? `Extensie ${v.ext} staat op de lijst met vrije extensies. Er is niets opgezegd; dat doet de directie eind van de maand.`
        : run.bron === 'nieuw' ? "Het abonnement staat al op het contract en bij de maandwijzigingen; vul dat bij het afronden niet nog een keer in." : 'Er is niets besteld: de vrije extensie is hergebruikt.'} De samenvatting staat als notitie op het ticket.</Msg>}
      {klaar && <ProcKlaar key={run.id} t={t} naarRun={naarRun} dicht={() => close(true)} />}
      <Omhulsel klaar={klaar}><ol className="telp-stappen">
        {run.stappen.map((s, i) => {
          const nu = (s.key === run.nu || s.key === run.naast) && !klaar;
          const Eigen = SERVERSTAP[s.key];
          if (s.deel === 'tel' && run.nu === 'm365') return null;   // pas in beeld als Microsoft 365 klopt
          return (
            <li key={s.key} className={s.klaar ? 'af' : nu ? 'nu' : 'later'} aria-current={nu ? 'step' : undefined}>
              <span className="telp-nr">{s.klaar ? <Vink size={15} /> : !tel ? i + 1 : s.deel === 'm365' ? 1 : run.stappen[0].deel === 'm365' ? `2.${i}` : i + 1}</span>
              <div className="telp-in">
                <div className="telp-kop"><b>{s.titel}</b>
                  {s.klaar && <small>{s.klaar.by}, {moment(s.klaar.at)}</small>}
                  {s.klaar && !klaar && i > besteld && s.key !== 'm365' && <button type="button" className="linkknop" onClick={() => doe('tel.proc.terug', { stap: s.key }, 'Terug naar deze stap...')}>opnieuw doen</button>}</div>
                {s.key === 'm365' && s.klaar && run.m365?.reden && <small className="telp-reden">Doorgegaan zonder goedgekeurde controle: {run.m365.reden}</small>}
                {nu && (s.key === 'm365' ? <M365Stap s={s} run={run} t={t} omg={omg} doe={doe} opnieuw={opnieuw} close={close} /> : SERVERSTAP[s.key] ? <Eigen s={s} run={run} t={t} omg={omg} doe={doe} opnieuw={opnieuw} kijk={kijk} dc={dc} close={close} /> : <Stap key={s.key} s={s} run={run} d={d} t={t} doe={doe} />)}
              </div>
            </li>);
        })}
        {tel && run.nu === 'm365' && <li className="later"><span className="telp-nr"><Lock size={13} /></span><div className="telp-in"><div className="telp-kop"><b>Telefonie gaat open als Microsoft 365 klopt</b></div></div></li>}
        {!run.compleet && run.nu !== 'm365' && <li className="later"><span className="telp-nr">…</span><div className="telp-in"><div className="telp-kop"><b>De volgende stappen hangen af van je antwoord</b></div></div></li>}
      </ol></Omhulsel>
      {stop !== null && <div className="telp-stop"><label className="f">Waarom hoeft de procedure niet verder?</label>
        <input type="text" value={stop} onChange={(e) => setStop(e.target.value)} autoFocus placeholder="Bijv. medewerker begint toch niet" />
        <div className="btns"><Btn s onClick={() => setStop(null)}>Toch doorgaan</Btn><Btn s v="d" disabled={stop.trim().length < 5} onClick={stoppen}>Procedure stoppen</Btn></div></div>}
      <div className="foot">{!klaar && stop === null && <button type="button" className="linkknop" style={{ marginRight: 'auto' }} onClick={() => setStop('')}>Procedure stoppen</button>}
        {!klaar && <span className="hint" style={{ margin: 0 }}>Je voortgang is bewaard; een collega kan verder waar jij was.</span>}
        <button className="btn" onClick={dicht}>{klaar ? 'Terug naar ticket' : 'Later verder'}</button></div>
    </div>);
}

// Stap 1: Microsoft 365. De knop opent het juiste scherm, ingevuld; daarna controleert de app bij de klant of het echt klopt.
function M365Stap({ s, run, t, omg, doe, opnieuw, close }) {
  const [mail, setMail] = useState(run.email || '');
  const [reden, setReden] = useState(null);
  const uit = run.soort === 'uit';
  const m = run.m365;
  const l = t.license;   // licentieaanvraag op dit ticket (nieuwe medewerker zonder vrije licentie)
  const lic = !uit && l?.newUser && l.qty > 0 && !l.userCreated ? l : null;
  const naar = async () => {
    const om = omg || await api('omg.lijst', {}, { quiet: true }).catch(() => null);
    const a = await import('./TicketActies.jsx');
    const [given, ...rest] = run.naam.split(' ');
    close(true);
    const alleenM365 = run.variant !== 'tel';   // het serveraccount is daar een eigen stap
    if (uit) a.uitDienst(t, om, { runId: run.id, alleenM365, vooraf: { given, sur: rest.join(' '), email: run.email } });
    else a.nieuweGebruiker(t, om, lic?.status === 'afgerond' ? { runId: run.id, alleenM365, vooraf: lic.newUser, licId: lic.id, besteld: true } : { runId: run.id, alleenM365, vooraf: { given, sur: rest.join(' ') } });
  };
  const controleer = () => doe('tel.proc.m365', { email: mail.trim() }, 'Controleren in Microsoft 365...');
  const geenLic = !uit && !!m?.punten?.some((p) => !p.ok && /geen licentie toegewezen/i.test(p.tekst));   // daar komt niemand vanzelf voorbij: laten zien wat er vrij is
  const [vrij, vrijOpnieuw] = useLicentiesNu(t, geenLic);
  const pax8 = useMagPax8();   // v2.141.1: wie de Pax8-inkoop doet regelt het zelf
  const wacht = lic && lic.status !== 'afgerond';
  const bestaat = !uit && (!!m?.punten?.[0]?.ok || !!run.sync);   // het account is er al: nooit een tweede aanmaken, alleen herstellen wat nog niet klopt
  const herstel = () => { close(true); naarM365({ companyId: t.companyId, company: t.company, view: 'users', zoek: { soort: 'user', q: run.email || mail.trim() } }); };
  return (
    <div className="telp-stap">
      {!m?.bezig && (!bestaat || (run.sync && !m)) && <ul>{s.uitleg.map((x) => <li key={x}>{x}</li>)}</ul>}
      {s.let_op && !m?.bezig && <Msg kind="warn">{s.let_op}</Msg>}
      {wacht && <Msg kind="info"><b>De licentie is aangevraagd en moet nog worden besteld door de directie.</b> Je krijgt een melding zodra hij er is. Open dan dit ticket en ga hier verder.</Msg>}
      {lic?.status === 'afgerond' && <Msg kind="ok">De licentie is besteld. Je kunt het account nu aanmaken.</Msg>}
      {m && (m.bezig ? <Msg kind="info"><Loader2 size={15} className="draai" /> <b>De app controleert of alles klopt.</b> Dat kan een paar minuten duren; daarna ga je vanzelf verder. Je kunt dit venster sluiten.</Msg>
        : <Msg kind="warn"><b>{m.fout ? 'De controle is niet gelukt.' : 'Microsoft 365 is nog niet helemaal klaar.'}</b> {m.fout}</Msg>)}
      {m?.punten?.length > 0 && <ul className="telp-punten">{m.punten.map((p) => <li key={p.tekst} className={p.ok ? 'ok' : m.bezig ? 'nog' : 'nee'}>{p.ok ? <Vink size={15} /> : m.bezig ? <Loader2 size={15} className="draai" /> : <X size={15} />}{p.tekst}</li>)}</ul>}
      {geenLic && <div className="nlv-mis"><Msg kind="warn"><b>Deze medewerker heeft nog geen licentie.</b> {vrij?.ok && !vrij.vrij ? (pax8 ? 'Er is er ook geen een vrij. Regel er zelf een in Pax8 (of laat hem aanvragen) en wijs hem daarna toe.' : 'Er is er ook geen een vrij. Vraag op het ticket een licentie aan; wijs hem daarna toe.') : 'Wijs er een toe, daarna gaat de app vanzelf verder.'}</Msg>
        <LicentiesNu d={vrij} opnieuw={vrijOpnieuw} />
        <div className="btns">{vrij?.ok && !vrij.vrij ? <><ZelfInPax8 t={t} sluit={() => close(true)} /><Btn v={pax8 ? '' : 'p'} icon={Plus} onClick={() => import('./Licenties.jsx').then((a) => a.licentieAanvragen(t))}>{pax8 ? 'Laten aanvragen' : 'Licentie aanvragen'}</Btn></> : <Btn v={m.bezig ? 'p' : ''} icon={Cloud} onClick={herstel}>Licentie toewijzen</Btn>}</div></div>}
      {bestaat && m && !m.bezig && <p className="telp-intro">Herstel wat hierboven een kruisje heeft in Microsoft 365 en klik daarna op Controleren.</p>}
      {!m?.bezig && <div className="btns telp-knop">{bestaat ? <Btn v="p" icon={Cloud} onClick={herstel}>{run.sync ? 'Microsoft 365 openen' : 'Gebruiker openen in Microsoft 365'}</Btn>
        : <Btn v={wacht ? '' : 'p'} icon={Cloud} onClick={naar}>{uit ? 'Uit dienst melden in Microsoft 365' : 'Aanmaken in Microsoft 365'}</Btn>}</div>}
      {!m?.bezig && <div className="telp-controle">
        <div><label className="f" htmlFor="telp-m365">Al gedaan? Laat de app het controleren</label><input type="text" inputMode="email" id="telp-m365" value={mail} onChange={(e) => setMail(e.target.value)} placeholder={uit ? 'E-mailadres van de medewerker' : 'Nieuw e-mailadres van de medewerker'} /></div>
        <Btn icon={RefreshCw} onClick={controleer}>Controleren</Btn>
      </div>}
      {m && !m.bezig && (reden === null ? <button type="button" className="linkknop" onClick={() => setReden('')}>De controle klopt niet, maar ik moet toch verder</button>
        : <div className="telp-stop"><label className="f" htmlFor="telp-reden">Waarom kun je toch verder? Dit komt op het ticket.</label>
          <input type="text" id="telp-reden" value={reden} onChange={(e) => setReden(e.target.value)} autoFocus placeholder="Bijv. deze medewerker had nooit een Microsoft 365-account" />
          <div className="btns"><Btn s onClick={() => setReden(null)}>Annuleren</Btn><Btn s v="p" disabled={reden.trim().length < 10} onClick={() => doe('tel.proc.m365', { email: mail.trim(), reden }, 'Vastleggen...')}>Toch verder</Btn></div></div>)}
      {m?.bezig && <button type="button" className="linkknop" onClick={opnieuw}>Nu kijken of het klaar is</button>}
    </div>);
}

const VELD = { ext: ['Extensienummer', 'Bijv. 214'], nummer: ['Mobiel nummer', 'Bijv. 06 12345678'], email: ['Nieuw e-mailadres', 'naam@bedrijf.nl'], voorbeeld: ['Gekopieerd van collega', 'Naam van de collega'] };

function Stap({ s, run, d, t, doe }) {
  const [w, setW] = useState(() => ({ ext: run.velden?.ext || '', nummer: run.velden?.nummer || '', email: run.email || '', voorbeeld: run.velden?.voorbeeld || '' }));
  const [keuze, setKeuze] = useState('');
  const [bezig, setBezig] = useState(false);
  const zv = (k) => (e) => setW({ ...w, [k]: e.target.value });
  const veld = (k) => <div key={k}><label className="f" htmlFor={`telp-${k}`}>{VELD[k][0]}</label><input type="text" id={`telp-${k}`} value={w[k]} onChange={zv(k)} placeholder={VELD[k][1]} inputMode={k === 'ext' ? 'numeric' : k === 'nummer' ? 'tel' : undefined} /></div>;
  const velden = s.keuze === 'bron' ? (keuze === 'vrij' ? ['ext', 'nummer'] : []) : s.velden || [];
  const kan = !bezig && velden.every((k) => w[k].trim()) && (!s.keuze || keuze);
  const ga = async (naam = 'tel.proc.stap', body = {}, msg = 'Stap vastleggen...') => { setBezig(true); try { await doe(naam, { stap: s.key, velden: w, keuze, ...body }, msg); } finally { setBezig(false); } };
  // De e-mail-stap: kopieervelden volgen wat je invult
  const kopieer = (s.kopieer || []).map((k) => (k.label === 'E-mailadres' ? { ...k, tekst: w.email || k.tekst } : k));
  return (
    <div className="telp-stap">
      <div className="telp-pad" aria-label="Waar in Kubus"><b>{PORTAAL}</b>{(s.waar || []).map((x) => <span key={x}><ChevronRight size={14} />{x}</span>)}</div>
      <ul>{s.uitleg.map((x) => <li key={x}>{x}</li>)}</ul>
      {s.let_op && <Msg kind="warn">{s.let_op}</Msg>}
      {s.abonnement && d.product && <div className={`telp-abo${d.product.sure ? '' : ' twijfel'}`}><Smartphone size={20} /><span><small>Kies dit abonnement</small><b>{d.product.name}</b><small>{d.product.why}. Staat het er niet bij of twijfel je? Vraag de directie, bestel niets anders.</small></span></div>}
      {s.abonnement && !d.product && <Msg kind="warn">Welk abonnement het moet zijn, staat nog niet vast. De directie kiest het bij Servicedesk &gt; Licenties &gt; Vrije extensies. Bestel nog niets.</Msg>}
      {kopieer.length > 0 && !(s.keuze && !s.kopieer) && <div className="telp-kopies">{kopieer.map((k) => <Kopie key={k.label} {...k} />)}</div>}
      {s.keuze === 'bron' && <>
        {d.pool.length > 0 && <Msg kind="info">Volgens de app vrij: {d.pool.map((p) => `${p.ext} (${p.nummer}${p.van ? `, was van ${p.van}` : ''})`).join('; ')}. Controleer het altijd in {PORTAAL}; dat is leidend.
          <div className="btns" style={{ marginTop: 6 }}>{d.pool.slice(0, 4).map((p) => <Btn key={p.id} s onClick={() => { setKeuze('vrij'); setW({ ...w, ext: p.ext, nummer: p.nummer }); }}>{p.ext} gebruiken</Btn>)}</div></Msg>}
        <div className="telp-start">
          <button type="button" className={keuze === 'vrij' ? 'on' : ''} onClick={() => setKeuze('vrij')}><Phone size={20} /><span><b>Ja, er is een extensie vrij</b><small>Die gebruiken we. Er hoeft niets besteld te worden.</small></span></button>
          <button type="button" className={keuze === 'nieuw' ? 'on' : ''} onClick={() => setKeuze('nieuw')}><PhoneOff size={20} /><span><b>Nee, er is niets vrij</b><small>Dan bestel je een nieuw abonnement.</small></span></button>
        </div>
        {keuze === 'nieuw' && d.pool.length > 0 && <Msg kind="warn">Weet je het zeker? Volgens de app {d.pool.length === 1 ? `is extensie ${d.pool[0].ext} nog vrij` : `zijn ${d.pool.map((p) => p.ext).join(', ')} nog vrij`}. Bestel alleen als je in {PORTAAL} hebt gezien dat er echt niets vrij is.</Msg>}</>}
      {s.keuze === 'esim' && <div className="telp-start">
        <button type="button" className={keuze === 'bekend' ? 'on' : ''} onClick={() => setKeuze('bekend')}><Vink size={20} /><span><b>Ja, nog bekend</b><small>Ik heb de PDF met QR-code en de confirmatiecode.</small></span></button>
        <button type="button" className={keuze === 'vervangen' ? 'on' : ''} onClick={() => setKeuze('vervangen')}><RefreshCw size={20} /><span><b>Nee, ik heb een nieuwe uitgegeven</b><small>Mobiel &gt; Vervang e-sim &gt; KPN</small></span></button>
      </div>}
      {velden.length > 0 && <div className="telp-velden">{velden.map(veld)}</div>}
      {s.actie === 'mail' ? <Versturen run={run} t={t} ga={ga} bezig={bezig} />
        : s.actie === 'contract' ? <div className="btns"><Btn v="p" icon={Vink} disabled={!kan || !d.product} onClick={() => ga('tel.proc.besteld', {}, 'Op het contract zetten...')}>Besteld</Btn></div>
          : <div className="btns"><Btn v="p" icon={Vink} disabled={!kan} onClick={() => ga()}>{s.keuze ? 'Volgende stap' : run.stappen[run.stappen.length - 1].key === s.key ? 'Klopt, afronden' : 'Gedaan, volgende stap'}</Btn></div>}
    </div>);
}

function Versturen({ run, t, ga, bezig }) {
  const [aan, setAan] = useState(t.contact?.email || '');
  const [code, setCode] = useState('');
  const [pdf, setPdf] = useState(null);
  const [zelf, setZelf] = useState(null);
  const f = useRef(null);
  const kies = (b) => {
    if (!b) return;
    if (!/\.pdf$/i.test(b.name)) { toast('Kies de PDF met de QR-code.', 'e'); return; }
    if (b.size > 2500000) { toast('Deze PDF is te groot om te mailen.', 'e'); return; }
    const r = new FileReader();
    r.onload = () => setPdf({ name: b.name, data: String(r.result).split(',')[1] || '' });
    r.readAsDataURL(b);
  };
  if (zelf !== null) return (
    <div className="telp-mail"><label className="f" htmlFor="telp-zelf">Hoe en aan wie heb je de PDF en de confirmatiecode gegeven?</label>
      <input type="text" id="telp-zelf" value={zelf} onChange={(e) => setZelf(e.target.value)} autoFocus placeholder="Bijv. ter plekke ingesteld op de telefoon van de medewerker" />
      <div className="btns"><Btn onClick={() => setZelf(null)}>Toch mailen</Btn><Btn v="p" icon={Vink} disabled={bezig || zelf.trim().length < 5} onClick={() => ga('tel.proc.stap', { anders: zelf })}>Gedaan</Btn></div></div>);
  return (
    <div className="telp-mail">
      <div className="telp-velden">
        <div><label className="f">PDF met QR-code</label><input ref={f} type="file" accept="application/pdf,.pdf" style={{ display: 'none' }} onChange={(e) => { kies(e.target.files[0]); e.target.value = ''; }} />
          <Btn icon={pdf ? Vink : FileUp} onClick={() => f.current?.click()}>{pdf ? pdf.name : 'PDF kiezen'}</Btn></div>
        <div><label className="f" htmlFor="telp-code">Confirmatiecode</label><input type="text" id="telp-code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" placeholder="Staat bij de e-sim in Kubus" /></div>
        <div><label className="f" htmlFor="telp-aan">Versturen aan</label><input type="text" id="telp-aan" value={aan} onChange={(e) => setAan(e.target.value)} placeholder="E-mailadres" /></div>
      </div>
      <div className="hint">Standaard naar de contactpersoon van het ticket{t.contact?.name ? ` (${t.contact.name})` : ''}. Een nieuwe medewerker kan zijn eigen mailbox vaak nog niet openen. De code wordt niet bewaard.</div>
      <div className="btns"><Btn v="p" icon={Send} disabled={bezig || !pdf || code.trim().length < 4 || !aan.trim()} onClick={() => ga('tel.proc.mail', { aan, code, pdf }, 'E-sim versturen...')}>Versturen</Btn>
        <button type="button" className="linkknop" onClick={() => setZelf('')}>Al op een andere manier gegeven</button></div>
    </div>);
}

// ---------------------------------------------------------------- Overzicht (Servicedesk > Licenties > Vrije extensies)
export function VrijeExtensies() {
  const [d, setD] = useState(null);
  const [sel, setSel] = useState([]);
  const laad = (fresh = true) => api('tel.proc.overzicht', { fresh }, { quiet: true }).then((r) => { setD(r); setSel([]); }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); }, []);
  if (!d) return <Loading text="Vrije extensies ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const opzeggen = async () => {
    const r = await openModal((close) => <Opzeggen d={d} items={d.free.filter((x) => sel.includes(x.id))} close={close} />);
    if (!r) return;
    const x = await act('tel.proc.opgezegd', { ids: sel, iponeKey: r.key }, { msg: 'Vastleggen...' });
    if (x?.error) toast(x.error, 'e');
    laad();
  };
  const weg = async (x) => { if (await ask(`Extensie ${x.ext} van de lijst halen? In ${PORTAAL} verandert er niets.`, 'Van de lijst halen') && await act('tel.proc.vrij.weg', { id: x.id })) laad(); };
  const erbij = async () => { if (await openModal((close) => <Erbij d={d} close={close} />)) laad(); };
  const abo = async () => { if (await openModal((close) => <AbonnementKiezen d={d} close={close} />, { wide: true })) laad(); };
  return (
    <div className="telp">
      {d.monthEnd && d.free.length > 0 && <Msg kind="warn"><b>Het is bijna eind van de maand.</b> {d.free.length === 1 ? 'Er is 1 extensie vrij' : `Er zijn ${d.free.length} extensies vrij`}. Bepaal hoeveel je er achter de hand houdt en zeg de rest op in {PORTAAL}.</Msg>}
      <div className="headrow" style={{ marginBottom: 8 }}>
        <div className="hint" style={{ margin: 0 }}>Extensies die vrijkwamen doordat een medewerker uit dienst ging{d.company ? ` bij ${d.company}` : ''}. Ze heten in {PORTAAL} '{d.name}' en zijn nog niet opgezegd. {PORTAAL} is leidend.</div>
        <div className="btns" style={{ margin: 0 }}><Btn s icon={ExternalLink} onClick={() => opent(d.portal)}>{PORTAAL} openen</Btn><Btn s icon={RefreshCw} onClick={() => laad()}>Vernieuwen</Btn></div>
      </div>
      <Card title={`Nu vrij (${d.free.length})`} icon={Phone} right={d.company && <Btn s icon={Plus} onClick={erbij}>Extensie toevoegen</Btn>}>
        {d.free.length ? <div className="telp-tabel"><table className="tbl"><thead><tr>{d.canManage && <th />}<th>Extensie</th><th>Mobiel nummer</th><th>Was van</th><th>Vrij sinds</th><th>Ticket</th><th /></tr></thead>
          <tbody>{d.free.map((x) => (
            <tr key={x.id}>{d.canManage && <td><input type="checkbox" aria-label={`Extensie ${x.ext} kiezen`} checked={sel.includes(x.id)} onChange={(e) => setSel(e.target.checked ? [...sel, x.id] : sel.filter((y) => y !== x.id))} /></td>}
              <td><b>{x.ext}</b></td><td>{x.nummer}</td><td>{x.van || 'onbekend'}</td><td>{dag(x.since)}</td>
              <td>{x.ticketId ? <button type="button" className="linkknop" onClick={() => openTicket(x.ticketId)}>{x.ticketNumber}</button> : '-'}</td>
              <td style={{ textAlign: 'right' }}><Btn s icon={Trash2} title="Staat ten onrechte op de lijst" onClick={() => weg(x)} /></td></tr>))}</tbody></table></div>
          : <div className="hint" style={{ margin: 0 }}>Geen vrije extensies. Ze komen hier vanzelf bij als een medewerker via een ticket uit dienst gaat.</div>}
        {d.canManage && d.free.length > 0 && <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={PhoneOff} disabled={!sel.length} onClick={opzeggen}>{sel.length ? `${sel.length} opgezegd in ${PORTAAL}` : 'Kies wat je hebt opgezegd'}</Btn></div>}
      </Card>
      <div className="telp-twee">
        <Card title="Deze maand" icon={RefreshCw}>
          <p className="telp-som"><b>{d.freed}</b> vrijgekomen, <b>{d.used.length}</b> hergebruikt, <b>{d.cancelled.length}</b> opgezegd</p>
          {d.used.map((x) => <div key={x.id} className="hint">{x.ext}: van {x.van || 'onbekend'} naar {x.voor} op {dag(x.op)}</div>)}
          {d.cancelled.map((x) => <div key={x.id} className="hint">{x.ext}: opgezegd door {x.opBy} op {dag(x.op)}</div>)}
        </Card>
        <Card title="Abonnement voor nieuwe medewerkers" icon={Smartphone} right={d.canManage && d.company && <Btn s onClick={abo}>Wijzigen</Btn>}>
          {d.product ? <p className="telp-som"><b>{d.product.name}</b><br /><small>{d.product.why}. Dit krijgt de medewerker te zien bij een bestelling.</small></p>
            : <div className="hint" style={{ margin: 0 }}>{d.company ? 'Nog niet bekend. Kies het abonnement, anders kan er niets besteld worden.' : 'Verschijnt na het eerste ticket met deze werkwijze.'}</div>}
        </Card>
      </div>
      {d.running.length > 0 && <Card title={`Nog niet klaar (${d.running.length})`} icon={Ticket}>
        {d.running.map((r) => <div key={r.id} className="telp-run">{r.soort === 'uit' ? <UserMinus size={18} /> : <UserPlus size={18} />}
          <span className="telp-run-t"><b>{r.naam}</b><small>{r.soort === 'uit' ? 'Uit dienst' : 'Nieuwe medewerker'} · gestart {moment(r.at)}{r.by ? ` door ${r.by}` : ''}</small></span>
          <Chip k="o">{r.totaal ? `${r.gedaan} van ${r.totaal} gedaan` : 'nog te doen'}</Chip><Btn s icon={Ticket} onClick={() => openTicket(r.ticketId)}>{r.ticketNumber || 'Ticket'}</Btn></div>)}
      </Card>}
    </div>);
}

function useAbonnementen(d) {
  const [p, setP] = useState(null);
  useEffect(() => { api('tel.keuze', { companyId: d.companyId, company: d.company }, { quiet: true }).then((r) => setP(r.products.filter((x) => x.kind === 'Mobiel - abonnementen').sort((a, b) => (b.atCustomer - a.atCustomer) || (a.old - b.old)))).catch(() => setP([])); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return p;
}

function Opzeggen({ d, items, close }) {
  const p = useAbonnementen(d);
  const [contract, setContract] = useState(true);
  const [key, setKey] = useState(d.product?.key || '');
  return (
    <>
      <h3><PhoneOff size={18} /> {items.length === 1 ? 'Extensie opgezegd' : `${items.length} extensies opgezegd`}</h3>
      <Msg kind="warn">De app zegt niets op. Zeg ze eerst op in {PORTAAL} en leg het daarna hier vast: {items.map((x) => `${x.ext} (${x.nummer})`).join(', ')}.</Msg>
      <Check checked={contract} onChange={setContract}>Ook van het contract halen en bij de maandwijzigingen voor Exact zetten (-{items.length})</Check>
      {contract && <><label className="f">Welk abonnement was het?</label>{!p ? <Loading text="Abonnementen ophalen..." /> : <select value={key} onChange={(e) => setKey(e.target.value)}><option value="">Kies het abonnement</option>
        {p.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}</select>}<div className="hint">Hadden ze verschillende abonnementen, leg ze dan per abonnement apart vast.</div></>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" disabled={contract && !key} onClick={() => close({ key: contract ? key : '' })}>Vastleggen</button></div>
    </>);
}

function Erbij({ d, close }) {
  const [w, setW] = useState({ ext: '', nummer: '' });
  return (
    <>
      <h3><Plus size={18} /> Vrije extensie toevoegen</h3>
      <div className="hint" style={{ marginTop: 0 }}>Voor extensies die in {PORTAAL} al '{d.name}' heten, maar hier nog niet staan.</div>
      <div className="telp-velden">{['ext', 'nummer'].map((k) => <div key={k}><label className="f">{VELD[k][0]}</label><input type="text" value={w[k]} onChange={(e) => setW({ ...w, [k]: e.target.value })} placeholder={VELD[k][1]} /></div>)}</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!w.ext.trim() || !w.nummer.trim()} onClick={async () => { if (await act('tel.proc.vrij.nieuw', { ...w, companyId: d.companyId, company: d.company })) close(true); }}>Toevoegen</button></div>
    </>);
}

function AbonnementKiezen({ d, close }) {
  const p = useAbonnementen(d);
  const kies = async (key) => { if (await act('tel.proc.abonnement', { iponeKey: key })) close(true); };
  return (
    <>
      <h3><Smartphone size={18} /> Abonnement voor nieuwe medewerkers</h3>
      <div className="hint" style={{ marginTop: 0 }}>Automatisch is het abonnement dat {d.company} het meest heeft, volgens de laatst ingelezen IPOne-factuur en het contract. Na opzeggingen en bestellingen kan dat iets afwijken.</div>
      {!p ? <Loading text="Abonnementen ophalen..." /> : <div className="list" style={{ maxHeight: 360, overflow: 'auto' }}>
        <label className="li" style={{ cursor: 'pointer' }}><input type="radio" name="abo" checked={!d.fixed} onChange={() => kies('')} /><span className="m"><b>Automatisch</b><small>Het meest gebruikte abonnement</small></span></label>
        {p.map((x) => <label key={x.key} className="li" style={{ cursor: 'pointer' }}><input type="radio" name="abo" checked={d.fixed === x.key} onChange={() => kies(x.key)} />
          <span className="m"><b>{x.name}</b><small>{[x.atCustomer ? `${x.atCustomer} op de laatst ingelezen factuur` : '', x.old ? 'ouder product, waarschijnlijk niet meer te bestellen' : ''].filter(Boolean).join(' · ') || 'nog niet bij deze klant'}</small></span></label>)}</div>}
      <div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div>
    </>);
}
