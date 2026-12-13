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
  [/\b401\b|unauthori[sz]ed|invalid[_ ]token|token (is )?expired|invalid_grant/i,
    'De aanmelding of koppeling is verlopen. Meld opnieuw aan, of laat de app-beheerder de koppeling vernieuwen bij Instellingen.', true],
  [/\b403\b|forbidden|authorization_requestdenied|insufficient privileges|access (is )?denied/i,
    'Je hebt geen rechten voor deze actie. Bij een klant ligt dat meestal aan de GDAP-rollen: kijk in Microsoft 365 beheer bij de tegel "beperkte rechten" of deze klant ertussen staat.', true],
  [/\b404\b|not ?found|resource does not exist|request_resourcenotfound/i,
    'Dit bestaat niet (meer). Mogelijk is het net verwijderd of gewijzigd: vernieuw het scherm en probeer het opnieuw.', true],
  [/\b50[0234]\b|internal server error|bad gateway|service unavailable|gateway timeout/i,
    'De dienst heeft een storing. Probeer het over een paar minuten opnieuw.', true],
  [/^(\w+Error|\w+Exception|KeyError|TypeError|ValueError|AttributeError|IndexError)\b|'nonetype' object|object has no attribute|list index out of range|unsupported operand|invalid literal for|not subscriptable|is not iterable|positional argument|^onbekende fout$/i,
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
