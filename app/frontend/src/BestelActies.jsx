// Acties op een bestelling die op meer plekken voorkomen (Voorraad, ticketvenster, project): geleverd aan de klant, klant akkoord,
// annuleren/retour/beschadigd met reden, afwijking afhandelen en datums/verantwoordelijke wijzigen. Regels staan in h_bestelproces.py.
import { useEffect, useState } from 'react';
import { AlertTriangle, Ban, CalendarClock, CheckCircle2, PackageX, ThumbsUp, Undo2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Loading } from './ui.jsx';

const naam = (o) => o.what || `${o.qty || 1}x ${o.brand ? `${o.brand} ` : ''}${o.name}`;
export const GESTOPT = ['geannuleerd', 'retour', 'beschadigd'];
export const bestellingLoopt = (o) => !GESTOPT.includes(o.status) && (o.status !== 'binnen' || !!o.toDeliver || !!o.openDeviations?.length || !!o.deviations?.some?.((d) => typeof d === 'string'));
const aantalVan = (o) => o.qty || parseInt(o.what, 10) || 1;

// ---------------------------------------------------------------- geleverd aan de klant
export async function geleverdMelden(ids, { ticketId = null, undo = false } = {}) {
  const x = await act('vr.geleverd', { ids, ...(undo ? { undo: true } : {}), ...(ticketId ? { ticketId } : {}) }, { msg: undo ? 'Terugzetten...' : 'Levering vastleggen...' });
  if (!x) return false;
  const n = x.ok.length;
  const tekst = undo ? 'Staat weer op nog te leveren.' : `${n === 1 ? 'Geleverd aan de klant' : `${n} bestellingen geleverd aan de klant`}. Facturatie neemt het product nu mee.`;
  toast([tekst, x.warning, x.errors.length && `Niet gelukt: ${x.errors.join('; ')}.`].filter(Boolean).join(' '), x.errors.length || x.warning ? 'w' : 'g');
  return true;
}

// ---------------------------------------------------------------- klant akkoord
export async function akkoordMelden(o, { ticketId = null } = {}) {
  const r = await openModal((close) => <AkkoordVenster o={o} close={close} />);
  if (!r) return false;
  const x = await act('vr.akkoord', { id: o.id, ...r, ...(ticketId ? { ticketId } : {}) }, { msg: 'Vastleggen...' });
  if (!x) return false;
  if (!r.ok) toast('Niet akkoord: de bestelling is geannuleerd.', 'g');
  else toast(x.mail ? `Klant akkoord. ${x.mail}` : 'Klant akkoord. Sales is ingelicht en kan het bestellen.', x.mail ? 'w' : 'g');
  return true;
}
function AkkoordVenster({ o, close }) {
  const [note, setNote] = useState('');
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ThumbsUp size={18} />Is de klant akkoord?</h3>
      <div className="hint" style={{ marginTop: 0 }}>{naam(o)}{o.company ? ` · ${o.company}` : ''}. Pas na akkoord kan sales het bestellen.</div>
      <label className="f">Toelichting (optioneel)</label>
      <input autoFocus value={note} onChange={(e) => setNote(e.target.value)} placeholder="Bijv. akkoord per e-mail van vandaag" style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn" onClick={() => close({ ok: false, note: note.trim() })}><Ban size={14} /> Niet akkoord</button>
        <button className="btn p" onClick={() => close({ ok: true, note: note.trim() })}><ThumbsUp size={14} /> Klant is akkoord</button></div>
    </>);
}

