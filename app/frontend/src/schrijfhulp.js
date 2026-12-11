// Schrijfhulp (v2.99): controleert lokaal, zonder AI en zonder tegoed, of een tekst in een ticket een goed verhaal naar de klant is.
// Geeft korte tips ("je kan er beter dit van maken") en waar het kan een verbeterde versie. Nooit blokkerend: de medewerker beslist.
// Soorten: klant (bericht aan de klant), oplossing (oplossing/afronden, de klant leest mee), notitie, tijd (omschrijving tijdregel).

// Vage of lege oplossingen die de klant niets zeggen
const VAAG = /^(alert|melding|opgelost|is opgelost|gedaan|klaar|done|fixed|fix|ok|oke|oké|n\.?v\.?t\.?|nvt|zie (ticket|notitie|hierboven|mail)|werkt( weer)?|werkt nu|afgehandeld|afgesloten|resolved|closed|solved|test|geen actie|geen|gesprek|gebeld|ticket|dubbel|-+|\.+|x+)$/i;

// Persoonlijke oordelen over de klant: horen niet in een ticket (de klant kan meelezen)
const OORDEEL = /\b(niet (erg |zo |echt )?(aardig|vriendelijk|behulpzaam|blij|tevreden|meewerkend)|onaardig|onvriendelijk|onbeschoft|brutaal|chagrijnig|boos|kwaad|ge[iï]rriteerd|vervelende? (man|vrouw|meneer|mevrouw|klant|gebruiker|figuur|type)|lastig(e)? (klant|man|vrouw|meneer|mevrouw|gebruiker)|zeurde?|zeurt|zeuren|gezeur|moeilijke (klant|man|vrouw|gebruiker)|dom(me)?|stom(me)?|idioot|irritant|onkundig|snapt (er )?(het |echt )?niets|begrijpt (er )?(het |echt )?niets|digibeet|kneus|sukkel|ongeduldig|onredelijk|arrogant|bot(te)? (man|vrouw|meneer|mevrouw))\b/i;

// Informeel taalgebruik, met een nette vervanging (leeg = weglaten)
const INFORMEEL = [[/\b(ff|effe|eventjes)\b/gi, ''], [/\bidd\b/gi, 'inderdaad'], [/\b(tnx|thx|thnx|thanks)\b/gi, 'bedankt'], [/\b(pls|plz|plez)\b/gi, 'graag'],
  [/\bmss\b/gi, 'misschien'], [/\bwss\b/gi, 'waarschijnlijk'], [/\bgwn\b/gi, 'gewoon'], [/\b(ofzo|of zo|enzo|en zo)\b/gi, ''], [/\b(lol|haha+|hihi|jeetje|shit|kut|verdorie|tering|kak)\b/gi, '']];

// Afkortingen die de klant niet kent: voluit schrijven
const AFKORTING = [[/\b(pw|ww|wachtw)\b/gi, 'wachtwoord'], [/\bgebr\b/gi, 'gebruiker'], [/\bi\.?v\.?m\.?(?=\s|$)/gi, 'in verband met'], [/\bm\.?b\.?t\.?(?=\s|$)/gi, 'met betrekking tot'],
  [/\bmvg\b/gi, 'Met vriendelijke groet'], [/\bo365\b/gi, 'Microsoft 365'], [/\bm365\b/gi, 'Microsoft 365'], [/\bw10\b/gi, 'Windows 10'], [/\bw11\b/gi, 'Windows 11'],
  [/\boutl\b/gi, 'Outlook'], [/\bnw\b/gi, 'nieuw'], [/\bevt\b/gi, 'eventueel'], [/\biig\b/gi, 'in ieder geval'], [/\bz\.?s\.?m\.?(?=\s|$)/gi, 'zo snel mogelijk'],
  [/\bi\.?p\.?v\.?(?=\s|$)/gi, 'in plaats van'], [/\bt\.?a\.?v\.?(?=\s|$)/gi, 'ter attentie van'], [/\bdmv\b/gi, 'door middel van'], [/\bgeb\b/gi, 'gebruiker']];

