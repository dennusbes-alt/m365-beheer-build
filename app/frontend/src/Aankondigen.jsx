// Uitleg aan medewerkers van een klant per product (ak.*, v2.148): phishingsimulatie, BullPhish ID-training, wachtwoordmanager
// (MyGlue) en de onderdelen uit de projectuitleg. Eén venster (aankondigen) vanuit de projecttaak, de wachtwoordmanager en
// Microsoft 365 > Uitleg aan medewerkers; daar ook het overzicht van verstuurde en geplande berichten (AankondigingenLijst).
import { useEffect, useMemo, useState } from 'react';
import { CalendarClock, CheckCircle2, Eye, Megaphone, Send, Trash2, Users, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, CheckList, Chip, Loading } from './ui.jsx';

let PRODUCTEN = null;
export const producten = async () => {
  if (!PRODUCTEN) PRODUCTEN = api('ak.producten', {}, { quiet: true }).then((r) => r.items).catch(() => { PRODUCTEN = null; return []; });
  return PRODUCTEN;
};
// Welk product past bij een projecttaak (op de titel)
export const productVoorTaak = (lijst, titel) => (lijst || []).find((p) => p.eigen && p.taak && new RegExp(p.taak, 'i').test(titel || ''))
  || (lijst || []).find((p) => !p.eigen && p.taak && new RegExp(p.taak, 'i').test(titel || ''));

const morgen9 = () => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); return d; };
const isoLokaal = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

// klant: {companyId?, company?, tid?} (leeg = de geopende klant in Microsoft 365 beheer); extra: {projectId, taskId}
export function aankondigen({ product, klant = {}, extra = {}, velden = {} }) {
  return openModal((close) => <Venster product={product} klant={klant} extra={extra} begin={velden} close={close} />, { wide: true });
}

