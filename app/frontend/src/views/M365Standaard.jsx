// Compliance > Inrichting NEN 7510 / NIS2 (cstd.*, v2.143): Microsoft 365 in één keer goed volgens NEN 7510 of NIS2, net als de Standaardinrichting van Intune.
import { useEffect, useState } from 'react';
import { AppWindow, CheckCircle2, CircleAlert, CircleDashed, ClipboardList, FileSearch, KeyRound, Laptop, Mail, RefreshCw, Share2, ShieldCheck, Sparkles, Tag, Users } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast } from '../overlays.jsx';
import { Btn, Check, Kies, Loading } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';
import { useApp } from '../store.jsx';
import { useInrichtingRapport } from './InrichtingRapport.jsx';

const ICOON = { mfa: KeyRound, apps: AppWindow, mail: Mail, delen: Share2, logging: FileSearch, accounts: Users, apparaten: Laptop, labels: Tag };
const STAAT = { ok: ['ok', 'In orde'], deels: ['deels', 'Deels geregeld'], mist: ['mist', 'Nog inrichten'], onbekend: ['anders', 'Niet te lezen'] };
const P_IC = { ok: CheckCircle2, warn: CircleAlert, err: CircleAlert, unknown: CircleDashed };
const P_KL = { ok: 'ok', warn: 'anders', err: 'mist', unknown: 'onbekend' };
const CA_NL = { ok: 'staat aan', report: 'alleen rapporteren', off: 'staat uit', missing: 'nog niet aanwezig' };
const LINK_NL = { opruim: 'Inactieve gebruikers', istandaard: 'Standaardinrichting (Intune)', nen7510: 'NEN 7510-check', domeinen: 'Domeinen' };

function Deel({ p, inrichten, naar }) {
  const I = ICOON[p.key] || ShieldCheck;
  const [k, l] = STAAT[p.state] || STAAT.onbekend;
  return (<div className={`stdi-deel ${k}`}>
    <header><span className="stdi-ic"><I size={19} /></span><b>{p.title}</b><em>{l}</em></header>
    <p>{p.what}</p>
    {p.points.length > 0 && <ul>{p.points.map((x) => { const P = P_IC[x.status] || CircleDashed; return <li key={x.key} className={P_KL[x.status]}><P size={15} /><span>{x.title}<small>{x.text}{x.ref ? ` · ${x.ref}` : ''}</small></span></li>; })}</ul>}
    {p.actions.some((a) => a.key.startsWith('ca_')) && <ul className="cstd-ca">{p.actions.filter((a) => a.key.startsWith('ca_')).map((a) => <li key={a.key} className={a.state === 'ok' ? 'ok' : 'anders'}>{a.state === 'ok' ? <CheckCircle2 size={15} /> : <CircleAlert size={15} />}<span>Beleid: {a.title}<small>{CA_NL[a.state]}</small></span></li>)}</ul>}
    {p.manual && <div className="cstd-hand">{p.manual}</div>}
    <footer>
      <small>{p.notice}</small>
      <span className="cstd-knoppen">
        {p.link && <Btn s onClick={() => naar(p.link)}>{LINK_NL[p.link] || 'Openen'}</Btn>}
        {p.canApply && <Btn s icon={Sparkles} onClick={() => inrichten([p.key])}>{p.state === 'ok' ? 'Opnieuw toepassen' : 'Inrichten'}</Btn>}
      </span>
    </footer>
  </div>);
}