// Veelgemaakte spelfouten (Nederlands, IT-servicedesk)
const SPELLING = [['opgelosd', 'opgelost'], ['gebelt', 'gebeld'], ['geinstalleerd', 'geïnstalleerd'], ['geinstalleert', 'geïnstalleerd'], ['geïnstalleert', 'geïnstalleerd'],
  ['geupdate', 'geüpdatet'], ['geüpdate', 'geüpdatet'], ['geupdated', 'geüpdatet'], ['geüpdated', 'geüpdatet'], ['gereboot', 'opnieuw opgestart'], ['gerebooted', 'opnieuw opgestart'],
  ['probleen', 'probleem'], ['onstaan', 'ontstaan'], ['nogsteeds', 'nog steeds'], ['als nog', 'alsnog'], ['in iedergeval', 'in ieder geval'], ['vanavont', 'vanavond'],
  ['gemailt', 'gemaild'], ['ge-mailt', 'gemaild'], ['ge-maild', 'gemaild'], ['opgestard', 'opgestart'], ['ingelogt', 'ingelogd'], ['uitgelogt', 'uitgelogd'], ['gewijzigt', 'gewijzigd'],
  ['geïnformeert', 'geïnformeerd'], ['geinformeerd', 'geïnformeerd'], ['geinformeert', 'geïnformeerd'], ['gecontroleert', 'gecontroleerd'], ['geconfigureert', 'geconfigureerd'],
  ['geconfigureerd', 'geconfigureerd'], ['beeindigd', 'beëindigd'], ['email', 'e-mail'], ['emails', 'e-mails'], ['emailadres', 'e-mailadres'], ['mailadres', 'e-mailadres'],
  ['ge-reset', 'gereset'], ['geresett', 'gereset'], ['geresetted', 'gereset'], ['gedelete', 'verwijderd'], ['gedeleted', 'verwijderd'], ['geremoved', 'verwijderd'],
  ['gecheckt', 'gecontroleerd'], ['gechecked', 'gecontroleerd'], ['gefixt', 'opgelost'], ['gefixed', 'opgelost'], ['aangepast', 'aangepast'], ['vervolgends', 'vervolgens'],
  ['achtergelaten', 'achtergelaten'], ['wachtwoort', 'wachtwoord'], ['uitendelijk', 'uiteindelijk'], ['uiteindenlijk', 'uiteindelijk'], ['eigelijk', 'eigenlijk'],
  ['namenlijk', 'namelijk'], ['natuurlijke', 'natuurlijke'], ['opniew', 'opnieuw'], ['opnieuwe', 'opnieuw'], ['instaleren', 'installeren'], ['geinstaleerd', 'geïnstalleerd'],
  ['toegevoegt', 'toegevoegd'], ['verwijdert', 'verwijderd'], ['ontvangt', 'ontvangt']].filter(([a, b]) => a !== b);

// Afkortingen die in hoofdletters horen (niet als 'schreeuwen' tellen)
const ACRONIEM = new Set(('MFA VPN DNS SPF DKIM DMARC EDR SIEM SOC PC CPU RAM SSD HDD USB OST PST UPN URL PDF CSV SLA BCDR RMM WIFI LAN WAN NAS API SMTP IMAP POP3 HTTPS HTTP SSL TLS '
  + 'BIOS UEFI TPM DHCP NTFS SMB RDP SSO SAML GDAP AVG ICT KPN ODIDO VOIP SIM PIN IBAN BTW KVK NEN ISO AZURE ENTRA INTUNE TEAMS EXCEL WORD XML JSON OAUTH ADFS AAD WSUS LTSC MDM MAM APN '
  + 'SAAS IAAS CRM ERP HTML OTP').split(' '));

const PRODUCT = [[/\boutlook\b/g, 'Outlook'], [/\bteams\b/g, 'Teams'], [/\bwindows\b/g, 'Windows'], [/\bonedrive\b/gi, 'OneDrive'], [/\bsharepoint\b/gi, 'SharePoint'],
  [/\bexcel\b/g, 'Excel'], [/\bintune\b/g, 'Intune'], [/\bautopilot\b/g, 'Autopilot'], [/\bauthenticator\b/g, 'Authenticator'], [/\bost\b/g, 'OST-bestand'], [/\bpst\b/g, 'PST-bestand']];

