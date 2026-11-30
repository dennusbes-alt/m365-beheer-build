// Documentatie (startscherm): de documentatie uit IT Glue per klant zoeken en lezen. Werkinstructies, projectdocumentatie en
// afvinklijsten die de app zelf maakt zijn hier te bewerken, aan te maken en te verwijderen; overige documenten openen in IT Glue.
import { Fragment, useEffect, useState } from 'react';
import { BookOpen, Building2, BriefcaseBusiness, ExternalLink, FileText, FolderOpen, Lightbulb, Link2, Network, Pencil, Plus, RefreshCw, Save, Ticket, Trash2, X } from 'lucide-react';
import { TicketKiezen } from './ActiefTicket.jsx';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading, SearchBox } from './ui.jsx';

const LABEL = { titel: 'Titel', 'vraag-of-probleem': 'Vraag of probleem', oplossing: 'Oplossing', ticket: 'Ticket', trefwoorden: 'Trefwoorden',
  project: 'Project', soort: 'Soort', inhoud: 'Inhoud', bijgewerkt: 'Bijgewerkt', medewerker: 'Medewerker', status: 'Status', afvinklijst: 'Afvinklijst', 'gekoppeld-aan': 'Gekoppeld aan' };
const LANG = new Set(['vraag-of-probleem', 'oplossing', 'inhoud', 'afvinklijst']);
const openUrl = (url) => act('open.url', { url }, { nobusy: true, quiet: true });

export default function Documentatie() {
  const [d, setD] = useState(null);
  const [org, setOrg] = useState('');
  const [q, setQ] = useState('');
  const [zoekOrg, setZoekOrg] = useState('');
  const laad = (o = org, z = q) => api('doc.overzicht', { org: o, q: z }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, orgs: [], docs: [] }));
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { const t = setTimeout(() => laad(org, q), q ? 300 : 0); return () => clearTimeout(t); }, [org, q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d?.loading) { const t = setTimeout(() => laad(), 4000); return () => clearTimeout(t); } return undefined; }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="klanten breed"><Loading text="Documentatie ophalen uit IT Glue..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><Msg kind="info">IT Glue is nog niet gekoppeld (app-beheerder: Servicedesk &gt; Instellingen).</Msg></div>;
  const lees = (doc) => openModal((close) => <DocVenster id={doc.id} close={close} />, { wide: true }).then((x) => { if (x) laad(); });
  const nieuw = async () => {
    const soort = await openModal((close) => <SoortKiezen close={close} />);
    if (!soort) return;
    const r = await openModal((close) => (soort === 'werkinstructie' ? <Bewerken doc={null} org={org} orgs={d.orgs} close={close} />
      : <NieuwDocument org={org} orgs={d.orgs} close={close} />), { wide: true });
    if (r) laad();
  };
  const orgs = d.orgs.filter((o) => !zoekOrg || o.name.toLowerCase().includes(zoekOrg.toLowerCase()));
  const groepen = {};
  d.docs.forEach((x) => { (groepen[x.type] = groepen[x.type] || []).push(x); });
  return (
    <div className="klanten breed">
      <div className="headrow" style={{ marginBottom: 8 }}>
        <div className="m"><h2 style={{ margin: 0 }}>Documentatie</h2>
          <div className="hint" style={{ margin: 0 }}>Uit IT Glue · {d.total} document(en){d.loading ? ' · wordt geladen...' : ''}. Projectdocumentatie en kennis worden automatisch aangevuld.</div></div>
        <div className="btns"><Btn v="p" icon={Plus} onClick={nieuw}>Nieuw document</Btn><Btn icon={RefreshCw} onClick={() => { setD(null); laad(); }}>Vernieuwen</Btn></div>
      </div>
      <div className="dc-raster">
        <div className="card" style={{ padding: 10 }}>
          <SearchBox value={zoekOrg} onChange={setZoekOrg} placeholder="Zoek klant..." />
          <div className="list" style={{ maxHeight: 'calc(100vh - 290px)', marginTop: 6 }}>
            {orgs.map((o) => (
              <div key={o.name} className={`li${org === o.name ? ' on' : ''}`} onClick={() => { setOrg(o.name); setQ(''); }}>
                <Building2 size={14} /><span className="m"><b>{o.name}</b></span><Chip k="mu">{o.count}</Chip></div>))}
          </div>
        </div>
        <div>
          <SearchBox value={q} onChange={setQ} placeholder={org ? `Zoek in de documentatie van ${org}...` : 'Zoek in alle documentatie...'} />
          {!org && !q ? <div className="hint" style={{ padding: 16 }}><BookOpen size={16} /> Kies links een klant of zoek in alle documentatie.</div>
            : !d.docs.length ? <div className="hint" style={{ padding: 16 }}>Geen documenten gevonden.</div>
              : Object.entries(groepen).map(([type, lijst]) => (
                <div key={type} style={{ marginTop: 12 }}>
                  <div className="dc-type">{/project/i.test(type) ? <FolderOpen size={15} /> : <FileText size={15} />}{type} <Chip k="mu">{lijst.length}</Chip></div>
                  {lijst.map((x) => (
                    <div key={x.id} className="sdq-rij" style={{ alignItems: 'center', cursor: 'pointer' }} onClick={() => lees(x)}>
                      <div className="sdq-hoofd"><div className="sdq-titel">{x.title} {x.own && <Chip k="g">beheerd door de app</Chip>}</div>
                        <div className="sdq-meta">{!org && <span>{x.org}</span>}{x.updated && <span>bijgewerkt {x.updated.split('-').reverse().join('-')}</span>}<span>{x.snippet}</span></div></div>
                      {x.url && <Btn s icon={ExternalLink} onClick={(e) => { e.stopPropagation(); openUrl(x.url); }} title="Openen in IT Glue" />}
                    </div>))}
                </div>))}
        </div>
      </div>
    </div>);
}

