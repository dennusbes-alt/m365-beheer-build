// Microsoft 365 > Apparaten > Standaardinrichting: Intune bij een nieuwe of bestaande klant in een keer goed zetten (std.*, v2.137).
import { useEffect, useState } from 'react';
import { AppWindow, CheckCircle2, CircleAlert, CircleDashed, ClipboardCheck, Cloud, Copy, FileText, History, Fingerprint, Globe, HardDrive, KeyRound, Laptop, LockKeyhole, Mail, MonitorCheck, RefreshCw, Rocket, Sparkles, Tag, UserCheck } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, Check, Kies, Loading, Picker } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';
import { Toestemming } from '../Toestemming.jsx';
import TeamsMappen from './TeamsMappen.jsx';
import { useInrichtingRapport } from './InrichtingRapport.jsx';

const ICOON = { updates: RefreshCw, autopilot: Rocket, rmm: MonitorCheck, office: AppWindow, foxit: FileText, edge: Globe, onedrive: Cloud, officebeleid: Mail, edgebeleid: UserCheck, hello: Fingerprint, bitlocker: LockKeyhole };
const STAAT = { ok: ['ok', 'In orde'], deels: ['deels', 'Deels geregeld'], mist: ['mist', 'Nog inrichten'], anders: ['anders', 'Wijkt af'], onbekend: ['anders', 'Niet te lezen'] };
const P_IC = { ok: CheckCircle2, anders: CircleAlert, onbekend: CircleAlert, dubbel: Copy };
const ACTIE = { weg: 'Vervangen', eruit: 'Alleen het dubbele eruit', los: 'Vervangen, pakket bewaren', houden: 'Laten staan' };

// Wat mag er met iets dat er al staat? rest = wat het regelt buiten de gekozen onderdelen; dat gaat verloren als het helemaal weggaat.
export function oudKeuze(x, sel, titels) {
  const rest = [...Object.keys(x.covers).filter((k) => !sel.includes(k)).map((k) => titels[k]), ...x.extra];
  const opties = rest.length && x.can.includes('eruit') ? ['eruit', 'weg', 'houden'] : [...x.can.filter((a) => a !== 'eruit'), 'houden'];
  return { rest, opties, standaard: x.keep || (rest.length && !x.can.includes('eruit')) ? 'houden' : opties[0] };
}
// Naamsjabloon: zelfde regels als h_klantdatto.sjabloon
const MACRO = /%(SERIAL|RAND:(\d{1,2}))%/gi;
export function naamFout(t) {
  const m = [...t.matchAll(MACRO)]; const vast = t.replace(MACRO, '');
  if (m.length !== 1) return 'Zet er één keer %SERIAL% of %RAND:5% in, anders krijgen alle computers dezelfde naam.';
  if (!/^[a-z0-9-]*$/i.test(vast) || /^-|-$/.test(t)) return 'Alleen letters, cijfers en streepjes, en geen streepje aan het begin of eind.';
  if (!/[a-z]/i.test(vast)) return 'Zet er minstens één letter in.';
  const n = Number(m[0][2] || 0);
  if (m[0][2] && (n < 3 || n > 10)) return 'Kies 3 tot 10 willekeurige cijfers.';
  return vast.length + (n || 6) > 15 ? `Te lang: Windows staat 15 tekens toe${n ? '' : ', waarvan minstens 6 voor het serienummer'}.` : '';
}
const voorbeeld = (t) => t.replace(MACRO, (x, s, n) => (n ? '4821376059'.slice(0, Number(n)) : 'PF3K2XY2'.slice(-(15 - t.replace(MACRO, '').length))));

