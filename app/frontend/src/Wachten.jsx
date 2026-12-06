// Wachtstatussen op een ticket: wachten op leverancier of derde partij (SLA stil) en hervatten. Wachten op collega zet de app zelf
// (licentieaanvraag); hervatten kan altijd.
import { useState } from 'react';
import { Building, PauseCircle, Play, Truck } from 'lucide-react';
import { act } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Btn, Chip } from './ui.jsx';
import { TijdErbij, boekErbij, standaardTijd } from './TijdErbij.jsx';

export const WACHT = { leverancier: 'Wachten op leverancier', derde: 'Wachten op derde partij', collega: 'Wachten op collega' };

export function WachtChip({ t }) {
  return t.waiting ? <Chip k="o" title="Ticket wacht; de SLA staat stil (als dat in Autotask zo is ingesteld)">{WACHT[t.waiting] || 'Wacht'}</Chip> : null;
}

export async function laatWachten(t) {
  const r = await openModal((close) => <WachtVenster t={t} close={close} />);
  if (!r) return false;
  const { min, ...v } = r;
  const x = await act('sd.wacht', { id: t.id, ...v }, { msg: 'Ticketstatus wijzigen...' });
  if (x) toast(`Ticket ${t.number} staat op ${x.status}.${(await boekErbij(t, min, `Ticket op ${String(x.status).toLowerCase()}${v.reden ? `: ${v.reden}` : ''}`)) || ''}`, 'g');
  return !!x;
}

export async function hervatten(t) {
  const x = await act('sd.hervat', { id: t.id }, { msg: 'Ticket hervatten...' });
  if (x) toast(`Ticket ${t.number} hervat (${x.status}).`, 'g');
  return !!x;
}

// Knop in een ticketkaart of queue-rij: Wachten of (als het ticket wacht) Hervatten
export function WachtKnop({ t, onKlaar, klein }) {
  if (t.waiting) {
    return <Btn s v="p" icon={Play} title={`${WACHT[t.waiting] || 'Wacht'}: weer oppakken (terug naar de vorige status)`}
      onClick={async () => { if (await hervatten(t) && onKlaar) onKlaar(); }}>{klein ? '' : 'Hervatten'}</Btn>;
  }
  return <Btn s icon={PauseCircle} title="Wachten op leverancier of derde partij (SLA staat stil)"
    onClick={async () => { if (await laatWachten(t) && onKlaar) onKlaar(); }}>{klein ? '' : 'Wachten'}</Btn>;
}

function WachtVenster({ t, close }) {
  const [soort, setSoort] = useState('derde');
  const [reden, setReden] = useState('');
  const [min, setMin] = useState(() => standaardTijd(t));
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><PauseCircle size={18} />Ticket laten wachten</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number} · {t.title}</div>
      <label className="f">Waarop wacht het ticket?</label>
      <div className="btns" style={{ margin: 0 }}>
        <Btn s v={soort === 'leverancier' ? 'p' : ''} icon={Truck} onClick={() => setSoort('leverancier')}>Leverancier (product)</Btn>
        <Btn s v={soort === 'derde' ? 'p' : ''} icon={Building} onClick={() => setSoort('derde')}>Derde partij (bijv. Microsoft support)</Btn>
      </div>
      <label className="f">Reden / referentie</label>
      <input value={reden} onChange={(e) => setReden(e.target.value)} autoFocus style={{ width: '100%' }}
        placeholder={soort === 'derde' ? 'Bijv. Microsoft-supportcase 2611290040001234' : 'Bijv. laptop besteld bij leverancier, levering donderdag'} />
      <div className="hint">De SLA staat stil zolang het ticket wacht (zoals ingesteld bij de status in Autotask). Is het antwoord of product er, klik dan op Hervatten.
        {soort === 'leverancier' && ' Bestellingen, offertes en licentieaanvragen zetten het ticket ook vanzelf op wachten (en weer terug als alles klaar is).'}</div>
      <TijdErbij t={t} value={min} onChange={setMin} label="Tijd tot nu boeken" />
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button><button className="btn p" onClick={() => close({ soort, reden: reden.trim(), min })}>{min > 0 ? `Laten wachten + ${min} min` : 'Laten wachten'}</button></div>
    </>);
}