function Venster({ product: begin, klant, extra, begin: beginVelden, close }) {
  const [lijst, setLijst] = useState([]);
  const [product, setProduct] = useState(begin || '');
  const [d, setD] = useState(null);
  const [aan, setAan] = useState([]);
  const [afd, setAfd] = useState('');
  const [cc, setCc] = useState(true);
  const [velden, setVelden] = useState(beginVelden || {});
  const [tekst, setTekst] = useState('');
  const [wanneer, setWanneer] = useState('nu');
  const [moment, setMoment] = useState(isoLokaal(morgen9()));
  const [voorbeeld, setVoorbeeld] = useState(null);
  const [bezig, setBezig] = useState(false);
  const [bevestig, setBevestig] = useState('');   // één venster tegelijk: bevestigen gebeurt in dit venster zelf
  useEffect(() => { producten().then(setLijst); }, []);
  useEffect(() => {
    if (!product) return;
    setD(null); setVoorbeeld(null);
    api('ak.voorbereiden', { product, ...klant }, { quiet: true }).then((r) => { setD(r); setAan(r.medewerkers.map((m) => m.mail)); setVelden({}); })
      .catch((e) => setD({ error: e.message }));
  }, [product]); // eslint-disable-line react-hooks/exhaustive-deps
  const afdelingen = useMemo(() => [...new Set((d?.medewerkers || []).map((m) => m.department).filter(Boolean))].sort(), [d]);
  const items = (d?.medewerkers || []).filter((m) => !afd || m.department === afd).map((m) => ({ v: m.mail, l: m.name, s: [m.mail, m.department, m.job].filter(Boolean).join(' · ') }));
  const toon = async () => {
    const r = await act('ak.voorbeeld', { product, klant: d.klant, velden, extra: tekst }, { quiet: true });
    if (r) setVoorbeeld(r);
  };
  const versturen = async () => {
    const ontv = d.medewerkers.filter((m) => aan.includes(m.mail));
    const when = wanneer === 'gepland' ? Math.round(new Date(moment).getTime() / 1000) : 0;
    if (when && when * 1000 < Date.now() + 5 * 60000) { toast('Kies een moment minstens 5 minuten vanaf nu.', 'e'); return; }
    const wat = `"${d.product.title}" ${when ? `op ${new Date(when * 1000).toLocaleString('nl-NL', { dateStyle: 'medium', timeStyle: 'short' })} ` : 'nu '}versturen aan ${ontv.length} medewerker(s) van ${d.klant}${cc && d.contact ? `, kopie aan ${d.contact.name}` : ''}?`;
    if (bevestig !== wat) { setBevestig(wat); return; }
    setBevestig(''); setBezig(true);
    const r = await act('ak.versturen', { product, ...klant, aan: ontv, cc: cc && d.contact ? [d.contact.mail] : [], velden, extra: tekst, when, ...extra },
      { msg: when ? 'Inplannen...' : `Versturen aan ${ontv.length} medewerker(s)...` });
    setBezig(false);
    if (!r) return;
    toast(r.text, r.errors?.length ? 'e' : 'g');
    close({ ...r, n: ontv.length, planned: !!when });
  };
  return (
    <div className="ak">
      <div className="ak-kop"><Megaphone size={20} /><div><h3>Uitleg aan medewerkers</h3>
        <span>Een persoonlijke e-mail ("Beste Anna,") vanuit jouw mailbox. Antwoorden gaan naar de servicedesk.</span></div></div>
      <label className="ak-rij"><span>Onderwerp</span>
        <select value={product} onChange={(e) => setProduct(e.target.value)}>
          <option value="">Kies waar de uitleg over gaat...</option>
          <optgroup label="Producten">{lijst.filter((p) => p.eigen).map((p) => <option key={p.key} value={p.key}>{p.title}</option>)}</optgroup>
          <optgroup label="Veranderingen in Microsoft 365 en de werkplek">{lijst.filter((p) => !p.eigen).map((p) => <option key={p.key} value={p.key}>{p.title}</option>)}</optgroup>
        </select></label>
      {product && !d && <Loading text="Medewerkers ophalen uit Microsoft 365..." />}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {d && !d.error && <>
        {d.eerder?.length > 0 && <Msg kind="info">Eerder over dit onderwerp: {d.eerder.map((x) => `${x.status === 'gepland' ? 'gepland' : 'verstuurd'} ${new Date((x.when || x.at) * 1000).toLocaleDateString('nl-NL')} (${(x.aan || []).length || x.sent || 0})`).join(', ')}.</Msg>}
        <div className="ak-twee">
          <div>
            <div className="ak-sub"><Users size={14} /> Aan wie <small>({d.medewerkers.length} medewerkers met een licentie bij {d.klant})</small></div>
            {afdelingen.length > 1 && <div className="ak-afd">
              <button type="button" className={!afd ? 'aan' : ''} onClick={() => setAfd('')}>Iedereen</button>
              {afdelingen.map((a) => <button key={a} type="button" className={afd === a ? 'aan' : ''} onClick={() => setAfd(a)}>{a}</button>)}</div>}
            <CheckList items={items} value={aan} onChange={setAan} height={230} placeholder="Zoek medewerker..." />
            <label className="ak-cc"><input type="checkbox" checked={cc && !!d.contact} disabled={!d.contact} onChange={(e) => setCc(e.target.checked)} />
              {d.contact ? <>Kopie aan de contactpersoon: <b>{d.contact.name}</b> ({d.contact.mail})</> : 'Geen contactpersoon bekend in Autotask (geen kopie).'}</label>
          </div>
          <div>
            <div className="ak-sub"><Eye size={14} /> Wat er in staat</div>
            <div className="ak-samen"><b>{d.tekst.onderwerp}</b><p>{d.tekst.inleiding}</p><small>Wat is het? · Waarom? · Wat merk je? · Wat moet je doen? · Hulp nodig?</small></div>
            {d.product.velden.map((v) => <label key={v.k} className="ak-rij"><span>{v.l}</span>
              {v.opties ? <select value={velden[v.k] || v.opties[0]} onChange={(e) => setVelden({ ...velden, [v.k]: e.target.value })}>{v.opties.map((o) => <option key={o}>{o}</option>)}</select>
                : <input value={velden[v.k] || ''} onChange={(e) => setVelden({ ...velden, [v.k]: e.target.value })} />}</label>)}
            <label className="ak-rij kol"><span>Eigen toevoeging (optioneel)</span>
              <textarea rows={3} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Bijv. 'Donderdag om 10:00 lopen we langs om te helpen.'" /></label>
            <Btn s icon={Eye} onClick={toon}>Voorbeeld bekijken</Btn>
          </div>
        </div>
        {voorbeeld && <div className="ak-vb"><div className="ak-vb-kop"><span>Voorbeeld: <b>{voorbeeld.onderwerp}</b></span><button type="button" onClick={() => setVoorbeeld(null)}><X size={14} /></button></div>
          <iframe title="Voorbeeld" sandbox="" srcDoc={voorbeeld.html} /></div>}
        <div className="ak-wanneer">
          <label><input type="radio" checked={wanneer === 'nu'} onChange={() => setWanneer('nu')} /> Nu versturen</label>
          <label><input type="radio" checked={wanneer === 'gepland'} onChange={() => setWanneer('gepland')} /> Inplannen op</label>
          <input type="datetime-local" value={moment} disabled={wanneer !== 'gepland'} onChange={(e) => setMoment(e.target.value)} />
          {wanneer === 'gepland' && <small>De app van een ingelogde collega verstuurt hem op dat moment.</small>}
        </div>
      </>}
      {bevestig && <Msg kind="warn">{bevestig} Klik nogmaals om te bevestigen.</Msg>}
      <div className="ak-knoppen"><Btn onClick={() => (bevestig ? setBevestig('') : close(null))}>{bevestig ? 'Terug' : 'Annuleren'}</Btn>
        <Btn v="p" icon={wanneer === 'gepland' ? CalendarClock : Send} disabled={!d || d.error || !aan.length || bezig} onClick={versturen}>
          {bevestig ? 'Ja, bevestigen' : wanneer === 'gepland' ? 'Inplannen' : `Versturen aan ${aan.length}`}</Btn></div>
    </div>);
}