function Naam({ v, zet, start }) {
  const uit = v.match(/^([a-z0-9]{1,8})-%(SERIAL|RAND:5)%$/i);
  const [eigen, setEigen] = useState(!!v && !uit);
  const begin = uit ? uit[1] : start; const soort = eigen ? 'eigen' : (uit?.[2] || 'SERIAL').toUpperCase();
  const [b, setB] = useState(begin);
  const maak = (bb, s) => { setB(bb); zet(`${bb}-%${s}%`); };
  const fout = naamFout(v);
  return (<>
    <label className="f">Zo heten nieuwe computers</label>
    <div className="btns"><Kies on={soort === 'SERIAL'} onClick={() => { setEigen(false); maak(b || start, 'SERIAL'); }}>Afkorting en serienummer</Kies>
      <Kies on={soort === 'RAND:5'} onClick={() => { setEigen(false); maak(b || start, 'RAND:5'); }}>Afkorting en getal</Kies><Kies on={eigen} onClick={() => setEigen(true)}>Zelf samenstellen</Kies></div>
    <div className="stdi-naam">{eigen
      ? <input type="text" aria-label="Naamsjabloon" value={v} maxLength={40} onChange={(e) => zet(e.target.value.trim())} placeholder="Bijvoorbeeld JD-%SERIAL% of JD-%RAND:5%" />
      : <input type="text" className="kort" aria-label="Afkorting van de klant" value={b} maxLength={8} onChange={(e) => maak(e.target.value.trim().toUpperCase(), soort)} />}
      {fout ? <span className="fout">{fout}</span> : <span>Een computer heet dan bijvoorbeeld <b>{voorbeeld(v)}</b></span>}</div>
    {eigen && <div className="hint">%SERIAL% wordt het serienummer, %RAND:5% een willekeurig getal van 5 cijfers.</div>}
  </>);
}

function Namen({ d, close }) {
  const [sj, setSj] = useState(d.names.template || `${d.names.start}-%SERIAL%`);
  const [l, setL] = useState(null);
  const [sel, setSel] = useState([]);
  const [alles, setAlles] = useState(false);
  const fout = naamFout(sj);
  useEffect(() => {
    setL(null);
    if (fout) return undefined;
    let weg = false;
    const t = setTimeout(() => api('std.namen', { template: sj }, { quiet: true }).then((r) => { if (!weg) { setL(r.devices); setSel(r.devices.filter((x) => x.bad && x.new).map((x) => x.id)); } }).catch((e) => !weg && setL({ error: e.message })), 400);
    return () => { weg = true; clearTimeout(t); };
  }, [sj, fout]);
  const rijen = Array.isArray(l) ? l.filter((x) => (alles ? !x.ok : x.bad)) : [];
  const kan = rijen.filter((x) => x.new).map((x) => x.id);
  return (<>
    <h3>Bestaande computers een duidelijke naam geven</h3>
    <div className="hint" style={{ marginTop: 0 }}>De nieuwe naam werkt na de volgende herstart. De app herstart niets en de medewerker merkt er verder niets van.</div>
    {d.names.template ? <p>Volgens het sjabloon van deze klant: <b>{d.names.template}</b></p> : <Naam v={sj} zet={setSj} start={d.names.start} />}
    {fout ? null : !l ? <Loading text="Computers ophalen..." /> : l.error ? <Msg kind="warn">{l.error}</Msg> : <>
      <div className="stdi-nkop"><Check checked={kan.length > 0 && kan.every((i) => sel.includes(i))} onChange={(v) => setSel(v ? kan : [])}>Alles kiezen</Check><Check checked={alles} onChange={(v) => { setAlles(v); if (!v) setSel(sel.filter((i) => l.find((x) => x.id === i)?.bad)); }}>Ook computers met een eigen naam tonen</Check></div>
      {rijen.length ? <div className="stdi-namen">{rijen.map((x) => (
        <div key={x.id}>{x.new ? <Check checked={sel.includes(x.id)} onChange={(v) => setSel(v ? [...sel, x.id] : sel.filter((i) => i !== x.id))}><b>{x.name}</b></Check> : <b>{x.name}</b>}
          <small>{x.user || 'geen gebruiker'}</small>{x.new ? <span>wordt <b>{x.new}</b></span> : <small>{x.why}</small>}</div>))}</div> : <Msg kind="ok">Elke computer heeft al een duidelijke naam.</Msg>}
    </>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Tag} disabled={!sel.length || !Array.isArray(l)} onClick={() => close(l.filter((x) => sel.includes(x.id)).map((x) => ({ id: x.id, new: x.new })))}>{sel.length === 1 ? '1 computer hernoemen' : `${sel.length} computers hernoemen`}</Btn></div>
  </>);
}
const UITLEG = { Basis: 'Nieuwe computers klaarzetten en bijhouden', Apps: 'Staan vanzelf op elke computer', Instellingen: 'Wat de app voor de gebruiker regelt' };

