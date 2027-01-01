// Overdracht (v2.170, adviesrapport 5.2.4): staat een ticket op jouw naam en gaat het naar een ander, dan vraagt de app wat er is gedaan,
// wat er nog moet gebeuren en of je uren erop staan. De server bepaalt of het nodig is (h_controle.overdracht_eis).
import React, { useState } from 'react';
import { ArrowRightLeft } from 'lucide-react';
import { act, api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Check } from './ui.jsx';
import { nl } from './Grafiek.jsx';

function Venster({ tickets, close }) {
  const [tekst, setTekst] = useState('');
  const [uren, setUren] = useState(false);
  const zonder = tickets.filter((t) => !t.uren);
  const mist = tekst.trim().length < 10 ? 'Schrijf eerst wat er is gedaan en wat er nog moet.' : !uren ? 'Vink aan dat je uren erop staan.' : '';
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ArrowRightLeft size={18} />Overdragen</h3>
      <div className="hint" style={{ marginTop: 0 }}>{tickets.length === 1 ? 'Dit ticket staat' : `Deze ${tickets.length} tickets staan`} op jouw naam. Je collega ziet dit als interne notitie op het ticket.</div>
      <ul style={{ margin: '6px 0', paddingLeft: 18 }}>{tickets.slice(0, 8).map((t) => (
        <li key={t.id}>{t.number} · {t.title} <span className="hint" style={{ margin: 0 }}>{t.uren ? `${nl(t.uren, 2)} uur van jou` : 'nog geen uren van jou'}</span></li>))}
        {tickets.length > 8 && <li>en nog {tickets.length - 8}</li>}</ul>
      <label className="f" htmlFor="ov-tekst">Wat is er gedaan en wat moet er nog gebeuren?</label>
      <textarea id="ov-tekst" rows={5} autoFocus value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Bijvoorbeeld: printer opnieuw toegevoegd, helpt niet. Nog doen: driver op de server vervangen en daarna Sanne terugbellen." />
      <Check checked={uren} onChange={setUren}>{zonder.length ? 'Mijn uren staan erop, of ik heb er geen tijd aan besteed' : 'Mijn uren staan volledig op het ticket'}</Check>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button>
        <button className="btn p" disabled={!!mist} onClick={() => close({ tekst: tekst.trim(), uren: true })}>Overdragen</button>
        {mist && <span className="hint" style={{ margin: '0 8px 0 0' }}>{mist}</span>}</div>
    </>);
}

// Toewijzen; vraagt de server om een overdracht, dan eerst het venster. Geeft null bij een fout of annuleren.
export async function metOverdracht(naam, body, opts = {}) {
  try { return await api(naam, body, { ...opts, quiet: true }); } catch (e) {
    if (!e.overdracht) { toast(e.message, 'e'); return null; }
    const r = await openModal((close) => <Venster tickets={e.overdracht.tickets} close={close} />);
    if (!r) return null;
    return act(naam, { ...body, overdracht: r }, opts);
  }
}
