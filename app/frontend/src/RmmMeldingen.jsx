// Datto RMM: open monitormeldingen van alle klanten (tabblad bij Computers) en per computer, geïnstalleerde software, en updates nu laten
// installeren (Patch Now). Oplossen gebeurt in Datto; per melding staat erbij wat eruit kwam, ook als het maar deels lukte (h_rmmmeldingen).
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, BellRing, CheckCircle2, ChevronDown, ChevronRight, Download, Laptop, Package, RefreshCw, Ticket, Zap } from 'lucide-react';
import { act, api, lees, rust } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { openTicket } from './store.jsx';
import KlantFilter, { GEEN, past } from './KlantFilter.jsx';
import { AllesVink, Btn, Chip, csv, Leeg, Loading, MAX_RIJEN, Meer, norm, SearchBox, Vernieuw } from './ui.jsx';

const KLEUR = { Kritiek: 'r', Hoog: 'r', Gemiddeld: 'o', Laag: 'b', Informatie: 'mu', Onbekend: 'mu' };
const ERNST = ['Kritiek', 'Hoog', 'Gemiddeld', 'Laag', 'Informatie', 'Onbekend'];
const PORTIE = 25;   // per keer naar Datto; zo blijft het venster antwoorden en zie je de voortgang
const nMeld = (n) => `${n} melding${n === 1 ? '' : 'en'}`;

async function naarTicket(nummer) {
  const r = await act('rmm.alerts.ticket', { number: nummer }, { msg: 'Ticket zoeken...' });
  if (r?.id) openTicket(r.id);
}

// ---------------------------------------------------------------- oplossen, met de uitkomst per melding
const STAND = { ok: ['Opgelost', 'g'], al: ['Was al opgelost', 'g'], onzeker: ['Niet zeker', 'o'], fout: ['Niet gelukt', 'r'], niet: ['Niet gedaan', 'mu'] };

