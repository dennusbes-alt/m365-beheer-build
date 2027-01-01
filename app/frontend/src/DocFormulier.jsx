// Gestructureerd invullen van documentatie (v2.116.2): per soort onderdelen (kaarten) met velden, uitleg, voorbeelden en keuzes.
// Het resultaat wordt een net opgemaakt document (tabellen per onderdeel) voor IT Glue: structHtml (ook het live voorbeeld).
import { useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronRight, ClipboardCheck, Cpu, FileText, Globe, Info, ListOrdered, Network, Plus, Router, Server, Settings2, Shield, Sparkles, Trash2, Wifi, Wrench } from 'lucide-react';
import { api } from './api.js';
import { toast } from './overlays.jsx';

// Veldsoorten: t = tekst (met suggesties in s), k = keuze (o), l = lijst (één regel per punt), s = stappen
export const FORMULIEREN = {
  Netwerkdocumentatie: [
    { k: 'internet', t: 'Internetverbinding', I: Globe, u: 'De verbinding naar buiten. Staat vaak op de factuur of in het klantportaal van de provider.', v: [
      { k: 'provider', l: 'Provider', s: ['KPN Zakelijk', 'Ziggo Zakelijk', 'Odido Zakelijk', 'Eurofiber', 'Glasvezel Buitenaf', 'Tweak', 'Delta Fiber'] },
      { k: 'type', l: 'Soort verbinding', f: 'k', o: ['Glasvezel', 'Kabel (coax)', 'DSL/VDSL', '4G/5G', 'Straalverbinding'] },
      { k: 'snelheid', l: 'Snelheid', p: 'bijv. 1000/1000 Mbit/s', s: ['100/100 Mbit/s', '500/500 Mbit/s', '1000/1000 Mbit/s', '1000/50 Mbit/s'] },
      { k: 'ip', l: 'Vast IP-adres', p: 'bijv. 84.12.34.56 (of een reeks /29)' },
      { k: 'backup', l: 'Back-upverbinding', f: 'k', o: ['Geen', '4G/5G-router', 'Tweede glasvezel/kabel', 'Via de firewall (failover)'] },
      { k: 'contract', l: 'Klantnummer / contract', p: 'bijv. klantnummer of contractnummer bij de provider' },
    ] },
    { k: 'firewall', t: 'Router en firewall', I: Shield, u: 'Het apparaat tussen internet en het netwerk. Beheerwachtwoord hoort in IT Glue bij Passwords, niet hier.', v: [
      { k: 'merk', l: 'Merk en model', s: ['Fortinet FortiGate 40F', 'Fortinet FortiGate 60F', 'Sophos XGS 87', 'Sophos XGS 107', 'Ubiquiti UniFi Dream Machine Pro', 'WatchGuard Firebox T25', 'SonicWall TZ270', 'DrayTek Vigor 2865', 'Router van de provider'] },
      { k: 'beheer', l: 'Beheeradres (intern)', p: 'bijv. https://192.168.1.1:4443' },
      { k: 'firmware', l: 'Firmwareversie', p: 'bijv. 7.4.3' },
      { k: 'cloud', l: 'Beheerd via', f: 'k', o: ['Lokaal', 'FortiCloud', 'Sophos Central', 'UniFi Site Manager', 'WatchGuard Cloud', 'Provider'] },
      { k: 'vpn', l: 'VPN', f: 'k', o: ['Geen', 'OpenVPN', 'SSL-VPN / FortiClient', 'IPsec (site-to-site)', 'WireGuard', 'Sophos Connect', 'Anders'] },
      { k: 'licentie', l: 'Licentie / support tot', p: 'bijv. 01-03-2027' },
    ] },
    { k: 'lan', t: 'Netwerk (LAN)', I: Network, u: 'De adressen in het kantoornetwerk. Kijk op de firewall of de DHCP-server.', v: [
      { k: 'reeks', l: 'IP-reeks', p: 'bijv. 192.168.1.0/24' },
      { k: 'gateway', l: 'Gateway', p: 'bijv. 192.168.1.1' },
      { k: 'dhcp', l: 'DHCP-server', f: 'k', o: ['Firewall/router', 'Windows-server', 'Switch', 'Geen (vaste adressen)'] },
      { k: 'dhcpreeks', l: 'DHCP-reeks', p: 'bijv. 192.168.1.100 - 192.168.1.200' },
      { k: 'dns', l: 'DNS-servers', p: 'bijv. 192.168.1.10 (DC), 1.1.1.1' },
      { k: 'vlans', l: "VLAN's", f: 'l', p: '10 - Kantoor - 192.168.10.0/24\n20 - Telefonie - 192.168.20.0/24\n30 - Gasten - 192.168.30.0/24' },
    ] },
    { k: 'wifi', t: 'Wifi', I: Wifi, u: 'Draadloze netwerken. Het wifi-wachtwoord hoort in IT Glue bij Passwords.', v: [
      { k: 'systeem', l: 'Systeem', s: ['Ubiquiti UniFi', 'Aruba Instant On', 'Cisco Meraki', 'Fortinet FortiAP', 'Sophos AP', 'Wifi van de router'] },
      { k: 'ssid', l: 'Netwerknamen (SSID)', p: 'bijv. Kantoor, Kantoor-Gast' },
      { k: 'gast', l: 'Gastennetwerk', f: 'k', o: ['Ja, gescheiden van het kantoornetwerk', 'Ja, maar niet gescheiden', 'Nee'] },
      { k: 'ap', l: 'Access points', f: 'l', p: 'AP-01 - begane grond receptie\nAP-02 - eerste verdieping' },
    ] },
    { k: 'switches', t: 'Switches', I: Router, u: 'Netwerkswitches met locatie (bijv. serverkast, meterkast).', v: [
      { k: 'lijst', l: 'Switches', f: 'l', p: 'HPE Aruba 1930 24G PoE - serverkast\nUniFi USW-Lite-8-PoE - vergaderruimte' },
      { k: 'poe', l: 'PoE in gebruik voor', f: 'k', o: ['Access points', 'Telefoons', 'Camera\'s', 'Access points en telefoons', 'Niet in gebruik'] },
    ] },
    { k: 'apparaten', t: 'Servers, NAS en printers', I: Server, u: 'Belangrijke apparaten met een vast adres. Haal ze op uit Datto RMM en vul aan.', rmm: true, v: [
      { k: 'lijst', l: 'Apparaten', f: 'l', p: 'SRV-DC01 - Windows Server 2022 - 192.168.1.10 - domeincontroller\nNAS01 - Synology DS923+ - 192.168.1.20 - back-up\nPRN-01 - HP LaserJet - 192.168.1.50' },
    ] },
    { k: 'extra', t: 'Bijzonderheden', I: Info, u: 'Alles wat een collega moet weten: rare instellingen, afspraken met de provider, bekende problemen.', v: [
      { k: 'tekst', l: 'Bijzonderheden', f: 'l', p: 'bijv. Poort 3389 staat NIET open; extern werken alleen via VPN' },
    ] },
  ],
  Opleverdocument: [
    { k: 'wat', t: 'Wat is opgeleverd', I: ClipboardCheck, u: 'In gewone taal, zodat de klant het ook begrijpt.', v: [
      { k: 'lijst', l: 'Opgeleverd', f: 'l', p: 'Nieuwe firewall met VPN voor thuiswerken\n12 laptops ingericht via Intune' },
    ] },
    { k: 'inrichting', t: 'Wat is er ingericht', I: Settings2, u: 'De technische kant: wat staat waar en hoe.', v: [
      { k: 'lijst', l: 'Ingericht', f: 'l', p: 'MFA verplicht voor alle gebruikers\nBack-up van Microsoft 365 via Datto SaaS' },
    ] },
    { k: 'test', t: 'Getest en akkoord', I: CheckCircle2, u: 'Wie heeft het getest en heeft de klant akkoord gegeven?', v: [
      { k: 'door', l: 'Getest door / met', p: 'bijv. Jan (Justdata) met de office manager' },
      { k: 'akkoord', l: 'Akkoord van de klant', f: 'k', o: ['Ja, akkoord', 'Akkoord met opmerkingen', 'Nog niet'] },
      { k: 'datum', l: 'Datum oplevering', p: 'dd-mm-jjjj' },
    ] },
    { k: 'open', t: 'Openstaande punten', I: Wrench, u: 'Wat nog moet gebeuren, met wie het oppakt.', v: [
      { k: 'lijst', l: 'Openstaand', f: 'l', p: 'Oude NAS afvoeren - Justdata - voor 1 maart' },
    ] },
    { k: 'beheer', t: 'Afspraken voor beheer', I: FileText, u: 'Hoe het vanaf nu wordt beheerd.', v: [
      { k: 'lijst', l: 'Afspraken', f: 'l', p: 'Updates firewall maandelijks door Justdata\nNieuwe medewerkers aanmelden via de servicedesk' },
    ] },
  ],
  Configuratie: [
    { k: 'systeem', t: 'Systeem', I: Cpu, u: 'Om welk systeem of welke dienst gaat het?', v: [
      { k: 'naam', l: 'Naam en functie', p: 'bijv. SRV-APP01 - boekhoudpakket' },
      { k: 'soort', l: 'Soort', f: 'k', o: ['Server', 'Applicatie', 'Clouddienst', 'Netwerkapparaat', 'Telefonie', 'Printer/scanner', 'Anders'] },
      { k: 'locatie', l: 'Locatie / adres', p: 'bijv. serverkast kantoor, of https://portal.leverancier.nl' },
      { k: 'leverancier', l: 'Leverancier en support', p: 'bijv. leverancier, telefoonnummer support' },
      { k: 'versie', l: 'Versie', p: 'bijv. 2024.2' },
    ] },
    { k: 'instellingen', t: 'Instellingen', I: Settings2, u: 'De belangrijkste instellingen, zodat iemand het kan herstellen of nabouwen.', v: [
      { k: 'lijst', l: 'Instellingen', f: 'l', p: 'Database op D:\\Data\nDagelijkse taak om 02:00 voor de export' },
    ] },
    { k: 'wijzigingen', t: 'Wijzigingen', I: Wrench, u: 'Wat is er wanneer veranderd?', v: [
      { k: 'lijst', l: 'Wijzigingen', f: 'l', p: '04-12-2026 - update naar 2024.2 - Justdata' },
    ] },
  ],
  // v2.170: proceduresjabloon uit het adviesrapport (werkwijze van Justdata of afspraak met de klant)
  Procedure: [
    { k: 'kop', t: 'Procedure', I: Info, u: 'Waar gaat het over en wie is ervoor verantwoordelijk?', v: [
      { k: 'naam', l: 'Naam van het proces', p: 'bijv. Medewerker uit dienst' },
      { k: 'doel', l: 'Doel', p: 'bijv. Het account is op tijd dicht en de klant betaalt niet voor licenties die niet meer nodig zijn' },
      { k: 'eigenaar', l: 'Proceseigenaar', p: 'functie, bijv. Teamleider servicedesk' },
      { k: 'rollen', l: 'Wie doet wat', f: 'l', p: 'Servicedesk: aanvraag vastleggen en uitvoeren\nDirectie: bestelling goedkeuren' },
    ] },
    { k: 'stappen', t: 'Stappen', I: ListOrdered, u: 'Eén handeling per stap, in de volgorde waarin je het doet.', v: [
      { k: 'stappen', l: 'Stappen', f: 's' },
    ] },
    { k: 'vastleggen', t: 'Vastleggen en controleren', I: ClipboardCheck, u: 'Waar leg je het vast, en hoe zie je dat het goed is gegaan?', v: [
      { k: 'systemen', l: 'Gebruikte systemen', p: 'bijv. Justdata beheer, Autotask, Exact' },
      { k: 'registratie', l: 'Wat leg je vast', f: 'l', p: 'Uren op het ticket\nAfvinklijst volledig' },
      { k: 'controle', l: 'Controlepunten', f: 'l', p: 'Alle stappen afgevinkt of n.v.t. met reden' },
      { k: 'afronding', l: 'Klaar als', f: 'l', p: 'De klant weet dat het klaar is\nEr staan geen acties meer open' },
    ] },
    { k: 'afwijking', t: 'Als het anders loopt', I: Wrench, u: 'Wat doe je als een stap niet kan of iets niet klopt?', v: [
      { k: 'lijst', l: 'Afwijkingen', f: 'l', p: 'Klopt er iets niet: meld het bij Controle > Afwijkingen' },
    ] },
    { k: 'beheer', t: 'Beheer van dit document', I: FileText, u: 'Zodat iedereen de juiste versie gebruikt.', v: [
      { k: 'versie', l: 'Versie en datum', p: 'bijv. 1.0, 4 januari 2027' },
      { k: 'nakijken', l: 'Opnieuw nakijken', f: 'k', o: ['Elke maand', 'Elk kwartaal', 'Elk half jaar', 'Elk jaar'] },
      { k: 'akkoord', l: 'Akkoord door', p: 'functie, bijv. directie' },
    ] },
  ],
  Handleiding: [
    { k: 'doel', t: 'Doel', I: Info, u: 'Waarvoor is deze handleiding en voor wie?', v: [
      { k: 'doel', l: 'Waarvoor', p: 'bijv. Inloggen op de VPN vanaf thuis' },
      { k: 'voor', l: 'Voor wie', f: 'k', o: ['Medewerkers van de klant', 'Servicedesk (Justdata)', 'Beheerders', 'Iedereen'] },
    ] },
    { k: 'stappen', t: 'Stappen', I: ListOrdered, u: 'Eén handeling per stap, in de volgorde waarin je het doet.', v: [
      { k: 'stappen', l: 'Stappen', f: 's' },
    ] },
    { k: 'mislukt', t: 'Als het niet lukt', I: Wrench, u: 'Bekende fouten en wat je dan doet.', v: [
      { k: 'lijst', l: 'Oplossingen', f: 'l', p: 'Foutmelding "Credential invalid": wachtwoord opnieuw invoeren\nLukt het niet: bel de servicedesk' },
    ] },
  ],
};