function DocVenster({ id, close }) {
  const [d, setD] = useState(null);
  const [bewerk, setBewerk] = useState(false);
  useEffect(() => { api('doc.lees', { id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, [id]);
  if (!d) return <Loading text="Document ophalen..." />;
  if (d.error) return <><Msg kind="warn">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close()}>Sluiten</button></div></>;
  if (bewerk) return <Bewerken doc={d} close={close} />;
  const weg = async () => {
    if (!await ask(`"${d.title}" verwijderen uit IT Glue? Dit kan niet ongedaan worden gemaakt.`, 'Verwijderen')) return;
    if (await act('doc.verwijder', { id: d.id }, { msg: 'Verwijderen...' })) { toast('Verwijderd uit IT Glue.', 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileText size={18} />{d.title}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{d.org} · {d.type}{d.updated ? ` · bijgewerkt ${d.updated.split('-').reverse().join('-')}` : ''}</div>
      {d.meta?.length > 0 && <div className="dc-meta">{d.meta.map((m) => <Fragment key={m.label}><span>{m.label}</span><b>{m.value}</b></Fragment>)}</div>}
      <div className="dc-doc">
        {(d.sections || []).map((s, i) => (
          <section key={i}>{s.label && <h4 className="dc-label">{s.label}</h4>}<div dangerouslySetInnerHTML={{ __html: s.html }} /></section>))}
        {!(d.sections || []).length && !d.meta?.length && <p className="hint">Geen tekst gevonden; bekijk het document in IT Glue.</p>}
      </div>
      {!d.own && <div className="hint">Dit document is niet door de app gemaakt; bewerk het in IT Glue.</div>}
      <div className="foot">
        {d.own && <button className="btn" onClick={weg}><Trash2 size={14} /> Verwijderen</button>}
        {d.url && <button className="btn" onClick={() => openUrl(d.url)}><ExternalLink size={14} /> Openen in IT Glue</button>}
        {d.own && <button className="btn" onClick={() => setBewerk(true)}><Pencil size={14} /> Bewerken</button>}
        <button className="btn p" onClick={() => close()}>Sluiten</button>
      </div>
    </>);
}

function Bewerken({ doc, org, orgs, close }) {
  const nieuw = !doc;
  const [v, setV] = useState(doc ? { ...doc.fields } : { titel: '', 'vraag-of-probleem': '', oplossing: '', trefwoorden: '' });
  const [klant, setKlant] = useState(org || '');
  const velden = Object.keys(v).filter((k) => !['bijgewerkt', 'status', 'soort', 'project', 'medewerker'].includes(k) || nieuw);
  const bewaar = async () => {
    const x = await act('doc.opslaan', { id: doc?.id, org: klant, fields: v }, { msg: nieuw ? 'Nalezen en opslaan in IT Glue...' : 'Opslaan in IT Glue...' });
    if (x) { toast(nieuw ? 'Werkinstructie nagelezen en opgeslagen in IT Glue.' : 'Opgeslagen in IT Glue.', 'g'); close(true); }
  };
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Pencil size={18} />{nieuw ? 'Nieuwe werkinstructie' : `Bewerken: ${doc.title}`}</h3>
      {nieuw && <>
        <label className="f">Klant (IT Glue-organisatie)</label>
        <select value={klant} onChange={(e) => setKlant(e.target.value)} style={{ width: 'auto', minWidth: 300 }}>
          <option value="" disabled>Kies de klant</option>{(orgs || []).map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}</select></>}
      {velden.map((k) => (
        <div key={k}><label className="f">{LABEL[k] || k}</label>
          {LANG.has(k) ? <textarea rows={k === 'inhoud' ? 14 : 6} value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            : <input value={v[k] || ''} onChange={(e) => setV({ ...v, [k]: e.target.value })} style={{ width: '100%' }} />}</div>))}
      <div className="hint">Werkinstructies worden voor het opslaan nagelezen op inhoud, duidelijkheid en spelling; alleen een echte oplossing gaat naar IT Glue.</div>
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!String(v.titel || '').trim() || (nieuw && !klant)} onClick={bewaar}><Save size={14} /> Opslaan</button></div>
    </>);
}

// Projecten: stand van de projectdocumentatie en 'nu bijwerken'
export function ProjectDocumentatie({ projectId }) {
  const [s, setS] = useState(null);
  const laad = () => api('doc.project.stand', { projectId }, { quiet: true }).then(setS).catch(() => setS({}));
  useEffect(() => { laad(); }, [projectId]); // eslint-disable-line react-hooks/exhaustive-deps
  const nu = async () => {
    const x = await act('doc.project', { projectId }, { msg: 'Projectdocumentatie opbouwen in IT Glue (kan een minuut duren)...' });
    if (x) { toast(`Projectdocumentatie bijgewerkt in IT Glue: ${x.docs.map((d) => d.soort).join(', ')}.`, 'g'); laad(); }
  };
  if (!s) return null;
  return (
    <div className="pr-doc">
      <FolderOpen size={15} />
      <span>Projectdocumentatie in IT Glue: {s.at ? <>bijgewerkt {s.at.replace('T', ' ').slice(5)} ({s.by}) · {s.docs.join(', ')}</> : 'nog niet opgebouwd'}
        {s.planned && <> · <b>wordt binnen 5 minuten bijgewerkt</b></>}</span>
      <Btn s icon={RefreshCw} onClick={nu}>Nu bijwerken</Btn>
    </div>);
}

// Nieuw document: eerst kiezen wat het is (werkinstructie of documentatie bij een klant)
function SoortKiezen({ close }) {
  const Kaart = ({ k, icon: I, titel, tekst, voorbeeld }) => (
    <div className="card tegelklik dc-keuze" onClick={() => close(k)}>
      <I size={22} /><div><b>{titel}</b><div className="hint" style={{ margin: '2px 0 0' }}>{tekst}</div><div className="hint" style={{ margin: '4px 0 0' }}><i>Bijvoorbeeld: {voorbeeld}</i></div></div>
    </div>);
  return (
    <>
      <h3>Wat wil je vastleggen?</h3>
      <div style={{ display: 'grid', gap: 10 }}>
        <Kaart k="document" icon={Network} titel="Documentatie bij een klant" tekst="Hoe het bij deze klant is ingericht: netwerk, een oplevering, configuratie of een handleiding. Snel in te vullen met een sjabloon; optioneel te koppelen aan een ticket of project."
          voorbeeld="netwerkdocumentatie na een oplevering, opleverdocument van een project, configuratie van de firewall" />
        <Kaart k="werkinstructie" icon={Lightbulb} titel="Werkinstructie (kennis)" tekst="Hoe je een probleem oplost of iets instelt, zodat een collega het de volgende keer zelf kan. Wordt eerst nagelezen en komt terug als oplossing bij vergelijkbare tickets."
          voorbeeld="Outlook start niet op: profiel herstellen" />
      </div>
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button></div>
    </>);
}

const SJABLOON = {
  Netwerkdocumentatie: `# Internetverbinding
- Provider en abonnement:
- Vast IP-adres:
# Router / firewall
- Merk en model:
- Beheeradres (intern):
- Firmwareversie:
# Netwerk
- LAN (IP-reeks, gateway, DHCP):
- VLAN's:
- Gastennetwerk:
# Wifi
- Netwerknamen (SSID):
- Access points (merk, aantal, locatie):
# Switches
- Merk/model en locatie:
# Servers, NAS en printers
-
# Bijzonderheden
- `,
  Opleverdocument: `# Wat is opgeleverd
-
# Wat is er ingericht
-
# Getest en akkoord
- Getest door / met:
- Akkoord van de klant:
# Openstaande punten
-
# Afspraken voor beheer
- `,
  Configuratie: `# Systeem
- Naam en functie:
- Locatie / adres:
# Instellingen
-
# Wijzigingen
- Datum en wat:`,
  Handleiding: `# Doel
Waarvoor is deze handleiding?
# Stappen
1.
2.
3.
# Als het niet lukt
- `,
  Overig: '',
};

// Eenvoudige opmaak (# kop, - opsomming, 1. genummerd) als voorbeeld zoals het in IT Glue komt
function voorbeeldHtml(t) {
  const esc = (x) => x.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  let uit = ''; let lijst = null;
  (t || '').split('\n').forEach((r) => {
    const kop = r.match(/^(#{1,3})\s+(.*)/); const li = r.match(/^\s*(?:[-*]|(\d+)[.)])\s+(.*)/);
    if (lijst && !li) { uit += `</${lijst}>`; lijst = null; }
    if (kop) uit += `<h${kop[1].length + 1}>${esc(kop[2])}</h${kop[1].length + 1}>`;
    else if (li) { const s = li[1] ? 'ol' : 'ul'; if (lijst !== s) { if (lijst) uit += `</${lijst}>`; uit += `<${s}>`; lijst = s; } uit += `<li>${esc(li[2])}</li>`; }
    else if (r.trim()) uit += `<p>${esc(r)}</p>`;
  });
  return uit + (lijst ? `</${lijst}>` : '');
}

function NieuwDocument({ org, orgs, close }) {
  const [klant, setKlant] = useState(org || '');
  const [soort, setSoort] = useState('Netwerkdocumentatie');
  const [titel, setTitel] = useState('');
  const [inhoud, setInhoud] = useState(SJABLOON.Netwerkdocumentatie);
  const [koppel, setKoppel] = useState(null);
  const [kiezen, setKiezen] = useState(false);
  const [voorbeeld, setVoorbeeld] = useState(false);
  useEffect(() => { api('tl.actief', {}, { quiet: true }).then((r) => { if (r.ticket) setKoppel(r.ticket); }).catch(() => {}); }, []);
  const kiesSoort = (s) => {
    const leeg = !inhoud.trim() || Object.values(SJABLOON).includes(inhoud);
    setSoort(s);
    if (leeg) setInhoud(SJABLOON[s]);
    if (!titel.trim() || /^(Netwerkdocumentatie|Opleverdocument|Configuratie|Handleiding)/.test(titel)) setTitel(s === 'Overig' ? '' : `${s}${klant ? ` ${klant}` : ''}`);
  };
  const opslaan = async () => {
    const r = await act('doc.nieuw', { org: klant, kind: soort, title: titel, content: inhoud, link: koppel }, { msg: 'Opslaan in IT Glue...' });
    if (r) {
      toast(`Opgeslagen in IT Glue bij ${r.org}${r.note && !r.note.startsWith('niet') ? `; notitie op ${r.note}` : ''}.`, 'g');
      if (r.note?.startsWith('niet')) toast(`Notitie op het ticket/de taak ${r.note}.`, 'e');
      close(true);
    }
  };
  if (kiezen) return <TicketKiezen titel="Koppelen aan ticket of projecttaak" uitleg="Optioneel. Op het gekozen ticket of de projecttaak komt een notitie met een link naar dit document in IT Glue." close={(x) => { if (x) setKoppel(x); setKiezen(false); }} />;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Network size={18} />Documentatie vastleggen</h3>
      <div className="row">
        <div><label className="f">Klant (IT Glue-organisatie)</label>
          <select value={klant} onChange={(e) => setKlant(e.target.value)}><option value="" disabled>Kies de klant</option>{(orgs || []).map((o) => <option key={o.name} value={o.name}>{o.name}</option>)}</select></div>
        <div><label className="f">Soort</label>
          <select value={soort} onChange={(e) => kiesSoort(e.target.value)}>{Object.keys(SJABLOON).map((s) => <option key={s} value={s}>{s}</option>)}</select></div>
      </div>
      <label className="f">Titel</label>
      <input value={titel} onChange={(e) => setTitel(e.target.value)} placeholder="bijv. Netwerkdocumentatie hoofdkantoor" style={{ width: '100%' }} />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }}>
        <label className="f">Inhoud</label>
        <div className="tv-filter" style={{ marginBottom: 4 }}><button className={!voorbeeld ? 'on' : ''} onClick={() => setVoorbeeld(false)}>Schrijven</button><button className={voorbeeld ? 'on' : ''} onClick={() => setVoorbeeld(true)}>Voorbeeld</button></div>
      </div>
      {voorbeeld ? <div className="dc-doc" style={{ minHeight: 260, maxHeight: 420, overflow: 'auto' }} dangerouslySetInnerHTML={{ __html: voorbeeldHtml(inhoud) || '<p class="hint">Nog leeg.</p>' }} />
        : <textarea rows={16} value={inhoud} onChange={(e) => setInhoud(e.target.value)} style={{ fontFamily: 'inherit' }} />}
      <div className="hint" style={{ marginTop: 2 }}>Opmaak: <b># </b>kop, <b>- </b>opsomming, <b>1. </b>genummerde stap. Niet ingevulde punten uit het sjabloon worden bij het opslaan weggelaten. Wachtwoorden niet hier, maar in IT Glue bij Passwords.</div>
      <label className="f">Koppelen aan ticket of project (optioneel)</label>
      {koppel ? (
        <div className="btns" style={{ margin: 0, alignItems: 'center' }}>
          <Chip k="b">{koppel.soort === 'taak' ? <BriefcaseBusiness size={12} /> : <Ticket size={12} />} {koppel.soort === 'taak' ? `${koppel.title}${koppel.project ? ` · ${koppel.project}` : ''}` : `${koppel.number} ${koppel.title || ''}`}</Chip>
          <Btn s icon={X} onClick={() => setKoppel(null)}>Niet koppelen</Btn><Btn s onClick={() => setKiezen(true)}>Ander ticket of taak</Btn>
          <span className="hint" style={{ margin: 0 }}>Er komt een notitie met de link op dit ticket/deze taak.</span></div>
      ) : <div className="btns" style={{ margin: 0, alignItems: 'center' }}><Btn s icon={Link2} onClick={() => setKiezen(true)}>Ticket of projecttaak kiezen</Btn><span className="hint" style={{ margin: 0 }}>Mag je overslaan.</span></div>}
      <div className="foot"><button className="btn" onClick={() => close()}>Annuleren</button>
        <button className="btn p" disabled={!klant || !titel.trim() || !inhoud.trim()} onClick={opslaan}><Save size={14} /> Opslaan in IT Glue</button></div>
    </>);
}