function Punt({ p }) {
  const I = P_IC[p.s] || CircleDashed;
  return <li className={p.s}><I size={15} /><span>{p.text}{p.why && <small>{p.why}</small>}</span></li>;
}

function Deel({ d, inrichten, mag, scherm, zetScherm }) {
  const I = ICOON[d.key] || ClipboardCheck;
  const [k, l] = STAAT[d.state];
  const open = d.points.filter((p) => p.s !== 'ok');
  const goed = d.points.filter((p) => p.s === 'ok');
  return (
    <article className={`stdi-deel ${k}`}>
      <header><span className="stdi-ic"><I size={19} /></span><b>{d.title}</b><em>{l}</em></header>
      <p>{d.what}</p>
      {open.length > 0 && <ul>{open.map((p) => <Punt key={p.text} p={p} />)}</ul>}
      <footer>
        {goed.length > 0 && <details><summary>{goed.length === 1 ? '1 punt in orde' : `${goed.length} punten in orde`}</summary><ul>{goed.map((p) => <Punt key={p.text} p={p} />)}</ul></details>}
        {d.key === 'autopilot' && d.todo === 0 && <Btn s onClick={zetScherm}>{scherm ? 'Inrichtingsscherm uitzetten' : 'Inrichtingsscherm aanzetten'}</Btn>}
        {(d.todo > 0 || d.state === 'anders') && (mag ? <Btn s onClick={() => inrichten([d.key])}>Inrichten</Btn> : <small>Stelt de directie in</small>)}
      </footer>
    </article>);
}

