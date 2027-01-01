// Afwijking melden (v2.170, adviesrapport 5.7.10): vanuit Controle of een ticket. Los bestand, zodat het ticketvenster niet heel Controle laadt.
import React, { useEffect, useState } from 'react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Loading } from './ui.jsx';

// Ook vanuit een ticket of factuur te openen: wat klopt er niet, bij wie ligt het.
export const afwijkingMelden = (start = {}) => openModal((close) => <Nieuw start={start} close={close} />);

function Nieuw({ start, close }) {
  const [o, setO] = useState(null);
  const [v, setV] = useState({ klant: '', tekst: '', eigenaar: '', oorzaak: '', bron: 'handmatig', ...start });
  useEffect(() => { api('afw.lijst', {}, { quiet: true }).then(setO).catch((e) => setO({ error: e.message, mensen: [], oorzaken: [] })); }, []);
  if (!o) return <Loading text="Laden..." />;
  const z = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const klaar = async () => { const r = await act('afw.nieuw', v, { msg: 'Vastleggen...' }); if (r) { toast('Afwijking vastgelegd.', 'g'); close(true); } };
  return (
    <>
      <h3>Afwijking melden</h3>
      {start.number && <div className="hint" style={{ marginTop: 0 }}>Ticket {start.number}{start.klant ? ` · ${start.klant}` : ''}</div>}
      {o.error && <Msg kind="warn">De lijst met collega's kon niet worden opgehaald: {o.error}</Msg>}
      <label className="f" htmlFor="afw-tekst">Wat klopt er niet?</label>
      <textarea id="afw-tekst" rows={3} autoFocus value={v.tekst} onChange={z('tekst')} placeholder="Bijvoorbeeld: op de factuur staan 3 uur, in het ticket staat 1 uur" />
      <div className="velden">
        {!start.ticketId && <div><label className="f" htmlFor="afw-klant">Klant (als dat speelt)</label><input id="afw-klant" value={v.klant} onChange={z('klant')} /></div>}
        <div><label className="f" htmlFor="afw-eig">Wie pakt het op?</label><select id="afw-eig" value={v.eigenaar} onChange={z('eigenaar')}><option value="">Nog niemand</option>{o.mensen.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}</select></div>
        <div><label className="f" htmlFor="afw-oorz">Oorzaak (als je die al weet)</label><select id="afw-oorz" value={v.oorzaak} onChange={z('oorzaak')}><option value="">Nog niet bekend</option>{o.oorzaken.map((x) => <option key={x}>{x}</option>)}</select></div>
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" disabled={v.tekst.trim().length < 5} onClick={klaar}>Vastleggen</button></div>
    </>);
}