const zinnen = (t) => t.split(/(?<=[.!?])\s+|\n+/).map((x) => x.trim()).filter(Boolean);
const woorden = (t) => (t.match(/[A-Za-zÀ-ÿ0-9]+/g) || []);

function vervangAlles(t, lijst) {
  let uit = t;
  for (const [re, w] of lijst) uit = uit.replace(re, w);
  return uit;
}

function spelling(t) {
  const gevonden = [];
  let uit = t;
  for (const [fout, goed] of SPELLING) {
    const re = new RegExp(`(^|[^A-Za-zÀ-ÿ-])(${fout.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})(?=[^A-Za-zÀ-ÿ]|$)`, 'gi');
    if (re.test(uit)) {
      gevonden.push([fout, goed]);
      uit = uit.replace(re, (m, voor, w) => voor + (w[0] === w[0].toUpperCase() ? goed[0].toUpperCase() + goed.slice(1) : goed));
    }
  }
  return [uit, gevonden];
}

function netjes(t) {
  return t.replace(/[ \t]{2,}/g, ' ').replace(/\s+([,.!?;:])/g, '$1').replace(/([,.!?;:])(?=[A-Za-zÀ-ÿ])/g, '$1 ')
    .replace(/(^|[.!?]\s+|\n)([a-zà-ÿ])/g, (m, voor, l) => voor + l.toUpperCase()).replace(/ ,/g, ',').trim();
}

// Geeft { punten: [{k, t}], voorstel } (voorstel = verbeterde tekst of null). k: 'vaag' | 'oordeel' | 'toon' | 'afkorting' | 'spelling' | 'vorm'
export function controleer(tekst, soort = 'notitie') {
  const t = String(tekst || '').trim();
  const punten = [];
  if (t.length < 2) return { punten, voorstel: null };
  const naarKlant = soort === 'klant' || soort === 'oplossing';
  const kaal = t.replace(/[.!?,;:]+$/g, '').trim();

  if (naarKlant && VAAG.test(kaal)) {
    punten.push({ k: 'vaag', t: `"${kaal}" zegt de klant niets. Beschrijf kort wat er aan de hand was, wat je hebt gedaan en wat het resultaat is. Bijvoorbeeld: "De melding over de mislukte back-up is onderzocht: de back-upagent was gestopt. De agent is opnieuw gestart en de back-up van vannacht is geslaagd."` });
  } else if (naarKlant && woorden(t).length < 6) {
    punten.push({ k: 'vaag', t: 'Wat kort voor de klant. Een goede oplossing vertelt in een of twee zinnen wat het probleem was, wat je hebt gedaan en of het nu weer werkt.' });
  }

  let v = t;
  const oordeelZinnen = zinnen(t).filter((z) => OORDEEL.test(z));
  if (oordeelZinnen.length) {
    punten.push({ k: 'oordeel', t: `Persoonlijke indrukken over de klant ("${oordeelZinnen[0].slice(0, 60)}${oordeelZinnen[0].length > 60 ? '...' : ''}") horen niet in het ticket: de klant kan het lezen. Beschrijf alleen de feiten, bijv. "Gebruiker gebeld; we hebben afgesproken morgen verder te kijken." Iets intern melden? Bespreek het met je leidinggevende.` });
    v = zinnen(v).map((z) => (OORDEEL.test(z) ? z.split(/\s*[,;]\s*|\s+(?:en|maar)\s+/).filter((d) => d && !OORDEEL.test(d)).join(', ') : z))
      .filter(Boolean).map((z) => (/[.!?]$/.test(z) ? z : `${z}.`)).join(' ');
  }

  const informeel = INFORMEEL.filter(([re]) => { re.lastIndex = 0; return re.test(v); });
  if (informeel.length && soort !== 'tijd') {
    const vb = (v.match(informeel[0][0]) || [''])[0];
    punten.push({ k: 'toon', t: `Informeel taalgebruik ("${vb}") maakt het minder professioneel. Schrijf zakelijk en vriendelijk.` });
    v = vervangAlles(v, informeel);
  }

  if (/!{2,}/.test(v)) { punten.push({ k: 'toon', t: 'Meerdere uitroeptekens komen onvriendelijk of gehaast over. Een punt is genoeg.' }); v = v.replace(/!{2,}/g, '.'); }
  const groot = woorden(v).filter((w) => w.length >= 4 && w === w.toUpperCase() && /[A-Z]/.test(w) && !ACRONIEM.has(w));
  if (groot.length >= 2) {
    punten.push({ k: 'toon', t: 'Hele woorden in hoofdletters lezen als schreeuwen. Gebruik gewone letters.' });
    v = v.replace(/[A-Za-zÀ-ÿ0-9]+/g, (w) => (groot.includes(w) ? w.toLowerCase() : w));
  }

  if (naarKlant) {
    const afk = AFKORTING.filter(([re]) => { re.lastIndex = 0; return re.test(v); });
    if (afk.length) {
      const vb = (v.match(afk[0][0]) || [''])[0];
      punten.push({ k: 'afkorting', t: `Schrijf afkortingen voluit ("${vb}" wordt "${afk[0][1]}"): de klant kent ze niet.` });
      v = vervangAlles(v, afk);
    }
  }

  const [gespeld, fouten] = spelling(v);
  if (fouten.length) {
    punten.push({ k: 'spelling', t: `Spelling: ${fouten.slice(0, 3).map(([a, b]) => `"${a}" wordt "${b}"`).join(', ')}.` });
    v = gespeld;
  }
  const MAG = new Set(['dat', 'die', 'had', 'is', 'was']);
  const dubbel = (v.match(/\b(\w{2,})\s+\1\b/gi) || []).filter((m) => !MAG.has(m.split(/\s+/)[0].toLowerCase()));
  if (dubbel.length) {
    punten.push({ k: 'spelling', t: `Er staat een woord dubbel ("${dubbel[0]}").` });
    v = v.replace(/\b(\w{2,})\s+\1\b/gi, (m, w) => (MAG.has(w.toLowerCase()) ? m : w));
  }

  if (soort !== 'tijd' && t.length >= 20) {
    const zonderPunt = !/[.!?)]$/.test(t) && !/\n\s*[-*\d]/.test(t);
    const kleineLetter = /^[a-zà-ÿ]/.test(t);
    if (naarKlant && (zonderPunt || kleineLetter)) punten.push({ k: 'vorm', t: 'Begin met een hoofdletter en sluit af met een punt; dat leest netter voor de klant.' });
  }
  v = vervangAlles(v, PRODUCT);
  v = netjes(v);
  if (soort !== 'tijd' && naarKlant && v && !/[.!?)]$/.test(v) && !/\n\s*[-*\d]/.test(v)) v += '.';
  if (!punten.some((p) => p.k !== 'vorm')) return { punten: [], voorstel: null };
  const voorstel = v && v !== t && woorden(v).length >= 2 ? v : null;
  return { punten, voorstel };
}

