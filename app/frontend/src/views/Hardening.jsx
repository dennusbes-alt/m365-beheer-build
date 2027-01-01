// Compliance > Tenanthardening (th.*, v2.164): onderwerpen kiezen, keuzes per onderwerp, nulmeting, functioneel en technisch ontwerp (PDF),
// inrichten per onderwerp met handmatige stappen om af te vinken, en oplevering met opleverdocument en eindrapport (PDF).
import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, CircleAlert, CircleDashed, ClipboardCheck, FileCheck2, FileText, Flag, Hammer, KeyRound, ListChecks, Plus, RefreshCw, ShieldCheck, Sparkles, Trash2, Wrench } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, openModal, toast, vraagTekst } from '../overlays.jsx';
import { Btn, Check, Kies, Loading, Tabs } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';

const STAP = [['kies', '1. Onderwerpen', ListChecks], ['keuzes', '2. Keuzes', Wrench], ['ontwerp', '3. Nulmeting en ontwerp', FileText],
  ['inrichten', '4. Inrichten', Hammer], ['oplevering', '5. Oplevering', FileCheck2]];
const STAND = { ok: ['ok', 'In orde'], rapport: ['deels', 'Alleen rapporteren'], afwijking: ['mist', 'Nog inrichten'], onbekend: ['anders', 'Niet te meten'], lic: ['anders', 'Niet in licentie'] };
const IC = { ok: CheckCircle2, rapport: CircleAlert, afwijking: CircleAlert, onbekend: CircleDashed, lic: CircleDashed };
const KL = { ok: 'ok', rapport: 'anders', afwijking: 'mist', onbekend: 'onbekend', lic: 'onbekend' };
const DOC = { nul: 'Nulmeting', fo: 'Functioneel ontwerp', to: 'Technisch ontwerp', opl: 'Opleverdocument', eind: 'Eindrapport' };
const pct = (n) => (n === null || n === undefined ? '-' : `${n}%`);   // niets te meten is geen 0%
const datum = (iso) => { try { return new Date(iso).toLocaleDateString('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' }); } catch { return ''; } };

function Waarde({ v, w, zet }) {
  if (v.type === 'bool') return <Check checked={!!w} onChange={zet}>{v.t}</Check>;
  const kop = <label className="f">{v.t}{v.unit ? ` (${v.unit})` : ''}</label>;
  if (v.type === 'choice') return <>{kop}<div className="btns">{v.opts.map(([k, l]) => <Kies key={String(k)} on={w === k} onClick={() => zet(k)}>{l}</Kies>)}</div></>;
  if (v.type === 'int') return <>{kop}<input className="inp" type="number" min={v.min} max={v.max} value={w ?? ''} style={{ maxWidth: 140 }} onChange={(e) => zet(e.target.value === '' ? '' : Number(e.target.value))} /></>;
  if (v.type === 'text') return <>{kop}<input className="inp" value={w || ''} onChange={(e) => zet(e.target.value)} /></>;
  if (v.type === 'list') {
    const l = w || [];
    const zetI = (i, k, x) => zet(l.map((y, j) => (j === i ? { ...y, [k]: x } : y)));
    return <>{kop}
      {l.map((x, i) => <div key={i} className="th-fav"><input className="inp" placeholder="Naam" value={x.name} onChange={(e) => zetI(i, 'name', e.target.value)} />
        <input className="inp" placeholder="https://..." value={x.url} onChange={(e) => zetI(i, 'url', e.target.value)} />
        <Btn s icon={Trash2} title="Weghalen" onClick={() => zet(l.filter((_, j) => j !== i))} /></div>)}
      <Btn s icon={Plus} onClick={() => zet([...l, { name: '', url: 'https://' }])}>Favoriet toevoegen</Btn></>;
  }
  return null;
}

