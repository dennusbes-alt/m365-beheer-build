// Een actie die Microsoft weigert omdat het Justdata-account bij deze klant een rol mist: aanbieden om in te loggen met een beheerder van
// de klant (alleen deze sessie) en de actie daarna nog eens doen. Geeft null als het niet gelukt is (de melding is dan al getoond).
import { act, api } from './api.js';
import { ask, toast } from './overlays.jsx';

export async function metKlantlogin(naam, body, { login, ...opts } = {}) {
  try { return await api(naam, body, { ...opts, quiet: true }); } catch (e) {
    if (!e.klantLogin) { toast(e.message, 'e'); return null; }
    const tekst = e.message.replace(' (knop op het scherm Baselines of Tenanthardening)', '');
    if (!await ask(`${tekst}\n\nDe browser opent voor het inloggen. Daarna wordt deze aanpassing meteen opnieuw gedaan.`, 'Inloggen en opnieuw proberen')) return null;
    const r = await act(login || 'th.klantlogin', {}, { msg: 'Inloggen met een Global Administrator van de klant (browser)...' });
    if (!r) return null;
    toast(`Ingelogd met ${r.account}. Alleen in deze sessie.`, 'g');
    return act(naam, body, opts);
  }
}