// ---------------------------------------------------------------- annuleren, retour, beschadigd
const SOORT = {
  geannuleerd: ['Bestelling annuleren', Ban, 'Annuleren', 'Bijv. dubbel besteld, of de klant wil het niet meer'],
  retour: ['Retour', Undo2, 'Retour melden', 'Bijv. verkeerd model geleverd'],
  beschadigd: ['Beschadigd', PackageX, 'Beschadigd melden', 'Bijv. scherm gebarsten bij het uitpakken'],
};
/** Formulier; ook los in een open venster te gebruiken (daar kan geen tweede venster bij). close(null) = niets doen. */
export function StopFormulier({ o, kind, close }) {
  const [reason, setReason] = useState('');
  const totaal = aantalVan(o);
  const [qty, setQty] = useState(totaal);
  const [naar, setNaar] = useState('leverancier');
  const [opnieuw, setOpnieuw] = useState(kind === 'beschadigd');
  const [titel, I, knop, plek] = SOORT[kind];
  const po = o.poNumber || o.po;
  const klaar = reason.trim().length > 0;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><I size={18} />{titel}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{naam(o)}{o.company ? ` · ${o.company}` : ''}{o.supplier ? ` · ${o.supplier}` : ''}. De regel blijft met zijn historie bewaard.</div>
      {kind === 'geannuleerd' && o.status === 'besteld' && <Msg kind="warn">{po ? <>Inkooporder <b>{po}</b> staat in Autotask. De app kan een inkooporder daar niet annuleren: loop die zelf na in Autotask en zeg hem af bij {o.supplier || 'de leverancier'}. De regel blijft daarvoor op de werklijst staan.</>
        : <>Hij is al besteld{o.supplier ? ` bij ${o.supplier}` : ''}: zeg hem ook af bij de leverancier.</>}</Msg>}
      <label className="f">Reden (verplicht)</label>
      <input autoFocus value={reason} onChange={(e) => setReason(e.target.value)} placeholder={plek} style={{ width: '100%' }} />
      {totaal > 1 && <><label className="f">Aantal (van {totaal})</label>
        <input type="number" min={1} max={totaal} value={qty} onChange={(e) => setQty(e.target.value)} style={{ width: 90 }} /></>}
      {kind === 'retour' && o.status !== 'beschadigd' && <><label className="f">Waar gaat het heen?</label>
        <select value={naar} onChange={(e) => setNaar(e.target.value)} style={{ width: 'auto', minWidth: 260 }}>
          <option value="leverancier">Terug naar de leverancier</option><option value="voorraad">Terug op onze eigen voorraad</option></select></>}
      {kind !== 'geannuleerd' && <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={opnieuw} onChange={(e) => setOpnieuw(e.target.checked)} />
        <span>Meteen een vervanging op de bestellijst zetten (zelfde ticket of project)</span></label>}
      <div className="hint">Stond het product al op het ticket of project, dan gaat het er ook af en komt het niet op de factuur. Is het al gefactureerd, dan meldt de app dat er een creditfactuur nodig is.</div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Terug</button>
        <button className="btn d" disabled={!klaar} onClick={() => close({ kind, reason: reason.trim(), qty: Math.max(1, Math.min(totaal, parseInt(qty, 10) || totaal)),
          ...(kind === 'retour' && naar === 'voorraad' ? { toStock: true } : {}), ...(kind !== 'geannuleerd' && opnieuw ? { reorder: true } : {}) })}><I size={14} /> {knop}</button></div>
    </>);
}
export async function stopUitvoeren(o, r, { ticketId = null } = {}) {
  const x = await act('vr.bestelling.stop', { id: o.id, ...r, ...(ticketId ? { ticketId } : {}) }, { msg: 'Verwerken...' });
  if (!x) return false;
  // wat er gebeurd is meldt de app al uit het logboek; hier alleen wat iemand nog moet doen
  const nog = [x.poCheck && "Loop de inkooporder nog na: die staat bij Voorraad onder 'Jij bent aan zet'.", x.credit && 'Er is nog een creditfactuur nodig; dat staat als afwijking bij de bestelling.', x.mail].filter(Boolean).join(' ');
  toast(nog || { geannuleerd: 'Geannuleerd.', retour: 'Als retour gemeld.', beschadigd: 'Als beschadigd gemeld.' }[x.status], nog ? 'w' : 'g');
  return true;
}
export async function bestellingStoppen(o, kind, opts = {}) {
  const r = await openModal((close) => <StopFormulier o={o} kind={kind} close={close} />);
  return r ? stopUitvoeren(o, r, opts) : false;
}
export async function stopTerug(o) {
  if (!await ask(`Annulering van ${naam(o)} terugdraaien? De bestelling komt terug op de lijst zoals hij was. Stond het product op een ticket of project, zet het daar dan zelf weer op.`, 'Terugdraaien')) return false;
  const x = await act('vr.bestelling.stop', { id: o.id, undo: true }, { msg: 'Terugzetten...' });
  if (x) toast('De bestelling staat weer op de lijst.', 'g');
  return !!x;
}
export async function inkooporderNagelopen(o) {
  if (!await ask(`Is inkooporder ${o.poNumber || ''} in Autotask nagelopen en afgezegd bij ${o.supplier || 'de leverancier'}?`, 'Ja, nagelopen')) return false;
  const x = await act('vr.po.nagelopen', { id: o.id }, { msg: 'Bijwerken...' });
  if (x) toast('Nagelopen.', 'g');
  return !!x;
}

// ---------------------------------------------------------------- afwijking afhandelen
export async function afwijkingAfhandelen(o, { ticketId = null } = {}) {
  const r = await openModal((close) => <AfwijkingVenster o={o} close={close} />);
  if (!r) return false;
  const x = await act('vr.afwijking.klaar', { id: o.id, solution: r, ...(ticketId ? { ticketId } : {}) }, { msg: 'Vastleggen...' });
  if (x) toast('Afwijking afgehandeld.', 'g');
  return !!x;
}
function AfwijkingVenster({ o, close }) {
  const [v, setV] = useState('');
  const lijst = o.openDeviations || [];
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><AlertTriangle size={18} />Afwijking afhandelen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{naam(o)}{o.company ? ` · ${o.company}` : ''}{o.supplier ? ` · ${o.supplier}` : ''}</div>
      {lijst.map((x) => <Msg key={x.id} kind="warn">{x.text}{x.by ? ` (gemeld door ${x.by})` : ''}</Msg>)}
      <label className="f">Hoe is het opgelost? (verplicht)</label>
      <input autoFocus value={v} onChange={(e) => setV(e.target.value)} placeholder="Bijv. leverancier stuurt een creditnota" style={{ width: '100%' }} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Terug</button>
        <button className="btn p" disabled={!v.trim()} onClick={() => close(v.trim())}><CheckCircle2 size={14} /> Opgelost</button></div>
    </>);
}