// Een paar instellingen in Entra ID mag het Justdata-account niet wijzigen: daarvoor is een beheerder van de klant nodig
const LoginVraag = ({ titels, close }) => (<>
  <h3>Inloggen als beheerder van de klant</h3>
  <p>Microsoft staat het Justdata-account niet toe deze instellingen te wijzigen:</p>
  <ul className="th-regels">{titels.map((t) => <li key={t}>{t}</li>)}</ul>
  <p>Log in met een Global Administrator van de klant zelf. De aanmelding geldt alleen zolang de app open is.</p>
  <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn onClick={() => close('zonder')}>Zonder deze verder</Btn>
    <Btn v="p" icon={KeyRound} onClick={() => close('login')}>Inloggen en inrichten</Btn></div>
</>);

function Onderwerp({ o, m, inrichten, meet, hand, bezig, applied, login }) {
  const [k, l] = STAND[m?.s] || ['anders', m ? 'Niet te meten' : 'Nog niet gemeten'];
  const open = (m?.r || []).filter((x) => x.s === 'afwijking' && x.canFix).length;
  const doen = open > 0;   // 'niet te meten' eerst opnieuw meten: dan weet je wat er nu staat
  const inlog = (m?.r || []).some((x) => x.s === 'afwijking' && x.canFix && ((x.login && login) || applied[x.k]?.login));
  return (<div className={`stdi-deel ${k}`}>
    <header><span className="stdi-ic"><ShieldCheck size={19} /></span><b>{o.t}</b><em>{m && m.score !== null ? `${l} · ${pct(m.score)}` : l}</em></header>
    <p>{o.short}</p>
    {m && <ul>{m.r.map((x) => { const P = IC[x.s] || CircleDashed; return <li key={x.k} className={KL[x.s]}><P size={15} /><span>{x.t}<small>{x.x}{x.manual && x.s === 'afwijking' ? ` Handmatig: ${x.manual}` : ''}</small>
      {x.s === 'afwijking' && applied[x.k]?.ok === false && <small className="th-mis">Niet gelukt op {datum(applied[x.k].at)}: {applied[x.k].text}</small>}</span></li>; })}</ul>}
    {m && m.hand.length > 0 && <div className="th-hand"><b>Handmatige stappen</b>{m.hand.map((h) => <Check key={h.k} checked={!!h.done} onChange={(v) => hand(o.k, h, v)}>
      {h.t}<small>{h.done ? `Afgevinkt door ${h.by || '-'} op ${datum(h.at)}${h.note ? `: ${h.note}` : ''}` : `${h.what} · ${h.where}`}</small></Check>)}</div>}
    <footer><small>{o.notice}</small>
      <span className="cstd-knoppen">{inlog && <Btn s icon={KeyRound} disabled={bezig} onClick={() => inrichten([o.k], true)}>Inloggen als beheerder van de klant</Btn>}
        {m && (doen ? <Btn s icon={Sparkles} disabled={bezig} onClick={() => inrichten([o.k])}>{`Inrichten (${open})`}</Btn>
          : <Btn s icon={RefreshCw} disabled={bezig} onClick={meet}>Opnieuw meten</Btn>)}</span></footer>
  </div>);
}

