// Compliance > Gevoeligheidslabels (v2.161.11): labels en labelbeleid zelf beheren in Microsoft 365 van de klant.
// Labels aanmaken, wijzigen (naam, kleur, uitleg, markering, delen buiten de organisatie, Teams en sites), volgorde en verwijderen;
// labelbeleid aanmaken, wijzigen (welke labels, standaardlabels, verplicht, reden bij verlagen) en verwijderen. Backend: lab.label.* / lab.beleid.*
import { useState } from 'react';
import { ArrowDown, ArrowUp, CircleAlert, Lock, Pencil, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { act } from '../api.js';
import { Msg, askType, openModal, toast } from '../overlays.jsx';
import { Btn, Chip } from '../ui.jsx';

const KLEUREN = ['#1b8a55', '#00aeef', '#1b7ea9', '#003f6b', '#c87800', '#be2828', '#7a3db8', '#6b7280'];
const MARKERING = [['geen', 'Geen'], ['voet', 'Voettekst'], ['kop', 'Koptekst'], ['beide', 'Kop- en voettekst']];
const DELEN = [
  ['toegestaan', 'Iedereen', 'Geen beveiliging: wie het bestand heeft, kan het openen.'],
  ['alleen lezen na aanmelden', 'Externen alleen lezen', "Versleuteld. Collega's openen en bewerken; mensen buiten de organisatie kunnen alleen lezen, na aanmelden."],
  ['niet', 'Alleen eigen organisatie', "Versleuteld. Alleen collega's kunnen het openen; buiten de organisatie lukt dat niet."]];
const NAAM_M = { voet: 'Voettekst', kop: 'Koptekst', beide: 'Kop- en voettekst' };

export const markeringTekst = (k, t) => (k === 'geen' || !String(t || '').trim() ? '' : `${NAAM_M[k]} "${String(t).trim()}"`);

// Korte omschrijving van wat een label doet (chips in de lijst)
export function wat(e) {
  if (!e) return [];
  const uit = [];
  if (e.markingKind !== 'geen' && e.markingText) uit.push([`${NAAM_M[e.markingKind]} "${e.markingText}"`, '']);
  if (e.external === 'niet') uit.push(['Alleen eigen organisatie', 'r']);
  else if (e.external === 'alleen lezen na aanmelden') uit.push(['Versleuteld, externen alleen lezen', 'o']);
  else if (e.encrypt) uit.push(['Versleuteld', 'o']);
  if (e.containers && (e.guests === false || e.external === 'niet')) uit.push(['Teams en sites: geen gasten', 'pu']);
  if (!uit.length) uit.push(['Alleen het label, geen beveiliging', 'mu']);
  return uit;
}

// Hoe het eruitziet in Word: kop- en voettekst en het label in de balk
function Voorbeeld({ naam, kleur, mk, mt, versl, uitleg }) {
  const tekst = mt.trim() || naam || 'Label';
  return (
    <div className="lab-vb" aria-label="Voorbeeld van een document met dit label">
      <div className="lab-vb-balk"><span>Gevoeligheid:</span><b style={{ background: kleur }}>{versl && <Lock size={11} />}{naam || 'Naam van het label'}</b></div>
      <div className="lab-vb-blad">
        <div className={`lab-vb-kop${mk === 'kop' || mk === 'beide' ? ' aan' : ''}`}>{(mk === 'kop' || mk === 'beide') && tekst}</div>
        <div className="lab-vb-tekst"><i style={{ width: '70%' }} /><i /><i style={{ width: '90%' }} /><i style={{ width: '55%' }} /><i /><i style={{ width: '80%' }} /></div>
        <div className={`lab-vb-voet${mk === 'voet' || mk === 'beide' ? ' aan' : ''}`}>{(mk === 'voet' || mk === 'beide') && tekst}</div>
      </div>
      {uitleg && <div className="lab-vb-tip"><b>Uitleg bij aanwijzen:</b> {uitleg}</div>}
    </div>);
}

function LabelVenster({ x, d, close }) {
  const e = x?.edit || {};
  const [naam, setNaam] = useState(x?.name || '');
  const [kleur, setKleur] = useState(e.color || x?.color || '#00aeef');
  const [uitleg, setUitleg] = useState(e.when || x?.tooltip || '');
  const [mk, setMk] = useState(e.markingKind || 'geen');
  const [mt, setMt] = useState(e.markingText || '');
  const [ext, setExt] = useState(e.external || 'toegestaan');
  const [versl, setVersl] = useState(!!e.encrypt);
  const [sites, setSites] = useState(x ? e.containers !== false : true);
  const [geenGasten, setGeenGasten] = useState(e.guests === false);
  const [beleid, setBeleid] = useState(x ? '' : (d.policies[0]?.name || ''));
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const echtVersl = ext !== 'toegestaan' || versl;
  const opslaan = async () => {
    setBezig(true);
    const r = await act('lab.label.opslaan', {
      id: x?.id || '', containers: sites, policy: beleid,
      label: { name: naam.trim(), color: kleur, when: uitleg.trim(), marking: markeringTekst(mk, mt), encrypt: echtVersl, external: ext, internalOnly: ext === 'niet', guests: ext !== 'niet' && !geenGasten },
    }, { msg: x ? 'Label bijwerken in Microsoft 365...' : 'Label aanmaken in Microsoft 365...' });
    setBezig(false);
    if (!r) return;
    if (r.partial || !r.ok) { setUit(r); return; }
    toast(`${r.title}: ${r.text}`, 'g');
    close(true);
  };
  return (
    <>
      <h3>{x ? `Label '${x.name}' bewerken` : 'Nieuw gevoeligheidslabel'}</h3>
      <div className="lab-venster">
        <div className="lab-velden">
          <label className="f">Naam (zo zien medewerkers het in Word, Excel, PowerPoint en Outlook)</label>
          <input value={naam} onChange={(ev) => setNaam(ev.target.value)} maxLength={60} autoFocus placeholder="Bijv. Intern" />
          <label className="f">Kleur</label>
          <div className="lab-kleuren">
            {KLEUREN.map((k) => <button key={k} type="button" className={kleur.toLowerCase() === k ? 'on' : ''} style={{ background: k }} onClick={() => setKleur(k)} aria-label={`Kleur ${k}`} />)}
            <input type="color" value={kleur} onChange={(ev) => setKleur(ev.target.value)} title="Eigen kleur" />
          </div>
          <label className="f">Wanneer gebruik je dit label (uitleg bij aanwijzen)</label>
          <textarea rows={2} value={uitleg} onChange={(ev) => setUitleg(ev.target.value)} maxLength={1000} placeholder="Bijv. Voor alles wat binnen de organisatie blijft." />
          <label className="f">Markering op het document en in de mail</label>
          <span className="schakel" role="group" aria-label="Markering">
            {MARKERING.map(([k, l]) => <button key={k} type="button" className={mk === k ? 'on' : ''} aria-pressed={mk === k} onClick={() => setMk(k)}>{l}</button>)}
          </span>
          {mk !== 'geen' && <input value={mt} onChange={(ev) => setMt(ev.target.value)} maxLength={100} placeholder={`Tekst, bijv. ${naam || 'Intern'}`} style={{ marginTop: 6 }} />}
          <label className="f">Delen met mensen buiten de organisatie</label>
          <div className="lab-keuzes">
            {DELEN.map(([k, l, u]) => (
              <button key={k} type="button" className={ext === k ? 'on' : ''} aria-pressed={ext === k} onClick={() => setExt(k)}>
                {k === 'toegestaan' ? <ShieldCheck size={16} /> : <Lock size={16} />}<span><b>{l}</b><small>{u}</small></span></button>))}
          </div>
          {ext === 'toegestaan' && <label className="check" style={{ marginTop: 6 }}><input type="checkbox" checked={versl} onChange={(ev) => setVersl(ev.target.checked)} /> Toch versleutelen (iedereen met een account mag openen en bewerken)</label>}
          <label className="check" style={{ marginTop: 10 }}><input type="checkbox" checked={sites} onChange={(ev) => setSites(ev.target.checked)} /> Ook te gebruiken op Teams, groepen en SharePoint-sites</label>
          {sites && <label className="check" style={{ marginLeft: 22 }}><input type="checkbox" checked={ext === 'niet' || geenGasten} disabled={ext === 'niet'} onChange={(ev) => setGeenGasten(ev.target.checked)} /> Teams en sites met dit label: geen gasten van buiten</label>}
          {!x && d.policies.length > 0 && <>
            <label className="f">Meteen beschikbaar maken voor de medewerkers</label>
            <select value={beleid} onChange={(ev) => setBeleid(ev.target.value)}>
              <option value="">Nee, nog in geen labelbeleid zetten</option>
              {d.policies.map((p) => <option key={p.name} value={p.name}>In labelbeleid '{p.name}'</option>)}
            </select></>}
          {!x && !d.policies.length && <div className="hint">Er is nog geen labelbeleid: maak er hierna een, anders zien de medewerkers dit label niet.</div>}
        </div>
        <div className="lab-voorb">
          <label className="f">Voorbeeld</label>
          <Voorbeeld naam={naam} kleur={kleur} mk={mk} mt={mt} versl={echtVersl} uitleg={uitleg} />
          <div className="lab-lijst" style={{ marginTop: 8 }}>{wat({ markingKind: mk, markingText: mt.trim(), external: ext, encrypt: echtVersl, containers: sites, guests: ext !== 'niet' && !geenGasten })
            .map(([t, k]) => <Chip key={t} k={k}>{t}</Chip>)}</div>
        </div>
      </div>
      {uit && <Msg kind="warn"><b>Opgeslagen, maar niet alles is overgenomen.</b> {uit.text}</Msg>}
      <div className="foot">
        <button className="btn" onClick={() => close(uit ? true : undefined)}>{uit ? 'Sluiten' : 'Annuleren'}</button>
        {!uit && <button className="btn p" disabled={bezig || !naam.trim() || (mk !== 'geen' && !mt.trim())} onClick={opslaan}>{x ? 'Opslaan in Microsoft 365' : 'Aanmaken in Microsoft 365'}</button>}
      </div>
    </>);
}

function BeleidVenster({ p, d, close }) {
  const [naam, setNaam] = useState(p?.name || 'Justdata - Gevoeligheidslabels');
  const [ids, setIds] = useState(p ? p.labelIds : d.labels.map((x) => x.id));
  const [doc, setDoc] = useState(p?.defaultDoc || '');
  const [mail, setMail] = useState(p?.defaultMail || '');
  const [verplicht, setVerplicht] = useState(!!p?.mandatory);
  const [reden, setReden] = useState(p ? !!p.justify : true);
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const gekozen = d.labels.filter((x) => ids.includes(x.id));
  const zet = (id, aan) => setIds(aan ? [...ids, id] : ids.filter((y) => y !== id));
  const opslaan = async () => {
    setBezig(true);
    const r = await act('lab.beleid.opslaan', { name: naam.trim(), isNew: !p, labels: ids, defaultDoc: ids.includes(doc) ? doc : '', defaultMail: ids.includes(mail) ? mail : '', mandatory: verplicht, justify: reden },
      { msg: 'Labelbeleid opslaan in Microsoft 365...' });
    setBezig(false);
    if (!r) return;
    if (r.partial) { setUit(r); return; }
    toast(`${r.title}: ${r.text}`, 'g');
    close(true);
  };
  return (
    <>
      <h3>{p ? `Labelbeleid '${p.name}' bewerken` : 'Nieuw labelbeleid'}</h3>
      <div className="hint" style={{ marginTop: 0 }}>Het labelbeleid bepaalt welke labels de medewerkers zien en hoe Word en Outlook zich gedragen. Het geldt voor alle medewerkers.</div>
      <label className="f">Naam</label>
      <input value={naam} onChange={(ev) => setNaam(ev.target.value)} disabled={!!p} maxLength={64} title={p ? 'Microsoft kan een labelbeleid niet hernoemen' : ''} />
      <label className="f">Labels in dit beleid</label>
      <div className="lab-kies">{d.labels.map((x) => (
        <label key={x.id} className="check"><input type="checkbox" checked={ids.includes(x.id)} onChange={(ev) => zet(x.id, ev.target.checked)} />
          <i style={{ background: x.color || '#9aa5b1' }} />{x.name}{x.encrypt && <Lock size={12} />}</label>))}</div>
      <div className="lab-twee">
        <div><label className="f">Standaardlabel voor nieuwe documenten</label>
          <select value={ids.includes(doc) ? doc : ''} onChange={(ev) => setDoc(ev.target.value)}><option value="">Geen</option>{gekozen.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
        <div><label className="f">Standaardlabel voor nieuwe e-mail</label>
          <select value={ids.includes(mail) ? mail : ''} onChange={(ev) => setMail(ev.target.value)}><option value="">Geen</option>{gekozen.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
      </div>
      <label className="check" style={{ marginTop: 10 }}><input type="checkbox" checked={verplicht} onChange={(ev) => setVerplicht(ev.target.checked)} /> Labelen verplicht (opslaan of versturen kan pas met een label)</label>
      <label className="check"><input type="checkbox" checked={reden} onChange={(ev) => setReden(ev.target.checked)} /> Reden vragen als iemand een lager label kiest</label>
      {uit && <Msg kind="warn"><b>Opgeslagen, maar niet alles is overgenomen.</b> {uit.text}</Msg>}
      <div className="foot">
        <button className="btn" onClick={() => close(uit ? true : undefined)}>{uit ? 'Sluiten' : 'Annuleren'}</button>
        {!uit && <button className="btn p" disabled={bezig || !naam.trim() || !ids.length} onClick={opslaan}>{p ? 'Opslaan in Microsoft 365' : 'Aanmaken in Microsoft 365'}</button>}
      </div>
    </>);
}

export default function LabelBeheer({ d, herlaad }) {
  const [bezig, setBezig] = useState(false);
  const labelOpen = async (x) => { if (await openModal((close) => <LabelVenster x={x} d={d} close={close} />, { wide: true })) herlaad(); };
  const beleidOpen = async (p) => { if (await openModal((close) => <BeleidVenster p={p} d={d} close={close} />, { wide: true })) herlaad(); };
  const naam = (id) => d.labels.find((x) => x.id === id)?.name || '';
  const inBeleid = (x) => d.policies.filter((p) => p.labelIds?.includes(x.id)).map((p) => p.name);
  const verschuif = async (i, r) => {
    const ids = d.labels.map((x) => x.id);
    [ids[i], ids[i + r]] = [ids[i + r], ids[i]];
    setBezig(true);
    const ok = await act('lab.label.volgorde', { ids }, { msg: 'Volgorde opslaan...' });
    setBezig(false);
    if (ok) herlaad();
  };
  const labelWeg = async (x) => {
    const bel = inBeleid(x);
    if (!await askType(`Label '${x.name}' verwijderen uit Microsoft 365 van deze klant?${bel.length ? ` Het wordt eerst uit ${bel.length === 1 ? `labelbeleid '${bel[0]}'` : `${bel.length} labelbeleidsregels`} gehaald.` : ''} Documenten en mail die dit label al hebben, houden het label en de versleuteling; medewerkers kunnen het niet meer kiezen.`, 'VERWIJDER', 'Label verwijderen')) return;
    const r = await act('lab.label.weg', { id: x.id, name: x.name }, { msg: 'Label verwijderen...' });
    if (r) { toast(`Label '${x.name}': ${r.text}`, 'g'); herlaad(); }
  };
  const beleidWeg = async (p) => {
    if (!await askType(`Labelbeleid '${p.name}' verwijderen? De labels zelf blijven bestaan, maar medewerkers zien ze niet meer (tenzij ze in ander labelbeleid staan).`, 'VERWIJDER', 'Labelbeleid verwijderen')) return;
    const r = await act('lab.beleid.weg', { name: p.name }, { msg: 'Labelbeleid verwijderen...' });
    if (r) { toast(r.text, 'g'); herlaad(); }
  };
  return (
    <>
      <section className="lab-kaart">
        <div className="lab-kaartkop"><h3>Labels in Microsoft 365</h3><Btn s v="p" icon={Plus} onClick={() => labelOpen(null)}>Nieuw label</Btn></div>
        {!d.labels.length ? <div className="hint">Er staan nog geen gevoeligheidslabels in deze tenant. Maak er een, of zet hieronder in één keer een labelplan in Microsoft 365.</div>
          : <div className="lab-rijen">
            {d.labels.map((x, i) => {
              const bel = inBeleid(x);
              return (
                <div key={x.id || x.name} className={`lab-rij${x.disabled ? ' uit' : ''}`} style={{ borderLeftColor: x.color || '#9aa5b1' }}>
                  <div className="lab-rij-tekst">
                    <b>{x.name}{x.encrypt && <Lock size={13} />}{x.disabled && <Chip k="mu">uitgeschakeld</Chip>}</b>
                    {x.tooltip && <small>{x.tooltip}</small>}
                    <div className="lab-lijst">{wat(x.edit).map(([t, k]) => <Chip key={t} k={k}>{t}</Chip>)}
                      {bel.length ? <Chip k="g" title={bel.join(', ')}>In labelbeleid{bel.length > 1 ? ` (${bel.length})` : ''}</Chip>
                        : <Chip k="r" title="Medewerkers zien dit label pas als het in een labelbeleid staat">In geen labelbeleid</Chip>}</div>
                  </div>
                  <div className="lab-rij-knoppen">
                    <button type="button" className="ikoon" disabled={bezig || i === 0} onClick={() => verschuif(i, -1)} title="Hoger in de lijst (minder gevoelig)" aria-label="Omhoog"><ArrowUp size={15} /></button>
                    <button type="button" className="ikoon" disabled={bezig || i === d.labels.length - 1} onClick={() => verschuif(i, 1)} title="Lager in de lijst (gevoeliger)" aria-label="Omlaag"><ArrowDown size={15} /></button>
                    <Btn s icon={Pencil} onClick={() => labelOpen(x)}>Bewerken</Btn>
                    <Btn s icon={Trash2} onClick={() => labelWeg(x)}>Verwijderen</Btn>
                  </div>
                </div>);
            })}
            <div className="hint" style={{ margin: 0 }}>Volgorde: bovenaan het minst gevoelig, onderaan het meest. Microsoft gebruikt dit om te bepalen wat een 'lager' label is.</div>
          </div>}
      </section>

      <section className="lab-kaart">
        <div className="lab-kaartkop"><h3>Labelbeleid</h3><Btn s v="p" icon={Plus} disabled={!d.labels.length} onClick={() => beleidOpen(null)}>Nieuw labelbeleid</Btn></div>
        {!d.policies.length ? <div className="hint"><CircleAlert size={13} /> Er is nog geen labelbeleid: medewerkers zien de labels pas als ze in een labelbeleid staan.</div>
          : <div className="lab-rijen">{d.policies.map((p) => (
            <div key={p.name} className="lab-rij" style={{ borderLeftColor: '#1b7ea9' }}>
              <div className="lab-rij-tekst">
                <b>{p.name}</b>
                <div className="lab-lijst">{p.labels.length ? p.labels.map((n) => { const x = d.labels.find((y) => y.name === n); return <span key={n} className="lab-label"><i style={{ background: x?.color || '#9aa5b1' }} />{n}</span>; })
                  : <Chip k="r">Geen labels</Chip>}</div>
                <small>Standaard documenten: {naam(p.defaultDoc) || 'geen'} · Standaard e-mail: {naam(p.defaultMail) || 'geen'} · Labelen {p.mandatory ? 'verplicht' : 'niet verplicht'} · {p.justify ? 'Reden bij een lager label' : 'Geen reden bij een lager label'}</small>
              </div>
              <div className="lab-rij-knoppen">
                <Btn s icon={Pencil} onClick={() => beleidOpen(p)}>Bewerken</Btn>
                <Btn s icon={Trash2} onClick={() => beleidWeg(p)}>Verwijderen</Btn>
              </div>
            </div>))}</div>}
      </section>
    </>);
}
