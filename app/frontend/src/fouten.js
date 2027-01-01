// v2.157: technische foutmeldingen (Python-uitzonderingen, HTTP-codes, netwerkfouten van Graph/Autotask/Datto) omzetten
// naar een zin in gewone taal met wat je nu kunt doen. De originele tekst blijft er kort achter staan (voor de app-beheerder),
// en blijft beschikbaar als err.techniek. Meldingen die de app zelf al in het Nederlands schrijft, blijven ongewijzigd.

const NL = /\b(de|het|een|niet|geen|van|voor|bij|wordt|moet|eerst|klant|gelukt|opnieuw|weigert|controleer)\b/i;

const REGELS = [
  [/failed to fetch|networkerror|load failed|err_connection/i,
    'De verbinding met het programma is verbroken. Wacht even en probeer het opnieuw; blijft het, start Justdata beheer dan opnieuw.', false],
  [/unexpected token|is not valid json|json\.decoder|jsondecodeerror|unexpected end of json/i,
    'Het programma gaf een onverwacht antwoord. Probeer het opnieuw; blijft het, stuur dan het logboek naar de app-beheerder.', true],
  [/\b429\b|too many requests|thread threshold|rate ?limit|throttl/i,
    'De dienst is even te druk (te veel verzoeken tegelijk). Wacht een paar seconden en probeer het opnieuw.', true],
  [/timed? ?out|timeout|readtimeout|deadline exceeded/i,
    'De dienst reageerde niet op tijd. Probeer het zo opnieuw; bij grote lijsten helpt het om eerst te filteren.', true],
  [/max retries|connectionerror|connection (reset|aborted|refused)|getaddrinfo|name or service not known|nodename nor servname|ssl(error|eoferror)|eof occurred|remote end closed/i,
    'De dienst is niet bereikbaar. Controleer je internet- of VPN-verbinding en probeer het opnieuw.', true],
  [/on-premises mastered|on-premises (organization|environment)|dirsync|directory sync|synchroni[sz]ed from|write scope/i,
    'Dit komt uit de Active Directory van de klant (eigen server). Wijzig het daar; na de synchronisatie staat het ook in Microsoft 365.', true],
  [/\b401\b|unauthori[sz]ed|invalid[_ ]token|token (is )?expired|invalid_grant/i,
    'De aanmelding of koppeling is verlopen. Meld opnieuw aan, of laat de app-beheerder de koppeling vernieuwen bij Instellingen.', true],
  [/\b403\b|forbidden|authorization_requestdenied|insufficient privileges|access (is )?denied/i,
    'Je hebt geen rechten voor deze actie. Bij een klant ligt dat meestal aan de GDAP-rollen: kijk in Microsoft 365 beheer bij de tegel "beperkte rechten" of deze klant ertussen staat.', true],
  [/\b404\b|not ?found|resource does not exist|request_resourcenotfound/i,
    'Dit bestaat niet (meer). Mogelijk is het net verwijderd of gewijzigd: vernieuw het scherm en probeer het opnieuw.', true],
  [/\b50[0234]\b|internal server error|bad gateway|service unavailable|gateway timeout/i,
    'De dienst heeft een storing. Probeer het over een paar minuten opnieuw.', true],
  [/^(StopIteration|\w+Error|\w+Exception|KeyError|TypeError|ValueError|AttributeError|IndexError)\b|'nonetype' object|object has no attribute|list index out of range|unsupported operand|invalid literal for|not subscriptable|is not iterable|positional argument|^onbekende fout$/i,
    'Er ging iets mis in het programma. Probeer het opnieuw; blijft het, stuur dan het logboek (m365-beheer-app-log.txt in je gebruikersmap) naar de app-beheerder.', true],
];

export function menselijk(tekst) {
  const t = String(tekst ?? '').trim();
  if (!t) return 'Er ging iets mis. Probeer het opnieuw.';
  for (const [re, zin, detail] of REGELS) {
    if (!re.test(t)) continue;
    // Een melding die de app al in gewone taal schreef (bijv. 'SharePoint weigert (403): ...') niet vervangen
    if (NL.test(t) && !/^(\w+Error|\w+Exception)\b/.test(t) && !/failed to fetch/i.test(t)) return t;
    const kort = t.length > 140 ? `${t.slice(0, 137)}...` : t;
    return detail ? `${zin} (Details: ${kort})` : zin;
  }
  return t;
}

/** Fout-object met een begrijpelijke tekst; de oorspronkelijke tekst staat in .techniek */
export function fout(tekst, extra) {
  return Object.assign(new Error(menselijk(tekst)), { techniek: String(tekst ?? '') }, extra || {});
}

