// Compliance > Gevoeligheidslabels (lab.*, v2.145): wat er nu in Microsoft 365 staat, en het labelplan in één keer toepassen
// (labels + labelbeleid). Vanuit een project (na akkoord van de klant) komt het labelplan van dat project mee via doorgeven.labelsProject.
import { useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert, Lock, Megaphone, RefreshCw, Tag, Wand2 } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Loading } from '../ui.jsx';
import { doorgeven } from '../store.jsx';

export default function Labels() {
  const [d, setD] = useState(null);
  const [proj] = useState(() => { const p = doorgeven.labelsProject; doorgeven.labelsProject = null; return p || null; });
  const [bron, setBron] = useState(proj ? 'project' : 'algemeen');
  const [plan, setPlan] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const lees = (vers) => { setD(null); api('lab.stand', vers === true ? { fresh: true } : {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); };
  const leesPlan = () => {
    setPlan(null);
    api('lab.plan', bron === 'project' ? { projectId: proj.projectId, projectName: proj.name } : { profile: bron }, { quiet: true }).then(setPlan).catch((e) => setPlan({ error: e.message }));
  };
  useEffect(() => lees(), []);
  useEffect(leesPlan, [bron]); // eslint-disable-line react-hooks/exhaustive-deps
  const toepassen = async () => {
    if (!await ask(`${plan.steps.filter((s) => !s.manual).length} stappen uitvoeren in Microsoft 365 van deze klant? Labels die al bestaan worden bijgewerkt; Microsoft zet ze binnen 24 uur bij alle medewerkers klaar.`, 'Toepassen')) return;
    setBezig(true);
    const r = await act('lab.toepassen', bron === 'project' ? { projectId: proj.projectId, projectName: proj.name } : { profile: bron }, { msg: 'Gevoeligheidslabels in Microsoft 365 zetten...' });
    setBezig(false);
    if (!r) return;
    setUit(r); lees(true);
    toast(r.failed ? `${r.ok} gelukt, ${r.failed} niet gelukt: zie het overzicht.` : `Labels en labelbeleid staan in Microsoft 365${bron === 'project' ? '; de projecttaak is afgerond' : ''}.`, r.failed ? 'e' : 'g');
  };
  return (
    <div className="lab">
      <div className="lab-kop"><Tag size={20} /><div><h2>Gevoeligheidslabels</h2><span>Labels op documenten en mail (bijv. Intern, Vertrouwelijk) volgens het labelplan dat de klant heeft goedgekeurd.</span></div>
        <Btn s icon={RefreshCw} onClick={() => lees(true)}>Vernieuwen</Btn></div>

      <section className="lab-kaart">
        <h3>Nu in Microsoft 365</h3>
        {!d && <Loading />}
        {d?.error && <Msg kind="warn">{d.error}</Msg>}
        {d && !d.error && <>
          {d.reason && <Msg kind="warn">{d.reason}</Msg>}
          {!d.labels.length ? <div className="hint">Er staan nog geen gevoeligheidslabels in deze tenant.</div>
            : <div className="lab-lijst">{d.labels.map((x) => <span key={x.id || x.name} className={`lab-label${x.disabled ? ' uit' : ''}`} title={x.tooltip}>
              <i style={{ background: x.color || '#9aa5b1' }} />{x.name}{x.encrypt && <Lock size={12} />}</span>)}</div>}
          {d.policies.length > 0 && <div className="hint" style={{ marginTop: 8 }}>Labelbeleid: {d.policies.map((p) => `${p.name}${p.labels.length ? ` (${p.labels.length} labels)` : ''}`).join(' · ')}</div>}
        </>}
      </section>

      <section className="lab-kaart">
        <h3>Labelplan toepassen</h3>
        <span className="schakel" role="group" aria-label="Welk labelplan" style={{ margin: '0 0 8px' }}>
          {proj && <button type="button" className={bron === 'project' ? 'on' : ''} aria-pressed={bron === 'project'} onClick={() => setBron('project')}>Labelplan van project {proj.name}</button>}
          <button type="button" className={bron === 'algemeen' ? 'on' : ''} aria-pressed={bron === 'algemeen'} onClick={() => setBron('algemeen')}>Standaard (algemeen)</button>
          <button type="button" className={bron === 'zorg' ? 'on' : ''} aria-pressed={bron === 'zorg'} onClick={() => setBron('zorg')}>Standaard (zorg, NEN 7510)</button>
        </span>
        {bron !== 'project' && <div className="hint" style={{ marginTop: 0 }}>Het standaardvoorstel zonder aanpassingen. Beter: maak het labelplan in het project, laat de klant akkoord geven en zet het daar vandaan in Microsoft 365 (dan krijgen de medewerkers ook de instructie).</div>}
        {!plan && <Loading />}
        {plan?.error && <Msg kind="warn">{plan.error}</Msg>}
        {plan && !plan.error && <>
          <div className="lab-stappen">{plan.steps.map((s) => (
            <div key={s.key} className={`lab-stap${s.manual ? ' hand' : ''}`}>
              {s.color ? <i style={{ background: s.color }} /> : <Tag size={14} />}<span><b>{s.title}</b><small>{s.text}</small></span></div>))}</div>
          <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={Wand2} disabled={bezig} onClick={toepassen}>In Microsoft 365 zetten</Btn></div>
        </>}
        {uit && <div className="lab-uit">{uit.results.map((u, i) => (
          <div key={i} className={u.ok && !u.partial ? 'ok' : u.manual || u.partial ? 'hand' : 'fout'}>{u.ok && !u.partial ? <CheckCircle2 size={15} /> : <CircleAlert size={15} />}<span><b>{u.title}</b> {u.text}</span></div>))}</div>}
      </section>

      {((d && !d.error && d.labels.length > 0) || uit?.ok > 0) && <section className="lab-kaart">
        <h3 style={{ display: 'flex', gap: 6, alignItems: 'center' }}><Megaphone size={17} />Uitleg aan de medewerkers</h3>
        <div className="hint" style={{ marginTop: 0 }}>Labels veranderen het werk van iedereen. Stuur de medewerkers een aankondiging met een complete handleiding (PDF): per label wanneer je het gebruikt, met voorbeelden, wat je ziet in Word en Outlook, het standaardlabel, verplicht kiezen en wat versleuteling betekent. Met de labels die hier zijn ingesteld; je kunt hem ook inplannen op de dag dat de labels live gaan.</div>
        <div className="btns" style={{ marginTop: 6 }}><Btn icon={Megaphone} onClick={async () => { const m = await import('../Aankondigen.jsx'); m.aankondigen({ product: 'u:labels', velden: uit?.plan ? { labelplan: uit.plan } : {} }); }}>Aankondiging met handleiding</Btn></div>
      </section>}
    </div>);
}