function Keuzes({ delen, d, close }) {
  const [sel, setSel] = useState(delen);
  const [proef, setProef] = useState(false);
  const [groep, setGroep] = useState(null);
  const [groepen, setGroepen] = useState(null);
  const bestaand = d.devices > 0;
  const [office, setOffice] = useState(bestaand && !(d.existing || []).some((x) => x.covers.office) ? 'nieuw' : 'alle');   // een onvolledige Office-app: meteen vervangen
  const [admin, setAdmin] = useState(false);
  const [scherm, setScherm] = useState(!!d.screen);   // zoals het nu staat; bij een nieuwe klant dus uit
  const vast = (k) => k === 'autopilot' && d.parts.some((p) => p.key === k && p.todo > 0);   // Autopilot hoort er altijd bij
  const [naam, setNaam] = useState(d.names.template || `${d.names.start}-%SERIAL%`);
  const [site, setSite] = useState(d.datto.length === 1 ? d.datto[0].uid : '');
  useEffect(() => { if (proef && !groepen) api('groups.list', { fresh: false }, { quiet: true }).then((r) => setGroepen(r.groups.filter((g) => ['M365', 'Beveiliging', 'Dynamisch'].includes(g.type)))).catch(() => setGroepen([])); }, [proef, groepen]);
  const gekozen = d.parts.filter((p) => sel.includes(p.key));
  const [anders, setAnders] = useState({});   // alleen wat de beheerder zelf heeft omgezet
  const titels = Object.fromEntries(d.parts.map((p) => [p.key, p.title]));
  const vervangt = (k) => ['updates', 'autopilot'].includes(k) || (!proef && !(k === 'office' && office === 'nieuw' && bestaand));
  const oud = (d.existing || []).filter((x) => Object.keys(x.covers).some((k) => sel.includes(k) && vervangt(k)))
    .map((x) => { const o = oudKeuze(x, sel.filter(vervangt), titels); return { ...x, ...o, keus: o.opties.includes(anders[x.id]) ? anders[x.id] : o.standaard }; });
  const fout = sel.includes('autopilot') && !d.names.domain && !!naamFout(naam) || sel.includes('rmm') && !site;
  return (<>
    <h3>Intune inrichten</h3>
    <div className="hint" style={{ marginTop: 0 }}>De app zet elk gekozen onderdeel compleet neer. Wat er al stond en hetzelfde regelt, wordt vervangen, zodat niets dubbel blijft bestaan.</div>
    {delen.length > 1 && <><label className="f">Wat inrichten</label><div className="stdi-keus">{d.parts.filter((p) => delen.includes(p.key)).map((p) => <Check key={p.key} checked={sel.includes(p.key)} disabled={vast(p.key)} onChange={(v) => setSel(v ? [...sel, p.key] : sel.filter((x) => x !== p.key))}>{p.title}</Check>)}</div>{delen.some(vast) && <div className="hint">Autopilot hoort er altijd bij: zonder komt een nieuwe computer niet vanzelf in Intune.</div>}</>}
    {gekozen.some((p) => !['updates', 'autopilot'].includes(p.key)) && <>
      <label className="f">Voor wie</label>
      <div className="btns"><Kies on={!proef} onClick={() => setProef(false)}>Alle computers</Kies><Kies on={proef} onClick={() => setProef(true)}>Eerst een proefgroep</Kies></div>
      {proef && (groep ? <div className="hint">Alleen voor <b>{groep.l}</b>. <button type="button" className="linkknop" onClick={() => setGroep(null)}>Andere groep</button>. Bevalt het, voer dit dan nog een keer uit voor alle computers. Updates en Autopilot gelden altijd voor iedereen.</div>
        : groepen ? <Picker items={groepen.map((g) => ({ v: g.id, l: g.name, s: g.type }))} placeholder="Zoek een groep..." height={150} onPick={setGroep} /> : <Loading text="Groepen ophalen..." />)}
    </>}
    {sel.includes('office') && !proef && bestaand && <>
      <label className="f">Microsoft 365 Apps installeren op</label>
      <div className="btns"><Kies on={office === 'nieuw'} onClick={() => setOffice('nieuw')}>Alleen nieuwe computers</Kies><Kies on={office === 'alle'} onClick={() => setOffice('alle')}>Alle computers</Kies></div>
      <div className="hint">{office === 'alle' ? 'Op computers waar Office al staat, wordt de installatie opnieuw ingesteld. Office moet daarvoor dicht zijn.' : `De ${d.devices} bestaande computers houden hun eigen Office.`}</div>
    </>}
    {sel.includes('autopilot') && <>
      <label className="f">De medewerker is op een nieuwe computer</label>
      <div className="btns"><Kies on={!admin} onClick={() => setAdmin(false)}>Gewone gebruiker</Kies><Kies on={admin} onClick={() => setAdmin(true)}>Beheerder</Kies></div>
      <label className="f">Inrichtingsscherm bij een nieuwe computer</label>
      <div className="btns"><Kies on={!scherm} onClick={() => setScherm(false)}>Geen scherm</Kies><Kies on={scherm} onClick={() => setScherm(true)}>Wachten tot alles klaar is</Kies></div>
      <div className="hint">{scherm ? 'De medewerker ziet de voortgang en kan pas aan het werk als alles is geïnstalleerd (hooguit een uur).' : 'De medewerker kan direct beginnen. Apps en instellingen komen er vanzelf op de achtergrond bij, dus in het begin kan er nog iets missen.'}</div>
      {!d.names.domain && <Naam v={naam} zet={setNaam} start={d.names.start} />}
    </>}
    {sel.includes('rmm') && (d.datto.length > 1 ? <>
      <label className="f">Bij welke site in Datto RMM horen de computers?</label>
      <div className="btns">{d.datto.map((s) => <Kies key={s.uid} on={site === s.uid} onClick={() => setSite(s.uid)}>{s.name}</Kies>)}</div>
      {!site && <div className="hint">Deze klant heeft meer dan één site. Kies er een.</div>}
    </> : d.datto.length === 1 && <div className="hint">Datto RMM: computers komen bij <b>{d.datto[0].name}</b>. Waar Datto al op staat, verandert niets.</div>)}
    {oud.length > 0 && <>
      <label className="f">Wat er nu al staat ({oud.length})</label>
      <div className="stdi-oud">{oud.map((x) => (
        <div key={x.id} className={x.keus === 'houden' ? 'houd' : ''}>
          <div><b>{x.name}</b><small>{x.kind} · {x.used ? `voor ${x.who}` : 'wordt nergens voor gebruikt'}</small>
            {x.note && <small>{x.note}</small>}
            {x.rest.length > 0 && <small className={x.keus === 'weg' ? 'let' : ''}>{x.keus === 'weg' ? 'Dit verdwijnt dan ook: ' : 'Regelt ook: '}{x.rest.slice(0, 5).join(', ')}{x.rest.length > 5 ? ` en nog ${x.rest.length - 5}` : ''}</small>}
            {x.keus === 'houden' && <small>Blijft staan. De app slaat over wat hierin al is geregeld.</small>}</div>
          <select aria-label={`Wat doen met ${x.name}`} value={x.keus} onChange={(e) => setAnders({ ...anders, [x.id]: e.target.value })}>{x.opties.map((a) => <option key={a} value={a}>{a === 'weg' && x.rest.length ? 'Helemaal weghalen' : a === 'weg' && x.can.includes('los') ? 'Vervangen en pakket verwijderen' : ACTIE[a]}</option>)}</select>
        </div>))}</div>
      <div className="hint">Eerst staat het nieuwe klaar, dan pas gaat het oude weg. Van alles wordt een kopie bewaard; terugzetten kan onderaan het scherm.</div>
    </>}
    {(proef || (office === 'nieuw' && bestaand && sel.includes('office'))) && (d.existing || []).length > 0 && <div className="hint">{proef ? 'Bij een proefgroep blijft alles staan wat er al is. Vervangen gebeurt als je dit daarna voor alle computers uitvoert.' : 'De huidige Office-app blijft staan voor de bestaande computers. Kies Alle computers om hem te vervangen.'}</div>}
    {gekozen.length > 0 && <details className="stdi-merkt" open={delen.length === 1}><summary>Wat merkt de medewerker hiervan?</summary><ul>{gekozen.map((p) => <li key={p.key}><b>{p.title}</b>{p.notice}</li>)}</ul></details>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Sparkles} disabled={!sel.length || fout || (proef && !groep)}
      onClick={() => close({ parts: sel, target: proef ? { groupId: groep.v, name: groep.l } : null, office, admin, screen: sel.includes('autopilot') ? scherm : null, template: d.names.domain ? '' : naam, site, replace: Object.fromEntries(oud.map((x) => [x.id, x.keus])), names: Object.fromEntries(oud.map((x) => [x.id, x.name])) })}>{sel.length === 1 ? 'Inrichten' : `${sel.length} onderdelen inrichten`}</Btn></div>
  </>);
}