function Oplossen({ rijen, close }) {
  const [uit, setUit] = useState([]);
  const [klaar, setKlaar] = useState(false);
  const [stop, setStop] = useState('');
  const gestart = useRef(false);
  useEffect(() => {
    if (gestart.current) return;
    gestart.current = true;
    (async () => {
      const alles = [];
      for (let i = 0; i < rijen.length; i += PORTIE) {
        const deel = rijen.slice(i, i + PORTIE);
        let r;
        try {
          r = await api('rmm.alerts.oplossen', { items: deel.map((a) => ({ uid: a.uid, device: a.device, kind: a.kind })) }, { quiet: true });
        } catch (e) {   // geen antwoord: dan weten we niet wat er met dit deel is gebeurd
          r = { results: deel.map((a) => ({ uid: a.uid, device: a.device, kind: a.kind, state: 'onzeker', text: e.message })), stopped: e.message };
        }
        alles.push(...r.results); setUit([...alles]);
        if (r.stopped) {
          alles.push(...rijen.slice(i + PORTIE).map((a) => ({ uid: a.uid, device: a.device, kind: a.kind, state: 'niet', text: 'niet gedaan: eerder gestopt' })));
          setUit([...alles]); setStop(r.stopped); break;
        }
      }
      setKlaar(true);
    })();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const goed = uit.filter((r) => r.state === 'ok' || r.state === 'al');
  const mis = uit.filter((r) => r.state !== 'ok' && r.state !== 'al');
  return (
    <>
      <h3>Meldingen oplossen in Datto RMM</h3>
      {!klaar ? <Loading text={`Bezig: ${uit.length} van ${rijen.length}...`} />
        : <Msg kind={mis.length ? 'warn' : 'ok'}>{goed.length} van {nMeld(rijen.length)} opgelost.{mis.length ? ` Bij ${mis.length} is dat niet gelukt of niet zeker; die blijven in de lijst staan.` : ''}</Msg>}
      {stop && <Msg kind="err">Gestopt: {stop}</Msg>}
      {uit.length > 0 && <div className="wu-lijst" style={{ maxHeight: 320 }}>{[...mis, ...goed].map((r) => (
        <div key={r.uid}><Chip k={STAND[r.state]?.[1] || 'mu'}>{STAND[r.state]?.[0] || r.state}</Chip> <b>{r.device || 'Onbekende computer'}</b> {r.kind}{r.state !== 'ok' && r.text && <small>{r.text}</small>}</div>))}</div>}
      <div className="foot"><button type="button" className="btn p" disabled={!klaar} onClick={() => close(goed.map((r) => r.uid))}>Sluiten</button></div>
    </>);
}

/** Meldingen oplossen: eerst bevestigen, dan een venster met de uitkomst per melding. Geeft de uid's die echt opgelost zijn. */
async function losOp(rijen) {
  const tekst = rijen.length === 1 ? `De melding "${rijen[0].text || rijen[0].kind}" op ${rijen[0].device || 'deze computer'} oplossen?` : `${nMeld(rijen.length)} op ${new Set(rijen.map((a) => a.deviceUid || a.device)).size} computer(s) oplossen?`;
  if (!await ask(`${tekst}\n\nDe melding verdwijnt dan uit Datto RMM. Is de oorzaak er nog, dan komt er later een nieuwe melding.`, 'Oplossen', false, 'Oplossen in Datto RMM')) return [];
  let ok = [];
  await openModal((close) => <Oplossen rijen={rijen} close={(u) => { ok = u || []; close(u); }} />);
  return ok;
}

function Regel({ a, gekozen, onVink, mag, onLos, onApparaat, kort }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`sdq-rij${gekozen ? ' gekozen' : ''}${a.muted ? ' grijs' : ''}`}>
      {onVink && <input type="checkbox" checked={gekozen} onChange={() => onVink(a.uid)} aria-label={`Melding van ${a.device} selecteren`} />}
      <div style={{ flex: 1, minWidth: 220 }}>
        <div><Chip k={KLEUR[a.priority] || 'mu'}>{a.priority}</Chip> <b>{kort ? a.kind : a.device || 'Onbekende computer'}</b>{!kort && <span className="hint" style={{ margin: 0 }}> · {a.site || 'klant onbekend'} · {a.kind}</span>}</div>
        <div style={{ margin: '3px 0', overflowWrap: 'anywhere' }}>{a.text || a.kind}</div>
        <div className="hint" style={{ margin: 0 }}>{a.since ? `Sinds ${a.since}` : 'Begintijd onbekend'}{a.muted ? ' · gedempt' : ''}{a.autoMin ? ` · lost vanzelf op na ${a.autoMin} minuten` : ''}
          {a.ticket && <> · <button type="button" className="linkknop" onClick={() => naarTicket(a.ticket)}><Ticket size={12} /> {a.ticket}</button></>}{!a.ticket && a.ticketNote ? ` · ${a.ticketNote}` : ''}
          {a.detail && <> · <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? 'minder' : 'meer uitleg'}</button></>}</div>
        {open && <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 240, overflow: 'auto', fontSize: 12, margin: '6px 0 0' }}>{a.detail}</pre>}
      </div>
      <div className="btns" style={{ margin: 0 }}>
        {onApparaat && a.deviceUid && <Btn s icon={Laptop} onClick={() => onApparaat(a)}>Computer</Btn>}
        {mag && <Btn s icon={CheckCircle2} onClick={() => onLos([a])}>Oplossen</Btn>}
      </div>
    </div>);
}