const ST = { verstuurd: ['Verstuurd', 'g'], gepland: ['Gepland', 'b'], bezig: ['Bezig', 'b'], fout: ['Niet gelukt', 'r'], geannuleerd: ['Geannuleerd', 'mu'] };

// Overzicht per klant (geopende klant) of van alle klanten (alle)
export function AankondigingenLijst({ alle = false, gen = 0 }) {
  const [d, setD] = useState(null);
  const lees = () => api('ak.lijst', { alle, vers: true }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { lees(); }, [gen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  if (!d.items.length) return <div className="hint">Nog niets verstuurd of gepland.</div>;
  const annuleer = async (x) => {
    if (!await ask(`Geplande uitleg "${x.title}" voor ${x.klant} annuleren?`, 'Annuleren', true)) return;
    if (await act('ak.annuleren', { id: x.id })) { toast('Geannuleerd.', 'g'); lees(); }
  };
  return (
    <div className="ak-lijst">
      {d.items.map((x) => (
        <div key={x.id} className="ak-item">
          <Chip k={ST[x.status]?.[1]}>{ST[x.status]?.[0] || x.status}</Chip>
          <div className="ak-item-m"><b>{x.title}</b>
            <small>{alle && `${x.klant} · `}{new Date((x.when || x.at) * 1000).toLocaleString('nl-NL', { dateStyle: 'medium', timeStyle: 'short' })} · {x.status === 'verstuurd' ? `${x.sent} van ${x.aantal}` : x.aantal} medewerker(s) · door {x.by}
              {x.errors?.length ? ` · ${x.errors.length} fout(en): ${x.errors[0]}` : ''}</small></div>
          {x.status === 'verstuurd' && !x.errors?.length && <CheckCircle2 size={16} className="ak-ok" />}
          {x.status === 'gepland' && <Btn s icon={Trash2} onClick={() => annuleer(x)}>Annuleren</Btn>}
        </div>))}
    </div>);
}

// Microsoft 365 > Gebruikers > Uitleg aan medewerkers (geopende klant)
export default function Aankondigingen() {
  const [lijst, setLijst] = useState([]);
  const [gen, setGen] = useState(0);
  useEffect(() => { producten().then(setLijst); }, []);
  const start = async (key) => { const r = await aankondigen({ product: key }); if (r) setGen((g) => g + 1); };
  return (
    <div className="ak-scherm">
      <div className="lab-kop"><Megaphone size={20} /><div><h2>Uitleg aan medewerkers</h2>
        <span>Laat medewerkers weten wat er verandert en wat ze moeten doen. Medewerkers die het weten, doen ook mee.</span></div></div>
      <div className="ak-tegels">
        {lijst.filter((p) => p.eigen).map((p) => (
          <button key={p.key} type="button" className="ak-tegel" onClick={() => start(p.key)}><Megaphone size={18} /><b>{p.title}</b><span>Uitleg sturen of inplannen</span></button>))}
        <button type="button" className="ak-tegel mu" onClick={() => start('')}><Megaphone size={18} /><b>Ander onderwerp</b><span>MFA, labels, BitLocker, Windows Hello ...</span></button>
      </div>
      <h3 className="ak-h3">Verstuurd en gepland</h3>
      <AankondigingenLijst gen={gen} />
    </div>);
}
