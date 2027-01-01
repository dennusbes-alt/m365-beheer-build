"""Datto EDR-meldingen duiden (v2.170): wat speelt er echt, hoe zeker is dat en wat is de ene volgende stap.

Waarom: collega's wisten niet of een melding echt was en gingen zelf op computers in processen kijken. EDR-regels slaan ook steeds vaker aan op
AI-programma's (Claude, Cursor, Codex, ...), omdat die net als een aanvaller opdrachten uitproberen. Dit onderdeel combineert:
- Datto EDR: dreigingsnaam, regel, volledige opdrachtregel, stamboom van programma's, eigenaar, reputatie, eerdere en gelijke meldingen;
- Datto RMM: wie er werkte, of het programma in de softwarelijst staat, en een controle op de computer zelf die alleen leest
  (component 'Justdata EDR-controle': handtekening, herkomst, draait het nog, wie startte het).

Regels waar niet aan getornd wordt:
- Een zwaar teken (wachtwoorden uitlezen, back-ups wissen, beveiliging uitzetten, ...) wint ALTIJD van een geruststellend teken, ook bij een bekend
  AI-programma: dan kijkt de tweede lijn. Een aanvaller kan ook via zo'n programma werken.
- Een naam of map alleen maakt iets nooit veilig: een aanvaller noemt zijn programma ook claude.exe. Zonder gecontroleerde handtekening is het
  hoogstens 'waarschijnlijk'.
- De app grijpt nooit zelf in en handelt nooit zelf af: hij wijst een stap aan en vult de tekst in, de collega klikt."""
from __future__ import annotations

import base64
import binascii
import json
import logging
import re
import time
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
COMPONENT = 'Justdata EDR-controle'
SCRIPT = 'Justdata-EDR-controle.ps1'
_GELOGD: set = set()
_SOFT: dict = {}

# ---------------------------------------------------------------- wat er in de opdracht gebeurt
# (patroon, wat het betekent, is het ook gewoon beheerwerk?) Zwaar: altijd naar de tweede lijn.
ZWAAR = [
    (r'sekurlsa|mimikatz|lsadump|comsvcs(\.dll)?["\']?[ ,]+(#?\+?\d+|minidump)|procdump\S*\s.*lsass|\blsass(\.exe)?\b.*(dump|\.dmp)', 'Het probeert wachtwoorden uit het geheugen van Windows te halen.'),
    (r'reg(\.exe)?["\']?\s+save\s+["\']?hklm\\(sam|security|system)|ntds\.dit|\\config\\sam\b', 'Het probeert de wachtwoordendatabase van Windows te kopiëren.'),
    (r'vssadmin\S*\s+(delete|resize)|shadowcopy\s+delete|win32_shadowcopy.*delete|wbadmin\S*\s+delete|recoveryenabled\s+no', 'Het wist of blokkeert herstelpunten en back-ups. Dat doet gijzelsoftware vlak voor het versleutelen.'),
    (r'set-mppreference\b.*-disable|add-mppreference\b.*-exclusion|(stop|sc|net)\S*\s+.*(windefend|dattoav|sense\b|huntagent)|disableantispyware', 'Het probeert de beveiliging uit te zetten of te omzeilen.'),
    (r'net1?(\.exe)?["\']?\s+(user|localgroup|group)\b.*/add|add-localgroupmember|new-localuser', 'Het maakt een gebruiker aan of geeft iemand beheerrechten.'),
    (r'wevtutil(\.exe)?["\']?\s+cl\b|clear-eventlog|fsutil\S*\s+usn\s+deletejournal', 'Het wist logboeken. Dat doet iemand die zijn sporen wil uitwissen.'),
    (r'\bsecurity\s+(dump-keychain|export\b)', 'Het haalt opgeslagen wachtwoorden uit de sleutelhanger van de Mac.'),
    (r'login data\b|\\(cookies|key4\.db|logins\.json)\b|protecteddata\]?::unprotect|cryptunprotectdata', 'Het leest opgeslagen wachtwoorden of cookies van de browser.'),
    (r'mshta(\.exe)?["\']?\s+(https?:|javascript:|vbscript:)|rundll32\S*\s+javascript:|regsvr32\S*\s.*(/i:https?|scrobj)', 'Het start code van internet via een omweg. Dat is een bekende truc van aanvallers.'),
    (r'\b(ba|z)?sh\s+-i\b[^\n]{0,200}/dev/tcp/|\bnc(at)?(\.exe)?\s[^\n|;]{0,200}\s-e\s+\S*(sh|cmd|powershell|pwsh)\b|\bsocat\b[^\n]{0,200}\bexec:|sockets\.tcpclient[\s\S]{0,900}getstream[\s\S]{0,1500}(iex|invoke-expression)',
     'Het geeft iemand van buitenaf de besturing over de computer.'),
    (r'\bpsexec|invoke-(mimikatz|bloodhound|smbexec|wmiexec|kerberoast)|rubeus|cobalt\s*strike|meterpreter|sharphound', 'Het is een hulpmiddel waarmee aanvallers naar andere computers gaan.'),
]
LET_OP = [
    (r'-e(nc|ncodedcommand|c)?\s+[A-Za-z0-9+/=]{40,}|frombase64string', 'De opdracht is gecodeerd, dus niet direct te lezen. Aanvallers doen dat, maar installatieprogramma\'s en AI-programma\'s ook.'),
    (r'(iex|invoke-expression)\b|downloadstring|downloadfile|invoke-webrequest|\biwr\b|\bcurl(\.exe)?\s|certutil\S*\s.*-urlcache|bitsadmin|start-bitstransfer', 'De opdracht haalt iets op van internet.'),
    (r'schtasks\S*\s+/create|register-scheduledtask|currentversion\\run\b|\\start menu\\programs\\startup|new-service\b|\bsc(\.exe)?\s+create', 'Het zorgt dat iets vanzelf meestart met de computer.'),
    (r'-w(indowstyle)?\s+hidden|createnowindow', 'Het draait onzichtbaar voor de gebruiker.'),
    (r'\bsecurity\s+find-(generic|internet)-password\b(?![^\n]*claude code-credentials)', 'Het leest een wachtwoord uit de sleutelhanger van de Mac.'),
    (r'\b(whoami|systeminfo|nltest|net1?(\.exe)?\s+(view|group|accounts)|quser|arp\s+-a|get-aduser|get-adcomputer)\b', 'Het vraagt gegevens op over de computer, de gebruiker of het netwerk.'),
]
# dezelfde signalen, maar dan in de naam van de regel of de MITRE-techniek: Datto geeft niet altijd de opdrachtregel mee
ZWAAR_NAAM = [
    (r'credential|lsass|mimikatz|dpapi|password|ntds|kerberoast|\bsam\b.*(dump|hive)', 'De regel van Datto gaat over het stelen van wachtwoorden.'),
    (r'shadow ?cop|backup.*(delet|destr)|inhibit.*recovery', 'De regel van Datto gaat over het wissen van back-ups.'),
    (r'\bimpact\b', 'Datto deelt de regel in bij dingen die schade kunnen aanrichten.'),
    (r'web ?shell|cobalt|beacon|command[ _-]and[ _-]control|\bc2\b|exfiltrat|reverse shell', 'De regel van Datto gaat over contact met een aanvaller.'),
    (r'lateral|psexec|pass[- ]the[- ]hash', 'De regel van Datto gaat over het overspringen naar andere computers.'),
    (r'(disabl|tamper|impair).*(defender|antivirus|security|edr|firewall)|(defender|antivirus|security|edr).*(disabl|tamper)', 'De regel van Datto gaat over het uitzetten van de beveiliging.'),
]
CONTACT = ZWAAR_NAAM[3][1]
# 'Suspicious Arguments - C2' slaat aan op bijna elke opdracht van Claude Code (ruim 200 open op een laptop, 1-1-2027). Die regelnaam telt bij een herkend
# AI-programma alleen nog als de opdracht zelf een tunnel of een omweg naar buiten maakt
TUNNEL = (r'/dev/(tcp|udp)/|\b(ssh|plink)(\.exe)?\b[^\n;|]{0,300}\s-(?-i:[a-zA-Z]*[RD])\s*\S*\d|\b(chisel|ngrok|frpc|ligolo|gost|dnscat\w*|iodine)(\.exe)?\b|cloudflared\S*\s+(tunnel|access)|socks[45]?[ah]?(://|\s|=|-)|'
          r'\b(tor|nc|ncat|socat)(\.exe)?\s+-|\.onion\b|netsh\S*\s+interface\s+portproxy')
MAX_OPDRACHT = 33000   # langer kan een opdracht in Windows niet zijn; is hij op een ander systeem toch langer, dan is niet alles gelezen
MAX_GELEZEN = 40000    # zoveel ontcijferde tekst wordt bekeken; meer = niet alles gelezen
ACCOUNT = ZWAAR[4][1]
# deze patronen zijn traag op heel lange opdrachten; zonder een van deze woorden kunnen ze nooit raak zijn
NODIG = {ZWAAR[0][1]: r'sekurlsa|mimikatz|lsadump|dump|dmp|comsvcs', ZWAAR[3][1]: r'disable|exclusion|windefend|dattoav|sense|huntagent'}
# programma's die nooit zelf een account horen te maken: dan is het geen collega die een computer inricht
NOOIT_ACCOUNT = r'(^|[\\/])(w3wp|httpd|nginx|tomcat\w*|php[\w-]*|sqlservr|mysqld|winword|excel|outlook|olk|powerpnt|msaccess|wscript|cscript|mshta|acrord32|acrobat)(\.exe)?$'
# programma's die zelf altijd in orde zijn maar alles kunnen uitvoeren: hun handtekening of hash zegt niets over wat ermee gebeurde
TOLK = r'^(powershell|powershell_ise|pwsh|cmd|wscript|cscript|mshta|rundll32|regsvr32|wmic|certutil|msbuild|installutil|bitsadmin|python\w*|py|node|bash|wsl|java\w*|curl|msiexec|schtasks|reg|net1?|explorer|svchost|zsh|sh|dash|osascript|security|ssh|git|xargs)(\.exe)?$'
# waar de regel van Datto over gaat, in gewone taal: de naam van de regel zegt een medewerker niets
REGEL_NL = [
    (r'wallpaper|deface', 'het veranderen van de bureaubladachtergrond. Gijzelsoftware doet dat ook, om een losgeldbrief te tonen. Een script dat de achtergrond instelt of opvraagt, geeft dezelfde melding'),
    (r'encod|obfusc|base64', 'een opdracht die niet direct leesbaar is'),
    (r'discover|enumerat|recon|whoami|system info', 'het opvragen van gegevens over de computer of het netwerk'),
    (r'keychain|credential|password|lsass|dpapi', 'toegang tot opgeslagen wachtwoorden'),
    (r'download|curl|wget|transfer|web request', 'iets ophalen van internet'),
    (r'schedul|persist|startup|run key|autorun', 'iets dat vanzelf meestart met de computer'),
    (r'firewall|netsh', 'het aanpassen van de firewall'),
    (r'delet|indicator removal|file removal|clear', 'het verwijderen van bestanden of sporen'),
    (r'script|powershell|command.*interpret|execution', 'het uitvoeren van een script of opdracht'),
]
# threatName in data is bij echte meldingen een rapportcijfer van Datto, geen virusnaam
RAPPORT = {'good': 'goed bekend', 'low risk': 'laag risico', 'unknown': 'onbekend', 'suspicious': 'verdacht', 'probably good': 'waarschijnlijk goed', 'verified good': 'goed bekend', 'questionable': 'twijfelachtig'}
# dreigingssoorten (h_edruitleg.SOORT) die nooit 'waarschijnlijk vals alarm' mogen heten
ERNSTIG = {'ransomware', 'achterdeur (backdoor)', 'worm', 'hacktool', 'dropper', 'exploit'}