function Keuzes({ d, delen, close }) {
  const kan = d.parts.filter((p) => p.canApply);
  const [sel, setSel] = useState(delen);
  const [mode, setMode] = useState('report');
  const nood0 = d.breakglass.map((x) => x.id);
  const [nood, setNood] = useState(nood0);
  const [geenNood, setGeenNood] = useState(false);
  const [openbaar, setOpenbaar] = useState(false);
  const mfa = sel.includes('mfa');
  const gekozen = kan.filter((p) => sel.includes(p.key));
  const fout = mfa && d.p1 && !nood.length && !geenNood;
  return (<>
    <h3>Microsoft 365 inrichten volgens {d.profile === 'nis2' ? 'NIS2' : 'NEN 7510'}</h3>
    <div className="hint" style={{ marginTop: 0 }}>De app zet elk gekozen onderdeel goed. Nog een keer uitvoeren werkt het bij en maakt niets dubbel.</div>
    <label className="f">Wat inrichten</label>
    <div className="stdi-keus">{kan.map((p) => <Check key={p.key} checked={sel.includes(p.key)} onChange={(v) => setSel(v ? [...sel, p.key] : sel.filter((x) => x !== p.key))}>{p.title}</Check>)}</div>
    {mfa && (d.p1 ? <>
      <label className="f">Voorwaardelijke toegang</label>
      <div className="btns"><Kies on={mode === 'report'} onClick={() => setMode('report')}>Eerst alleen rapporteren (aanbevolen)</Kies><Kies on={mode === 'on'} onClick={() => setMode('on')}>Direct aanzetten</Kies></div>
      <div className="hint">{mode === 'report' ? 'Het beleid kijkt een paar dagen mee zonder iemand te blokkeren. Controleer de aanmeldingen en zet het daarna hier met één klik aan.' : 'Medewerkers zonder MFA moeten direct de Authenticator-app instellen. Oude mailprogramma\'s werken meteen niet meer.'}</div>
      <label className="f">Noodaccount (blijft buiten voorwaardelijke toegang)</label>
      {d.breakglass.length ? <div className="stdi-keus">{d.breakglass.map((x) => <Check key={x.id} checked={nood.includes(x.id)} onChange={(v) => setNood(v ? [...nood, x.id] : nood.filter((i) => i !== x.id))}>{x.name}<small> {x.upn}</small></Check>)}</div>
        : <Msg kind="warn">Er is geen noodaccount gevonden (naam met nood of breakglass). Maak er eerst een aan via Gebruikers, met een lang wachtwoord in de kluis, zodat niemand zichzelf kan buitensluiten.</Msg>}
      {!nood.length && <Check checked={geenNood} onChange={setGeenNood}>Ik begrijp het risico en ga toch verder zonder noodaccount</Check>}
      <div className="hint">Beheerders van Justdata (via GDAP) zijn altijd uitgesloten. Bestaat het beleid al, dan blijven de uitzonderingen en voorwaarden die erin staan gewoon staan; het noodaccount komt erbij.</div>
      {(() => {
        const bleef = d.parts.filter((p) => sel.includes(p.key)).flatMap((p) => p.actions).filter((a) => a.kept?.length);
        return bleef.length > 0 && <Msg kind="info"><b>Bestaand beleid: dit blijft staan</b>{bleef.map((a) => <div key={a.key}>{a.title}: {a.kept.join('; ')}</div>)}</Msg>;
      })()}
    </> : <Msg kind="info">Deze klant heeft geen Entra ID P1 (bijvoorbeeld in Business Premium). De app zet dan Security Defaults aan: MFA voor iedereen en oude aanmeldmethoden geblokkeerd.{d.otherCa ? '' : ''}</Msg>)}
    {sel.includes('delen') && <Check checked={openbaar} onChange={setOpenbaar}>Ook alle openbare groepen en Teams privé maken</Check>}
    {gekozen.length > 0 && <details className="stdi-merkt" open><summary>Wat merken de medewerkers hiervan?</summary><ul>{gekozen.map((p) => <li key={p.key}><b>{p.title}</b>{p.notice}</li>)}</ul></details>}
    <div className="foot"><Btn onClick={() => close(null)}>Annuleren</Btn><Btn v="p" icon={Sparkles} disabled={!sel.length || fout}
      onClick={() => close({ parts: sel, profile: d.profile, mode, exclude: nood, noBreakglass: geenNood, publicGroups: openbaar })}>{sel.length === 1 ? 'Inrichten' : `${sel.length} onderdelen inrichten`}</Btn></div>
  </>);
}

