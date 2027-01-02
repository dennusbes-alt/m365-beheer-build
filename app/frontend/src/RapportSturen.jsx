// Klantrapport los versturen of noteren als gegeven (v2.173): gedeeld door Management > Klantrapportages en Beheer > Klanttevredenheid.
// Alleen onderdelen die voor de klant gelden zijn te kiezen; elke verzending komt in de verzendlijst van de klant (h_tevredenheid).
import { useEffect, useState } from 'react';
import { CheckCircle2, FileText, Mail, Send } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Loading } from './ui.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const eigenSleutel = (van, tot) => (van && tot ? `V-${van.replaceAll('-', '')}-${tot.replaceAll('-', '')}` : '');
const uitSleutel = (k) => { const m = /^V-(\d{4})(\d\d)(\d\d)-(\d{4})(\d\d)(\d\d)$/.exec(k || ''); return m ? [`${m[1]}-${m[2]}-${m[3]}`, `${m[4]}-${m[5]}-${m[6]}`] : ['', '']; };
export const standaardEigen = () => { const n = new Date(); return eigenSleutel(iso(new Date(n.getFullYear(), n.getMonth() - 1, 1)), iso(n)); };
export const dagNl = (s) => (s ? `${s.slice(8, 10)}-${s.slice(5, 7)}-${s.slice(0, 4)}` : '');