# ---------------------------------------------------------------- AI-programma's
# (naam, programma, mappen waar het hoort te staan, uitgever in de handtekening, naam in de softwarelijst van Datto RMM)
AI = [
    ('Claude', r'^claude(\.exe)?$', r'\\anthropicclaude\\|\\windowsapps\\claude_|\\\.local\\bin\\claude(\.exe)?$|\\\.local\\share\\claude\\|\\@anthropic-ai\\claude-code|\\claude(-data)?\\(claude_\w+\\)?claude-code\\|'
     r'\\\.(vscode|vscode-insiders|vscode-server|cursor|windsurf)\\extensions\\anthropic\.claude-code-|\\\.claude\\(local|downloads)\\|\\claude\.app\\contents\\|\\caskroom\\claude(-code)?\\', r'anthropic', r'^claude\b'),
    ('ChatGPT', r'^chatgpt(\.exe)?$', r'\\windowsapps\\openai\.|\\chatgpt\.app\\contents\\', r'openai|microsoft corporation', r'^chatgpt\b'),
    ('Codex', r'^codex(-[\w-]+)?(\.exe)?$', r'\\windowsapps\\openai\.|\\@openai\\codex|\\\.codex\\|\\codex\.app\\contents\\|\\caskroom\\codex\\|\\extensions\\openai\.chatgpt-', r'openai', r'^codex\b'),
    ('Cursor', r'^cursor(\.exe)?$', r'\\programs\\cursor\\|\\cursor\.app\\contents\\', r'anysphere|cursor', r'^cursor\b'),
    ('Windsurf', r'^windsurf(\.exe)?$', r'\\programs\\windsurf\\|\\windsurf\.app\\contents\\', r'exafunction|codeium|cognition', r'^windsurf\b'),
    ('Microsoft Copilot', r'^(copilot|m365copilot|mscopilot)\.exe$', r'\\windowsapps\\microsoft\.(copilot|microsoftofficehub|windows\.ai)', r'microsoft', r'^(microsoft )?(365 )?copilot\b'),
    ('GitHub Copilot', r'^copilot(-[\w-]+)?(\.exe)?$', r'\\github\.copilot|\\@github\\copilot|\\github copilot', r'github|microsoft', r'^github copilot\b'),
    ('Ollama', r'^ollama( app)?(\.exe)?$', r'\\programs\\ollama\\|\\ollama\.app\\contents\\', r'ollama', r'^ollama\b'),
    ('LM Studio', r'^lm studio(\.exe)?$', r'\\lm[ -]?studio\\', r'element labs', r'^lm studio\b'),
    ('Perplexity', r'^(perplexity|comet)(\.exe)?$', r'\\programs\\perplexity\\|\\perplexity\\', r'perplexity', r'^(perplexity|comet)\b'),
    ('Grok', r'^grok( bot)?(\.exe)?$', r'\\programs\\grok( bot)?\\', r'x\.?ai\b', r'^grok\b'),
    ('Gemini', r'^gemini(\.exe)?$', r'\\@google\\gemini-cli\\|\\gemini\.app\\contents\\', r'google', r'^(google )?gemini\b'),
    ('Antigravity', r'^antigravity(\.exe)?$', r'\\programs\\antigravity\\|\\antigravity\.app\\contents\\', r'google', r'^(google )?antigravity\b'),
    ('Kiro', r'^kiro(\.exe)?$', r'\\programs\\kiro\\|\\kiro\.app\\contents\\', r'amazon', r'^kiro\b'),
    ('OpenCode', r'^opencode(\.exe)?$', r'\\\.opencode\\bin\\|\\opencode-ai\\|\\opencode\.app\\contents\\', r'anomaly|opencode', r'^opencode\b'),
    ('Jan', r'^jan(\.exe)?$', r'\\programs\\jan\\|\\jan\.app\\contents\\', r'menlo|homebrew computer', r'^jan\b'),
]
# kenmerken die een AI-programma zelf in zijn opdrachten zet (gezien op 1-1-2027 bij Claude Code op Windows). Nodig omdat Datto maar drie programma's diep
# kijkt: bij Claude > bash > bash > powershell is Claude zelf al buiten beeld. Na te maken, dus nooit 'bevestigd' en een zwaar teken wint altijd.
SPOOR = [
    ('Claude', r'[\\/]\.claude[\\/]shell-snapshots[\\/]snapshot-|claude_code_shell_launcher_script|__claudecodescript|find-generic-password\b[^\n]*claude code-credentials', 'de opdracht gebruikt een eigen hulpbestand van Claude Code'),
    *((n, r'node_modules[\\/]' + p + r'[\\/]', f'de opdracht start een onderdeel van {n}') for n, p in (
        ('Claude', r'@anthropic-ai[\\/]claude-code'), ('Codex', r'@openai[\\/]codex'), ('Gemini', r'@google[\\/]gemini-cli'), ('GitHub Copilot', r'@github[\\/]copilot'), ('OpenCode', r'opencode-ai'))),
]
# hier zet een aanvaller een nagemaakt programma neer
VREEMD = r'\\users\\public\\|\\(temp|tmp|downloads|perflogs|recycler|\$recycle\.bin)\\|^[a-z]:\\[^\\]+$|^[a-z]:\\programdata\\[^\\]+$|\\startup\\'
# onderdelen van ons eigen beheer: Datto RMM voert scripts uit vanuit deze mappen
BEHEER = r'^[a-z]:\\(program files( \(x86\))?\\centrastage|programdata\\centrastage|program files( \(x86\))?\\datto\b)'
GEWONE_MAP = r'^[a-z]:\\(program files( \(x86\))?|windows\\(system32|syswow64|winsxs))\\'


# ---------------------------------------------------------------- feiten uit Datto EDR
def _naam(pad: str) -> str:
    return re.split(r'[\\/]', str(pad or '').strip().strip('"'))[-1]


def _eerste(plat: dict, patroon: str) -> str:
    for k, w in plat.items():
        if re.search(patroon, k, re.I) and isinstance(w, str) and w.strip():
            return w.strip()
    return ''


def _keten(ruw) -> list[dict]:
    """De stamboom van programma's uit de ruwe melding: [{name, path, cmd}], van oud naar nieuw zoals Datto hem geeft. De vorm is niet
    gedocumenteerd: daarom elke lijst of geneste ouder met een proces erin."""
    uit: list[dict] = []
    gezien: set = set()

    def knoop(d: dict) -> None:
        laag = {str(k).lower(): v for k, v in d.items()}
        pad = next((str(laag[k]) for k in ('path', 'processpath', 'imagepath', 'image', 'executablepath', 'fullpath') if isinstance(laag.get(k), str) and laag[k]), '')
        naam = next((str(laag[k]) for k in ('processname', 'name', 'filename', 'process') if isinstance(laag.get(k), str) and laag[k]), '')
        cmd = next((str(laag[k]) for k in ('commandline', 'cmdline', 'command', 'cmd') if isinstance(laag.get(k), str) and laag[k]), '')
        if (pad or cmd or naam.lower().endswith('.exe')) and (pad, naam, cmd) not in gezien and len(uit) < 25:
            gezien.add((pad, naam, cmd))
            uit.append({'name': (_naam(pad) or naam)[:120], 'path': pad[:400], 'cmd': cmd[:MAX_OPDRACHT]})

    def loop(w, sleutel: str, diep: int, boom: bool) -> None:
        if diep > 7 or len(uit) >= 25:
            return
        if isinstance(w, str) and w[:1] in '{[' and len(w) < 200000:
            try:
                w = json.loads(w)
            except ValueError:
                return
        in_boom = boom or bool(re.search(r'tree|parent|ancest|child|process(es)?$|lineage', sleutel, re.I))
        if isinstance(w, dict):
            if in_boom:
                knoop(w)
            for k, v in w.items():
                if isinstance(v, (dict, list, str)):
                    loop(v, str(k), diep + 1, in_boom)
        elif isinstance(w, list):
            for v in w[:40]:
                if isinstance(v, (dict, list)):
                    loop(v, sleutel, diep + 1, in_boom)
    loop({k: v for k, v in (ruw or {}).items() if isinstance(v, (dict, list)) or (isinstance(v, str) and v[:1] in '{[')}, '', 0, False)
    return uit if len(uit) > 1 else _keten_los(ruw) or uit


def _keten_los(ruw) -> list[dict]:
    """Zo stuurt Datto EDR het echt (gezien 1-1-2027): geen stamboom, maar losse velden in data: grandParentProcessPath/-Name/-CommandLine,
    parentProcess... en het programma zelf. Van oud naar nieuw."""
    d = (ruw or {}).get('data')
    if isinstance(d, str) and d[:1] == '{':
        try:
            d = json.loads(d)
        except ValueError:
            return []
    laag = {str(k).lower(): v.strip() for k, v in d.items() if isinstance(v, str) and v.strip()} if isinstance(d, dict) else {}
    uit = []
    for voor in ('grandparent', 'parent', ''):
        pad = laag.get(voor + 'processpath') or ('' if voor else laag.get('path', ''))
        naam = laag.get(voor + 'processname') or ('' if voor else laag.get('name', '') if laag.get('name', '').lower().endswith('.exe') else '')
        cmd = laag.get(voor + 'commandline', '')
        if pad or naam or cmd:
            uit.append({'name': (_naam(pad) or naam)[:120], 'path': (pad or naam)[:400], 'cmd': cmd[:MAX_OPDRACHT]})
    return uit if len(uit) > 1 else []


