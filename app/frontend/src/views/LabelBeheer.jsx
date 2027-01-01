// Compliance > Gevoeligheidslabels (v2.161.11): labels en labelbeleid zelf beheren in Microsoft 365 van de klant.
// Labels aanmaken, wijzigen (naam, kleur, uitleg, markering, delen buiten de organisatie, Teams en sites), volgorde en verwijderen;
// labelbeleid aanmaken, wijzigen (welke labels, standaardlabels, verplicht, reden bij verlagen) en verwijderen. Backend: lab.label.* / lab.beleid.*
import { useState } from 'react';
import { ArrowDown, ArrowUp, CircleAlert, Lock, Pencil, Plus, Trash2 } from 'lucide-react';
import { act } from '../api.js';
import { Msg, askType, openModal, toast } from '../overlays.jsx';
import { Btn, Chip } from '../ui.jsx';
import { LabelVelden, externKeuze, geenGasten, leegLabel, markeringTekst, schoon, wat } from './LabelVelden.jsx';

export { markeringTekst, wat };

// Label uit Microsoft 365 (lab.stand: edit) in de vorm van het labelplan, zodat overal dezelfde velden gelden (LabelVelden.jsx)
export const alsPlan = (x) => {
  const e = x?.edit || {};
  return { name: x?.name || '', color: e.color || x?.color || '#00aeef', when: e.when || x?.tooltip || '', examples: e.examples || '',
    marking: markeringTekst(e.markingKind || 'geen', e.markingText || ''), _mk: e.markingKind || 'geen', _mt: e.markingText || '',
    encrypt: !!e.encrypt, external: e.external || 'toegestaan', internalOnly: e.external === 'niet', guests: e.guests !== false };
};

function LabelVenster({ x, d, close }) {
  const [lab, setLab] = useState(() => (x ? alsPlan(x) : leegLabel()));
  const [sites, setSites] = useState(x ? x.edit?.containers !== false : true);
  const [beleid, setBeleid] = useState(x ? '' : (d.policies[0]?.name || ''));
  const [bezig, setBezig] = useState(false);
  const [uit, setUit] = useState(null);
  const [mk, mt] = lab._mk ? [lab._mk, lab._mt || ''] : ['geen', ''];
  const opslaan = async () => {
    setBezig(true);
    const ext = externKeuze(lab);
    const r = await act('lab.label.opslaan', {
      id: x?.id || '', containers: sites, policy: beleid,
      label: { ...schoon([lab])[0], name: lab.name.trim(), when: (lab.when || '').trim(), encrypt: ext !== 'toegestaan' || !!lab.encrypt, external: ext,
        internalOnly: ext === 'niet', guests: ext !== 'niet' && !geenGasten(lab) },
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
      <LabelVelden x={lab} zet={(p) => setLab({ ...lab, ...p })} sites={sites} zetSites={setSites} autoFocus />
      {!x && d.policies.length > 0 && <>
        <label className="f">Meteen beschikbaar maken voor de medewerkers</label>
        <select value={beleid} onChange={(ev) => setBeleid(ev.target.value)}>
          <option value="">Nee, nog in geen labelbeleid zetten</option>
          {d.policies.map((p) => <option key={p.name} value={p.name}>In labelbeleid '{p.name}'</option>)}
        </select></>}
      {!x && !d.policies.length && <div className="hint">Er is nog geen labelbeleid: maak er hierna een, anders zien de medewerkers dit label niet.</div>}
      {uit && <Msg kind="warn"><b>{uit.ok ? 'Opgeslagen, maar niet alles is overgenomen.' : 'Niet opgeslagen.'}</b> {uit.text}</Msg>}
      <div className="foot">
        <button className="btn" onClick={() => close(uit ? true : undefined)}>{uit ? 'Sluiten' : 'Annuleren'}</button>
        {!uit && <button className="btn p" disabled={bezig || !lab.name.trim() || (mk !== 'geen' && !mt.trim())} onClick={opslaan}>{x ? 'Opslaan in Microsoft 365' : 'Aanmaken in Microsoft 365'}</button>}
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
                    <div className="lab-lijst">{wat(alsPlan(x), x.edit?.containers !== false).map(([t, k]) => <Chip key={t} k={k}>{t}</Chip>)}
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
            {d.removing?.length > 0 && <div className="hint" style={{ margin: 0 }}>Wordt nog door Microsoft opgeruimd (verwijderd, kan enkele uren duren): {d.removing.join(', ')}.</div>}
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
