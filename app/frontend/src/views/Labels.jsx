// Compliance > Gevoeligheidslabels (lab.*, v2.145): wat er nu in Microsoft 365 staat, en het labelplan in één keer toepassen
// (labels + labelbeleid). Vanuit een project (na akkoord van de klant) komt het labelplan van dat project mee via doorgeven.labelsProject.
import { useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert, Lock, Megaphone, Pencil, RefreshCw, Tag, Wand2 } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Loading } from '../ui.jsx';
import { doorgeven } from '../store.jsx';
import LabelBeheer from './LabelBeheer.jsx';
import { LabelKaarten, PlanInstellingen, schoon } from './LabelVelden.jsx';

// v2.161.11: labels zelf aanpassen voordat ze in Microsoft 365 gaan (standaard, of zoals het nu bij de klant staat).
// v2.161.12: zelfde velden als overal (LabelVelden.jsx).
function LabelBewerken({ pl, setPl, klaar, annuleer }) {
  const s = pl.settings || {};
  const namen = pl.labels.map((x) => x.name).filter(Boolean);
  return (
    <div className="lab-bewerk">
      <LabelKaarten labels={pl.labels} setLabels={(labels) => setPl({ ...pl, labels })} sites={s.containers !== false} />
      <label className="f">Instellingen</label>
      <PlanInstellingen s={s} zetS={(k, v) => setPl({ ...pl, settings: { ...s, [k]: v } })} namen={namen} />
      <div className="btns" style={{ marginTop: 10 }}><Btn v="p" disabled={!namen.length} onClick={klaar}>Klaar met aanpassen</Btn><Btn onClick={annuleer}>Annuleren</Btn></div>
    </div>);
}

const OVERIG = [['beleid', 'Laten staan, in het labelbeleid'], ['los', 'Laten staan, uit het labelbeleid'], ['weg', 'Verwijderen']];

