// v2.161.12: één manier om een gevoeligheidslabel en de labelinstellingen te bewerken, overal in de app gelijk (eis Justdata: altijd 1 op 1):
// Gevoeligheidslabels > label bewerken/nieuw (LabelBeheer), labelplan aanpassen voor het toepassen (Labels) en het labelplan in een project
// (ProjectKompas). Een label heeft de vorm van het labelplan: {name, color, when, examples, marking, encrypt, external, internalOnly, guests}.
import { ArrowDown, ArrowUp, Lock, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { Chip } from '../ui.jsx';

export const KLEUREN = ['#1b8a55', '#00aeef', '#1b7ea9', '#003f6b', '#c87800', '#be2828', '#7a3db8', '#6b7280'];
const MARKERING = [['geen', 'Geen'], ['voet', 'Voettekst'], ['kop', 'Koptekst'], ['beide', 'Kop- en voettekst']];
const DELEN = [
  ['toegestaan', 'Iedereen', 'Geen beveiliging: wie het bestand heeft, kan het openen.'],
  ['alleen lezen na aanmelden', 'Externen alleen lezen', "Versleuteld. Collega's openen en bewerken; mensen buiten de organisatie kunnen alleen lezen, na aanmelden."],
  ['niet', 'Alleen eigen organisatie', "Versleuteld. Alleen collega's kunnen het openen; buiten de organisatie lukt dat niet."]];
const NAAM_M = { voet: 'Voettekst', kop: 'Koptekst', beide: 'Kop- en voettekst' };

export const markeringTekst = (k, t) => (k === 'geen' || !String(t || '').trim() ? '' : `${NAAM_M[k]} "${String(t).trim()}"`);

// 'Kop- en voettekst "Geheim"' -> ['beide', 'Geheim'] (ook vrije tekst zoals 'voettekst Vertrouwelijk')
export function leesMarkering(m) {
  const t = String(m || '').trim();
  if (!t) return ['geen', ''];
  const l = t.toLowerCase();
  const k = l.includes('kop') && l.includes('voet') ? 'beide' : l.includes('kop') ? 'kop' : 'voet';
  const q = t.match(/"([^"]*)"/);
  return [k, q ? q[1] : t.replace(/^(kop-?\s*en\s*voettekst|voettekst|koptekst)\s*:?\s*/i, '').trim()];
}
export const externKeuze = (x) => (x.internalOnly || /^niet/i.test(x.external || '') ? 'niet' : /aanmeld/i.test(x.external || '') ? 'alleen lezen na aanmelden' : 'toegestaan');
export const geenGasten = (x) => x.internalOnly || x.guests === false || (x.guests == null && /^intern$/i.test((x.name || '').trim()));
const markeringVan = (x) => (x._mk ? [x._mk, x._mt || ''] : leesMarkering(x.marking));

// Korte omschrijving van wat een label doet (chips), vanuit een label in planvorm
export function wat(x, sites = true) {
  const [mk, mt] = markeringVan(x);
  const ext = externKeuze(x);
  const uit = [];
  if (mk !== 'geen' && mt) uit.push([`${NAAM_M[mk]} "${mt}"`, '']);
  if (ext === 'niet') uit.push(['Alleen eigen organisatie', 'r']);
  else if (ext === 'alleen lezen na aanmelden') uit.push(['Versleuteld, externen alleen lezen', 'o']);
  else if (x.encrypt) uit.push(['Versleuteld', 'o']);
  if (sites && geenGasten(x)) uit.push(['Teams en sites: geen gasten', 'pu']);
  if (!uit.length) uit.push(['Alleen het label, geen beveiliging', 'mu']);
  return uit;
}