def soort_bron(a: dict) -> str:
    """'av' (antivirus), 'regel' (gedragsregel), 'correlatie', 'dns' of 'ransom'. Een exclusion werkt alleen bij 'av'."""
    bron = f"{a.get('source') or ''} {a.get('sourceType') or ''} {a.get('type') or ''}".lower()
    return ('ransom' if re.search(r'ransom|rwd', bron) else 'dns' if re.search(r'\bdns\b', bron) else 'correlatie' if 'correl' in bron
             else 'regel' if a.get('ruleId') and not a.get('threat')
             else 'av' if a.get('threat') and re.search(r'av\b|epp|antivirus|defender', bron) else 'regel' if re.search(r'rule|behav|edr|extension|reputation', bron)
             else 'av' if a.get('threat') or re.search(r'av\b|epp|antivirus|defender', bron) else 'regel')


def _als_tekst(code: str) -> str:
    """Tekst uit een base64-code (gewone tekst of de schrijfwijze van Windows), of '' als het geen leesbare tekst is (programma, ingepakt, afgekapt)."""
    try:
        ruw = base64.b64decode(re.sub(r'\s', '', code), validate=True)
    except (ValueError, binascii.Error):
        return ''
    for vorm in ('utf-8', 'utf-16-le'):
        try:
            s = ruw.decode(vorm)
        except UnicodeDecodeError:
            continue
        if s and sum(x.isprintable() or x in '\r\n\t' for x in s) >= 0.97 * len(s):
            return s
    return ''


def _vaste_codes(s: str, buiten: bool = False) -> tuple[list[str], bool]:
    """FromBase64String met een code die in de opdracht zelf staat (direct of via een variabele die een keer gevuld wordt): (de teksten, is alles gelukt)."""
    if buiten:
        s = re.sub(r'frombase64string\s*\(\s*\$[\w:]+\s*\)', '', s, flags=re.I)
    n = len(re.findall(r'frombase64string', s, re.I))
    if not n:
        return [], True
    uit = []
    for m in re.finditer(r'frombase64string\s*\(\s*(?:(["\'])([A-Za-z0-9+/=\s]+)\1|\$(\w+))\s*\)', s, re.I):
        code = m[2]
        if m[3]:
            keer = re.findall(r'\$' + m[3] + r'\s*[-+*/]?=(?!=)', s, re.I)
            vast = re.findall(r'\$' + m[3] + r'\s*=\s*(["\'])([A-Za-z0-9+/=\s]+)\1', s, re.I)
            code = vast[0][1] if len(keer) == len(vast) == 1 else ''
        if tekst := _als_tekst(code or ''):
            uit.append(tekst)
    return uit, len(uit) == n and not re.search(r'-bxor|gzipstream|deflatestream', s, re.I)


def leesbaar(opdracht: str, buiten: bool = False) -> tuple[str, bool]:
    """Gecodeerde PowerShell-opdrachten leesbaar maken, ook als er een laag onder zit: (de leesbare tekst, is alles gelukt). Lukt het niet (afgekapt of een
    andere vorm), dan is de opdracht NIET beoordeeld en mag de duiding dus nooit geruststellen. buiten = een code in een variabele overslaan."""
    uit, alles, rij = [], True, [str(opdracht or '')]
    for diep in range(5):
        nieuw = []
        for s in rij:
            x, ok = _laag(s, diep)
            y, ok2 = _vaste_codes(s, buiten)
            alles = alles and ok and ok2
            nieuw += [q for q in dict.fromkeys([*x, *y]) if q not in uit and q not in nieuw]
        uit += nieuw
        rij = nieuw
        if not rij:
            break
    else:
        alles = False   # na vijf lagen nog niet klaar
    tekst = '\n'.join(uit)
    return tekst[:MAX_GELEZEN], alles and len(tekst) <= MAX_GELEZEN


