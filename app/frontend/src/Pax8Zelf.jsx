// v2.141.1: wie de Pax8-inkoop doet (vier vaste personen, rechten.PAX8_INKOOP) regelt een licentie zelf in plaats van hem aan te vragen.
// Gebruikt waar een medewerker anders alleen 'Licentie aanvragen' of 'opzeggen' ziet: procedure nieuwe medewerker / uit dienst, nieuwe gebruiker.
import { useEffect, useState } from 'react';
import { Minus, Plus, ShoppingCart } from 'lucide-react';
import { api } from './api.js';
import { doorgeven } from './store.jsx';
import { Btn } from './ui.jsx';

let rol = null;
export const magPax8 = () => (rol ||= api('app.rol', {}, { quiet: true }).then((x) => !!x?.pax8Inkoop).catch(() => { rol = null; return false; }));

export function useMagPax8() {
  const [mag, setMag] = useState(false);
  useEffect(() => { let weg = false; magPax8().then((x) => !weg && setMag(x)); return () => { weg = true; }; }, []);
  return mag;
}

// t = ticket {id, number, title, companyId, company}; min = opzeggen; sluit = het huidige venster dicht (de app toont één venster tegelijk)
export function ZelfInPax8({ t, min, sluit, na, uitleg }) {
  const mag = useMagPax8();
  if (!mag || t?.companyId == null) return null;
  const start = () => { if (t.id) api('tl.open', { id: t.id }, { quiet: true }).catch(() => {}); if (sluit) sluit(); };
  const klaar = (r) => { if (r && na) na(r); };
  const ophogen = () => { start(); import('./Pax8Ophogen.jsx').then((a) => a.ophogen({ companyId: t.companyId, company: t.company, ticketId: t.id, ticketNumber: t.number || '' })).then(klaar); };
  const opzeggen = () => { start(); import('./Pax8Opzeggen.jsx').then((a) => a.zelfOpzeggen(t)).then(klaar); };
  const bestellen = () => {
    start();
    doorgeven.pax8 = { autotaskId: t.companyId, ticketId: t.id, ticketNumber: t.number || '', ticketTitle: t.title || '', what: t.title || '' };
    window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'pax8' } }));
    setTimeout(() => window.dispatchEvent(new CustomEvent('jd-naar', { detail: { pax8: 'bestellen' } })), 50);
  };
  const tip = uitleg ? <span className="hint" style={{ margin: 0, flexBasis: '100%' }}>{uitleg}</span> : null;
  if (min) return <>{tip}<Btn v="p" icon={Minus} onClick={opzeggen} title="Direct in Pax8; het contract gaat mee omlaag en tijd en notitie komen op het ticket">Zelf opzeggen in Pax8</Btn></>;
  return <>{tip}
    <Btn v="p" icon={Plus} onClick={ophogen} title="De klant heeft de licentie al: er komt er een bij op het lopende abonnement; contract, tijd en notitie gaan mee">Zelf ophogen in Pax8</Btn>
    <Btn icon={ShoppingCart} onClick={bestellen} title="De klant heeft deze licentie nog niet: naar Pax8 > Bestellen met klant en ticket al ingevuld">Nieuwe licentie bestellen in Pax8</Btn>
  </>;
}