function Vervangen({ n, klaar }) {
  const [l, setL] = useState(null);
  const laad = () => api('std.vervangen', {}, { quiet: true }).then((r) => setL(r.items)).catch(() => setL([]));
  useEffect(() => { laad(); }, [n]);
  if (!l?.length) return null;
  const terug = async (x) => {
    if (!await ask(`'${x.name}' weer terugzetten in Intune, met dezelfde toewijzingen?\n\nHet regelt dan weer hetzelfde als de standaard, dus staat het dubbel tot je een van de twee weghaalt.`, 'Terugzetten')) return;
    if (await act('std.terug', { file: x.file }, { msg: 'Terugzetten...' })) { toast(`${x.name} staat er weer.`, 'g'); laad(); klaar(); }
  };
  return (<details className="stdi-log"><summary><History size={15} /> Vervangen onderdelen ({l.length})</summary>
    {l.map((x) => <div key={x.file}><span><b>{x.name}</b><small>{x.kind} · {x.at}{x.by ? ` door ${x.by}` : ''} · {{ weg: 'weggehaald', eruit: 'dubbele instellingen eruit', los: 'niet meer toegewezen' }[x.action]}</small></span>
      {x.restored ? <small>teruggezet {x.restored}</small> : x.back ? <Btn s onClick={() => terug(x)}>Terugzetten</Btn> : <small>kan niet vanzelf terug</small>}</div>)}
  </details>);
}

