// Koppelingen tussen onderdelen: overal vanuit één plek naar hetzelfde ding in een ander systeem.
// - naarDatto(naam): Servicedesk > Apparaten (Datto RMM) met dit apparaat geopend
// - naarM365({companyId | tid, view, zoek}): de Microsoft 365-klant openen op een scherm (users / apparaten / groepen), met zoek
//   {soort: 'user' | 'device' | 'group', q, id?}: bij één exacte treffer opent het item direct
// - openTicket / openBedrijf (store.jsx): ticket- en bedrijfsvenster
import { doorgeven } from './store.jsx';

export const naarDatto = (naam) => {
  doorgeven.rmmZoek = String(naam || '');
  window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'servicedesk', sd: 'apparaten' } }));
};

export const naarM365 = (x) => window.dispatchEvent(new CustomEvent('jd-m365-open', { detail: x }));