// Hoe het eruitziet in Word: kop- en voettekst en het label in de balk
export function Voorbeeld({ x }) {
  const [mk, mt] = markeringVan(x);
  const tekst = mt.trim() || x.name || 'Label';
  const versl = externKeuze(x) !== 'toegestaan' || !!x.encrypt;
  return (
    <div className="lab-vb" aria-label="Voorbeeld van een document met dit label">
      <div className="lab-vb-balk"><span>Gevoeligheid:</span><b style={{ background: x.color || '#00aeef' }}>{versl && <Lock size={11} />}{x.name || 'Naam van het label'}</b></div>
      <div className="lab-vb-blad">
        <div className={`lab-vb-kop${mk === 'kop' || mk === 'beide' ? ' aan' : ''}`}>{(mk === 'kop' || mk === 'beide') && tekst}</div>
        <div className="lab-vb-tekst"><i style={{ width: '70%' }} /><i /><i style={{ width: '90%' }} /><i style={{ width: '55%' }} /><i /><i style={{ width: '80%' }} /></div>
        <div className={`lab-vb-voet${mk === 'voet' || mk === 'beide' ? ' aan' : ''}`}>{(mk === 'voet' || mk === 'beide') && tekst}</div>
      </div>
      {x.when && <div className="lab-vb-tip"><b>Uitleg bij aanwijzen:</b> {x.when}</div>}
    </div>);
}

// Velden van één label. zet(patch) werkt het label bij. sites/zetSites: per label (beheer); zonder zetSites volgt het de planinstelling.
export function LabelVelden({ x, zet, sites = true, zetSites, autoFocus }) {
  const [mk, mt] = markeringVan(x);
  const ext = externKeuze(x);
  const zetM = (k, t) => zet({ _mk: k, _mt: t, marking: markeringTekst(k, t) });
  const zetExt = (k) => zet({ external: k, internalOnly: k === 'niet', encrypt: k !== 'toegestaan' ? true : false });
  return (
    <div className="lab-venster">
      <div className="lab-velden">
        <label className="f">Naam (zo zien medewerkers het in Word, Excel, PowerPoint en Outlook)</label>
        <input value={x.name || ''} onChange={(e) => zet({ name: e.target.value })} maxLength={60} autoFocus={autoFocus} placeholder="Bijv. Intern" />
        <label className="f">Kleur</label>
        <div className="lab-kleuren">
          {KLEUREN.map((k) => <button key={k} type="button" className={(x.color || '').toLowerCase() === k ? 'on' : ''} style={{ background: k }} onClick={() => zet({ color: k })} aria-label={`Kleur ${k}`} />)}
          <input type="color" value={x.color || '#00aeef'} onChange={(e) => zet({ color: e.target.value })} title="Eigen kleur" />
        </div>
        <label className="f">Wanneer gebruik je dit label (uitleg bij aanwijzen)</label>
        <textarea rows={2} value={x.when || ''} onChange={(e) => zet({ when: e.target.value })} maxLength={400} placeholder="Bijv. Voor alles wat binnen de organisatie blijft." />
        <label className="f">Voorbeelden (voor de uitleg aan de medewerkers)</label>
        <input value={x.examples || ''} onChange={(e) => zet({ examples: e.target.value })} maxLength={400} placeholder="Bijv. werkroosters, notulen, interne nieuwsbrief" />
        <label className="f">Markering op het document en in de mail</label>
        <span className="schakel" role="group" aria-label="Markering">
          {MARKERING.map(([k, l]) => <button key={k} type="button" className={mk === k ? 'on' : ''} aria-pressed={mk === k} onClick={() => zetM(k, mt)}>{l}</button>)}
        </span>
        {mk !== 'geen' && <input value={mt} onChange={(e) => zetM(mk, e.target.value)} maxLength={100} placeholder={`Tekst, bijv. ${x.name || 'Intern'}`} style={{ marginTop: 6 }} />}
        <label className="f">Delen met mensen buiten de organisatie</label>
        <div className="lab-keuzes">
          {DELEN.map(([k, l, u]) => (
            <button key={k} type="button" className={ext === k ? 'on' : ''} aria-pressed={ext === k} onClick={() => zetExt(k)}>
              {k === 'toegestaan' ? <ShieldCheck size={16} /> : <Lock size={16} />}<span><b>{l}</b><small>{u}</small></span></button>))}
        </div>
        {ext === 'toegestaan' && <label className="check" style={{ marginTop: 6 }}><input type="checkbox" checked={!!x.encrypt} onChange={(e) => zet({ encrypt: e.target.checked })} /> Toch versleutelen (iedereen met een account mag openen en bewerken)</label>}
        {zetSites && <label className="check" style={{ marginTop: 10 }}><input type="checkbox" checked={sites} onChange={(e) => zetSites(e.target.checked)} /> Ook te gebruiken op Teams, groepen en SharePoint-sites</label>}
        {sites ? <label className="check" style={{ marginLeft: zetSites ? 22 : 0, marginTop: zetSites ? 0 : 10 }}><input type="checkbox" checked={geenGasten(x)} disabled={ext === 'niet'} onChange={(e) => zet({ guests: !e.target.checked })} /> Teams en sites met dit label: geen gasten van buiten</label>
          : !zetSites && <div className="hint">Teams en sites: staat uit bij de instellingen hieronder.</div>}
      </div>
      <div className="lab-voorb">
        <label className="f">Voorbeeld</label>
        <Voorbeeld x={x} />
        <div className="lab-lijst" style={{ marginTop: 8 }}>{wat(x, sites).map(([t, k]) => <Chip key={t} k={k}>{t}</Chip>)}</div>
      </div>
    </div>);
}

