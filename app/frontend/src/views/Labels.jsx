// Compliance > Gevoeligheidslabels (lab.*, v2.145): wat er nu in Microsoft 365 staat, en het labelplan in één keer toepassen
// (labels + labelbeleid). Vanuit een project (na akkoord van de klant) komt het labelplan van dat project mee via doorgeven.labelsProject.
import { useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert, Lock, Megaphone, Pencil, Plus, RefreshCw, Tag, Trash2, Wand2 } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Loading } from '../ui.jsx';
import { doorgeven } from '../store.jsx';
import LabelBeheer from './LabelBeheer.jsx';

const EXTERN = [['toegestaan', 'Toegestaan (geen beveiliging)'], ['alleen lezen na aanmelden', 'Versleuteld: externen alleen lezen na aanmelden'], ['niet', 'Niet: alleen de eigen organisatie']];
const externKeuze = (x) => (x.internalOnly || /^niet/i.test(x.external || '') ? 'niet' : /aanmeld/i.test(x.external || '') ? 'alleen lezen na aanmelden' : 'toegestaan');
const geenGasten = (x) => x.internalOnly || x.guests === false || (x.guests == null && /^intern$/i.test((x.name || '').trim()));

// v2.161.11: labels zelf aanpassen voordat ze in Microsoft 365 gaan (standaard, of zoals het nu bij de klant staat)
function LabelBewerken({ pl, setPl, klaar, annuleer }) {
  const zetL = (i, k, v) => setPl({ ...pl, labels: pl.labels.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });
  const zetE = (i, v) => setPl({ ...pl, labels: pl.labels.map((x, j) => (j === i ? { ...x, external: v, internalOnly: v === 'niet', encrypt: v !== 'toegestaan' ? true : x.encrypt && v !== 'toegestaan' } : x)) });
  const s = pl.settings || {};
  const zetS = (k, v) => setPl({ ...pl, settings: { ...s, [k]: v } });
  const namen = pl.labels.map((x) => x.name).filter(Boolean);
  return (
    <div className="lab-bewerk">
      {pl.labels.map((x, i) => (
        <div key={i} className="lab-bewerk-rij">
          <div className="btns" style={{ alignItems: 'center', margin: 0 }}>
            <input type="color" value={x.color || '#00aeef'} onChange={(e) => zetL(i, 'color', e.target.value)} title="Kleur" style={{ width: 34, padding: 0, height: 28 }} />
            <input value={x.name} onChange={(e) => zetL(i, 'name', e.target.value)} placeholder="Naam van het label" style={{ flex: 1, minWidth: 160, fontWeight: 700 }} />
            <button type="button" className="linkknop" style={{ color: 'var(--rd)' }} onClick={() => setPl({ ...pl, labels: pl.labels.filter((_, j) => j !== i) })} title="Label weghalen uit het plan (in Microsoft 365 blijft het bestaan)"><Trash2 size={14} /></button>
          </div>
          <div className="lab-bewerk-velden">
            <div><label className="f">Wanneer gebruiken (uitleg in Word en Outlook)</label><input value={x.when || ''} onChange={(e) => zetL(i, 'when', e.target.value)} /></div>
            <div><label className="f">Markering op document en mail</label><input value={x.marking || ''} onChange={(e) => zetL(i, 'marking', e.target.value)} placeholder='Bijv. Voettekst "Intern" of Kop- en voettekst "Geheim"' /></div>
            <div><label className="f">Delen met mensen buiten de organisatie</label>
              <select value={externKeuze(x)} onChange={(e) => zetE(i, e.target.value)}>{EXTERN.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          </div>
          <div className="btns" style={{ margin: '4px 0 0', gap: 14 }}>
            <label className="check"><input type="checkbox" checked={!!x.encrypt || externKeuze(x) !== 'toegestaan'} disabled={externKeuze(x) !== 'toegestaan'} onChange={(e) => zetL(i, 'encrypt', e.target.checked)} /> Versleutelen</label>
            <label className="check"><input type="checkbox" checked={geenGasten(x)} disabled={externKeuze(x) === 'niet'} onChange={(e) => zetL(i, 'guests', !e.target.checked)} /> Teams en SharePoint-sites met dit label: geen gasten</label>
          </div>
        </div>))}
      {pl.labels.length < 8 && <Btn s icon={Plus} onClick={() => setPl({ ...pl, labels: [...pl.labels, { name: '', color: '#00aeef', when: '', examples: '', marking: '', encrypt: false, internalOnly: false, external: 'toegestaan' }] })}>Label toevoegen</Btn>}
      <div className="lab-bewerk-velden" style={{ marginTop: 10 }}>
        <div><label className="f">Standaardlabel documenten</label><select value={s.defaultDoc || ''} onChange={(e) => zetS('defaultDoc', e.target.value)}><option value="">Geen</option>{namen.map((n) => <option key={n} value={n}>{n}</option>)}</select></div>
        <div><label className="f">Standaardlabel e-mail</label><select value={s.defaultMail || ''} onChange={(e) => zetS('defaultMail', e.target.value)}><option value="">Geen</option>{namen.map((n) => <option key={n} value={n}>{n}</option>)}</select></div>
      </div>
      <div className="btns" style={{ margin: '6px 0 0', gap: 14 }}>
        <label className="check"><input type="checkbox" checked={!!s.mandatory} onChange={(e) => zetS('mandatory', e.target.checked)} /> Labelen verplicht</label>
        <label className="check"><input type="checkbox" checked={s.justify !== false} onChange={(e) => zetS('justify', e.target.checked)} /> Reden vragen bij een lager label</label>
        <label className="check"><input type="checkbox" checked={s.containers !== false} onChange={(e) => zetS('containers', e.target.checked)} /> Labels ook voor Teams en sites</label>
      </div>
      <div className="btns" style={{ marginTop: 10 }}><Btn v="p" disabled={!namen.length} onClick={klaar}>Klaar met aanpassen</Btn><Btn onClick={annuleer}>Annuleren</Btn></div>
    </div>);
}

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
  const params = () => (bron === 'project' ? { projectId: proj.projectId, projectName: proj.name } : bron === 'eigen' ? { plan: eigen } : { profile: bron });
  const lees = (vers) => { setD(null); api('lab.stand', vers === true ? { fresh: true } : {}, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); };
  const leesPlan = () => {
    setPlan(null);
    api('lab.plan', params(), { quiet: true }).then((r) => { setPlan(r); if (r.current && !huidig) setHuidig(r.current); }).catch((e) => setPlan({ error: e.message }));
  };
  const aanpassen = () => setBewerk(JSON.parse(JSON.stringify({ labels: plan.plan.labels, settings: plan.plan.settings, profile: plan.plan.profile })));
  const kiesEigen = (pl) => { setEigen(pl); setBron('eigen'); setUit(null); };
  useEffect(() => lees(), []);
  useEffect(leesPlan, [bron, eigen]); // eslint-disable-line react-hooks/exhaustive-deps
  const toepassen = async () => {
    if (!await ask(`${plan.steps.filter((s) => !s.manual).length} stappen uitvoeren in Microsoft 365 van deze klant? Labels die al bestaan worden bijgewerkt; Microsoft zet ze binnen 24 uur bij alle medewerkers klaar.`, 'Toepassen')) return;
    setBezig(true);
    const r = await act('lab.toepassen', params(), { msg: 'Gevoeligheidslabels in Microsoft 365 zetten...' });
    setBezig(false);
    if (!r) return;
    setUit(r); lees(true);
    toast(r.failed ? `${r.ok} gelukt, ${r.failed} niet gelukt: zie het overzicht.` : `Labels en labelbeleid staan in Microsoft 365${bron === 'project' ? '; de projecttaak is afgerond' : ''}.`, r.failed ? 'e' : 'g');
  };
  return (
    <div className="lab">
      <div className="lab-kop"><Tag size={20} /><div><h2>Gevoeligheidslabels</h2><span>Labels op documenten en mail (bijv. Intern, Vertrouwelijk) volgens het labelplan dat de klant heeft goedgekeurd.</span></div>
        <Btn s icon={RefreshCw} onClick={() => lees(true)}>Vernieuwen</Btn></div>

      {d && !d.error && d.editable && <LabelBeheer d={d} herlaad={() => lees(true)} />}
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
          {!bewerk && <div className="btns" style={{ marginTop: 10 }}><Btn v="p" icon={Wand2} disabled={bezig} onClick={toepassen}>In Microsoft 365 zetten</Btn>
            {bron !== 'project' ? <Btn icon={Pencil} disabled={bezig} onClick={aanpassen}>Aanpassen</Btn> : <span className="hint" style={{ margin: 0 }}>Aanpassen doe je in het labelplan van het project (de klant moet het goedkeuren).</span>}</div>}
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
