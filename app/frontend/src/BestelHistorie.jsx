// v2.161: historie van één bestelling (wat er gebeurde, wanneer, door wie of door welk document). Gegevens: o.history uit h_voorraad.hist
// (laatste 30 regels). Te openen via Meer > Historie in Voorraad en bij de bestelling in het ticketvenster.
import { History } from 'lucide-react';
import { openModal } from './overlays.jsx';
import { Btn, Leeg } from './ui.jsx';

const WAT = {
  aangevraagd: 'Aangevraagd', besteld: 'Besteld', terug: 'Terug naar te bestellen', verwerkt: 'Uit een document verwerkt', levering: 'Levering',
  binnen: 'Binnen gemeld', deellevering: 'Deellevering', gekoppeld: 'Gekoppeld', ongedaan: 'Ongedaan gemaakt', notitie: 'Notitie',
  akkoord: 'Klant akkoord', geleverd: 'Geleverd', gewijzigd: 'Gewijzigd', afwijking: 'Afwijking', opgelost: 'Opgelost', geannuleerd: 'Geannuleerd',
  retour: 'Retour', beschadigd: 'Beschadigd',
};
const tijd = (s) => (s ? `${String(s).slice(8, 10)}-${String(s).slice(5, 7)}-${String(s).slice(0, 4)} ${String(s).slice(11, 16)}`.trim() : '');

export function BestelHistorie({ titel, regels, openDoc, close }) {
  const lijst = [...(regels || [])].reverse();   // nieuwste bovenaan
  return (
    <div>
      <h3 style={{ marginTop: 0 }}>Historie: {titel}</h3>
      {!lijst.length ? <Leeg icon={History} klein titel="Nog geen historie" uitleg="De app houdt de historie bij vanaf versie 2.160. Oudere stappen staan alleen in de bestelling zelf." />
        : <ol className="bh-lijst">
          {lijst.map((h, i) => (
            <li key={`${h.at}-${i}`}>
              <span className="bh-tijd">{tijd(h.at)}</span>
              <span className="bh-wat"><b>{WAT[h.what] || h.what}</b>{h.text ? ` · ${h.text}` : ''}
                <small>{[h.by && `door ${h.by}`, h.doc && !openDoc && 'via een document'].filter(Boolean).join(' · ')}
                  {h.doc && openDoc && <>{h.by ? ' · ' : ''}<button type="button" className="linkknop" onClick={() => openDoc(h.doc)}>document bekijken</button></>}</small></span>
            </li>))}
        </ol>}
      <div className="foot"><Btn onClick={() => close(null)}>Sluiten</Btn></div>
    </div>);
}

export const historieTonen = (titel, regels, openDoc) => openModal((close) => <BestelHistorie titel={titel} regels={regels} close={close}
  openDoc={openDoc ? (id) => { close(null); openDoc(id); } : null} />);