// ---------------------------------------------------------------- tabblad: alle open meldingen
export function Meldingen({ onApparaat }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [ernst, setErnst] = useState('');
  const [kf, setKf] = useState(GEEN);
  const [vink, setVink] = useState([]);
  const laad = (fresh, stil) => lees('rmm.alerts', { fresh: !!fresh }, (r) => { setD(r); setFout(''); }, stil ? { achter: true } : undefined).catch((e) => { if (!stil) setFout(e.message); });
  useEffect(() => {
    laad(false);
    let t; const tik = () => { t = setTimeout(() => { if (!document.hidden) laad(true, true); tik(); }, rust(120000)); };
    tik(); return () => clearTimeout(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const alle = d?.alerts || [];
  const klanten = useMemo(() => [...new Map(alle.map((a) => [a.site || '', a.site || 'Klant onbekend'])).entries()].sort((x, y) => x[1].localeCompare(y[1])), [d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && !d) return <><Msg kind="err">{fout}</Msg><div className="btns"><Btn icon={RefreshCw} onClick={() => { setFout(''); laad(true); }}>Opnieuw proberen</Btn></div></>;
  if (!d) return <Loading text="Meldingen ophalen uit Datto RMM..." />;
  if (d.configured === false) return <Msg kind="info">Datto RMM is nog niet gekoppeld. De app-beheerder doet dit onder Servicedesk &gt; Instellingen.</Msg>;
  const zoek = norm(q).trim();
  const basis = alle.filter((a) => past(kf, a.site || '') && (!zoek || norm(`${a.device} ${a.site} ${a.kind} ${a.text} ${a.ticket}`).includes(zoek)));
  const rijen = basis.filter((a) => !ernst || a.priority === ernst);
  const zicht = rijen.slice(0, MAX_RIJEN);
  const gekozen = rijen.filter((a) => vink.includes(a.uid));   // alleen wat nu in de lijst staat
  const doe = async (lijst) => {
    const ok = await losOp(lijst);
    if (ok.length) { setD((o) => ({ ...o, alerts: o.alerts.filter((a) => !ok.includes(a.uid)) })); setVink((v) => v.filter((u) => !ok.includes(u))); }
    if (lijst.length !== ok.length) laad(true, true);
  };
  const exporteer = () => csv(`datto-meldingen-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Computer', 'Ernst', 'Soort', 'Melding', 'Sinds', 'Ticket'], ...rijen.map((a) => [a.site, a.device, a.priority, a.kind, a.text, a.since, a.ticket])]);
  return (
    <>
      <div className="headrow" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div style={{ flex: '1 1 260px' }}><SearchBox value={q} onChange={setQ} placeholder="Zoek op computer, klant, tekst of ticket..." /></div>
        <KlantFilter klanten={klanten} value={kf} onChange={(v) => { setKf(v); setVink([]); }} />
        <select value={ernst} onChange={(e) => { setErnst(e.target.value); setVink([]); }} aria-label="Ernst" style={{ width: 'auto' }}>
          <option value="">Alle ernst ({basis.length})</option>
          {ERNST.map((p) => { const n = basis.filter((a) => a.priority === p).length; return n || ernst === p ? <option key={p} value={p}>{p} ({n})</option> : null; })}
        </select>
        <Btn s icon={Download} disabled={!rijen.length} onClick={exporteer}>CSV</Btn>
        <Vernieuw s onClick={() => laad(true)} />
      </div>
      {fout && <Msg kind="warn">Bijwerken lukte niet: {fout} Je ziet de lijst van {d.at}.</Msg>}
      {d.more && <Msg kind="warn">Er zijn meer meldingen dan de app ophaalt. Los de oudste eerst op, of kijk in Datto RMM.</Msg>}
      <div className="hint">{nMeld(rijen.length)}{rijen.length !== alle.length ? ` van ${alle.length}` : ''}{d.at ? ` · stand van ${d.at}` : ''}</div>
      {d.mayResolve && rijen.length > 0 && <div className="sdq-bulk">
        <AllesVink ids={rijen.map((a) => a.uid)} value={vink} onChange={setVink} />
        {gekozen.length > 0 && <><b>{gekozen.length} geselecteerd</b><Btn s v="p" icon={CheckCircle2} onClick={() => doe(gekozen)}>Oplossen</Btn><button type="button" className="linkknop" onClick={() => setVink([])}>selectie wissen</button></>}
      </div>}
      {!rijen.length ? <Leeg icon={BellRing} titel={alle.length ? 'Geen meldingen met deze keuze' : 'Geen open meldingen'} uitleg={alle.length ? 'Pas de zoekterm of het filter aan.' : 'Datto RMM heeft nu geen open meldingen.'} />
        : <div className="cd-lijst">{zicht.map((a) => <Regel key={a.uid} a={a} mag={d.mayResolve} gekozen={vink.includes(a.uid)} onLos={doe} onApparaat={onApparaat}
            onVink={d.mayResolve ? (u) => setVink((v) => (v.includes(u) ? v.filter((x) => x !== u) : [...v, u])) : null} />)}<Meer totaal={rijen.length} /></div>}
    </>);
}

// ---------------------------------------------------------------- in het apparaatdetail
export function MeldingenBlok({ uid }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const laad = (nog = () => true) => api('rmm.alerts.apparaat', { uid }, { quiet: true }).then((r) => { if (nog()) { setD(r); setFout(''); } }).catch((e) => { if (nog()) setFout(e.message); });
  useEffect(() => { let aan = true; setD(null); setFout(''); laad(() => aan); return () => { aan = false; }; }, [uid]); // eslint-disable-line react-hooks/exhaustive-deps
  const rijen = d?.alerts || [];
  const doe = async (lijst) => { await losOp(lijst); laad(); };
  return (
    <div className="edr-blok">
      <div className="headrow" style={{ margin: 0 }}><b><BellRing size={15} style={{ verticalAlign: -2 }} /> Meldingen van Datto RMM</b>
        {d && (rijen.length ? <Chip k={KLEUR[rijen[0].priority] || 'o'}>{rijen.length} open</Chip> : <Chip k="g">geen open meldingen</Chip>)}</div>
      {fout ? <div className="hint"><AlertTriangle size={13} /> {fout} <button type="button" className="linkknop" onClick={() => laad()}>opnieuw</button></div> : !d && <div className="hint">Ophalen...</div>}
      {rijen.length > 0 && <div className="cd-lijst" style={{ marginTop: 8 }}>{rijen.slice(0, 20).map((a) => <Regel key={a.uid} a={a} kort mag={d.mayResolve} onLos={doe} />)}</div>}
      {rijen.length > 20 && <div className="hint">De eerste 20 van {rijen.length}. De rest staat bij het tabblad Meldingen.</div>}
      {d?.mayResolve && rijen.length > 1 && <div className="btns" style={{ marginTop: 8 }}><Btn s icon={CheckCircle2} onClick={() => doe(rijen)}>Alle {rijen.length} oplossen</Btn></div>}
    </div>);
}

export function SoftwareBlok({ uid, naam, begin = false }) {   // begin: meteen open (eigen tabblad)
  const [open, setOpen] = useState(begin);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const nu = useRef(uid);
  nu.current = uid;
  useEffect(() => { setOpen(begin); setD(null); setFout(''); setQ(''); if (begin) laad(); }, [uid]); // eslint-disable-line react-hooks/exhaustive-deps
  const laad = (fresh) => { setFout(''); return api('rmm.software', { uid, fresh: !!fresh }, { quiet: true }).then((r) => { if (nu.current === uid) setD(r); }).catch((e) => { if (nu.current === uid) setFout(e.message); }); };
  const klik = () => { if (!open && !d) laad(); setOpen(!open); };
  const lijst = (d?.software || []).filter((s) => norm(`${s.name} ${s.version}`).includes(norm(q).trim()));
  return (
    <div className="edr-blok">
      {!begin && <button type="button" className="linkknop" onClick={klik} aria-expanded={open} style={{ fontWeight: 700 }}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />} <Package size={15} style={{ verticalAlign: -2 }} /> Geïnstalleerde software{d?.software?.length ? ` (${d.software.length})` : ''}</button>}
      {open && <div style={{ marginTop: 8 }}>
        {fout ? <Msg kind="err">{fout} <button type="button" className="linkknop" onClick={() => laad()}>Opnieuw proberen</button></Msg> : !d ? <Loading text="Software ophalen uit Datto RMM..." /> : !d.software.length ? <div className="hint">{d.note}</div> : <>
          <SearchBox value={q} onChange={setQ} placeholder="Zoek een programma..." autoFocus />
          <div className="wu-lijst" style={{ maxHeight: 300 }}>{lijst.length ? lijst.map((s) => <div key={`${s.name}|${s.version}`}>{s.name}<small>{s.version || 'versie onbekend'}</small></div>) : <div>Niets gevonden.</div>}</div>
          <div className="btns" style={{ marginTop: 6 }}>
            <Btn s icon={Download} onClick={() => csv(`software-${naam || 'computer'}.csv`, [['Programma', 'Versie'], ...d.software.map((s) => [s.name, s.version])])}>CSV</Btn>
            <Vernieuw s onClick={() => laad(true)} /></div>
          <div className="hint">Volgens de laatste controle door de Datto-agent; iets wat net is geïnstalleerd kan nog ontbreken.</div></>}
      </div>}
    </div>);
}

// ---------------------------------------------------------------- updates nu installeren (Patch Now)
function PatchNu({ uid, naam, kies, close }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [pol, setPol] = useState(kies || '');
  const [bezig, setBezig] = useState(false);
  const laad = () => { setFout(''); api('rmm.patch.beleid', { uid }, { quiet: true }).then((r) => {
    setD(r);
    const kan = r.policies.filter((p) => !p.no);
    setPol((o) => (kan.some((p) => p.uid === o) ? o : kan.length === 1 ? kan[0].uid : ''));
  }).catch((e) => setFout(e.message)); };
  useEffect(laad, []); // eslint-disable-line react-hooks/exhaustive-deps
  const p = d?.policies.find((x) => x.uid === pol);
  const reden = !d ? '' : !d.windows ? 'Dit kan alleen op Windows-computers.' : !d.may ? d.mayText : !d.online ? `${d.name || naam} is offline. Probeer het opnieuw als de computer online is.`
    : !d.policies.length ? 'Voor deze computer geldt in Datto RMM geen patchbeleid. Regel dat bij Patchbeheer, tabblad Klanten.' : !d.policies.some((x) => !x.no) ? 'Geen van de patchbeleiden op deze computer kan nu installeren.' : '';
  const doe = async () => {
    setBezig(true);
    const r = await act('rmm.patch.nu', { uid, policyUid: pol }, { msg: 'Opdracht aan Datto geven...' });
    setBezig(false);
    if (r?.requested) { toast(`Datto heeft de opdracht voor ${r.name} aangenomen. Of de updates erop staan, zie je later bij Patchbeheer.`, 'g'); close(true); }
  };
  return (
    <>
      <h3>Updates nu installeren op {naam}</h3>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text="Patchbeleid ophalen uit Datto RMM..." /> : <>
        {reden ? <Msg kind="warn">{reden}</Msg> : <Msg kind="warn"><b>Er worden updates geïnstalleerd en de computer kan daarna opnieuw starten.</b> Vraag de gebruiker eerst om werk op te slaan{/server/i.test(d.name || naam) ? '; op een server kunnen programma\'s even niet werken' : ''}.</Msg>}
        {d.policies.length > 0 && <><label className="f">Volgens welk patchbeleid?</label>
          <div className="wu-lijst" role="radiogroup">{d.policies.map((x, i) => (
            <div key={x.uid || i}><label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', opacity: x.no ? 0.6 : 1 }}><input type="radio" name="patchnu" style={{ width: 'auto', marginTop: 3 }} disabled={!!x.no || !!reden} checked={pol === x.uid && !x.no} onChange={() => setPol(x.uid)} />
              <span><b>{x.name}</b><small>{x.no || (x.reboot ? 'start de computer na het installeren vanzelf opnieuw' : 'geen gedwongen herstart in dit beleid')}</small></span></label></div>))}</div>
          <div className="hint">Datto installeert alleen updates die in dit beleid zijn goedgekeurd.</div></>}
      </>}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
        {fout && <button type="button" className="btn p" onClick={laad}>Opnieuw proberen</button>}
        {d && !reden && <button type="button" className="btn p" disabled={bezig || !p} onClick={doe}><Zap size={15} /> {bezig ? 'Bezig...' : 'Nu installeren'}</button>}
      </div>
    </>);
}

/** Venster 'Updates nu installeren' voor één Windows-computer (uid van Datto RMM); policyUid = voorkeur. */
export const patchNu = (uid, naam, policyUid) => openModal((close) => <PatchNu uid={uid} naam={naam || 'deze computer'} kies={policyUid} close={close} />);