const leeg = (v) => (Array.isArray(v) ? !v.some((x) => String(x || '').trim()) : !String(v || '').trim());
const regels = (v) => String(v || '').split('\n').map((x) => x.trim()).filter(Boolean);
const esc = (x) => String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

export function telIngevuld(soort, w) {
  const velden = (FORMULIEREN[soort] || []).flatMap((s) => s.v.map((v) => w[`${s.k}.${v.k}`]));
  return { n: velden.filter((x) => !leeg(x)).length, totaal: velden.length };
}

// Net document voor IT Glue: kop met gegevens, per onderdeel een kop en een tabel (of lijst/stappen). Niet ingevulde velden vallen weg.
export function structHtml(soort, w, { klant = '', titel = '' } = {}) {
  const th = 'style="text-align:left;width:32%;padding:6px 10px;background:#eef5fa;border:1px solid #d7e3ec;vertical-align:top"';
  const td = 'style="padding:6px 10px;border:1px solid #d7e3ec;vertical-align:top"';
  let uit = '';
  (FORMULIEREN[soort] || []).forEach((s) => {
    const gevuld = s.v.filter((v) => !leeg(w[`${s.k}.${v.k}`]));
    if (!gevuld.length) return;
    uit += `<h2>${esc(s.t)}</h2>`;
    const rijen = gevuld.filter((v) => !['l', 's'].includes(v.f));
    if (rijen.length) {
      uit += `<table style="border-collapse:collapse;width:100%" border="1" cellpadding="6"><tbody>${rijen.map((v) => `<tr><th ${th}>${esc(v.l)}</th><td ${td}>${esc(w[`${s.k}.${v.k}`])}</td></tr>`).join('')}</tbody></table>`;
    }
    gevuld.filter((v) => v.f === 'l').forEach((v) => {
      const r = regels(w[`${s.k}.${v.k}`]);
      if (s.v.length > 1) uit += `<h3>${esc(v.l)}</h3>`;
      uit += `<ul>${r.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;
    });
    gevuld.filter((v) => v.f === 's').forEach((v) => {
      uit += `<ol>${(w[`${s.k}.${v.k}`] || []).filter((x) => String(x || '').trim()).map((x) => `<li>${esc(x)}</li>`).join('')}</ol>`;
    });
  });
  return uit;
}

// Tekstversie (voor de terugval naar flexible assets en het zoeken): # kop, - punt, 1. stap
export function structTekst(soort, w) {
  const uit = [];
  (FORMULIEREN[soort] || []).forEach((s) => {
    const gevuld = s.v.filter((v) => !leeg(w[`${s.k}.${v.k}`]));
    if (!gevuld.length) return;
    uit.push(`# ${s.t}`);
    gevuld.forEach((v) => {
      if (v.f === 'l') regels(w[`${s.k}.${v.k}`]).forEach((x) => uit.push(`- ${x}`));
      else if (v.f === 's') (w[`${s.k}.${v.k}`] || []).filter((x) => String(x || '').trim()).forEach((x, i) => uit.push(`${i + 1}. ${x}`));
      else uit.push(`- ${v.l}: ${w[`${s.k}.${v.k}`]}`);
    });
  });
  return uit.join('\n');
}

function Veld({ id, v, waarde, zet }) {
  if (v.f === 'k') return (
    <div className="df-keuzes">{v.o.map((o) => <button type="button" key={o} className={waarde === o ? 'on' : ''} onClick={() => zet(waarde === o ? '' : o)}>{o}</button>)}</div>);
  if (v.f === 'l') return <textarea rows={Math.max(3, regels(waarde).length + 1)} value={waarde || ''} onChange={(e) => zet(e.target.value)} placeholder={v.p} />;
  if (v.f === 's') {
    const lijst = (waarde && waarde.length ? waarde : ['']);
    return (
      <div className="df-stappen">
        {lijst.map((x, i) => (
          <div key={i} className="df-stap"><span className="df-stapnr">{i + 1}</span>
            <input value={x} placeholder={i === 0 ? 'bijv. Open de app OpenVPN Connect' : 'Volgende stap...'} onChange={(e) => zet(lijst.map((y, j) => (j === i ? e.target.value : y)))}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); zet([...lijst.slice(0, i + 1), '', ...lijst.slice(i + 1)]); } }} />
            {lijst.length > 1 && <button type="button" className="df-weg" title="Stap weghalen" onClick={() => zet(lijst.filter((_, j) => j !== i))}><Trash2 size={14} /></button>}
          </div>))}
        <button type="button" className="linkknop" onClick={() => zet([...lijst, ''])}><Plus size={13} /> Stap toevoegen</button>
        <span className="hint" style={{ margin: '0 0 0 8px' }}>Enter = nieuwe stap</span>
      </div>);
  }
  return (
    <>
      <input value={waarde || ''} onChange={(e) => zet(e.target.value)} placeholder={v.p || (v.s ? `bijv. ${v.s[0]}` : '')} list={v.s ? `dl-${id}` : undefined} />
      {v.s && <datalist id={`dl-${id}`}>{v.s.map((x) => <option key={x} value={x} />)}</datalist>}
      {v.s && !waarde && <div className="df-sugg">{v.s.slice(0, 4).map((x) => <button type="button" key={x} onClick={() => zet(x)}>{x}</button>)}</div>}
    </>);
}