def _laag(opdracht: str, diep: int) -> tuple[list[str], bool]:
    """Een laag '-EncodedCommand' lezen. In een ontcijferde tekst (diep > 0) tellen alleen langere codes."""
    uit, alles = [], True
    ps = diep or re.search(r'powershell|pwsh|(^|\s)-e(nc\w*|c)\s', opdracht, re.I)
    for m in re.finditer(r'(?:^|\s)[-/]e(?:n|nc|nco\w*|c)?\s+["\']?([A-Za-z0-9+/=.]{%d,})' % (20 if diep else 6), opdracht, re.I) if ps else ():
        if not re.search(r'[A-Z]', m[1]):   # 'grep -e patroon': gecodeerde PowerShell heeft altijd hoofdletters
            continue
        try:
            s = base64.b64decode(m[1] + '=' * (-len(m[1]) % 4), validate=True).decode('utf-16-le')
        except (ValueError, binascii.Error, UnicodeDecodeError):
            alles = False   # vaak afgekapt door Datto: het begin is dan wel te lezen en telt mee, maar het oordeel blijft open
            begin = re.match(r'[A-Za-z0-9+/]*', m[1])[0]
            try:
                s = base64.b64decode(begin[:len(begin) // 8 * 8]).decode('utf-16-le', 'ignore')
            except (ValueError, binascii.Error):
                continue
            if len(s) >= 12 and sum(32 <= ord(x) < 127 or x in '\r\n\t' for x in s) >= 0.9 * len(s):
                uit.append(s)
            continue
        if '...' in m[1] or not s or sum(32 <= ord(x) < 127 or x in '\r\n\t' for x in s) < 0.9 * len(s):
            alles = False
        else:
            uit.append(s)
            if len(m[1]) % 4:   # PowerShell weigert een code zonder de juiste lengte: Datto heeft hem dus afgekapt
                alles = False
    return uit, alles


def feiten(ruw: dict, a: dict) -> dict:
    """Wat Datto EDR zelf al weet: {cmd, parent, chain, owner, reputation, recommendation, kind, rule}."""
    from .h_edr import _plat
    ruw = ruw or {}
    p = _plat(ruw)
    if p and 'velden' not in _GELOGD:   # een keer: alleen namen van velden, geen inhoud
        _GELOGD.add('velden')
        log.info('Datto EDR-melding (een): alle velden %s', sorted(p)[:150])
    cmd = _eerste(p, r'(^|\.)(commandline|cmdline|command_line)$') or _eerste(p, r'(^|\.)(command|args|arguments)$')
    ouder = _eerste(p, r'(^|\.)parent(process)?(path|image|commandline|name)?$|(^|\.)parent\.(path|name|commandline)$')
    soort = soort_bron(a)
    if not cmd and re.search(r'\.exe["\']?\s+\S', str(a.get('process') or ''), re.I):
        cmd = str(a['process'])   # soms staat de hele opdracht bij het proces
    keten = _keten(ruw)
    alles = '\n'.join(dict.fromkeys([cmd, *(x['cmd'] for x in keten)]))
    tekst, gelezen = leesbaar(alles)
    # Claude Code zet de opdracht in een omgevingsvariabele: Datto ziet dan alleen de vaste start en nooit de opdracht zelf (gezien op 1-1-2027)
    buiten = not gelezen and bool(re.search(r'\$env:claude_?code\w*', f'{alles}\n{tekst}', re.I)) and leesbaar(alles, True)[1]
    al = _eerste(p, r'(^|\.)decodedpayload$')   # Datto ontcijfert zelf ook: altijd meewegen, maar het zegt niet dat alles gelezen is
    if al and al not in tekst:
        tekst = f'{tekst}\n{al}'.strip()[:MAX_GELEZEN + 9000]
    return {'decoded': tekst, 'readable': gelezen, 'buiten': buiten, 'mitre': str(a.get('mitre') or ''), 'description': str(a.get('description') or '')[:1500],
            'cmd': cmd[:MAX_OPDRACHT], 'afgekapt': any(len(x) >= MAX_OPDRACHT for x in (cmd, *(y['cmd'] for y in keten))), 'parent': ouder[:400], 'chain': keten, 'owner': _eerste(p, r'(^|\.)(processowner|owner|username|user)$') or str(a.get('user') or ''),
            'reputation': _eerste(p, r'reputation(name|label|status)?$|verdict$')[:80], 'recommendation': _eerste(p, r'recommendation|remediation')[:1500], 'kind': soort,
            'rule': str(a.get('rule') or a.get('name') or ''), 'rated': str(a.get('rated') or ''), 'site': str(a.get('site') or '')}


def _verhouding(w) -> tuple[int, int] | None:
    m = re.match(r'\s*(\d+)\s*(?:/|van|of)\s*(\d+)', str(w or ''))
    return (int(m[1]), int(m[2])) if m and int(m[2]) > 0 else None


def herken_ai(paden: list[str], software: list[str] | None, pc: dict | None, opdracht: str = '') -> dict | None:
    """Zit er een bekend AI-programma in de keten? stand: 'bevestigd' (handtekening gecontroleerd op de computer), 'waarschijnlijk' (juiste map, in de
    softwarelijst of een eigen kenmerk in de opdracht), 'mogelijk' (alleen de naam bekend), 'verdacht' (heet zo, maar staat op een vreemde plek of heeft
    niet de goede handtekening; 'erg' = een plek of handtekening die bij een vervalsing past)."""
    getekend = {str(x.get('path') or '').lower(): x for x in [(pc or {}).get('file'), (pc or {}).get('program'), *((pc or {}).get('ai') or [])] if isinstance(x, dict) and x.get('signature')}
    kandidaat = mogelijk = None
    for pad in paden:
        p = str(pad).replace('/', '\\')   # Mac en Linux
        for naam, exe, mappen, uitgever, rmm in AI:
            past = bool(re.search(exe, _naam(pad), re.I))
            plek = '\\' in p and bool(re.search(mappen, p, re.I))
            if not past and not plek:
                continue
            x = getekend.get(str(pad).lower())
            if x:
                goed = x['signature'] == 'Valid' and bool(re.search(uitgever, str(x.get('signer') or ''), re.I))
                if goed:
                    return {'naam': naam, 'stand': 'bevestigd', 'pad': pad}
                if past:
                    return {'naam': naam, 'stand': 'verdacht', 'pad': pad, 'erg': True, 'waarom': 'de digitale handtekening klopt niet met de maker'}
            if plek or (past and '\\' not in p and any(re.search(rmm, s, re.I) for s in software or [])):
                kandidaat = kandidaat or {'naam': naam, 'stand': 'waarschijnlijk', 'pad': pad}
            elif past and '\\' not in p:
                mogelijk = mogelijk or {'naam': naam, 'stand': 'mogelijk', 'pad': pad}
            elif past and naam != 'Microsoft Copilot':   # copilot.exe is van twee makers: de tweede regel beslist
                return {'naam': naam, 'stand': 'verdacht', 'pad': pad, 'erg': bool(re.search(VREEMD, p, re.I)), 'waarom': 'het staat niet in de map waar dit programma hoort'}
    for naam, patroon, waarom in SPOOR:
        if not kandidaat and re.search(patroon, opdracht, re.I):
            kandidaat = {'naam': naam, 'stand': 'waarschijnlijk', 'pad': '', 'spoor': waarom}
    return kandidaat or mogelijk


def gelijke(a: dict, alle: list[dict], dos: dict) -> dict:
    """Dezelfde melding elders (zelfde bestand of zelfde dreiging met dezelfde bestandsnaam): hoeveel computers en klanten, en hoe is hij eerder beoordeeld."""
    sha, dreig, naam = str(a.get('sha1') or '').lower(), (a.get('threat') or a.get('rule') or a.get('name') or '').lower(), _naam(a.get('path')).lower()

    tolk = bool(re.search(TOLK, naam, re.I))

    def zelfde(x: dict) -> str:
        if sha and not tolk and str(x.get('sha1') or '').lower() == sha:
            return 'bestand'
        return 'soort' if naam and dreig and (x.get('threat') or x.get('rule') or x.get('name') or '').lower() == dreig and _naam(x.get('path')).lower() == naam else ''
    rij = [(x, z) for x in alle if x.get('id') != a.get('id') and (z := zelfde(x))]
    host = str(a.get('hostname') or '').lower()
    eerder = []
    for x, z in rij:
        d = (dos.get('alerts') or {}).get(x['id']) or {}
        if d.get('handledAt') and d.get('reason'):
            eerder.append({'reason': d['reason'], 'by': d.get('handledBy') or '', 'at': d['handledAt'], 'note': d.get('handledNote') or '', 'exact': z == 'bestand'})
    eerder.sort(key=lambda e: e['at'], reverse=True)
    hosts = {str(x.get('hostname') or '').lower() for x, _ in rij} - {host, ''}
    return {'hosts': len(hosts), 'customers': len({x.get('locationId') or x.get('org') for x, _ in rij if str(x.get('hostname') or '').lower() in hosts} - {None, ''}),
            'repeat': sum(1 for x, _ in rij if str(x.get('hostname') or '').lower() == host and not x.get('archived')), 'earlier': eerder[:5]}


# ---------------------------------------------------------------- het oordeel
OORDEEL = {   # code -> (kop, kleur)
    'gevaar': ('Dit is waarschijnlijk echt gevaarlijk', 'r'), 'gestopt': ('Echte dreiging, al tegengehouden', 'o'), 'verdacht': ('Verdacht: de tweede lijn moet meekijken', 'o'),
    'ai': ('Waarschijnlijk een AI-programma, geen aanval', 'b'), 'beheer': ('Waarschijnlijk ons eigen beheer via Datto RMM', 'b'),
    'vals': ('Waarschijnlijk vals alarm', 'g'), 'ongewenst': ('Ongewenste software, geen virus', 'b'), 'test': ('Onschuldig testbestand', 'g'),
    'onbekend': ('Nog niet te zeggen', 'mu'),
}


def _opsom(x: list[str]) -> str:
    return ', '.join(x[:-1]) + (' en ' if len(x) > 1 else '') + x[-1] if x else ''


# Een onderdeel van het Configuratiescherm openen: explorer > control.exe > rundll32 met een bekend onderdeel van Windows zelf
PANEEL = re.compile(r'^"?(?:c:\\windows\\(?:system32|syswow64)\\)?rundll32(?:\.exe)?"?\s+"?(?:c:\\windows\\(?:system32|syswow64)\\)?shell32\.dll"?,\s*control_rundll(?:asuser)?\s+"?(?:c:\\windows\\(?:system32|syswow64)\\)?'
                    r'(?:appwiz|bthprops|desk|firewall|hdwwiz|inetcpl|intl|irprops|joy|main|mmsys|ncpa|powercfg|sysdm|tabletpc|telephon|timedate|wscui)\.cpl"?(?:\s*,[\s,@\w]*)?$', re.I)


def _paneel(f: dict) -> bool:
    return bool(PANEEL.match(f['cmd'].strip()) and any(re.search(r'^c:\\windows\\(system32|syswow64)\\control\.exe$', str(x).strip(' "'), re.I) for x in (f['parent'], *(y.get('path') or '' for y in f['chain']))))


def duid(a: dict, f: dict, software: list[str] | None = None, pc: dict | None = None, elders: dict | None = None, server: bool = False) -> dict:
    """{code, titel, kleur, zekerheid: hoog|redelijk|laag, uitleg, redenen: [{t, k: alarm|let|goed|info}], ai}. Puur: alleen gegevens in, gegevens uit."""
    elders = elders or {}
    d, u = a.get('dreiging') or {}, a.get('uitkomst') or {}
    pc = pc if pc and pc.get('v') else None
    r: list[dict] = []
    zeg = lambda k, t: r.append({'k': k, 't': t})  # noqa: E731
    keten = f.get('chain') or []
    opdracht = '\n'.join(dict.fromkeys([f.get('cmd') or '', *(x.get('cmd') or '' for x in keten), f.get('decoded') or '']))   # dezelfde opdracht staat vaak ook in de stamboom
    zwaar = [t for p, t in ZWAAR if (t not in NODIG or re.search(NODIG[t], opdracht, re.I)) and re.search(p, opdracht, re.I)]
    compleet = bool(opdracht.strip()) and f.get('readable', True) and not f.get('afgekapt')   # is de hele opdracht echt gelezen? zo niet, dan nooit geruststellen
    regel, tactiek = (str(f.get('rule') or ''), str(f.get('mitre') or '')) if f['kind'] not in ('av', 'dns') else ('', '')
    # de naam van de regel is een serieus signaal (tweede lijn), maar geen bewijs; de MITRE-groep is zo breed (elk 'curl' valt onder contact met een aanvaller)
    # dat die alleen telt als de opdracht zelf niet te lezen is
    naam_alarm = [t for p, t in ZWAAR_NAAM if re.search(p, regel if compleet else f'{regel} {tactiek}', re.I)]
    breed = [t for p, t in ZWAAR_NAAM if compleet and re.search(p, tactiek, re.I) and t not in naam_alarm]
    gelezen = bool(f.get('decoded') and f.get('readable') and not f.get('afgekapt'))   # gecodeerd, maar de app kon hem lezen: dan is de codering zelf geen vraagteken meer
    let_op = [t for i, (p, t) in enumerate(LET_OP) if re.search(p, opdracht, re.I) and not (i == 0 and gelezen)]
    soort = d.get('soort') or ''
    pad = str(a.get('path') or '')
    tolk = bool(re.search(TOLK, _naam(pad), re.I))
    bestand = (pc or {}).get('file') or {}
    getekend = bestand.get('signature') == 'Valid' if bestand.get('exists') else None
    handtekening_stuk = bestand.get('signature') == 'HashMismatch'
    verh = _verhouding(a.get('avRatio'))
    veel_av = bool(verh and verh[0] >= 8)
    webserver = str((a.get('plek') or {}).get('naam') or '').startswith(('webserver', 'websitemap'))
    ketenpaden = [x.get('path') or x.get('name') or '' for x in keten] + [q.get('path') or '' for p in (pc or {}).get('running') or [] for q in p.get('parents') or []]
    eigen = [pad, *[_programma(t) for t in (a.get('process'), f.get('cmd'), f.get('parent')) if t]]
    ai = herken_ai([p for p in eigen + ketenpaden if p], software, pc, opdracht)
    nabij = elders.get('nabij')
    if nabij and (not ai or ai['stand'] == 'mogelijk'):
        ai = {'naam': nabij['naam'], 'stand': 'mogelijk', 'pad': (ai or {}).get('pad', '')}
    zeker_ai = bool(ai and ai['stand'] in ('bevestigd', 'waarschijnlijk'))
    steun = False   # alleen het kenmerk in de opdracht is na te maken: dan moet het programma zelf ook op deze computer gezien zijn
    if naam_alarm == [CONTACT] and zeker_ai and compleet and not zwaar and not f.get('afgekapt') and f['kind'] == 'regel' and not re.search(TUNNEL, opdracht, re.I):
        if ai.get('spoor') and ai['naam'] not in (elders.get('gezien') or ()):
            steun = True
        else:
            naam_alarm = []
            zeg('info', f"De naam van de regel klinkt zwaar (contact met een aanvaller), maar de app heeft de hele opdracht van {ai['naam']} gelezen en daar staat niets in dat daarop wijst.")
    beheer = any(re.search(BEHEER, p, re.I) for p in eigen + ketenpaden if p)
    tegen = (u.get('code') in ('quarantaine', 'verwijderd', 'gestopt', 'geblokkeerd')) and not u.get('mislukt')
    if tegen and u['code'] in ('quarantaine', 'verwijderd') and bestand.get('exists'):
        tegen = False
        zeg('alarm', 'Datto meldt dat het bestand weg is, maar het staat nog (of weer) op de computer.')

    for t in zwaar + naam_alarm:
        zeg('alarm', t)
    if f['kind'] == 'ransom' or soort == 'ransomware':
        zeg('alarm', 'De melding gaat over gijzelsoftware (bestanden versleutelen).')
    elif soort in ERNSTIG:
        zeg('alarm', f'Datto herkent het als {soort}.')
    if f['kind'] == 'correlatie':
        zeg('alarm', 'Datto zag meerdere verdachte dingen vlak na elkaar op deze computer.')
    if webserver:
        zeg('alarm', 'Het bestand hoort bij een webserver: er kan een achterdeur in de website zitten.')
    if veel_av:
        zeg('alarm', f'{verh[0]} van de {verh[1]} virusscanners vinden dit bestand kwaadaardig.')
    if handtekening_stuk:
        zeg('alarm', 'Het bestand is na het ondertekenen door de maker veranderd.')
    if ai and ai['stand'] == 'verdacht':
        zeg('alarm', f"Het programma noemt zich {ai['naam']}, maar {ai['waarom']}. Een aanvaller kan zijn programma zo noemen.")
    if u.get('mislukt'):
        zeg('alarm', 'Datto wilde ingrijpen, maar dat is niet gelukt.')
    for t in let_op:
        zeg('let', t)
    wat = next((t for p, t in REGEL_NL if re.search(p, regel, re.I)), '')
    if wat and not naam_alarm:
        zeg('info', f"De regel van Datto ('{regel[:60]}') gaat over {wat}.")
    if breed and not zwaar and not naam_alarm:
        zeg('info', 'Datto deelt deze regel in bij een zware groep, maar in de opdracht zelf staat niets dat daarop wijst.')
    if gelezen:
        zeg('info', 'De opdracht was gecodeerd. De app heeft hem leesbaar gemaakt en de inhoud meegewogen.')
    elif f.get('buiten'):
        zeg('let', 'Claude Code geeft de opdracht door buiten de melding om. Datto ziet alleen de vaste start, dus wat er is uitgevoerd staat er niet bij.')
    elif not f.get('readable', True):
        zeg('let', 'De app kan de gecodeerde opdracht niet helemaal lezen. Wat hij precies doet, is dus niet zeker.')
    elif f.get('afgekapt'):
        zeg('let', 'De opdracht is zo lang dat de app niet alles heeft gelezen. Wat hij precies doet, is dus niet zeker.')
    if f['kind'] == 'regel' and not opdracht.strip():
        zeg('let', 'Datto geeft bij deze melding niet door welke opdracht is uitgevoerd.')
    if (pc or {}).get('autostart'):
        zeg('let', f"Het start vanzelf mee met de computer ({', '.join(pc['autostart'][:3])}).")
    if verh and 0 < verh[0] < 8:
        zeg('let', f'{verh[0]} van de {verh[1]} virusscanners vinden dit bestand verdacht; de rest niet.')
    if a.get('signed') is False and getekend is None:
        zeg('let', 'Het bestand is niet digitaal ondertekend: de maker is niet te controleren.')
    if bestand.get('exists') and not getekend and not handtekening_stuk:
        zeg('let', 'Op de computer gecontroleerd: het bestand is niet (geldig) ondertekend, dus de maker staat niet vast.')
    if bestand.get('internet'):
        zeg('let', f"Het bestand is van internet gehaald{' (' + bestand['from'] + ')' if bestand.get('from') else ''}.")
    if elders.get('repeat'):
        zeg('let', f"Dezelfde melding staat op deze computer nog {elders['repeat']} keer open: het komt terug.")

    if tolk:
        zeg('info', f'{_naam(pad)} is een onderdeel dat opdrachten uitvoert. Het programma zelf is gewoon; het gaat om wat ermee gedaan werd.')
    elif getekend:
        zeg('goed', f"Op de computer gecontroleerd: het bestand heeft een geldige handtekening van {bestand.get('signer') or 'de maker'}.")
    elif a.get('signed') is True:
        zeg('goed', 'Volgens Datto is het bestand digitaal ondertekend.')
    if verh and verh[0] == 0 and not tolk:
        zeg('goed', f'Geen van de {verh[1]} virusscanners vindt dit bestand kwaadaardig.')
    product = _in_software(a, f, bestand, software)
    if product:
        zeg('goed', f'Het hoort bij software die volgens Datto RMM op deze computer is geïnstalleerd: {product}.')
    if ai and ai['stand'] == 'mogelijk':
        zeg('info', f"Rond hetzelfde tijdstip voerde {nabij['naam']} op deze computer ook andere opdrachten uit. Deze kan daarbij horen, maar dat is niet zeker." if nabij
            else f"In de stamboom staat een programma met de naam {ai['naam']}, maar Datto geeft niet door waar het staat. Dat is dus nog niet zeker.")
    elif ai and ai.get('spoor'):
        zeg('goed', f"Het is gestart door {ai['naam']}, een AI-programma: {ai['spoor']}.")
    elif ai and ai['stand'] != 'verdacht':
        zeg('goed', f"Het is gestart door {ai['naam']}, een AI-programma" + (', en de handtekening van de maker klopt.' if ai['stand'] == 'bevestigd' else '. De handtekening is nog niet gecontroleerd.'))
    if beheer:
        zeg('goed', 'Het is gestart door de agent van Datto RMM, dus door een script of taak van ons.')
    if tegen:
        zeg('goed', 'Datto heeft het al tegengehouden: ' + str(u.get('label') or '').lower() + '.')
    if bestand and pc and not bestand.get('exists') and pad:
        zeg('goed' if tegen else 'info', 'Op de computer gecontroleerd: het bestand staat er niet meer.')
    eerder = elders.get('earlier') or []
    vals_eerder = next((e for e in eerder if e['exact'] and re.match(r'vals alarm|bekend en geaccepteerd', e['reason'], re.I)), None)
    erg_eerder = next((e for e in eerder if e['exact'] and re.match(r'opgelost', e['reason'], re.I)), None)
    if vals_eerder:
        zeg('goed', f"Precies dit bestand is eerder beoordeeld als '{vals_eerder['reason'].split(' (')[0].lower()}' door {vals_eerder['by'] or 'een collega'} ({vals_eerder['at'][:10]}).")
    if elders.get('hosts'):
        zeg('info', f"Dezelfde melding kwam ook op {elders['hosts']} andere computer{'s' if elders['hosts'] > 1 else ''} bij {max(1, elders.get('customers') or 0)} klant{'en' if (elders.get('customers') or 0) > 1 else ''}.")
    if pc is None and f.get('owner'):
        zeg('info', f"Het draaide onder de gebruiker {f['owner']}.")

    def klaar(code: str, zeker: str, uitleg: str, titel: str = '') -> dict:
        rang = {'alarm': 0, 'let': 1, 'goed': 2, 'info': 3}
        return {'code': code, 'titel': titel or OORDEEL[code][0], 'kleur': OORDEEL[code][1], 'zekerheid': zeker, 'uitleg': uitleg, 'ai': ai, 'server': server, 'steun': steun,
                'redenen': sorted(r, key=lambda x: rang[x['k']])}

    alarm = [x for x in r if x['k'] == 'alarm']
    if soort == 'testbestand' and not zwaar:
        return klaar('test', 'hoog', 'Dit is het bekende EICAR-bestand om antivirus te testen. Er is niets aan de hand.')
    if f['kind'] == 'ransom' or soort == 'ransomware':
        return klaar('gevaar', 'redelijk', 'Dit lijkt op gijzelsoftware. Elke minuut telt: eerst het apparaat losmaken van het netwerk, daarna pas uitzoeken.')
    if (zwaar or naam_alarm or f['kind'] == 'correlatie') and (zeker_ai or beheer):
        wie = f"{ai['naam']}, een AI-programma" if zeker_ai else 'ons eigen beheer'
        return klaar('verdacht', 'laag', f'Het komt zo te zien van {wie}. Maar het deed iets dat aanvallers ook doen, en iemand kan zo\'n programma ook misbruiken. Daarom beoordeelt de tweede lijn dit. '
                     'De computer van het netwerk halen is niet de eerste stap.', f"Waarschijnlijk {ai['naam'] + ' (AI)' if zeker_ai else 'ons eigen beheer'}, maar laat de tweede lijn meekijken")
    if zwaar == [ACCOUNT] and len(alarm) == 1 and not any(re.search(NOOIT_ACCOUNT, p, re.I) for p in ketenpaden):
        return klaar('verdacht', 'laag', 'Er is een gebruiker aangemaakt of iemand kreeg beheerrechten. Een collega doet dat ook bij het inrichten van een computer, maar een aanvaller evengoed. '
                     'De tweede lijn zoekt uit wie dit deed. De computer van het netwerk halen is niet de eerste stap.', 'Nieuw account of beheerrechten: was dit een collega?')
    if zwaar or webserver or (ai and ai.get('erg')):
        return klaar('gevaar', 'redelijk', 'Wat hier gebeurde, past bij een aanval en niet bij gewoon werk.')
    if naam_alarm or (ai and ai['stand'] == 'verdacht'):
        return klaar('verdacht', 'redelijk' if naam_alarm and not compleet else 'laag', 'Datto slaat hier alarm over iets zwaars. ' + (
            'In de opdracht zelf ziet de app daar geen bewijs van. ' if compleet else 'De opdracht zelf is niet (helemaal) te lezen. ') + 'De tweede lijn beoordeelt of het echt is.' if naam_alarm else
            f"Het programma noemt zich {ai['naam']}, maar staat op een plek die de app niet kent. De tweede lijn beoordeelt of het echt is.")
    if alarm and tegen and not elders.get('repeat'):
        return klaar('gestopt', 'redelijk', 'Datto herkende iets kwaadaardigs en hield het tegen. Controleer alleen nog of er niets is achtergebleven.')
    if alarm:
        return klaar('gevaar', 'redelijk', 'Er zijn duidelijke tekenen van iets kwaadaardigs, en het is nog niet zeker tegengehouden.')
    if f['kind'] == 'dns':
        return klaar('gestopt', 'redelijk', 'De gebruiker, een website of een programma wilde naar een adres dat Datto niet vertrouwt' + (f" ({f['site']})" if f.get('site') else '') + '. Dat is tegengehouden. '
                     'Vaak gaat het om een reclame- of hulpadres op een gewone website.', 'Een website is tegengehouden')
    if soort == 'ongewenste software (PUA)':
        return klaar('ongewenst', 'redelijk', 'Dit is reclame- of meelifter-software. Niet gevaarlijk zoals een virus, maar het hoort niet op een zakelijke computer.')
    if vals_eerder and not erg_eerder:
        return klaar('vals', 'hoog' if getekend or (verh and verh[0] == 0) else 'redelijk', 'Precies hetzelfde bestand is eerder door een collega nagekeken en in orde bevonden.')
    av = f['kind'] == 'av'
    if (ai or beheer) and not av and not compleet:
        wie = ai['naam'] + ' (AI)' if ai else 'ons eigen beheer'
        if f.get('buiten') and zeker_ai:
            return klaar('onbekend', 'laag', f"{ai['naam']} startte PowerShell op zijn vaste manier. De opdracht zelf geeft Datto niet door, dus de app kan die niet beoordelen. Was de gebruiker toen met {ai['naam']} bezig, dan hoort het daarbij.",
                         f'Waarschijnlijk {wie}, maar de opdracht staat niet in de melding')
        return klaar('onbekend', 'laag', f"Het lijkt te komen van {ai['naam'] if ai else 'ons eigen beheer'}, maar de app kan niet zien wat er precies is uitgevoerd. Daarom is het niet met zekerheid onschuldig.",
                     f"{'Waarschijnlijk' if zeker_ai or not ai else 'Mogelijk'} {wie}, maar niet helemaal te lezen")
    if zeker_ai and not (av and soort and soort != 'verdacht gedrag (heuristiek)'):
        return klaar('ai', 'redelijk' if ai['stand'] == 'bevestigd' else 'laag',
                     f"{ai['naam']} werkt zelf op de computer: het probeert opdrachten uit en zoekt dingen op. Voor Datto EDR lijkt dat op een aanvaller. In deze opdracht is niets gevonden dat op een echte aanval wijst.",
                     f"Dit was {'' if ai['stand'] == 'bevestigd' else 'waarschijnlijk '}{ai['naam']} (AI), geen aanval")
    if compleet and not zwaar and not naam_alarm and not av and _paneel(f):
        return klaar('vals', 'redelijk', 'Iemand opende een onderdeel van het Configuratiescherm van Windows, zoals geluid, netwerk of programma\'s. Dat is gewoon gebruik.')
    if beheer and not av:
        return klaar('beheer', 'redelijk', 'Datto EDR zag een script van Datto RMM. Dat zijn onze eigen scripts en taken; die lijken soms op wat een aanvaller doet.')
    gerust = sum([bool(getekend), a.get('signed') is True and getekend is None, bool(verh and verh[0] == 0), bool(product), bool(re.search(GEWONE_MAP, pad, re.I))])
    concreet = av and soort and not d.get('algemeen') and soort != 'verdacht gedrag (heuristiek)'
    if not concreet and not let_op and not tolk and (gerust >= 3 or (getekend and gerust >= 2)):
        return klaar('vals', 'redelijk', 'Het is een bekend en ondertekend programma, en er is niets gevonden dat op misbruik wijst.')
    if av and soort and not gerust:
        if tegen and not elders.get('repeat'):
            return klaar('gestopt', 'redelijk' if not d.get('algemeen') else 'laag', 'De antivirus herkende een schadelijk bestand en hield het tegen. Controleer alleen nog of er niets is achtergebleven.')
        if soort != 'verdacht gedrag (heuristiek)':
            return klaar('gevaar' if not tegen else 'verdacht', 'redelijk', 'De antivirus herkent een schadelijk bestand, en ' + ('het komt steeds terug. Er zit dus nog iets op de computer.' if tegen else 'er is nog niets aan gedaan.'))
    return klaar('onbekend', 'laag', 'De gegevens die er nu zijn, wijzen niet duidelijk één kant op.' + ('' if pc else ' Een controle op de computer zelf geeft meestal uitsluitsel.'),
                 f"Mogelijk {ai['naam']} (AI), nog niet zeker" if ai else '')


_FEIT: dict = {}


def kort(a: dict, ruw: dict | None = None, pc: dict | None = None, gezien: set | None = None) -> dict:
    """Het oordeel voor in de lijst: {code, titel, kleur, ai}. Alleen uit de melding zelf (en een eerdere controle op de computer), zonder extra aanvragen."""
    f = _FEIT.get(a['id'])
    if f is None or ruw is not None:
        if len(_FEIT) > 9000:
            _FEIT.clear()
        f = _FEIT[a['id']] = feiten(ruw or {}, a)
    o = duid(a, f, None, pc, {'gezien': gezien} if gezien else None)
    return {'steun': o['steun'], 'zelf': bool(o.get('ai') and o['ai']['stand'] in ('bevestigd', 'waarschijnlijk') and not o['ai'].get('spoor')), 'code': o['code'], 'titel': o['titel'], 'kleur': o['kleur'], 'ai': o['ai']['naam'] if o.get('ai') and o['ai']['stand'] in ('bevestigd', 'waarschijnlijk') else ''}


def _tijd(x: dict) -> float | None:
    try:
        return datetime.strptime(str(x.get('event') or x.get('created') or '')[:16], '%d-%m-%Y %H:%M').timestamp()
    except ValueError:
        return None


def _zelf_gezien(alle: list[dict]) -> dict:
    """{computer: [(tijd, AI-programma, id)]}: wat Datto daar zelf zag draaien, op zijn eigen plek (niet alleen aan een kenmerk in de opdracht)."""
    uit: dict = {}
    for x in alle:
        if (x.get('oordeel') or {}).get('zelf') and (t := _tijd(x)) is not None:
            uit.setdefault(str(x.get('hostname') or '').lower(), []).append((t, x['oordeel']['ai'], x['id']))
    return uit


def gezien(a: dict, alle: list[dict], per: dict | None = None) -> set:
    """AI-programma's die op dezelfde computer binnen een uur zelf gezien zijn."""
    nu, host = _tijd(a), str(a.get('hostname') or '').lower()
    per = _zelf_gezien(alle) if per is None else per
    return {n for t, n, i in per.get(host, ()) if i != a['id'] and abs(t - nu) <= 3600} if host and nu is not None else set()


def samen(rij: list[dict]) -> list[dict]:
    """Tweede ronde over de lijst: meldingen die alleen nog op steun wachten, krijgen hun oordeel met wat er op die computer is gezien."""
    per = _zelf_gezien(rij)
    return [{**a, 'oordeel': {**kort(a, None, None, g), 'gezien': sorted(g)}} if (a.get('oordeel') or {}).get('steun') and (g := gezien(a, rij, per)) else a for a in rij]


def _nabij(a: dict, alle: list[dict]) -> dict | None:
    """Werkte er een AI-programma op dezelfde computer rond hetzelfde tijdstip (half uur ervoor of erna)? Een aanwijzing, geen bewijs."""
    t = _tijd
    nu, host = t(a), str(a.get('hostname') or '').lower()
    if nu is None or not host:
        return None
    namen = [x['oordeel']['ai'] for x in alle if x['id'] != a['id'] and (x.get('oordeel') or {}).get('ai') and str(x.get('hostname') or '').lower() == host and (w := t(x)) is not None and abs(w - nu) <= 1800]
    return {'naam': max(set(namen), key=namen.count), 'aantal': len(namen)} if namen else None


def _programma(tekst) -> str:
    from .h_edr import _proces
    return _proces(tekst)


def _in_software(a: dict, f: dict, bestand: dict, software: list[str] | None) -> str:
    """Staat het programma in de softwarelijst van Datto RMM? Alleen voor bestanden in de programmamap of met een productnaam; anders zegt een naam niets."""
    pad = str(a.get('path') or '')
    m = re.match(r'^[a-z]:\\program files(?: \(x86\))?\\([^\\]+)(?:\\([^\\]+)\\)?', pad, re.I)
    namen = [x for x in ((m[1] if m else ''), (m[2] if m else ''), str(bestand.get('product') or '') if bestand.get('signature') == 'Valid' else '') if x and len(x) > 3]
    algemeen = {'common files', 'microsoft', 'windows', 'internet explorer', 'update', 'bin', 'application', 'client'}
    for n in namen:
        if n.lower() in algemeen:
            continue
        for s in software or []:
            if re.search(r'(^|\W)' + re.escape(n.lower()) + r'($|\W)', s.lower()):
                return s
    return ''


# ---------------------------------------------------------------- de ene route
def route(a: dict, o: dict, f: dict, staat: dict) -> dict:
    """De ene aanbevolen stap (_advies), met daaronder altijd andere keuzes: de app wijst aan, de medewerker beslist."""
    r = _advies(a, o, f, staat)
    nu = r['nu']['actie']
    keuzes = []
    if not a.get('archived') and nu != 'wacht':
        ai = (o.get('ai') or {}).get('naam')
        keuzes = [('bekend', f'Dit was {ai} of ander bekend werk' if ai else 'Dit was een AI-programma of ander bekend werk', 'Weet je zeker wat dit was? Dan handel je de melding af als bekend. Je schrijft er zelf bij hoe je dat weet.')]
        if staat.get('pc') in ('kan', 'mislukt') and f['kind'] != 'dns':
            keuzes.append(('pc', 'Eerst de computer controleren', 'De app kijkt via Datto RMM mee. Er verandert niets en de gebruiker merkt er niets van.'))
        if not staat.get('escalated'):
            keuzes.append(('l2', 'Naar de tweede lijn', 'Twijfel je? Dan is dit altijd goed.'))
        if staat.get('kanIsoleren') and not staat.get('isolated'):
            keuzes.append(('isoleer', 'Computer van het netwerk halen', 'Alleen bij echt gevaar: de gebruiker kan dan niet werken.'))
        keuzes.append(('afhandelen', 'Zelf afhandelen', 'Je kiest zelf de uitkomst en schrijft op waarom.'))
    return {**r, 'keuzes': [{'actie': k, 'knop': t, 'x': x} for k, t, x in keuzes if k != nu and not (k == 'bekend' and nu in ('vraag', 'afhandelen'))]}


def _advies(a: dict, o: dict, f: dict, staat: dict) -> dict:
    """Precies een volgende stap: {nu: {actie, knop, t, x}, daarna: [tekst], niet: tekst, tekst: voorgestelde notitie, reden}.
    staat: {isolated, running, pc: ''|'kan'|'bezig'|'klaar'|'mislukt', pcReden, escalated, asked, quarantine, ticket}"""
    code = o['code']
    zeker = {'hoog': 'hoge', 'laag': 'lage'}.get(o['zekerheid'], 'redelijke')
    notitie = (f"{o['titel']} ({zeker} zekerheid). {o['uitleg']} " + ' '.join(x['t'] for x in o['redenen'] if x['k'] != 'info'))[:1800]
    uit = {'notitie': notitie.strip(), 'reden': '', 'niet': '', 'daarna': []}

    def stap(actie: str, knop: str, t: str, x: str, daarna: list[str] | None = None, reden: str = '') -> dict:
        return {**uit, 'nu': {'actie': actie, 'knop': knop, 't': t, 'x': x}, 'daarna': daarna or [], 'reden': reden}
    if a.get('archived'):
        return stap('', '', 'Klaar: deze melding is afgehandeld', 'Je hoeft niets meer te doen. Komt het terug, dan maakt Datto een nieuwe melding.')
    if staat.get('running'):
        return stap('wacht', '', 'Even wachten: er loopt nog een actie', f"{staat['running']} is gestart. Deze pagina ververst vanzelf zodra de uitkomst er is.")
    l2 = 'De tweede lijn beoordeelt en handelt af. Jij bent klaar.'
    uit['niet'] = 'Ga niet zelf op de computer processen bekijken, stoppen of bestanden weggooien: dan verdwijnt het bewijs.' if code in ('gevaar', 'verdacht', 'onbekend') else ''
    if staat.get('escalated'):
        return stap('wachtl2', '', 'Ligt bij de tweede lijn', f"Doorgezet door {staat['escalated']}. Je hoeft nu niets te doen; de tweede lijn beoordeelt en handelt af.")
    if code == 'gevaar':
        if o.get('server') and not staat.get('isolated'):   # een server isoleren legt de hele klant stil: dat beslist de tweede lijn
            return stap('l2', 'Direct naar de tweede lijn', 'Bel nu de tweede lijn en zet de melding door',
                        'Dit is een server. Isoleren legt het werk bij de klant stil, dus dat beslist de tweede lijn. Wacht niet tot iemand het ticket ziet: bel.', [l2])
        if not staat.get('isolated') and staat.get('kanIsoleren'):
            return stap('isoleer', 'Computer isoleren', 'Haal de computer van het netwerk', 'Zo kan het zich niet verspreiden. De gebruiker kan even niet werken: bel diegene direct daarna.',
                        ['Bel de gebruiker en zeg dat de computer aan moet blijven.', 'Zet de melding door naar de tweede lijn.'])
        return stap('l2', 'Naar de tweede lijn', 'Zet de melding door naar de tweede lijn', ('De computer is van het netwerk. ' if staat.get('isolated') else '') + 'De app zet alle bevindingen erbij.',
                    ['De tweede lijn onderzoekt de computer en heft daarna de isolatie op.' if staat.get('isolated') else l2])
    if code == 'verdacht':
        return stap('l2', 'Naar de tweede lijn', 'Zet de melding door naar de tweede lijn', 'De app zet alle bevindingen erbij, dus je hoeft zelf niets uit te zoeken.', [l2])
    pc = staat.get('pc') or ''
    if pc == 'bezig':
        return stap('wacht', '', 'De computer wordt gecontroleerd', 'Datto RMM zoekt de feiten op de computer op. Dat duurt meestal een paar minuten; het oordeel wordt daarna vanzelf bijgewerkt.')
    ai = o.get('ai') or {}
    if code == 'ai' and ai.get('stand') in ('bevestigd', 'waarschijnlijk') and (ai['stand'] == 'bevestigd' or not ai.get('spoor') or ai['naam'] in (staat.get('gezien') or ())):
        # het programma zelf is gezien en de hele opdracht is gelezen: de gebruiker bellen voegt niets toe
        return stap('afhandelen', 'Afhandelen', 'Handel de melding af als bekend en geaccepteerd',
                    f"De app herkende {ai['naam']} en las de hele opdracht. Je hoeft de gebruiker niet te bellen. De tekst staat al klaar.", _stil(f), 'geaccepteerd')
    if pc == 'kan' and code not in ('test', 'ongewenst') and not (code == 'vals' and o['zekerheid'] == 'hoog') and f['kind'] != 'dns':
        return stap('pc', 'Controleer deze computer', 'Laat de app de computer controleren',
                    'Datto RMM kijkt of het bestand er nog staat, wie de maker is en wie het startte. Er verandert niets en de gebruiker merkt er niets van.',
                    ['De app past het oordeel aan en wijst de volgende stap aan.'])
    if code == 'onbekend' and f.get('buiten') and ai.get('stand') in ('bevestigd', 'waarschijnlijk') \
            and (not ai.get('spoor') or ai['naam'] in (staat.get('gezien') or ())):   # de tweede lijn ziet de opdracht ook niet; de gebruiker weet het wel. Alleen een naam in de opdracht is na te maken
        if not staat.get('asked'):
            return stap('vraag', 'De gebruiker bevestigt het', f"Vraag de gebruiker: werkte je toen met {ai['naam']}?", f"Tijdstip: {a.get('event') or a.get('created') or 'onbekend'}. Gaat het om meer meldingen van dezelfde dag, vraag het dan in één keer.",
                        ['Ja: je handelt de melding af, de tekst staat al klaar.', 'Nee of geen idee: zet hem door naar de tweede lijn.'])
        return stap('afhandelen', 'Afhandelen', 'Handel de melding af als bekend en geaccepteerd', 'De tekst staat al klaar.', _stil(f), 'geaccepteerd')
    if code == 'onbekend':
        return stap('l2', 'Naar de tweede lijn', 'Zet de melding door naar de tweede lijn',
                    ((staat.get('pcReden') or '') + ' ' if pc in ('', 'mislukt') else '') + 'Het is met deze gegevens niet met zekerheid te zeggen. Dat is geen fout van jou: twijfel gaat altijd naar de tweede lijn.', [l2])
    if code == 'ai':
        if not staat.get('asked'):
            naam = (o.get('ai') or {}).get('naam') or 'een AI-programma'
            return stap('vraag', 'De gebruiker bevestigt het', f'Vraag de gebruiker: werkte je toen met {naam}?', f"Tijdstip: {a.get('event') or a.get('created') or 'onbekend'}. Bel de gebruiker of stel de vraag via het ticket.",
                        ['Ja: je handelt de melding af, de tekst staat al klaar.', 'Nee of geen idee: zet hem door naar de tweede lijn.'])
        return stap('afhandelen', 'Afhandelen', 'Handel de melding af als bekend en geaccepteerd', 'De tekst staat al klaar.', _stil(f), 'geaccepteerd')
    if code == 'beheer':
        return stap('afhandelen', 'Afhandelen', 'Handel de melding af als bekend en geaccepteerd', 'Het is een script van onszelf. Herken je het script niet, zet de melding dan door naar de tweede lijn.', _stil(f), 'geaccepteerd')
    if code == 'vals':
        return stap('afhandelen', 'Afhandelen als vals alarm', 'Handel de melding af als vals alarm', 'De app zet het bestand terug als het in quarantaine staat. De tekst staat al klaar.', _stil(f), 'valsalarm')
    if code == 'ongewenst' and not staat.get('quarantine'):
        return stap('quarantaine', 'In quarantaine zetten', 'Zet het bestand in quarantaine', 'Dan kan het niet meer starten. Terugzetten kan altijd nog.', ['Handel de melding daarna af als opgelost.'])
    return stap('afhandelen', 'Afhandelen als opgelost', 'Handel de melding af als opgelost', 'Het is tegengehouden. De tekst staat al klaar.', ['Komt dezelfde melding terug, zet hem dan door naar de tweede lijn.'], 'opgelost')


def _stil(f: dict) -> list[str]:
    """Hoe je voorkomt dat hij terugkomt: een exclusion werkt alleen voor antivirusmeldingen, voor een gedragsregel is een onderdrukkingsregel nodig."""
    if f['kind'] == 'av':
        return ['Komt dit vaker? Maak dan een exclusion voor precies dit bestand.']
    return ['Komt dit vaker? Dan maakt de tweede lijn een onderdrukkingsregel in Datto EDR (Create Suppression Rule). Een exclusion helpt hier niet: die werkt alleen voor antivirus.']


# ---------------------------------------------------------------- Datto RMM
def _software(uid: str) -> list[str] | None:
    """Namen uit de softwarelijst van Datto RMM (een uur onthouden); None = niet op te halen, dus geen conclusie."""
    from . import h_rmm as R
    item = _SOFT.get(uid)
    if item and time.time() - item[0] < 3600:
        return item[1]
    try:
        rij = R._alles(f'/api/v2/audit/device/{uid}/software', 'software')
    except ApiFout as e:
        log.info('EDR-duiding: softwarelijst niet opgehaald (%s)', str(e)[:120])
        return None
    uit = sorted({str(s.get('name') or '').strip() for s in rij if isinstance(s, dict)} - {''})
    if len(_SOFT) > 200:
        _SOFT.clear()
    _SOFT[uid] = (time.time(), uit)
    return uit


def component(vers: bool = False) -> str:
    from .h_omgevingen import _comp_uid
    return _comp_uid('edrcontrole', r'^justdata\s+edr-?\s*controle$', vers)


def lees_uitvoer(tekst: str) -> dict | None:
    """De regel 'EDRC|<base64 van json>' uit de uitvoer van het component; None als hij er niet (heel) in staat."""
    m = re.search(r'EDRC\|([A-Za-z0-9+/=]+)', str(tekst or ''))
    if not m:
        return None
    try:
        d = json.loads(base64.b64decode(m[1], validate=True).decode('utf-8'))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or d.get('v') != 1:
        return None
    for k in ('running', 'autostart', 'ai'):   # PowerShell 5.1 maakt van een lijst met een regel soms een los item
        w = d.get(k)
        d[k] = w if isinstance(w, list) else [w] if w else []
    for p in d['running']:
        if isinstance(p, dict) and not isinstance(p.get('parents'), list):
            p['parents'] = [p['parents']] if p.get('parents') else []
    return d


def _pc_bijwerken(aid: str, x: dict) -> dict | None:
    """De controle op de computer volgen; de uitkomst komt in het gedeelde dossier, zodat elke collega hem ziet."""
    from . import h_edr as E
    from .h_omgevingen import _resultaat, _stdout_volledig
    p = x.get('pc')
    if not p or p.get('state') != 'bezig':
        return p
    nieuw = None
    try:
        res = _resultaat(p['job'], p['device'])
        if res.get('ok') is not None or res.get('status') in ('completed', 'expired', 'failed'):
            d = lees_uitvoer(_stdout_volledig(p['job'], p['device'])) if res.get('ok') is not False else None
            nieuw = {**p, 'state': 'klaar', 'data': d} if d else {**p, 'state': 'mislukt', 'fout': 'De controle gaf geen bruikbare uitkomst.'}
    except ApiFout as e:
        log.info('EDR-controle %s: %s', p.get('job'), e)
    if not nieuw and time.time() - float(p.get('t') or 0) > 3600:
        nieuw = {**p, 'state': 'mislukt', 'fout': 'De computer gaf binnen een uur geen antwoord.'}
    if not nieuw:
        return p
    try:
        E._dossier_schrijf(lambda d: E._dos(d, aid).update(pc=nieuw))
    except ApiFout as e:
        log.info('EDR-controle niet bewaard: %s', e)
    return nieuw


def _gegevens(c: Ctx, aid: str) -> dict:
    from . import h_edr as E
    a = E._zoek_alert(aid)
    if not a:
        raise ApiFout('Deze melding is niet (meer) gevonden in Datto EDR.')
    try:
        ruw = E._req('GET', f'/api/Alerts/{aid}')
    except ApiFout:
        ruw = {}
    try:
        dos = E._dossier()
    except ApiFout:
        dos = {'alerts': {}, 'acties': []}
    x = dos['alerts'].get(aid) or {}
    a = E._met_dossier_uitkomst(a, x, E._q_kaart())
    g = E.Agenten(E._agents()).toon(a['hostname'], a.get('agentId')) or {}
    return {'a': a, 'ruw': ruw if isinstance(ruw, dict) else {}, 'dos': dos, 'x': x, 'agent': g, 'rmm': _toestel(g, a)}


def _toestel(g: dict, a: dict) -> dict | None:
    """Het Datto RMM-apparaat van deze melding. Dezelfde computernaam bij twee klanten: dan alleen op het nummer van de agent, nooit gokken."""
    from . import h_edr as E, h_rmm as R
    try:
        if not R._sleutels():
            return None
        rij = R._apparaten()
    except ApiFout as e:
        log.info('EDR-duiding: Datto RMM-apparaten: %s', e)
        return None
    d = next((d for d in rij if g.get('rmmUid') and d['uid'] == g['rmmUid']), None)
    if not d:
        zelfde = [d for d in rij if E._host(d['name']) == E._host(a['hostname'])]
        d = zelfde[0] if len(zelfde) == 1 else None
    return d


def _pc_stand(t: dict | None, pc: dict | None) -> tuple[str, str]:
    """('' | 'kan' | 'bezig' | 'klaar' | 'mislukt', waarom niet)"""
    if pc:
        return pc['state'], pc.get('fout') or ''
    if not t:
        return '', 'Deze computer is niet (zeker) gevonden in Datto RMM.'
    if t.get('os') and not re.search(r'windows', t['os'], re.I):
        return '', 'De controle op de computer werkt alleen op Windows.'
    if not t.get('online'):
        return '', 'De computer is nu offline, dus hij is niet te controleren.'
    if not component():
        return '', f"Het Datto-component '{COMPONENT}' is nog niet aangemaakt."
    return 'kan', ''


@api('edr.duiding')
def edr_duiding(c: Ctx, b: dict) -> dict:
    """{id}: {oordeel, route, feiten, pc, rmm}: wat speelt er, hoe zeker is dat en wat is de volgende stap. Alleen lezen (wel: uitkomst van een eerder
    gestarte controle op de computer bewaren)."""
    from . import h_edr as E
    _zet_auth(c)
    aid = str(b['id'])
    v = _gegevens(c, aid)
    a, t, x = v['a'], v['rmm'], v['x']
    f = feiten(v['ruw'], a)
    pc = _pc_bijwerken(aid, x)
    software = _software(t['uid']) if t else None
    try:
        alle = E._alerts() + E._alerts(True)
    except ApiFout:
        alle = E._alerts()
    server = bool(re.search(r'server', f"{(t or {}).get('type') or ''} {(t or {}).get('os') or ''} {v['agent'].get('os') or ''}", re.I))
    o = duid(a, f, software, (pc or {}).get('data'), {**gelijke(a, alle, v['dos']), 'nabij': _nabij(a, alle), 'gezien': gezien(a, alle)}, server)
    loopt = next((y for y in v['dos']['acties'] if y.get('state') == 'bezig' and aid in (y.get('alertIds') or [])), None)
    stand, reden = _pc_stand(t, pc)
    r = route(a, o, f, {'isolated': v['agent'].get('isolated'), 'running': NL_ACTIE(loopt['extension']) if loopt else '', 'pc': stand, 'pcReden': reden, 'escalated': (x.get('l2') or {}).get('by') or '',
                        'gezien': gezien(a, alle), 'asked': bool(x.get('gevraagd')), 'quarantine': (a.get('uitkomst') or {}).get('code') == 'quarantaine' and not (a.get('uitkomst') or {}).get('mislukt'),
                        'kanIsoleren': any(e['name'] == E.ISOLEER for e in E._respons_extensies())})
    f = {**f, 'cmd': f['cmd'][:3000], 'chain': [{**y, 'cmd': y['cmd'][:1500]} for y in f['chain']]}   # het scherm hoeft niet alles te tonen
    f = {**f, 'cmd': f['cmd'][:8000], 'decoded': f['decoded'][:12000], 'chain': [{**x, 'cmd': x['cmd'][:2000]} for x in f['chain']]}   # beoordeeld is alles; op het scherm het begin
    return {'oordeel': o, 'route': r, 'feiten': f, 'pc': {'state': stand, 'reason': reden, 'at': (pc or {}).get('at') or '', 'by': (pc or {}).get('by') or '', 'data': (pc or {}).get('data')},
            'rmm': {'user': t.get('user') or '', 'online': t.get('online'), 'software': None if software is None else len(software)} if t else None, 'l2': x.get('l2') or None}


def NL_ACTIE(naam: str) -> str:
    return 'Het isoleren' if naam == 'Host Isolation' else 'Het opheffen van de isolatie' if naam == 'Host Isolation Restore' else 'Het in quarantaine zetten' if re.search(r'quarantine', naam or '', re.I) \
        else 'Het terughalen' if re.search(r'restore', naam or '', re.I) else f"De actie '{naam}'"


@api('edr.pccontrole')
def edr_pccontrole(c: Ctx, b: dict) -> dict:
    """{id}: de controle op de computer starten (Datto RMM-component, alleen lezen)."""
    from . import h_edr as E
    from .h_omgevingen import _quickjob
    _zet_auth(c)
    aid = str(b['id'])
    v = _gegevens(c, aid)
    a, t = v['a'], v['rmm']
    bestaand = v['x'].get('pc')
    if bestaand and bestaand.get('state') == 'bezig' and time.time() - float(bestaand.get('t') or 0) < 3600:
        return {'state': 'bezig', 'already': True}
    stand, reden = _pc_stand(t, None)
    if stand != 'kan':
        raise ApiFout(reden)
    f = feiten(v['ruw'], a)
    ai = herken_ai([x['path'] for x in f['chain'] if x['path']] + [_programma(f['parent'])], None, None)   # liever de handtekening van het AI-programma dan van PowerShell
    programma = ai['pad'] if ai and '\\' in (ai.get('pad') or '') else _programma(a.get('process') or f.get('cmd'))
    job = _quickjob(t['uid'], f"EDR-controle - {t['name']}", component(), {'EdrPath': str(a.get('path') or '')[:400] or '-', 'EdrProcess': programma[:400] or '-'})
    wie = E._wie(c)
    pc = {'job': job['uid'], 'device': t['uid'], 'state': 'bezig', 'by': wie, 'at': E._nu(), 't': time.time()}

    def doe(d):
        x = E._dos(d, aid)
        x['pc'] = pc
        if x.get('status') == 'nieuw':
            x['status'], x['by'] = 'bezig', wie
        E._geschiedenis(x, wie, 'controle op de computer gestart (alleen lezen)')
    E._dossier_schrijf(doe)
    c.L(f"Datto EDR: controle gestart op {t['name']} (alleen lezen).")
    return {'state': 'bezig'}


@api('edr.gevraagd')
def edr_gevraagd(c: Ctx, b: dict) -> dict:
    """{id, note?}: de gebruiker bevestigt dat hij zelf met het programma werkte."""
    from . import h_edr as E
    _zet_auth(c)
    aid, wie = str(b['id']), E._wie(c)

    def doe(d):
        x = E._dos(d, aid)
        x['gevraagd'] = {'by': wie, 'at': E._nu()}
        E._geschiedenis(x, wie, 'de gebruiker bevestigt dat hij dit zelf deed' + (f": {str(b.get('note') or '').strip()[:200]}" if str(b.get('note') or '').strip() else ''))
    E._dossier_schrijf(doe)
    c.L('Datto EDR: de gebruiker bevestigt het gebruik van het programma.')
    return {}


@api('edr.naarl2')
def edr_naarl2(c: Ctx, b: dict) -> dict:
    """{id, note?}: met alle bevindingen naar de tweede lijn: het ticket van deze melding escaleren, of een nieuw ticket maken en dat escaleren."""
    from . import h_autotask as A, h_edr as E, h_rmm as R
    from .context import API
    _zet_auth(c)
    aid, wie = str(b['id']), E._wie(c)
    d = edr_duiding(c, {'id': aid})
    v = _gegevens(c, aid)
    a, t, o, f = v['a'], v['rmm'], d['oordeel'], d['feiten']
    if (v['x'].get('l2') or {}).get('by'):
        raise ApiFout(f"Deze melding is al doorgezet door {v['x']['l2']['by']} (ticket {v['x']['l2'].get('number') or 'onbekend'}).")
    kop = a.get('rule') or a['name']
    tekens = {'alarm': 'Alarm', 'let': 'Let op', 'goed': 'Geruststellend', 'info': 'Info'}
    tekst = '\n'.join(filter(None, [
        f"Datto EDR-melding op {a['hostname']}: {kop}", f"Oordeel van de app: {o['titel']} (zekerheid: {o['zekerheid']})", o['uitleg'], '', 'Bevindingen:',
        *[f"- {tekens[x['k']]}: {x['t']}" for x in o['redenen']], '', f"Bestand: {a['path']}" if a.get('path') else '', f"Opdracht: {f['cmd'][:800]}" if f.get('cmd') else '',
        'Gestart door: ' + ' > '.join(x['name'] for x in f['chain'][:8]) if f.get('chain') else '', f"Hash: {a['sha1']}" if a.get('sha1') else '',
        f"Computer geïsoleerd: {'ja' if v['agent'].get('isolated') else 'nee'}", f"Opmerking van {wie}: {str(b.get('note')).strip()[:1000]}" if str(b.get('note') or '').strip() else '']))
    tickets = E._tickets_bij(a['hostname'], f"{a['name']} {kop}")
    tk = next((x for x in tickets if x.get('match')), None)
    nieuw = False
    if not tk:
        bedrijf = R._bedrijf(t['siteUid'], t['site']) if t else None
        if not bedrijf:
            raise ApiFout('Er is geen ticket bij deze melding en de klant is niet herkend. Maak zelf een ticket voor de klant met de computernaam in het onderwerp en probeer het opnieuw.')
        at = A._at()
        tk = A._nieuw_ticket(at, int(bedrijf['id']), f"Datto EDR: {kop} op {a['hostname']}"[:250], tekst[:7000], A._ik(at), A._instellingen(), None)
        nieuw = True
    res = API['sd.escaleren'](c, {'ids': [tk['id']], 'reason': 'Datto EDR-melding doorgezet. De bevindingen van de app staan in de beschrijving van het ticket.' if nieuw else tekst[:7000]})
    if not res.get('ok'):
        fout = next((x.get('error') for x in res.get('results') or [] if x.get('error')), 'onbekende fout')
        raise ApiFout(f"Ticket {tk.get('number')} {'is gemaakt, maar ' if nieuw else ''}kon niet naar de tweede lijn: {fout}")

    def doe(dd):
        x = E._dos(dd, aid)
        x['l2'] = {'by': wie, 'at': E._nu(), 'ticketId': tk['id'], 'number': tk.get('number') or ''}
        if x.get('status') == 'nieuw':
            x['status'], x['by'] = 'bezig', wie
        E._geschiedenis(x, wie, f"doorgezet naar de tweede lijn (ticket {tk.get('number') or tk['id']})")
    try:
        E._dossier_schrijf(doe)
    except ApiFout as e:
        log.info('EDR: doorzetten niet in het dossier: %s', e)
        c.L('FOUT: het ticket ligt bij de tweede lijn, maar dat staat nog niet bij de melding in de app.')
    c.L(f"Datto EDR: melding op {a['hostname']} doorgezet naar de tweede lijn (ticket {tk.get('number') or tk['id']}).")
    return {'ticketId': tk['id'], 'number': tk.get('number') or '', 'new': nieuw, 'phone': o['code'] == 'gevaar'}


@api('edr.controle.stand')
def edr_controle_stand(c: Ctx, b: dict) -> dict:
    """Staat het Datto-component klaar? Met het script om te kopiëren ({script: true})."""
    import sys
    from pathlib import Path
    from . import h_rmm as R
    _zet_auth(c)
    uit = {'name': COMPONENT, 'ready': bool(R._sleutels() and component(bool(b.get('fresh')))), 'at': datetime.now().strftime('%H:%M')}
    if b.get('script'):
        basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' / 'datto' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2] / 'server' / 'datto'
        uit['text'] = (basis / SCRIPT).read_text(encoding='utf-8-sig')
    return uit