export function PeriodeKiezer({ opties, soort, setSoort, periode, setPeriode }) {
  const [van, tot] = uitSleutel(periode);
  const [v, setV] = useState([van, tot]);
  const zet = (a, b) => { setV([a, b]); setPeriode(a && b && a <= b ? eigenSleutel(a, b) : ''); };
  const kies = (s) => {
    setSoort(s);
    if (s === 'V') { const k = standaardEigen(); setV(uitSleutel(k)); setPeriode(k); } else setPeriode((opties.periods[s][1] || opties.periods[s][0]).key);
  };
  return (
    <>
      <select value={soort} onChange={(e) => kies(e.target.value)} style={{ minWidth: 0 }} aria-label="Soort periode">
        {Object.entries(opties.kinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        <option value="V">Zelf gekozen periode</option>
      </select>
      {soort === 'V' ? <span className="rp-eigen">
        <input type="date" value={v[0]} max={v[1] || undefined} onChange={(e) => zet(e.target.value, v[1])} aria-label="Vanaf" />
        <span>t/m</span>
        <input type="date" value={v[1]} min={v[0] || undefined} onChange={(e) => zet(v[0], e.target.value)} aria-label="Tot en met" />
      </span>
        : <select value={periode} onChange={(e) => setPeriode(e.target.value)} style={{ minWidth: 0 }} aria-label="Periode">
          {(opties.periods[soort] || []).map((q) => <option key={q.key} value={q.key}>{q.label}{q.current ? ' (lopend)' : ''}</option>)}
        </select>}
    </>);
}

// geldt: [{key, on}] van de klant; onderdelen die niet gelden zijn niet te kiezen
export function Onderdelen({ opties, delen, setDelen, geldt }) {
  const zet1 = (k) => setDelen(delen.includes(k) ? delen.filter((x) => x !== k) : opties.parts.map((o) => o.key).filter((x) => x === k || delen.includes(x)));
  const uit = (k) => geldt && geldt.find((g) => g.key === k)?.on === false;
  return (
    <div className="rp-delen">
      {opties.parts.map((o) => (
        <button type="button" key={o.key} disabled={uit(o.key)} className={'rp-deel' + (delen.includes(o.key) ? ' aan' : '')} onClick={() => zet1(o.key)} aria-pressed={delen.includes(o.key)}>
          <span className="rp-vink">{delen.includes(o.key) && <CheckCircle2 size={15} />}</span>
          <span><b>{o.label}</b><small>{uit(o.key) ? 'Geldt niet voor deze klant' : o.desc}</small></span>
        </button>))}
    </div>);
}

// Contactpersoon kiezen of een adres typen
export function AanKlant({ companyId, company, v, setV }) {
  const [contacten, setContacten] = useState(null);
  useEffect(() => { api('at.contacten', { companyId, companyName: company }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([])); }, [companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const kies = (id) => { const c = (contacten || []).find((x) => String(x.id) === id); if (c) setV({ ...v, contactId: c.id, contactName: c.name, to: c.email || v.to }); };
  return (
    <div className="rp-grid">
      <div><label className="f">Contactpersoon</label>
        <select value={v.contactId != null ? String(v.contactId) : ''} disabled={!contacten} onChange={(e) => kies(e.target.value)} style={{ width: '100%' }}>
          <option value="">{contacten ? 'Kies een contactpersoon' : 'Contactpersonen ophalen...'}</option>
          {(contacten || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? '' : ' (geen e-mail)'}</option>)}
        </select></div>
      <div><label className="f">E-mailadres</label><input value={v.to} onChange={(e) => setV({ ...v, to: e.target.value })} placeholder="naam@klant.nl" style={{ width: '100%' }} /></div>
    </div>);
}

// Openen met rapportSturen({companyId, company, period?, parts?}): geeft true terug als er iets is verstuurd of genoteerd
export const rapportSturen = (o) => openModal((close) => <RapportSturen o={o} close={close} />, { wide: true });

function RapportSturen({ o, close }) {
  const [opties, setOpties] = useState(null);
  const [geldt, setGeldt] = useState(null);
  const [fout, setFout] = useState('');
  const [soort, setSoort] = useState((o.period || 'K')[0]);
  const [periode, setPeriode] = useState(o.period || '');
  const [delen, setDelen] = useState(o.parts || []);
  const [v, setV] = useState({ to: '', cc: '', contactId: null, contactName: '', title: o.title || '', message: '', sender: 'servicedesk' });
  const [bezig, setBezig] = useState(false);
  useEffect(() => {
    Promise.all([api('mg.rp.opties', {}, { quiet: true }), api('mg.kt.klant', { companyId: o.companyId, company: o.company }, { quiet: true })]).then(([op, k]) => {
      setOpties(op); setGeldt(k.parts);
      const aan = k.parts.filter((x) => x.on).map((x) => x.key);
      setDelen(o.parts ? o.parts.filter((x) => aan.includes(x)) : aan);
      if (!o.period) setPeriode((op.periods.K[1] || op.periods.K[0]).key);
      const pl = k.auto[0];   // de laatste ontvanger is meestal weer de goede
      const vorig = k.sent.find((s) => s.to?.length);
      setV((x) => ({ ...x, to: (pl?.to || vorig?.to || []).join(', '), contactId: pl?.contactId ?? null, contactName: pl?.contactName || '' }));
    }).catch((e) => setFout(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout) return <><Msg kind="warn">{fout}</Msg><div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>;
  if (!opties) return <Loading text="Gegevens van de klant ophalen..." />;
  const basis = { companyId: o.companyId, company: o.company, period: periode, parts: delen };
  const stuur = async (test) => {
    setBezig(true);
    const r = await act('mg.rp.los', { ...basis, ...v, test }, { msg: test ? 'Proef maken en naar jou sturen...' : 'Rapport maken en versturen...' });
    setBezig(false);
    if (!r) return;
    const weg = r.skipped?.length ? ` Niet meegestuurd omdat er geen gegevens zijn: ${r.skipped.map((x) => x.label).join(', ')}.` : '';
    toast(`${test ? 'Proef verstuurd' : 'Verstuurd'} naar ${r.to.join(', ')}.${weg}`);
    if (!test) close(true);
  };
  const noteer = async () => { if (await act('mg.rp.gegeven', basis)) { toast('Genoteerd als gegeven.'); close(true); } };
  const kan = periode && delen.length > 0 && !bezig;
  return (
    <div className="modal-body">
      <h3>Rapport versturen aan {o.company}</h3>
      <div className="rp-sturen-periode"><PeriodeKiezer opties={opties} soort={soort} setSoort={setSoort} periode={periode} setPeriode={setPeriode} /></div>
      <Onderdelen opties={opties} delen={delen} setDelen={setDelen} geldt={geldt} />
      <AanKlant companyId={o.companyId} company={o.company} v={v} setV={setV} />
      <label className="f">Persoonlijke tekst (mag leeg blijven)</label>
      <textarea rows={3} value={v.message} onChange={(e) => setV({ ...v, message: e.target.value })} style={{ width: '100%' }} placeholder="Leeg: een korte standaardtekst over het rapport" />
      <Schrijfhulp tekst={v.message} soort="klant" onVervang={(t) => setV({ ...v, message: t })} />
      <details className="rp-meer"><summary>Titel, kopie en afzender</summary>
        <div className="rp-grid">
          <div><label className="f">Titel van het rapport</label><input value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} placeholder="Leeg: bijv. Kwartaalrapportage" style={{ width: '100%' }} /></div>
          <div><label className="f">Kopie aan</label><input value={v.cc} onChange={(e) => setV({ ...v, cc: e.target.value })} placeholder="Meerdere adressen scheiden met een komma" style={{ width: '100%' }} /></div>
        </div>
        <Check checked={v.sender === 'ik'} onChange={(x) => setV({ ...v, sender: x ? 'ik' : 'servicedesk' })}>Versturen vanuit mijn eigen postvak in plaats van de servicedesk</Check>
      </details>
      <div className="foot">
        <Btn onClick={() => close()}>Annuleren</Btn>
        <Btn icon={CheckCircle2} disabled={!kan} onClick={noteer} title="Niets versturen, alleen vastleggen dat de klant dit rapport al heeft">Al gegeven</Btn>
        <Btn icon={FileText} disabled={!kan} onClick={() => act('mg.rp.pdf', { ...basis, title: v.title }, { msg: 'Rapport opstellen...' })}>PDF bekijken</Btn>
        <Btn icon={Mail} disabled={!kan} onClick={() => stuur(true)}>Proef naar mij</Btn>
        <Btn v="p" icon={Send} disabled={!kan || !v.to.trim()} onClick={() => stuur(false)}>Versturen</Btn>
      </div>
    </div>);
}