export function DocFormulier({ soort, w, setW, klant }) {
  const [dicht, setDicht] = useState({});
  const [rmmBezig, setRmmBezig] = useState(false);
  const zet = (k, x) => setW((o) => ({ ...o, [k]: x }));
  const uitRmm = async (s) => {
    if (!klant) { toast('Kies eerst de klant.', 'e'); return; }
    setRmmBezig(true);
    try {
      const r = await api('rmm.siteapparaten', { companyName: klant, servers: true }, { quiet: true });
      const devs = (r.devices || []).filter((d) => !/workstation|desktop|laptop|notebook/i.test(`${d.type}`) || /server/i.test(`${d.os}`));
      if (!devs.length) { toast(r.configured === false ? 'Datto RMM is niet gekoppeld.' : `Geen servers of netwerkapparaten van ${klant} gevonden in Datto RMM.`, 'e'); return; }
      const nieuw = devs.map((d) => [d.name, d.os || d.type, d.ip, d.description].filter(Boolean).join(' - '));
      const k = `${s.k}.lijst`;
      const bestaand = regels(w[k]);
      zet(k, [...bestaand, ...nieuw.filter((x) => !bestaand.some((b) => b.split(' - ')[0] === x.split(' - ')[0]))].join('\n'));
      toast(`${devs.length} apparaat/apparaten uit Datto RMM toegevoegd. Vul de functie aan.`, 'g');
    } catch (e) { toast(e.message, 'e'); } finally { setRmmBezig(false); }
  };
  return (
    <div className="df">
      {(FORMULIEREN[soort] || []).map((s) => {
        const n = s.v.filter((v) => !leeg(w[`${s.k}.${v.k}`])).length;
        const open = !dicht[s.k];
        const I = s.I;
        return (
          <div key={s.k} className={`df-kaart${n ? ' gevuld' : ''}`}>
            <button type="button" className="df-kop" onClick={() => setDicht((d) => ({ ...d, [s.k]: open }))}>
              <span className="df-ic"><I size={16} /></span>
              <span className="df-t"><b>{s.t}</b><span>{s.u}</span></span>
              <span className={`df-tel${n === s.v.length ? ' vol' : ''}`}>{n ? (n === s.v.length ? <CheckCircle2 size={14} /> : `${n}/${s.v.length}`) : 'leeg'}</span>
              {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
            </button>
            {open && (
              <div className="df-velden">
                {s.rmm && <button type="button" className="df-rmm" disabled={rmmBezig} onClick={() => uitRmm(s)}><Sparkles size={14} />{rmmBezig ? 'Ophalen uit Datto RMM...' : `Ophalen uit Datto RMM${klant ? ` (${klant})` : ''}`}</button>}
                {s.v.map((v) => (
                  <div key={v.k} className={`df-veld${['l', 's', 'k'].includes(v.f) ? ' breed' : ''}`}>
                    <label>{v.l}</label>
                    <Veld id={`${s.k}-${v.k}`} v={v} waarde={w[`${s.k}.${v.k}`]} zet={(x) => zet(`${s.k}.${v.k}`, x)} />
                  </div>))}
              </div>)}
          </div>);
      })}
    </div>);
}