// ---------------------------------------------------------------- datums en verantwoordelijke
/** Keuzelijst medewerkers voor een bestelling; zonder verbinding blijft het formulier gewoon te gebruiken. */
export function useMedewerkers() {
  const [d, setD] = useState(null);
  useEffect(() => { api('vr.formulier', {}, { quiet: true }).then(setD).catch((e) => setD({ people: [], me: '', error: e.message })); }, []);
  return d;
}
export function Verantwoordelijke({ d, value, onChange }) {
  if (!d) return <Loading text="Medewerkers ophalen..." />;
  if (!d.people.length) return <div className="hint" style={{ margin: 0 }}>De medewerkers konden niet worden opgehaald. Je kunt dit later invullen.</div>;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} style={{ width: 'auto', minWidth: 200 }} aria-label="Verantwoordelijke">
      <option value="">Niemand gekozen</option>{d.people.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}</select>);
}
export async function gegevensWijzigen(o) {
  const r = await openModal((close) => <GegevensVenster o={o} close={close} />);
  if (!r) return false;
  const x = await act('vr.bestelling.gegevens', { id: o.id, ...r }, { msg: 'Opslaan...' });
  if (x) toast(x.changed.length ? 'Gegevens bijgewerkt.' : 'Er was niets gewijzigd.', 'g');
  return !!x;
}
function GegevensVenster({ o, close }) {
  const d = useMedewerkers();
  const [v, setV] = useState({ expected: String(o.expected || '').slice(0, 10), wanted: o.wanted || '', responsibleKey: o.responsibleKey || '' });
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CalendarClock size={18} />Datums en verantwoordelijke</h3>
      <div className="hint" style={{ marginTop: 0 }}>{naam(o)}{o.company ? ` · ${o.company}` : ''}. Is een datum voorbij en is het er nog niet, dan krijgen wie het aanvroeg, wie het bestelde en de verantwoordelijke een melding.</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        {o.status !== 'open' && <div><label className="f">Verwacht van de leverancier</label><input type="date" value={v.expected} onChange={(e) => setV({ ...v, expected: e.target.value })} /></div>}
        <div><label className="f">Klant wil het hebben op</label><input type="date" value={v.wanted} onChange={(e) => setV({ ...v, wanted: e.target.value })} /></div>
      </div>
      <label className="f">Verantwoordelijke</label>
      <Verantwoordelijke d={d} value={v.responsibleKey} onChange={(x) => setV({ ...v, responsibleKey: x })} />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" onClick={() => close({ wanted: v.wanted, ...(o.status !== 'open' ? { expected: v.expected } : {}), ...(d?.people.length ? { responsibleKey: v.responsibleKey } : {}) })}><CheckCircle2 size={14} /> Opslaan</button></div>
    </>);
}

// ---------------------------------------------------------------- vooraf: dubbel of al op voorraad
/** Waarschuwt in het bestelformulier; houdt nooit iets tegen. */
export function BestelCheck({ ticketId, projectId, productId, brand, name, qty }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    setD(null);
    if (!productId && String(name || '').trim().length < 4) return undefined;
    let weg = false;
    const t = setTimeout(() => api('vr.bestelcheck', { ticketId, projectId, productId, brand, name }, { quiet: true }).then((x) => { if (!weg) setD(x); }).catch(() => {}), productId ? 0 : 500);
    return () => { weg = true; clearTimeout(t); };
  }, [ticketId, projectId, productId, brand, name]);
  if (!d) return null;
  return (
    <>
      {d.duplicates.length > 0 && <Msg kind="warn"><b>Let op, mogelijk dubbel.</b> Dit is voor {ticketId ? 'dit ticket' : 'dit project'} al aangevraagd of besteld: {d.duplicates.map((x) => `${x.what} (${x.statusLabel.toLowerCase()}${x.by ? `, door ${x.by}` : ''})`).join('; ')}. Is het er echt nog een nodig, ga dan gewoon door.</Msg>}
      {d.stock > 0 && <Msg kind="info">{d.product?.name || 'Dit product'} ligt op voorraad: <b>{d.stock}</b> stuks{d.stock < (parseInt(qty, 10) || 1) ? ', minder dan je nodig hebt' : ''}. {ticketId || projectId ? 'Je kunt het ook direct uit de voorraad op het ticket of project zetten.' : 'Bestellen is misschien niet nodig.'}</Msg>}
      {d.stockError && <Msg kind="warn">{d.stockError}</Msg>}
    </>);
}