export default function Hardening() {
  const [cat, setCat] = useState(null);
  const [st, setSt] = useState(null);
  const [m, setM] = useState(null);
  const [meet, setMeet] = useState(false);
  const [stap, setStap] = useState(() => localStorage.getItem('th.stap') || 'kies');
  const [sel, setSel] = useState([]);
  const [vars, setVars] = useState({});
  const [vuil, setVuil] = useState(false);
  const [bezig, setBezig] = useState('');
  const laadStand = (fresh) => api('th.stand', { fresh }, { quiet: true }).then((s) => { setSt(s); setSel(s.topics); setVars(s.vars); setVuil(false); return s; }).catch((e) => setSt({ error: e.message }));
  const meten = (stil) => { setMeet(true); return api('th.meten', {}, { quiet: true }).then(setM).catch((e) => { if (!stil) toast(e.message, 'r'); setM({ error: e.message }); }).finally(() => setMeet(false)); };
  const laadAlles = () => {
    setCat(null); setSt(null);
    api('th.catalogus', {}, { quiet: true }).then(setCat).catch((e) => setCat({ error: e.message }));
    laadStand(false).then((s) => { if (s?.topics?.length) meten(true); });
  };
  useEffect(laadAlles, []);
  const naar = (k) => { localStorage.setItem('th.stap', k); setStap(k); };
  const per = useMemo(() => Object.fromEntries((cat?.topics || []).map((o) => [o.k, o])), [cat]);
  const mPer = useMemo(() => Object.fromEntries((m?.topics || []).map((t) => [t.k, t])), [m]);
  if (!cat || !st) return <><Hero icon={ShieldCheck} titel="Tenanthardening" sub="Microsoft 365 van de klant stap voor stap dichtzetten." /><Loading text="Onderwerpen en stand ophalen..." /></>;
  if (cat.error || st.error) return <><Hero icon={ShieldCheck} titel="Tenanthardening" /><Msg kind="warn">{cat.error || st.error}</Msg><Btn icon={RefreshCw} onClick={laadAlles}>Opnieuw</Btn></>;

  const opslaan = async (extra = {}) => {
    const r = await act('th.opslaan', { topics: sel, vars, ...extra }, { msg: 'Opslaan...' });
    if (r) { setSt(r); setSel(r.topics); setVars(r.vars); setVuil(false); toast('Opgeslagen (ook voor collega\'s).', 'g'); }
    return r;
  };
  const doc = async (naam, body, vraag) => {
    if (vuil && !(await opslaan())) return;
    if (vraag && !await ask(vraag, 'Doorgaan')) return;
    setBezig(naam);
    try {
      const r = await act(naam, body, { msg: 'Meten en document opstellen...' });
      if (r) { setSt(r.state); toast(`${r.file} opgeslagen in Downloads en geopend.`, 'g'); if (naam !== 'th.ontwerp') meten(true); }
    } finally { setBezig(''); }
  };
  const inrichten = async (topics, inloggen = false) => {
    if (vuil && !(await opslaan())) return;
    const namen = topics.map((t) => per[t]?.t).join(', ');
    const dicht = [...new Set(topics.flatMap((t) => mPer[t]?.r || [])
      .filter((x) => x.s === 'afwijking' && x.canFix && ((x.login && m.loginNeeded) || (inloggen && st.applied?.[x.k]?.login))).map((x) => x.t))];
    let klaar = false;
    if (dicht.length) {
      const keus = await openModal((close) => <LoginVraag titels={dicht} close={close} />);
      if (!keus) return;
      if (keus === 'login') {
        const r = await act('th.klantlogin', {}, { msg: 'Inloggen met een Global Administrator van de klant (browser)...' });
        if (!r) return;
        toast(`Ingelogd met ${r.account}. Alleen in deze sessie.`, 'g');
        klaar = true;
      }
    }
    if (!klaar && !await ask(`Inrichten: ${namen}.\n\nDe app zet wat nog niet in orde is goed volgens de gekozen keuzes. Voorwaardelijke toegang komt op 'alleen rapporteren'. Daarna wordt opnieuw gemeten.`, 'Inrichten')) return;
    const k = await act('th.inrichten', { topics }, { msg: 'Inrichten starten...' });
    if (!k) return;
    await toonKlus(k, { kolommen: [['doneText', 'Ingesteld'], ['stateText', 'Stand'], ['scoreText', 'Score'], ['manualText', 'Handmatig']] });
    laadStand(true);
    meten(true);
  };
  const hand = async (topic, h, done) => {
    let note = '';
    if (done) { note = await vraagTekst(`${h.t}\n\nOpmerking (mag leeg blijven):`, { title: 'Afvinken', okText: 'Afvinken' }); if (note === null) return; }
    const r = await act('th.hand', { topic, key: h.k, done, note });
    if (r) { setSt(r); setM((x) => x && { ...x, topics: x.topics.map((t) => (t.k !== topic ? t : { ...t, hand: t.hand.map((y) => (y.k !== h.k ? y : { ...y, ...(r.hand[`${topic}:${h.k}`] || { done: false }) })) })) }); if (h.measured) meten(true); }
  };
  const caAan = async () => {
    if (!await ask('Voorwaardelijke toegang van \'Alleen rapporteren\' naar \'Aan\' zetten?\n\nControleer eerst in de aanmeldlogboeken of niemand onterecht geblokkeerd zou worden. Het noodaccount blijft uitgesloten.', 'Aanzetten')) return;
    const r = await act('th.ca.aan', {}, { msg: 'Aanzetten...' });
    if (r) { toast('Voorwaardelijke toegang staat aan.', 'g'); laadStand(true); meten(true); }
  };

  const groepen = cat.groups.map((g) => [g, cat.topics.filter((o) => o.group === g)]);
  const gekozen = cat.topics.filter((o) => sel.includes(o.k));
  const rapport = (m?.topics || []).flatMap((t) => t.r).filter((x) => x.s === 'rapport' && x.k.startsWith('ca_'));
  const handOpen = (m?.topics || []).flatMap((t) => t.hand).filter((h) => !h.done).length;
  const docRegel = (k) => st.docs?.[k] && <small className="th-doc">{DOC[k]}: {datum(st.docs[k].at)}{st.docs[k].by ? ` door ${st.docs[k].by}` : ''}</small>;

  return (<>
    <Hero icon={ShieldCheck} titel="Tenanthardening" sub="Onderwerpen kiezen, nulmeting, functioneel en technisch ontwerp, inrichten en opleveren, met nette PDF's voor de klant."
      acties={<Btn icon={RefreshCw} disabled={meet || !st.topics.length} onClick={() => { if (!vuil) laadStand(true); meten(false); }}>{meet ? 'Meten...' : 'Opnieuw meten'}</Btn>}>
      <Kpi icon={ListChecks} n={st.topics.length} l="onderwerpen gekozen" s={`van ${cat.topics.length}`} k={st.topics.length ? 'b' : 'o'} />
      <Kpi icon={ShieldCheck} n={m && !m.error ? pct(m.score) : '-'} l="score nu" s={st.nul ? `nulmeting ${pct(st.nul.score)} (${datum(st.nul.at)})` : 'nog geen nulmeting'} k={m?.score >= 85 ? 'g' : m?.score >= 60 || (m && m.score === null) ? 'o' : 'r'} />
      <Kpi icon={ClipboardCheck} n={handOpen} l="handmatige stappen open" s={m ? '' : 'na meten'} k={handOpen ? 'o' : 'g'} />
      <Kpi icon={FileCheck2} n={Object.keys(st.docs || {}).length} l="documenten" s={Object.keys(st.docs || {}).map((k) => DOC[k]).join(', ') || 'nog geen'} k="b" />
    </Hero>
    <Tabs tabs={STAP} value={stap} onChange={naar} />
    {vuil && <Msg kind="info"><span>Er zijn niet-opgeslagen wijzigingen. <button type="button" className="linkknop" onClick={() => opslaan()}>Nu opslaan</button></span></Msg>}

    {stap === 'kies' && <>
      <div className="hint">Kies de onderwerpen die met de klant zijn afgesproken. Alleen deze komen in de nulmeting, het ontwerp, het inrichten en de oplevering.</div>
      {groepen.map(([g, l]) => <div key={g} className="th-groep"><h3>{g}</h3>
        <div className="th-kies">{l.map((o) => <label key={o.k} className={`th-kaart${sel.includes(o.k) ? ' on' : ''}`}>
          <input type="checkbox" checked={sel.includes(o.k)} onChange={(e) => { setSel(e.target.checked ? [...sel, o.k] : sel.filter((x) => x !== o.k)); setVuil(true); }} />
          <span><b>{o.t}</b><small>{o.short}</small><small className="th-tel">{o.rules.length} instelling{o.rules.length === 1 ? '' : 'en'}{o.hand.length ? ` · ${o.hand.length} handmatig` : ''}{o.vars.length ? ` · ${o.vars.length} keuze${o.vars.length === 1 ? '' : 's'}` : ''}</small></span>
        </label>)}</div></div>)}
      <div className="btns"><Btn onClick={() => { setSel(cat.topics.map((o) => o.k)); setVuil(true); }}>Alles kiezen</Btn>
        <Btn v="p" disabled={!sel.length} onClick={async () => { if (await opslaan()) { naar('keuzes'); meten(true); } }}>Opslaan en naar keuzes</Btn></div>
    </>}

    {stap === 'keuzes' && <>
      {!gekozen.length && <Msg kind="info">Kies eerst de onderwerpen (stap 1).</Msg>}
      <div className="hint">Per onderwerp de keuzes met de klant. Ze bepalen wat er wordt ingericht en staan in het functioneel en technisch ontwerp.</div>
      {gekozen.map((o) => <div key={o.k} className="th-keuzes stdi-deel">
        <header><span className="stdi-ic"><Wrench size={18} /></span><b>{o.t}</b><em>{o.group}</em></header>
        <p>{o.func}</p>
        {o.deps && <div className="hint">{o.deps}</div>}
        {o.vars.length === 0 && <small>Geen keuzes nodig: dit onderwerp volgt de vaste Justdata-baseline.</small>}
        {o.vars.filter((v) => !v.als || vars[v.als]).map((v) => <div key={v.k} className="th-var">
          <Waarde v={v} w={vars[v.k]} zet={(x) => { setVars({ ...vars, [v.k]: x }); setVuil(true); }} />{v.help && <small className="hint">{v.help}</small>}</div>)}
        <details><summary>Wat wordt er ingericht ({o.rules.length})</summary><ul className="th-regels">{o.rules.map((r) => <li key={r.k}><b>{r.t}</b>{r.cond ? ` (${r.cond})` : ''}{r.canFix ? '' : ' (handmatig/meten)'}<small>{r.what}{r.lic.length ? ` Licentie: ${r.lic.join(', ')}.` : ''}</small></li>)}
          {o.hand.map((h) => <li key={h.k}><b>{h.t}</b> (handmatig)<small>{h.where}</small></li>)}</ul></details>
      </div>)}
      {gekozen.length > 0 && <div className="btns"><Btn v="p" onClick={async () => { if (await opslaan()) naar('ontwerp'); }}>Opslaan en verder</Btn></div>}
    </>}

    {stap === 'ontwerp' && <>
      <div className="stdi-raster">
        <div className="stdi-deel"><header><span className="stdi-ic"><Flag size={18} /></span><b>Nulmeting</b>{st.nul && <em>{pct(st.nul.score)}</em>}</header>
          <p>Meet de gekozen onderwerpen vers en legt de stand vast vóór het inrichten (vervangt een eerdere nulmeting). PDF met alle punten en overzichten (postvakken, Teams, kwetsbaarheden, patchstatus).</p>
          {docRegel('nul')}
          <footer><span /><Btn v="p" icon={Flag} disabled={!!bezig || !st.topics.length} onClick={() => doc('th.nulmeting', {}, st.nul ? `Er is al een nulmeting van ${datum(st.nul.at)} (${pct(st.nul.score)}). Een nieuwe vervangt die.` : '')}>{bezig === 'th.nulmeting' ? 'Bezig...' : 'Nulmeting (PDF)'}</Btn></footer></div>
        <div className="stdi-deel"><header><span className="stdi-ic"><FileText size={18} /></span><b>Functioneel ontwerp</b></header>
          <p>Per onderwerp waarom, wat het oplevert, wat medewerkers merken, de gemaakte keuzes en de aanpak, met een akkoordblok voor de klant.</p>
          {docRegel('fo')}
          <footer><span /><Btn icon={FileText} disabled={!!bezig || !st.topics.length} onClick={() => doc('th.ontwerp', { kind: 'fo' })}>{bezig === 'th.ontwerp' ? 'Bezig...' : 'Functioneel ontwerp (PDF)'}</Btn></footer></div>
        <div className="stdi-deel"><header><span className="stdi-ic"><FileText size={18} /></span><b>Technisch ontwerp</b></header>
          <p>Per instelling het object, de naam en de waarden, de licentie en de handmatige stappen met het pad in het beheercentrum.</p>
          {docRegel('to')}
          <footer><span /><Btn icon={FileText} disabled={!!bezig || !st.topics.length} onClick={() => doc('th.ontwerp', { kind: 'to' })}>{bezig === 'th.ontwerp' ? 'Bezig...' : 'Technisch ontwerp (PDF)'}</Btn></footer></div>
      </div>
      {!st.nul && <div className="hint">Tip: leg eerst de nulmeting vast. Het ontwerp gebruikt die als uitgangspunt en het eindrapport vergelijkt ermee.</div>}
    </>}

    {stap === 'inrichten' && <>
      {!st.nul && <Msg kind="warn">Er is nog geen nulmeting vastgelegd. Doe dat eerst (stap 3), anders kan het eindrapport niet laten zien wat er is verbeterd.</Msg>}
      {rapport.length > 0 && <Msg kind="info"><span>{rapport.length} beleidsregel(s) voor voorwaardelijke toegang {rapport.length === 1 ? 'kijkt' : 'kijken'} nog alleen mee. <button type="button" className="linkknop" onClick={caAan}>Na controle aanzetten</button></span></Msg>}
      {m?.errors && Object.keys(m.errors).length > 0 && <div className="hint">Niet alles kon worden gelezen ({Object.keys(m.errors).join(', ')}); die punten tellen niet mee.</div>}
      <div className="btns"><Btn v="p" icon={Sparkles} disabled={!st.topics.length || meet} onClick={() => inrichten(st.topics)}>Alle gekozen onderwerpen inrichten</Btn>
        <Btn icon={RefreshCw} disabled={meet} onClick={() => { if (!vuil) laadStand(true); meten(false); }}>{meet ? 'Meten...' : 'Opnieuw meten'}</Btn></div>
      {!m && meet && <Loading text="Meten bij de klant..." />}
      {m?.error && <Msg kind="warn">{m.error}</Msg>}
      <div className="stdi-raster cstd-raster">{st.topics.map((t) => per[t] && <Onderwerp key={t} o={per[t]} m={mPer[t]} inrichten={inrichten} meet={() => meten(false)} hand={hand} bezig={meet} applied={st.applied || {}} login={!!m?.loginNeeded} />)}</div>
      {(st.runs || []).length > 0 && <details><summary>Laatste keren ingericht</summary><ul className="th-regels">{[...st.runs].reverse().map((r, i) => <li key={i}>
        <b>{per[r.topic]?.t || r.topic}</b> {datum(r.at)} door {r.by || '-'}<small>{r.ok} gelukt, {r.fail} niet gelukt, stand: {STAND[r.state]?.[1] || r.state}</small></li>)}</ul></details>}
    </>}

    {stap === 'oplevering' && <>
      <div className="stdi-raster">
        <div className="stdi-deel"><header><span className="stdi-ic"><FileCheck2 size={18} /></span><b>Opleverdocument</b></header>
          <p>Eindmeting en wat er is ingericht, de keuzes, handmatige stappen met wie en wanneer, openstaande punten, beheer na oplevering en aftekenen.</p>
          {docRegel('opl')}
          <footer><span /><Btn v="p" icon={FileCheck2} disabled={!!bezig || !st.topics.length} onClick={() => doc('th.oplevering', {}, handOpen ? `Er ${handOpen === 1 ? 'staat nog 1 handmatige stap' : `staan nog ${handOpen} handmatige stappen`} open. Die komen als openstaand in het document. Toch doorgaan?` : '')}>{bezig === 'th.oplevering' ? 'Bezig...' : 'Opleverdocument (PDF)'}</Btn></footer></div>
        <div className="stdi-deel"><header><span className="stdi-ic"><FileText size={18} /></span><b>Eindrapport</b></header>
          <p>De stand na de hardening vergeleken met de nulmeting: score, verbeterd, achteruit, nog open, kerncijfers voor en na, en aanbevelingen.</p>
          {docRegel('eind')}
          <footer><span /><Btn icon={FileText} disabled={!!bezig || !st.topics.length} onClick={() => doc('th.eindrapport', {})}>{bezig === 'th.eindrapport' ? 'Bezig...' : 'Eindrapport (PDF)'}</Btn></footer></div>
      </div>
      {st.eind && <div className="hint">Laatste eindmeting: {datum(st.eind.at)}{st.eind.by ? ` door ${st.eind.by}` : ''}, score {pct(st.eind.score)}{st.nul ? ` (nulmeting ${pct(st.nul.score)})` : ''}.</div>}
    </>}
  </>);
}