export default function Labels() {
  const [d, setD] = useState(null);
  const [proj] = useState(() => { const p = doorgeven.labelsProject; doorgeven.labelsProject = null; return p || null; });
  const [bron, setBron] = useState(proj ? 'project' : 'algemeen');
  const [plan, setPlan] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const [eigen, setEigen] = useState(null);     // zelf aangepast plan (bron 'eigen')
  const [bewerk, setBewerk] = useState(null);   // plan dat nu bewerkt wordt
  const [huidig, setHuidig] = useState(null);   // plan dat de app eerder bij deze klant toepaste
  const [overig, setOverig] = useState({});     // bestaande labels buiten het plan: id -> beleid | los | weg
  const params = () => (bron === 'project' ? { projectId: proj.projectId, projectName: proj.name } : bron === 'eigen' ? { plan: eigen } : { profile: bron });
  const lees = (vers) => { setD(null); api('lab.stand', vers === true ? { fresh: true } : {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); };
  const leesPlan = () => {
    setPlan(null);
    api('lab.plan', params(), { quiet: true }).then((r) => {
      setPlan(r); if (r.current?.labels?.length && !huidig) setHuidig(r.current);
      setOverig((o) => Object.fromEntries((r.others || []).map((x) => [x.id, o[x.id] || x.default])));
    }).catch((e) => setPlan({ error: e.message }));
  };
  const aanpassen = () => setBewerk(JSON.parse(JSON.stringify({ labels: plan.plan.labels, settings: plan.plan.settings, profile: plan.plan.profile })));
  const kiesEigen = (pl) => { setEigen({ ...pl, labels: schoon(pl.labels) }); setBron('eigen'); setUit(null); };
  useEffect(() => lees(), []);
  useEffect(leesPlan, [bron, eigen]); // eslint-disable-line react-hooks/exhaustive-deps
  const toepassen = async () => {
    const others = plan.others || [];
    const tel = (k) => others.filter((x) => overig[x.id] === k).map((x) => x.name);
    const weg = tel('weg'); const los = tel('los');
    const extra = [weg.length ? `Verwijderd: ${weg.join(', ')}.` : '', los.length ? `Uit het labelbeleid (blijven bestaan): ${los.join(', ')}.` : ''].filter(Boolean).join(' ');
    if (!await ask(`${plan.steps.filter((s) => !s.manual).length} stappen uitvoeren in Microsoft 365 van deze klant? Labels die al bestaan worden bijgewerkt; Microsoft zet ze binnen 24 uur bij alle medewerkers klaar.${extra ? ' ' + extra : ''}`,
      weg.length ? 'Toepassen en verwijderen' : 'Toepassen')) return;
    setBezig(true);
    const r = await act('lab.toepassen', { ...params(), others: overig }, { msg: 'Gevoeligheidslabels in Microsoft 365 zetten...' });
    setBezig(false);
    if (!r) return;
    setUit(r); lees(true); leesPlan();
    toast(r.failed || r.partial ? `${r.ok} gelukt${r.partial ? `, ${r.partial} deels gelukt` : ''}${r.failed ? `, ${r.failed} niet gelukt` : ''}: in het overzicht staat wat je nog moet doen.` : `Labels en labelbeleid staan in Microsoft 365${bron === 'project' ? '; de projecttaak is afgerond' : ''}.`, r.failed ? 'e' : r.partial ? 'w' : 'g');
  };
  return (
    <div className="lab">
      <div className="lab-kop"><Tag size={20} /><div><h2>Gevoeligheidslabels</h2><span>Labels op documenten en mail (bijv. Intern, Vertrouwelijk) volgens het labelplan dat de klant heeft goedgekeurd.</span></div>
        <Btn s icon={RefreshCw} onClick={() => { lees(true); leesPlan(); }}>Vernieuwen</Btn></div>

      {d && !d.error && d.editable && <LabelBeheer d={d} herlaad={() => { lees(true); leesPlan(); }} />}
      {(!d || d.error || !d.editable) && <section className="lab-kaart">
        <h3>Nu in Microsoft 365</h3>
        {!d && <Loading />}
        {d?.error && <Msg kind="warn">{d.error}</Msg>}
        {d && !d.error && <>
          {d.reason && <Msg kind="warn">{d.reason}</Msg>}
          {!d.labels.length ? <div className="hint">Er staan nog geen gevoeligheidslabels in deze tenant.</div>
            : <div className="lab-lijst">{d.labels.map((x) => <span key={x.id || x.name} className={`lab-label${x.disabled ? ' uit' : ''}`} title={x.tooltip}>
              <i style={{ background: x.color || '#9aa5b1' }} />{x.name}{x.encrypt && <Lock size={12} />}</span>)}</div>}
          {d.policies.length > 0 && <div className="hint" style={{ marginTop: 8 }}>Labelbeleid: {d.policies.map((p) => `${p.name}${p.labels.length ? ` (${p.labels.length} labels)` : ''}`).join(' · ')}</div>}
          <div className="hint" style={{ marginTop: 8 }}>Aanpassen en verwijderen kan zodra Security & Compliance bereikbaar is (klik op Vernieuwen).</div>
        </>}
      </section>}

      <section className="lab-kaart">
        <h3>Labelplan in één keer toepassen</h3>
        <span className="schakel" role="group" aria-label="Welk labelplan" style={{ margin: '0 0 8px' }}>
          {proj && <button type="button" className={bron === 'project' ? 'on' : ''} aria-pressed={bron === 'project'} onClick={() => setBron('project')}>Labelplan van project {proj.name}</button>}
          <button type="button" className={bron === 'algemeen' ? 'on' : ''} aria-pressed={bron === 'algemeen'} onClick={() => setBron('algemeen')}>Standaard (algemeen)</button>
          <button type="button" className={bron === 'zorg' ? 'on' : ''} aria-pressed={bron === 'zorg'} onClick={() => setBron('zorg')}>Standaard (zorg, NEN 7510)</button>
          {huidig && <button type="button" className={bron === 'eigen' && eigen === huidig ? 'on' : ''} onClick={() => kiesEigen(huidig)} title="Het labelplan dat de app eerder bij deze klant heeft gezet">Zoals nu bij de klant</button>}
          {eigen && eigen !== huidig && <button type="button" className={bron === 'eigen' ? 'on' : ''} aria-pressed={bron === 'eigen'} onClick={() => setBron('eigen')}>Aangepast</button>}
        </span>
        {bewerk && <LabelBewerken pl={bewerk} setPl={setBewerk} annuleer={() => setBewerk(null)} klaar={() => { kiesEigen(bewerk); setBewerk(null); }} />}
        {bron === 'eigen' && !bewerk && <div className="hint" style={{ marginTop: 0 }}>{eigen === huidig ? 'Het labelplan dat nu bij deze klant staat. Pas het aan en zet het opnieuw in Microsoft 365.' : 'Je eigen aangepaste labelplan.'}</div>}
        {['algemeen', 'zorg'].includes(bron) && !bewerk && <div className="hint" style={{ marginTop: 0 }}>Het standaardvoorstel; met 'Aanpassen' kun je het eerst wijzigen. Beter: maak het labelplan in het project, laat de klant akkoord geven en zet het daar vandaan in Microsoft 365 (dan krijgen de medewerkers ook de instructie).</div>}
        {!plan && <Loading />}
        {plan?.error && <Msg kind="warn">{plan.error}</Msg>}
        {plan && !plan.error && <>
          <div className="lab-stappen">{plan.steps.map((s) => (
            <div key={s.key} className={`lab-stap${s.manual ? ' hand' : ''}`}>
              {s.color ? <i style={{ background: s.color }} /> : <Tag size={14} />}<span><b>{s.title}</b><small>{s.text}</small></span></div>))}</div>
          {plan.others?.length > 0 && <div className="lab-overig">
            <b>Labels die de klant al heeft en die niet in dit plan staan</b>
            <div className="hint" style={{ margin: '2px 0 6px' }}>Kies per label wat ermee gebeurt. Verwijderen haalt het label eerst uit elk labelbeleid; documenten die het al hebben, houden het tot iemand een ander label kiest.</div>
            <div className="lab-overig-alle">Alle: {OVERIG.map(([k, t]) => <button key={k} type="button" className="link" onClick={() => setOverig(Object.fromEntries(plan.others.map((x) => [x.id, k])))}>{t}</button>)}</div>
            {plan.others.map((x) => (
              <div key={x.id} className="lab-overig-rij">
                <i style={{ background: x.color || '#9aa5b1' }} /><span><b>{x.name}</b><small>{x.policies.length ? `nu in labelbeleid ${x.policies.map((p) => `'${p}'`).join(', ')}` : 'nu in geen labelbeleid'}</small></span>
                <select value={overig[x.id] || x.default} aria-label={`Wat gebeurt er met ${x.name}`} onChange={(e) => setOverig({ ...overig, [x.id]: e.target.value })}>
                  {OVERIG.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
                </select>
              </div>))}
          </div>}
          {!bewerk && <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={Wand2} disabled={bezig} onClick={toepassen}>In Microsoft 365 zetten</Btn>
            {bron !== 'project' ? <Btn icon={Pencil} disabled={bezig} onClick={aanpassen}>Aanpassen</Btn> : <span className="hint" style={{ margin: 0 }}>Aanpassen doe je in het labelplan van het project (de klant moet het goedkeuren).</span>}</div>}
        </>}
        {uit?.partial > 0 && <Msg kind="warn"><b>Deels gelukt.</b> De labels staan er, maar Microsoft nam niet alles over. Hieronder staat per label wat ontbreekt en wat je moet doen; pas het plan daarna opnieuw toe.</Msg>}
        {uit && <div className="lab-uit">{uit.results.map((u, i) => (
          <div key={i} className={u.ok && !u.partial ? 'ok' : u.manual || u.partial ? 'hand' : 'fout'}>{u.ok && !u.partial ? <CheckCircle2 size={15} /> : <CircleAlert size={15} />}<span><b>{u.title}</b> {u.text}</span></div>))}</div>}
      </section>

      {((d && !d.error && d.labels.length > 0) || uit?.ok > 0 || uit?.partial > 0) && <section className="lab-kaart">
        <h3 style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Megaphone size={17} />Uitleg aan de medewerkers</h3>
        <div className="hint" style={{ marginTop: 0 }}>Labels veranderen het werk van iedereen. Stuur de medewerkers een aankondiging met een complete handleiding (PDF): per label wanneer je het gebruikt, met voorbeelden, wat je ziet in Word en Outlook, het standaardlabel, verplicht kiezen en wat versleuteling betekent. Met de labels die hier zijn ingesteld; je kunt hem ook inplannen op de dag dat de labels live gaan.</div>
        <div className="btns" style={{ marginTop: 6 }}><Btn icon={Megaphone} onClick={async () => { const m = await import('../Aankondigen.jsx'); m.aankondigen({ product: 'u:labels', velden: {} }); }}>Aankondiging met handleiding</Btn></div>
      </section>}
    </div>);
}