export default function Standaard() {
  const [d, setD] = useState(null);
  const rap = useInrichtingRapport('std');
  const laad = (fresh) => api('std.stand', { fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => {
    laad(false);
    const klaar = (e) => { if (/Standaardinrichting|Computernamen|Teams-mappen/.test(e.detail.titel || '')) laad(true); };   // ook als het venster al dicht is
    window.addEventListener('jd-klus-klaar', klaar);
    return () => window.removeEventListener('jd-klus-klaar', klaar);
  }, []);
  if (!d) return <Loading text="Kijken wat er al goed staat bij deze klant..." />;
  const ververs = <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw controleren</Btn>;
  if (d.error) return <><Hero icon={ClipboardCheck} titel="Standaardinrichting" sub="Intune in één keer goed." acties={ververs} /><Msg kind="warn">{d.error}</Msg></>;
  if (!d.license.intune) return (<>
    <Hero icon={ClipboardCheck} titel="Standaardinrichting" sub="Intune in één keer goed." acties={ververs} />
    <Msg kind="info">Deze klant heeft geen licentie met Intune. Dat zit in Microsoft 365 Business Premium. Zodra die licentie er is, kan de app alles hier inrichten.</Msg>
  </>);
  const mag = (p) => p.key !== 'updates' || d.mayUpdates;
  const todo = d.parts.filter((p) => p.todo > 0 && mag(p)).map((p) => p.key);
  const goed = d.parts.filter((p) => p.state === 'ok').length;
  const bl = d.bitlocker;
  const inrichten = async (delen) => {
    const b = await openModal((close) => <Keuzes delen={delen} d={d} close={close} />, { wide: true });
    if (!b) return;
    const k = await act('std.zet', b, { msg: 'Inrichten starten...' });
    if (!k) return;
    await toonKlus(k, { kolommen: [['tekst', 'Klaar']] });
    laad(true);
  };
  const zetScherm = async () => {
    const aan = !d.screen;
    if (!await ask(aan ? 'Het inrichtingsscherm aanzetten?\n\nOp een nieuwe computer ziet de medewerker de voortgang en kan die pas aan het werk als alles is geïnstalleerd (hooguit een uur).'
      : 'Het inrichtingsscherm uitzetten?\n\nOp een nieuwe computer kan de medewerker direct beginnen. Autopilot blijft gewoon werken: apps en instellingen komen er vanzelf op de achtergrond bij.', aan ? 'Aanzetten' : 'Uitzetten')) return;
    if (await act('std.scherm', { on: aan }, { msg: 'Inrichtingsscherm instellen...' })) { toast(`Inrichtingsscherm staat ${aan ? 'aan' : 'uit'}.`, 'g'); laad(true); }
  };
  const hernoem = async () => {
    const items = await openModal((close) => <Namen d={d} close={close} />, { wide: true });
    if (!items?.length) return;
    const k = await act('std.hernoem', { items }, { msg: 'Hernoemen starten...' });
    if (k) { await toonKlus(k, { kolommen: [['tekst', 'Klaar']] }); laad(true); }
  };
  const sleutels = async () => {
    if (!bl.noKey.length || !await ask(`Van ${bl.noKey.length} versleutelde ${bl.noKey.length === 1 ? 'computer' : 'computers'} staat geen herstelsleutel in Entra: ${bl.noKey.slice(0, 8).map((x) => x.name).join(', ')}${bl.noKey.length > 8 ? ' en meer' : ''}.\n\nNieuwe sleutels laten maken en opslaan? De gebruiker merkt er niets van. Doe dit nadat BitLocker hierboven is ingericht.`, 'Sleutels opslaan')) return;
    const r = await act('std.sleutels', {}, { msg: 'Sleutels aanvragen...' });
    if (r) { toast(r.done ? `Aangevraagd voor ${r.done} ${r.done === 1 ? 'computer' : 'computers'}. De sleutel verschijnt zodra de computer online is geweest.` : 'Alle sleutels staan er al.', 'g'); laad(true); }
  };
  return (<>
    <Hero icon={ClipboardCheck} titel="Standaardinrichting" sub={todo.length ? 'Zo richt Justdata elke computer in. Wat nog ontbreekt, regelt de app in één keer.' : 'Alles wat de app kan inrichten, staat goed.'}
      acties={<>{todo.length > 0 && <Btn v="p" icon={Sparkles} onClick={() => inrichten(todo)}>{goed ? 'Ontbrekende onderdelen inrichten' : d.existing.length ? 'Alles op orde brengen' : 'Alles inrichten'}</Btn>}{rap.knoppen}{ververs}</>}>
      <Kpi icon={CheckCircle2} n={`${goed} van ${d.parts.length}`} l="onderdelen in orde" s={todo.length ? `${todo.length} in te richten` : 'niets meer te doen'} k={goed === d.parts.length ? 'g' : 'o'} />
      <Kpi icon={UserCheck} n={d.license.premium ? `${d.license.used} van ${d.license.seats}` : 'Ja'} l={d.license.premium ? 'Business Premium in gebruik' : 'licentie met Intune'} k="b" />
      <Kpi icon={Laptop} n={d.devices} l={d.devices === 1 ? 'Windows-computer' : 'Windows-computers'} s="zakelijk, in Intune" k="c" />
      <Kpi icon={HardDrive} n={bl.total ? `${bl.encrypted} van ${bl.total}` : '-'} l="schijven versleuteld" k={bl.encrypted === bl.total ? 'g' : 'o'} />
      <Kpi icon={KeyRound} n={bl.readable ? bl.noKey.length : '?'} l="zonder herstelsleutel" s={bl.noKey.length ? 'klik om op te lossen' : bl.readable ? 'elke sleutel staat in Entra' : 'niet te lezen'} k={bl.noKey.length ? 'r' : 'g'} onClick={bl.noKey.length ? sleutels : undefined} />
    </Hero>
    {rap.regel}
    {d.rights && <Toestemming klaar={() => laad(true)} tekst="In jullie eigen Justdata-omgeving mist de app nog een nieuw recht (scripts in Intune). Dat is nodig voor Datto RMM en voor Teams-mappen. Een Global Administrator werkt het hier één keer bij; bij klanten gaat dit vanzelf." />}
    {d.names.bad > 0 && <Msg kind="info"><span>{d.names.bad === 1 ? '1 computer heeft' : `${d.names.bad} computers hebben`} nog een nietszeggende naam, zoals DESKTOP-4F7K2LQ. <button type="button" className="linkknop" onClick={hernoem}>Duidelijke namen geven</button></span></Msg>}
    {d.unread.length > 0 && <Msg kind="info">Deze profielen kon de app niet lezen, kijk zelf of ze iets hiervan regelen: {d.unread.join(', ')}.</Msg>}
    {Object.entries(UITLEG).map(([g, u]) => (
      <section key={g} className="stdi-groep"><h3>{g}<small>{u}</small></h3>
        <div className="stdi-raster">{d.parts.filter((p) => p.group === g).map((p) => <Deel key={p.key} d={p} mag={mag(p)} inrichten={inrichten} scherm={d.screen} zetScherm={zetScherm} />)}</div>
        {g === 'Basis' && !d.parts.some((p) => p.key === 'rmm') && <div className="hint">Deze klant heeft geen site in Datto RMM, dus dat onderdeel staat er niet bij.</div>}
      </section>))}
    <TeamsMappen />
    {d.parts.some((p) => p.state === 'anders' || p.points.some((x) => x.s === 'anders')) && <div className="hint">Wijkt af: iets wat er bij deze klant al stond, regelt dit anders. Kies Inrichten om het te vervangen. Staat er Bewust anders, dan is eerder gekozen om het te laten staan; met Inrichten kun je dat veranderen.</div>}
    <Vervangen n={goed} klaar={() => laad(true)} />
  </>);
}