export default function M365Standaard() {
  const app = useApp();
  const [profiel, setProfiel] = useState(() => localStorage.getItem('cstd.profiel') || 'nen');
  const [d, setD] = useState(null);
  const rap = useInrichtingRapport(profiel);
  const laad = (fresh, p = profiel) => api('cstd.stand', { profile: p, fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => {
    laad(false);
    const klaar = (e) => { if (/Inrichting NEN/.test(e.detail.titel || '')) laad(true); };
    window.addEventListener('jd-klus-klaar', klaar);
    return () => window.removeEventListener('jd-klus-klaar', klaar);
  }, []);
  const kies = (p) => { localStorage.setItem('cstd.profiel', p); setProfiel(p); setD(null); laad(false, p); };
  const ververs = <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw controleren</Btn>;
  const wissel = <div className="btns cstd-profiel"><Kies on={profiel === 'nen'} onClick={() => kies('nen')}>NEN 7510 (zorg)</Kies><Kies on={profiel === 'nis2'} onClick={() => kies('nis2')}>NIS2</Kies></div>;
  const titel = 'Inrichting NEN 7510 / NIS2';
  if (!d) return <><Hero icon={ClipboardList} titel={titel} sub="Microsoft 365 in één keer goed volgens de norm." acties={ververs} />{wissel}<Loading text="Kijken wat er al goed staat bij deze klant..." /></>;
  if (d.error) return <><Hero icon={ClipboardList} titel={titel} sub="Microsoft 365 in één keer goed volgens de norm." acties={ververs} />{wissel}<Msg kind="warn">{d.error}</Msg></>;
  const todo = d.parts.filter((p) => p.canApply && p.state !== 'ok').map((p) => p.key);
  const goed = d.parts.filter((p) => p.state === 'ok').length;
  const rapport = d.parts.flatMap((p) => p.actions).filter((a) => a.state === 'report');
  const inrichten = async (delen) => {
    const b = await openModal((close) => <Keuzes d={d} delen={delen} close={close} />, { wide: true });
    if (!b) return;
    const k = await act('cstd.zet', b, { msg: 'Inrichten starten...' });
    if (!k) return;
    await toonKlus(k, { kolommen: [['tekst', 'Klaar']] });
    laad(true);
  };
  const aanzetten = async () => {
    if (!await ask(`${rapport.length === 1 ? 'Dit beleid' : `Deze ${rapport.length} beleidsregels`} van 'Alleen rapporteren' naar 'Aan' zetten?\n\n${rapport.map((a) => `- ${a.title}`).join('\n')}\n\nControleer eerst in de aanmeldlogboeken of niemand onterecht geblokkeerd zou worden.`, 'Aanzetten')) return;
    const r = await act('cstd.aanzetten', {}, { msg: 'Aanzetten...' });
    if (r) { toast(`${r.enabled} beleidsregel(s) staan nu aan.`, 'g'); laad(true); }
  };
  return (<>
    <Hero icon={ClipboardList} titel={titel} sub={todo.length ? 'Wat de norm vraagt en de app kan regelen, zet je hier in één keer goed. De rest staat erbij met de stap die nodig is.' : 'Alles wat de app kan inrichten, staat goed.'}
      acties={<>{todo.length > 0 && <Btn v="p" icon={Sparkles} onClick={() => inrichten(todo)}>{goed ? 'Ontbrekende onderdelen inrichten' : 'Alles inrichten'}</Btn>}{rap.knoppen}{ververs}</>}>
      <Kpi icon={CheckCircle2} n={`${goed} van ${d.parts.length}`} l="onderdelen in orde" s={todo.length ? `${todo.length} automatisch in te richten` : 'niets automatisch meer te doen'} k={goed === d.parts.length ? 'g' : 'o'} />
      <Kpi icon={ShieldCheck} n={`${d.score}%`} l={d.profile === 'nis2' ? 'NIS2-score' : 'NEN 7510-score'} s="technische maatregelen" k={d.score >= 85 ? 'g' : d.score >= 60 ? 'o' : 'r'} />
      <Kpi icon={KeyRound} n={d.p1 ? 'Ja' : 'Nee'} l="Entra ID P1" s={d.p1 ? 'voorwaardelijke toegang mogelijk' : d.securityDefaults ? 'Security Defaults staat aan' : 'Security Defaults staat uit'} k={d.p1 || d.securityDefaults ? 'g' : 'o'} />
      <Kpi icon={Users} n={d.breakglass.length} l="noodaccount(s)" s={d.breakglass.length ? d.breakglass.map((x) => x.name).join(', ') : 'nog geen gevonden'} k={d.breakglass.length ? 'g' : 'r'} />
    </Hero>
    {wissel}
    {rap.regel}
    {rapport.length > 0 && <Msg kind="info"><span>{rapport.length === 1 ? '1 beleidsregel' : `${rapport.length} beleidsregels`} voor voorwaardelijke toegang {rapport.length === 1 ? 'kijkt' : 'kijken'} nog alleen mee. <button type="button" className="linkknop" onClick={aanzetten}>Nu aanzetten</button></span></Msg>}
    {d.otherCa > 0 && <div className="hint">Er {d.otherCa === 1 ? 'staat 1 ander beleid' : `staan ${d.otherCa} andere beleidsregels`} voor voorwaardelijke toegang. De app laat die staan; bekijk ze bij Voorwaardelijke toegang.</div>}
    {d.errors.length > 0 && <Msg kind="info">Niet alles kon worden gelezen ({d.errors.join(', ')}). Die controles tellen niet mee.</Msg>}
    <div className="stdi-raster cstd-raster">{d.parts.map((p) => <Deel key={p.key} p={p} inrichten={inrichten} naar={(v) => app?.setView(v)} />)}</div>
    <div className="hint">Voorwaardelijke toegang heet in de tenant 'Justdata - ...'. Wijzig dat beleid niet met de hand: nog een keer inrichten zet het terug.</div>
  </>);
}