// v2.157.1: fouten die de server als gegevens terugstuurt (ok, maar met error/errors/problem erin, bijv. per klant of per
// ticket in een bulkactie) ook in gewone taal. Loopt het antwoord tot 4 niveaus diep na; alleen tekst wordt vertaald.
const FOUTVELD = new Set(['error', 'problem', 'stockError', 'bundleError', 'fout', 'message_error']);
export function vertaalFouten(x, diepte = 0) {
  if (!x || typeof x !== 'object' || diepte > 4) return x;
  if (Array.isArray(x)) {
    for (let i = 0; i < x.length && i < 600; i++) if (x[i] && typeof x[i] === 'object') vertaalFouten(x[i], diepte + 1);
    return x;
  }
  for (const k of Object.keys(x)) {
    const v = x[k];
    if (FOUTVELD.has(k) && typeof v === 'string' && v) x[k] = menselijk(v);
    else if (k === 'errors' && Array.isArray(v)) x[k] = v.map((e) => (typeof e === 'string' ? menselijk(e) : vertaalFouten(e, diepte + 1)));
    else if (k === 'errors' && v && typeof v === 'object') { for (const e of Object.keys(v)) if (typeof v[e] === 'string') v[e] = menselijk(v[e]); }
    else if (v && typeof v === 'object') vertaalFouten(v, diepte + 1);
  }
  return x;
}

// v2.161: fout bij het aanmelden als nette melding op het inlogscherm: een titel, wat je nu kunt doen, en de technische tekst
// apart (inklapbaar, voor de app-beheerder). De Microsoft-codes (AADSTS...) komen uit de browserlogin via auth.py.
const LOGIN = [
  [/geannuleerd|access_denied|AADSTS65004|cancel/i, 'Inloggen is geannuleerd', 'Het browservenster is gesloten of je koos Annuleren. Klik op Nu aanmelden om het opnieuw te proberen.'],
  [/failed to fetch|networkerror|load failed|err_connection|verbinding met het programma/i, 'Geen verbinding met het programma', 'Justdata beheer reageert niet. Wacht even en probeer het opnieuw; blijft het, sluit het programma en start het opnieuw.'],
  [/timed? ?out|timeout|duurde te lang|verlopen voordat|flow in time|not complete .* in time/i, 'Het inloggen duurde te lang', 'Het browservenster bleef te lang open zonder dat het inloggen werd afgerond. Klik op Nu aanmelden en rond het inloggen in de browser af.'],
  [/AADSTS50020|AADSTS50177|AADSTS90072|geen toegang tot deze klant|niet bij Justdata/i, 'Dit account hoort niet bij Justdata', 'Log in met je Justdata-beheerdersaccount (je eigen account bij Justdata), niet met een account van een klant of een privéaccount.'],
  [/AADSTS50126|AADSTS50034|invalid username or password|onjuist wachtwoord/i, 'Gebruikersnaam of wachtwoord klopt niet', 'Controleer je gebruikersnaam en wachtwoord en probeer het opnieuw.'],
  [/AADSTS50053|AADSTS50057|locked|disabled|geblokkeerd|uitgeschakeld/i, 'Je account is geblokkeerd of uitgeschakeld', 'Neem contact op met de beheerder van Justdata om je account vrij te geven.'],
  [/AADSTS50055|AADSTS50173|password.*expired|wachtwoord.*verlopen/i, 'Je wachtwoord is verlopen', 'Wijzig je wachtwoord via office.com en meld daarna opnieuw aan.'],
  [/AADSTS5307\d|AADSTS53000|AADSTS53003|conditional access|voorwaardelijke toegang/i, 'Deze aanmelding wordt geblokkeerd door beleid', 'Het beveiligingsbeleid (voorwaardelijke toegang) staat deze aanmelding nu niet toe, bijvoorbeeld door je locatie of apparaat. Neem contact op met de beheerder.'],
  [/AADSTS50076|AADSTS50079|AADSTS50074|mfa|meervoudige|tweestaps/i, 'Extra controle (MFA) is niet afgerond', 'Rond de controle met de Authenticator-app of sms af in het browservenster en probeer het opnieuw.'],
  [/AADSTS700016|AADSTS7000215|app-registratie|appid/i, 'De koppeling met Microsoft ontbreekt', 'De app-registratie van Justdata beheer is niet gevonden. Neem contact op met de app-beheerder.'],
  [/AADSTS65001|consent|toestemming/i, 'Toestemming voor de app ontbreekt', 'Een beheerder van Justdata moet de app eerst toestemming geven. Neem contact op met de app-beheerder.'],
];
export function loginFout(tekst) {
  const t = String(tekst ?? '').trim();
  for (const [re, titel, uitleg] of LOGIN) if (re.test(t)) return { titel, uitleg, detail: t };
  return { titel: 'Inloggen is niet gelukt', uitleg: 'Probeer het opnieuw. Lukt het nog steeds niet, stuur dan de details hieronder naar de app-beheerder.', detail: t };
}