// Spellingscontrole van het systeem (Nederlands, v2.103.3): alleen in tekstvakken voor zinnen (textarea), niet in zoek-, naam- of
// adresvelden (daar gaf het rode lijnen onder namen). Rechtsklik in een tekstvak = suggesties van de spellingscontrole; buiten tekstvakken
// en zonder geselecteerde tekst geen browsermenu (Terug/Vernieuwen/Afdrukken horen niet in de app).
if (typeof document !== 'undefined') {
  const bewerkbaar = (el) => !!el && (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT' || el.isContentEditable);
  document.addEventListener('focusin', (e) => {
    const el = e.target;
    if (!el) return;
    if (el.tagName === 'TEXTAREA' || el.isContentEditable) {
      if (el.getAttribute('spellcheck') === 'false' || el.readOnly) return;
      el.spellcheck = true;
      if (!el.lang) el.lang = 'nl';
    } else if (el.tagName === 'INPUT' && !el.hasAttribute('spellcheck')) el.spellcheck = false;
  }, { passive: true });
  document.addEventListener('contextmenu', (e) => {
    if (e.defaultPrevented) return;
    const el = e.target;
    if (bewerkbaar(el) || (el?.closest && el.closest('textarea,input,[contenteditable="true"]'))) return;
    if (String(window.getSelection?.() || '').trim()) return;
    e.preventDefault();
    import('./kopieren.js').then((m) => m.kopieMenu(e));   // knoppen, chips en kolomkoppen: 'Kopiëren' (v2.130.1)
  });
}