export const leegLabel = () => ({ name: '', color: '#00aeef', when: '', examples: '', marking: '', encrypt: false, internalOnly: false, external: 'toegestaan', guests: true });

// Alle labels van een labelplan, in volgorde (bovenaan het minst gevoelig)
export function LabelKaarten({ labels, setLabels, sites = true }) {
  const zet = (i, patch) => setLabels(labels.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const schuif = (i, d) => { const l = [...labels]; [l[i], l[i + d]] = [l[i + d], l[i]]; setLabels(l); };
  return (
    <div className="lab-kaarten">
      {labels.map((x, i) => (
        <div key={i} className="lab-kaart-label" style={{ borderLeftColor: x.color || '#00aeef' }}>
          <div className="lab-kaart-label-kop">
            <b>{i + 1}. {x.name || 'Nieuw label'}</b>
            <span className="btns" style={{ margin: 0 }}>
              <button type="button" className="ikoon" disabled={i === 0} onClick={() => schuif(i, -1)} title="Omhoog (minder gevoelig)" aria-label="Omhoog"><ArrowUp size={14} /></button>
              <button type="button" className="ikoon" disabled={i === labels.length - 1} onClick={() => schuif(i, 1)} title="Omlaag (gevoeliger)" aria-label="Omlaag"><ArrowDown size={14} /></button>
              <button type="button" className="ikoon" style={{ color: 'var(--rd)' }} onClick={() => setLabels(labels.filter((_, j) => j !== i))} title="Label uit het plan halen" aria-label="Label uit het plan halen"><Trash2 size={14} /></button>
            </span>
          </div>
          <LabelVelden x={x} zet={(p) => zet(i, p)} sites={sites} />
        </div>))}
      {labels.length < 8 && <button type="button" className="lab-kaart-label nieuw" onClick={() => setLabels([...labels, leegLabel()])}><Plus size={16} /> Label toevoegen</button>}
      <div className="hint" style={{ margin: 0 }}>Volgorde: bovenaan het minst gevoelig, onderaan het meest. Microsoft gebruikt dit om te bepalen wat een 'lager' label is. Microsoft raadt hooguit 5 labels aan.</div>
    </div>);
}

// Instellingen van het labelbeleid in een labelplan
export function PlanInstellingen({ s, zetS, namen }) {
  return (
    <div className="kp-inst">
      <label>Standaardlabel documenten<select value={s.defaultDoc || ''} onChange={(e) => zetS('defaultDoc', e.target.value)}><option value="">Geen</option>{namen.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
      <label>Standaardlabel e-mail<select value={s.defaultMail || ''} onChange={(e) => zetS('defaultMail', e.target.value)}><option value="">Geen</option>{namen.map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
      <label className="check"><input type="checkbox" checked={!!s.mandatory} onChange={(e) => zetS('mandatory', e.target.checked)} /> Labelen verplicht</label>
      <label className="check"><input type="checkbox" checked={s.justify !== false} onChange={(e) => zetS('justify', e.target.checked)} /> Reden vragen bij een lager label</label>
      <label className="check"><input type="checkbox" checked={s.containers !== false} onChange={(e) => zetS('containers', e.target.checked)} /> Labels ook voor Teams en sites</label>
      <label className="check"><input type="checkbox" checked={!!s.auto} onChange={(e) => zetS('auto', e.target.checked)} /> Automatisch labelen (vraagt E5 of Purview; stel je in Purview in)</label>
    </div>);
}

// Labels uit het plan zonder hulpvelden (voor opslaan)
export const schoon = (labels) => labels.map(({ _mk, _mt, ...x }) => x); // eslint-disable-line no-unused-vars
