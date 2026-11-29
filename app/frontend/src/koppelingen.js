// Koppelingen tussen onderdelen: overal vanuit één plek naar hetzelfde ding in een ander systeem.
// - naarDatto(naam): Servicedesk > Apparaten (Datto RMM) met dit apparaat geopend
// - naarEdr(naam): Bewaking > Datto EDR met dit apparaat geopend (agent, meldingen, isoleren, terug naar Datto RMM)
// - naarM365({companyId | tid, view, zoek}): de Microsoft 365-klant openen op een scherm (users / apparaten / groepen), met zoek
//   {soort: 'user' | 'device' | 'group', q, id?}: bij één exacte treffer opent het item direct
// - openTicket / openBedrijf (store.jsx): ticket- en bedrijfsvenster
import { doorgeven } from './store.jsx';

export const naarDatto = (naam) => {
  doorgeven.rmmZoek = String(naam || '');
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'apparaten' } }));
};

export const naarEdr = (hostname) => {   // Bewaking > Datto EDR met dit apparaat geopend
  doorgeven.edrApparaat = String(hostname || '');
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'edr' } }));
  setTimeout(() => window.dispatchEvent(new CustomEvent('jd-edr', { detail: { hostname: String(hostname || '') } })), 0);
};

export const naarM365 = (x) => window.dispatchEvent(new CustomEvent('jd-m365-open', { detail: x }));
