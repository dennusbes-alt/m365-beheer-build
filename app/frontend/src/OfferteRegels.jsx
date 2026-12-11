// Regels van de offerte samenstellen (v2.109): gedeeld door het offertevenster en de contractdocumenten (sectie 3).
// Alles wat een klant kan afnemen: pakket + licenties + abonnementen (samensteller), losse licenties (Pax8), abonnementen
// (o.a. telefoon- en tabletbeheer met Intune, Secudoc), telefonie (IPOne), producten/hardware (voorraad, of snel een nieuw product),
// arbeid tegen het tarief Level 1 of Level 2, eenmalige kosten en vrije regels.
// Artikelcodes bepalen de groep in de offerte (PDF): B/V/E pakket, M licenties, A abonnementen, T telefonie, D diensten,
// L arbeid, P hardware en producten, S/X eenmalig.
import { useEffect, useRef, useState } from 'react';
import { Calculator, Clock, FileUp, Package, Phone, Plus, Repeat, Search, Shield, Trash2, Wrench } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';
import { STANDAARD_CFG, Samensteller } from './Contracten.jsx';
import { ProductImport } from './ProductImport.jsx';

export const eur = (n) => `€ ${Number(n || 0).toLocaleString('nl-NL', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const PER = { maand: '/mnd', jaar: '/jaar', eenmalig: '' };
export const TARIEVEN = { l1: 75, l2: 127.5 };
// Veelgebruikte eenmalige kosten (prijs daarna aanpassen; 0 = nog invullen)
const EENMALIG = [
  { naam: 'Migratie e-mail en bestanden', omschrijving: 'Overzetten van postvakken, OneDrive en gedeelde bestanden naar Microsoft 365', aantal: 1, prijs: 0 },
  { naam: 'Inrichten Microsoft 365-tenant', omschrijving: 'Tenant, domein, beveiliging en beleid volgens de Justdata-standaard', aantal: 1, prijs: 399 },
  { naam: 'Werkplek inrichten', omschrijving: 'Per computer: installatie, Intune en overzetten van gegevens', aantal: 1, prijs: 0 },
];
const GROEP = { B: 'Beheerpakket', V: 'Beheerpakket', E: 'Beheerpakket', M: 'Microsoft 365-licenties', A: 'Abonnementen', T: 'Telefonie',
  D: 'Overige diensten', L: 'Arbeid', P: 'Hardware en producten', S: 'Eenmalige kosten', X: 'Eenmalige kosten' };
const VOLGORDE = ['Beheerpakket', 'Microsoft 365-licenties', 'Abonnementen', 'Telefonie', 'Overige diensten', 'Arbeid', 'Hardware en producten', 'Eenmalige kosten'];
const letter = (r) => String(r?.code || '').slice(0, 1).toUpperCase();
// v2.139: abonnement (per maand / per jaar) in een eenmalige opdracht, bijv. een beveiligingsabonnement bij een router. Alleen met het merkteken
// abo (bewust gekozen); pakketregels en arbeid niet. Zelfde regel als h_contractdocs_tekst.klus_abo.
export const klusAbo = (r) => !!r.abo && ['maand', 'jaar'].includes(r.periode) && !['B', 'V', 'E', 'L'].includes(letter(r));
export const klusRegels = (regels) => (regels || []).map((r) => (klusAbo(r) ? r : { ...r, periode: 'eenmalig' }));
// Offerte wordt een eenmalige opdracht: abonnementen, licenties en telefonie per maand/jaar blijven doorlopen, de rest wordt eenmalig
export const naarKlus = (regels) => klusRegels((regels || []).map((r) => (['A', 'M', 'T', 'D'].includes(letter(r)) && ['maand', 'jaar'].includes(r.periode) ? { ...r, abo: true } : r)));
// Het product waar een abonnement bij hoort (bij = artikelcode van het product)
export const productVan = (r, regels) => (r.bij ? (regels || []).find((x) => x !== r && !x.bij && letter(x) === 'P' && x.code === r.bij) : null) || null;
export function groepVan(r) {
  const c = String(r.code || '').slice(0, 1).toUpperCase();
  if (['P', 'T', 'L'].includes(c)) return GROEP[c];
  if (r.periode === 'eenmalig') return 'Eenmalige kosten';
  return GROEP[c] || 'Overige diensten';
}
const volgendeCode = (regels, pre) => {
  const n = Math.max(0, ...regels.map((r) => String(r.code || '')).filter((c) => c.toUpperCase().startsWith(`${pre}-`)).map((c) => parseInt(c.slice(2), 10) || 0));
  return `${pre}-${String(n + 1).padStart(3, '0')}`;
};
export const offerteTotalen = (regels) => {
  const t = { maand: 0, jaar: 0, eenmalig: 0 };
  (regels || []).forEach((r) => { if (String(r.naam || '').trim()) t[r.periode in t ? r.periode : 'maand'] += (Number(r.prijs) || 0) * (Number(r.aantal) || 0); });
  return t;
};
const leeg = (w) => w === undefined || w === null || String(w).trim() === '';

// v2.122.11: eenmalige opdracht (producten, werk, inrichting) of doorlopend contract (pakket, licenties, abonnementen)? Keuze o.soort;
// zonder keuze: klus als alle regels hardware (P), arbeid (L) of eenmalig zijn. Een klus heeft geen looptijd of verlenging: alles eenmalig.
// Zelfde regel als h_contractdocs_tekst.is_klus.
export function isKlus(o) {
  const r = (o?.regels || []).filter((x) => String(x.naam || '').trim());
  if (o?.soort === 'klus') return true;
  if (o?.soort === 'contract') return r.length > 0 && r.every((x) => x.periode === 'eenmalig');   // v2.123: zonder doorlopende regel nooit een contract
  return r.some((x) => !klusAbo(x)) && r.every((x) => ['P', 'L', 'S', 'X'].includes(letter(x)) || x.periode === 'eenmalig' || klusAbo(x));
}

const SOORTEN = [
  { k: 'samen', l: 'Pakket + licenties', icon: Calculator, uitleg: 'Beheerpakket (Basis / Extra Veilig / Extra Veilig++), Microsoft 365-licenties en abonnementen samenstellen zoals op de offertepagina' },
  { k: 'lic', l: 'Licentie', icon: Shield, uitleg: 'Losse Microsoft 365-licentie uit Pax8, per termijn' },
  { k: 'abo', l: 'Abonnement', icon: Repeat, uitleg: 'Telefoonbeheer en tabletbeheer (Intune), Secudoc en andere abonnementen van Justdata' },
  { k: 'tel', l: 'Telefonie', icon: Phone, uitleg: 'Vaste telefonie en mobiel (IPOne)' },
  { k: 'prod', l: 'Product / hardware', icon: Package, uitleg: 'Uit de voorraad, of snel een nieuw product aanmaken' },
  { k: 'arbeid', l: 'Arbeid (L1 / L2)', icon: Clock, uitleg: 'Uren tegen het tarief Level 1 of Level 2' },
  { k: 'eenmalig', l: 'Eenmalig', icon: Wrench, uitleg: 'Inrichting, migratie en andere eenmalige kosten' },
];

// v = gegevens van de documenten (sa.docs.lees: data), met v.offerte.regels; setV werkt alles bij (ook pakket en omvang)
export function OfferteRegels({ v, setV }) {
  const o = v.offerte || {};
  const regels = o.regels || [];
  const klus = o?.soort === 'klus' || (!o?.soort && isKlus(o));
  const stdPeriode = klus ? 'eenmalig' : 'maand';
  const [open, setOpen] = useState('');
  // bevestigen binnen de offerte: een gewoon venster (ask) zou het offertevenster sluiten (de app toont één venster tegelijk)
  const [vraag, setVraag] = useState(null);
  const vraagRef = useRef(null);
  const bevestig = (tekst, ok) => new Promise((res) => setVraag({ tekst, ok, res }));
  useEffect(() => { if (vraag) vraagRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }); }, [vraag]);
  const antwoord = (ja) => { vraag?.res(ja); setVraag(null); };
  const zetO = (w) => setV({ ...v, offerte: { ...o, ...w } });
  const zetRegels = (n) => zetO({ regels: n });
  // v2.123.7: naam van een regel met product gewijzigd en het product staat er niet meer in = de koppeling vervalt
  // (anders kwam er bij definitief maken het oude product op de bestellijst, bijv. drie keer hetzelfde)
  const woorden = (t) => String(t || '').toLowerCase().match(/[a-z0-9]+/g)?.filter((x) => x.length > 1) || [];
  const past = (naam, pnaam) => { const pw = woorden(pnaam); if (!pw.length) return true; const rw = new Set(woorden(naam)); const s = pw.filter((x) => rw.has(x)).length; return s >= Math.max(1, Math.ceil(pw.length * 0.75)) || (s >= 2 && s >= Math.ceil(rw.size * 0.75)); };
  const zetRegel = (i, k, w) => zetRegels(regels.map((r, j) => {
    if (j !== i) return k === 'code' && r.bij && productVan(r, regels) === regels[i] ? { ...r, bij: w } : r;   // andere artikelcode: de koppeling gaat mee
    const n = { ...r, [k]: w };
    if (k === 'naam' && r.productId && !past(w, r.productNaam || r.naam)) { delete n.productId; delete n.productNaam; if (r.productOms && r.omschrijving === r.productOms) n.omschrijving = ''; delete n.productOms; }
    return n;
  }));
  // In een eenmalige opdracht is alles eenmalig, behalve wat echt doorloopt (abonnement, licentie, telefonie)
  const inSoort = (r, pre) => (!klus ? {} : ['A', 'M', 'T', 'D'].includes(pre) && ['maand', 'jaar'].includes(r.periode) ? { abo: true } : { periode: 'eenmalig' });
  const erbij = (r, pre) => { zetRegels([...regels, { omschrijving: '', aantal: 1, periode: stdPeriode, ...r, ...inSoort(r, pre), code: volgendeCode(regels, pre) }]); toast(`${r.naam} toegevoegd.`, 'g'); };
  // v2.139: eenmalig / per maand / per jaar. Een product per maand of per jaar is een abonnement: eigen artikelcode (A), zodat het op het contract
  // komt en niet op de bestellijst, en gekoppeld aan het product erboven. Terug naar eenmalig = weer de oude artikelcode.
  const zetPeriode = (i, w) => {
    const r = regels[i]; const c = letter(r); const n = { ...r, periode: w };
    let lijst = regels;
    if (w === 'eenmalig') {
      delete n.abo; delete n.bij;
      if (n.eerst) { n.code = regels.some((x, j) => j !== i && x.code === n.eerst) ? volgendeCode(regels, letter({ code: n.eerst }) || 'P') : n.eerst; delete n.eerst; }
    } else if (!['B', 'V', 'E', 'L'].includes(c)) {
      n.abo = true;
      if (['P', 'S', 'X', ''].includes(c)) {
        const erboven = c === 'P' ? regels.slice(0, i).filter((x) => letter(x) === 'P' && !x.bij && x.code !== r.code).pop() : null;
        if (r.code) n.eerst = r.code;
        n.code = volgendeCode(regels, 'A');
        if (erboven) n.bij = erboven.code;
        lijst = regels.map((x) => (c === 'P' && x.bij === r.code ? { ...x, bij: erboven?.code || '' } : x));
      }
    }
    zetRegels(lijst.map((x, j) => (j === i ? n : x)));
  };
  const [nieuw, setNieuw] = useState(-1);   // net toegevoegde regel: cursor in de naam
  const aboBij = (p) => {
    setNieuw(regels.length);
    zetRegels([...regels, { code: volgendeCode(regels, 'A'), naam: '', omschrijving: '', aantal: Number(p.aantal) || 1, prijs: 0, periode: 'maand', abo: true, bij: p.code }]);
  };
  const producten = regels.filter((r) => letter(r) === 'P' && !r.bij && r.code && !leeg(r.naam));
  // meerdere regels tegelijk (import): elke regel een eigen volgnummer
  const erbijMeer = (lijst, pre) => {
    const n = [...regels];
    lijst.forEach((r) => n.push({ omschrijving: '', aantal: 1, periode: stdPeriode, ...r, ...inSoort(r, pre), code: volgendeCode(n, pre) }));
    zetRegels(n);
  };
  const tarieven = { ...TARIEVEN, ...Object.fromEntries(Object.entries(o.tarieven || {}).filter(([, w]) => Number(w) > 0)) };
  const geldend = klus ? klusRegels(regels) : regels;   // periode zoals hij telt
  const t = offerteTotalen(geldend);
  const allesWeg = async () => {
    if (!await bevestig(`Alle ${regels.length} regel(s) uit de offerte verwijderen? De samenstelling van het pakket blijft bewaard.`, 'Alles verwijderen')) return;
    zetRegels([]); toast('Alle offerteregels verwijderd.', 'g');
  };
  const groepWeg = async (g, rijen) => {
    if (rijen.length > 1 && !await bevestig(`De ${rijen.length} regels van ${g} verwijderen?`, 'Verwijderen')) return;
    const weg = new Set(rijen.map(([, i]) => i));
    zetRegels(regels.filter((_, j) => !weg.has(j)));
  };
  // regels per groep (de index blijft die van de echte lijst)
  const groepen = {};
  // een abonnement dat bij een product hoort staat direct onder dat product
  regels.forEach((r, i) => {
    if (productVan(r, regels)) return;
    const g = (groepen[groepVan(geldend[i])] ||= []);
    g.push([r, i]);
    regels.forEach((x, j) => { if (productVan(x, regels) === r) g.push([x, j, r]); });
  });
  const namen = [...VOLGORDE.filter((g) => groepen[g]), ...Object.keys(groepen).filter((g) => !VOLGORDE.includes(g))];
  return (
    <>
      <div className="or-soorten">
        <span className="hint" style={{ margin: 0 }}>Toevoegen:</span>
        {SOORTEN.map((s) => <button key={s.k} type="button" title={s.uitleg} className={`btn s${open === s.k ? ' p' : ''}`} onClick={() => setOpen(open === s.k ? '' : s.k)}>
          <s.icon size={14} /> {s.l}</button>)}
        <Btn s icon={Plus} onClick={() => zetRegels([...regels, { code: '', naam: '', omschrijving: '', aantal: 1, prijs: 0, periode: stdPeriode }])}>Vrije regel</Btn>
        {regels.length > 0 && <span style={{ marginLeft: 'auto' }}><Btn s icon={Trash2} onClick={allesWeg}>Alle regels verwijderen</Btn></span>}
      </div>
      {open && <div className="card or-paneel">
        <div className="hint" style={{ marginTop: 0 }}>{SOORTEN.find((s) => s.k === open)?.uitleg}</div>
        {open === 'samen' && <SamenPaneel v={v} setV={setV} regels={regels} bevestig={bevestig} klaar={() => setOpen('')} />}
        {open === 'lic' && <LicentiePaneel erbij={erbij} />}
        {open === 'abo' && <AboPaneel erbij={erbij} />}
        {open === 'tel' && <TelefoniePaneel erbij={erbij} />}
        {open === 'prod' && <ProductPaneel erbij={erbij} erbijMeer={erbijMeer} />}
        {open === 'arbeid' && <ArbeidPaneel erbij={erbij} klus={klus} tarieven={tarieven} zetTarieven={(w) => zetO({ tarieven: { ...tarieven, ...w } })} />}
        {open === 'eenmalig' && <div className="btns">{EENMALIG.map((x) => <Btn s key={x.naam} onClick={() => erbij({ ...x, periode: 'eenmalig' }, 'X')}>+ {x.naam}</Btn>)}
          <Btn s onClick={() => erbij({ naam: 'Eenmalige kosten', aantal: 1, prijs: 0, periode: 'eenmalig' }, 'X')}>+ Andere eenmalige kosten</Btn></div>}
      </div>}
      {vraag && <div ref={vraagRef} className="or-vraag">
        <span>{vraag.tekst}</span>
        <Btn s onClick={() => antwoord(false)}>Annuleren</Btn>
        <button type="button" className="btn s d" onClick={() => antwoord(true)}>{vraag.ok}</button>
      </div>}
      <table className="tbl or-tabel" style={{ width: '100%', marginTop: 8 }}>
        <thead><tr><th style={{ width: 84 }}>Artikel</th><th>Omschrijving</th><th style={{ width: 68 }}>Aantal</th><th style={{ width: 92 }}>Prijs</th><th style={{ width: 130 }}>Periode</th><th style={{ width: 112, textAlign: 'right' }}>Totaal</th><th style={{ width: 36 }} /></tr></thead>
        <tbody>
          {namen.map((g) => {
            const sub = offerteTotalen(groepen[g].map(([, i]) => geldend[i]));
            return [
              <tr key={`g-${g}`} className="or-groep"><td colSpan={3}><b>{g}</b></td>
                <td colSpan={3} style={{ textAlign: 'right' }}>{[sub.eenmalig && `${eur(sub.eenmalig)}${g === 'Eenmalige kosten' ? '' : ' eenmalig'}`, sub.maand && `${eur(sub.maand)}/mnd`, sub.jaar && `${eur(sub.jaar)}/jaar`].filter(Boolean).join(' + ') || ''}</td>
                <td><button type="button" className="ib" title={`Alle regels van ${g} weghalen`} onClick={() => groepWeg(g, groepen[g])}><Trash2 size={14} /></button></td></tr>,
              ...groepen[g].map(([r, i, product]) => (
                <tr key={i} className={product ? 'or-bij' : undefined}>
                  <td><input value={r.code || ''} onChange={(e) => zetRegel(i, 'code', e.target.value)} style={{ width: '100%' }} title="De eerste letter bepaalt de groep in de offerte" /></td>
                  <td><input value={r.naam || ''} autoFocus={i === nieuw} onChange={(e) => zetRegel(i, 'naam', e.target.value)} placeholder={product ? 'Naam van het abonnement' : 'Product of dienst'} style={{ width: '100%' }} />
                    <input value={r.omschrijving || ''} onChange={(e) => zetRegel(i, 'omschrijving', e.target.value)} placeholder="Toelichting (optioneel)" style={{ width: '100%', marginTop: 3, fontSize: 12 }} />
                    {geldend[i].periode !== 'eenmalig' && !['B', 'V', 'E', 'L', 'P'].includes(letter(r)) && (product || producten.length > 0) && <label className="or-hoort">Hoort bij
                      <select value={product ? r.bij : ''} onChange={(e) => zetRegel(i, 'bij', e.target.value)}><option value="">geen product (los abonnement)</option>
                        {producten.map((x) => <option key={x.code} value={x.code}>{x.naam}</option>)}</select></label>}
                    {letter(r) === 'P' && !r.bij && r.code && !leeg(r.naam) && <button type="button" className="linkknop or-aboknop" onClick={() => aboBij(r)} title="Bijv. een beveiligingsabonnement of onderhoud bij dit apparaat, per maand of per jaar">
                      <Plus size={12} /> Abonnement bij dit product</button>}</td>
                  <td><input type="number" min="0" step={g === 'Arbeid' ? 0.25 : 1} value={r.aantal ?? ''} onChange={(e) => zetRegel(i, 'aantal', e.target.value === '' ? '' : Number(e.target.value))} style={{ width: '100%' }} />
                    {g === 'Arbeid' && <div className="hint" style={{ margin: 0 }}>uur</div>}</td>
                  <td><input type="number" step="0.01" value={r.prijs ?? ''} onChange={(e) => zetRegel(i, 'prijs', e.target.value === '' ? '' : Number(e.target.value))} style={{ width: '100%' }} /></td>
                  <td><select value={geldend[i].periode || 'maand'} disabled={klus && ['B', 'V', 'E', 'L'].includes(letter(r))} title={klus && ['B', 'V', 'E', 'L'].includes(letter(r)) ? 'In een eenmalige opdracht zijn pakket en arbeid eenmalig; per maand kan in een doorlopend contract' : 'Per maand of per jaar = abonnement'} onChange={(e) => (letter(r) === 'L' || ['B', 'V', 'E'].includes(letter(r)) ? zetRegel(i, 'periode', e.target.value) : zetPeriode(i, e.target.value))} style={{ width: '100%' }}>
                    <option value="maand">per maand</option><option value="jaar">per jaar</option><option value="eenmalig">eenmalig</option></select></td>
                  <td style={{ textAlign: 'right' }}>{eur((Number(r.prijs) || 0) * (Number(r.aantal) || 0))}{PER[geldend[i].periode || 'maand']}</td>
                  <td><button type="button" className="ib" title="Regel weghalen" onClick={() => zetRegels(regels.filter((_, j) => j !== i))}><Trash2 size={14} /></button></td>
                </tr>))];
          })}
          {!regels.length && <tr><td colSpan={7} className="hint" style={{ padding: 10 }}>Nog geen regels. Kies hierboven wat de klant afneemt: pakket, licenties, abonnementen, telefonie, producten, arbeid of eenmalige kosten.</td></tr>}
        </tbody>
      </table>
      <div style={{ display: 'flex', gap: 18, justifyContent: 'flex-end', flexWrap: 'wrap', marginTop: 8, fontWeight: 700, color: 'var(--navy)' }}>
        {klus ? <><span>Totaal eenmalig {eur(t.eenmalig)}</span>{t.maand > 0 && <span>Per maand {eur(t.maand)}</span>}{t.jaar > 0 && <span>Per jaar {eur(t.jaar)}</span>}</>
          : <>{t.eenmalig > 0 && <span>Eenmalig {eur(t.eenmalig)}</span>}<span>Maandelijks {eur(t.maand)}</span>{t.jaar > 0 && <span>Jaarlijks {eur(t.jaar)}</span>}</>}
        <span className="hint" style={{ margin: 0, fontWeight: 400 }}>excl. btw · arbeid buiten de offerte: L1 {eur(tarieven.l1)} / L2 {eur(tarieven.l2)} per uur</span>
      </div>
    </>);
}

// Pakket + licenties + abonnementen zoals de offertepagina; overnemen vervangt alleen de regels die eerder uit de samenstelling kwamen
function SamenPaneel({ v, setV, regels, bevestig, klaar }) {
  const o = v.offerte || {};
  const [cfg, setCfg] = useState(o.cfg || { ...STANDAARD_CFG, pakket: true });
  const overnemen = async () => {
    const r = await act('sa.docs.offerte.regels', { cfg }, { msg: 'Regels berekenen...', nobusy: true });
    if (!r) return;
    const uitSamen = (x) => !!x.key || String(x.code || '') === 'S-001';
    const oud = regels.filter(uitSamen).length;
    if (oud && !await bevestig(`De ${oud} regel(s) uit de vorige samenstelling vervangen door de ${r.regels.length} regel(s) van ${r.pakket}? Je andere regels (telefonie, producten, arbeid, eenmalig) blijven staan.`, 'Vervangen')) return;
    const rest = regels.filter((x) => !uitSamen(x) && !leeg(x.naam));
    setV({ ...v, pakket: cfg.pakket === false ? 'tm' : cfg.level, omvang: `${cfg.users} gebruikers${cfg.hasServers ? `, ${cfg.servers} server(s)` : ''}`,
      offerte: { ...o, regels: [...r.regels, ...rest], inbegrepen: r.inbegrepen, niveau: r.niveau, gebruikers: r.gebruikers, servers: r.servers, cfg } });
    toast(`${r.regels.length} regel(s) overgenomen uit ${r.pakket}.`, 'g');
    klaar();
  };
  return (
    <>
      <Samensteller cfg={cfg} onChange={setCfg} />
      <div className="btns" style={{ marginTop: 8 }}><Btn v="p" icon={Calculator} onClick={overnemen}>Regels overnemen in de offerte</Btn></div>
    </>);
}

function Aantal({ value, onChange, w = 70, step = 1 }) {
  return <input type="number" min={0} step={step} value={value} onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))} style={{ width: w }} />;
}

function LicentiePaneel({ erbij }) {
  const [px, setPx] = useState(null);
  const [q, setQ] = useState('');
  const [n, setN] = useState(1);
  useEffect(() => { api('px.keuze', {}, { quiet: true }).then(setPx).catch(() => setPx({ products: [] })); }, []);
  if (!px) return <Loading text="Licenties uit Pax8 ophalen..." />;
  if (!px.products.length) return <Msg kind="warn">Geen Pax8-licenties beschikbaar (Pax8 nog niet gekoppeld?). Gebruik <b>Pakket + licenties</b> of een vrije regel.</Msg>;
  const lijst = px.products.filter((x) => !q || x.name.toLowerCase().includes(q.toLowerCase())).slice(0, 30);
  return (
    <>
      <div className="row" style={{ gap: 10, alignItems: 'center' }}>
        <div className="ts-zoek" style={{ flex: 1 }}><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek licentie (bijv. Business Premium, Exchange)..." /></div>
        <span>Aantal <Aantal value={n} onChange={setN} /></span>
      </div>
      <div className="or-keuzes">{lijst.map((x) => (
        <div key={x.productId} className="or-keuze"><b>{x.name}</b>
          <div className="btns" style={{ margin: '4px 0 0' }}>{x.terms.map((t) => (
            <Btn s key={t.serviceId} onClick={() => erbij({ naam: `${x.name} (${t.short})`, omschrijving: t.perYear ? 'jaarcontract, jaarlijks vooraf' : t.term === 'month' ? 'maandelijks opzegbaar' : 'jaarcontract, per maand gefactureerd',
              aantal: Number(n) || 1, prijs: Number(t.sell) || 0, periode: t.perYear ? 'jaar' : 'maand', serviceId: t.serviceId, unit: 'licentie' }, 'M')}>
              + {t.short} · {eur(t.sell)}{t.perYear ? '/jaar' : '/mnd'}</Btn>))}</div>
        </div>))}</div>
    </>);
}

function AboPaneel({ erbij }) {
  const [lijst, setLijst] = useState(null);
  const [n, setN] = useState({});
  useEffect(() => { api('abo.lijst', {}, { quiet: true }).then((r) => setLijst(r.items || [])).catch(() => setLijst([])); }, []);
  if (!lijst) return <Loading text="Abonnementen ophalen..." />;
  return (
    <div className="or-keuzes">{lijst.map((a) => (
      <div key={a.key} className="or-keuze" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
        <span style={{ flex: 1 }}><b>{a.name}</b><div className="hint" style={{ margin: 0 }}>{eur(a.price)} {a.unitLabel} per maand{a.note ? ` · ${a.note}` : ''}</div></span>
        <Aantal value={n[a.key] ?? 1} onChange={(w) => setN({ ...n, [a.key]: w })} />
        <Btn s v="p" onClick={() => erbij({ naam: a.name, omschrijving: a.unitLabel, aantal: Number(n[a.key] ?? 1) || 1, prijs: a.price, periode: 'maand', aboKey: a.key, unit: a.unit }, 'A')}>Toevoegen</Btn>
      </div>))}
      {!lijst.length && <div className="hint">Nog geen abonnementen (Instellingen &gt; Abonnementen).</div>}</div>);
}

function TelefoniePaneel({ erbij }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [n, setN] = useState(1);
  const [oud, setOud] = useState(false);
  useEffect(() => { api('tel.keuze', {}, { quiet: true }).then(setD).catch((e) => setD({ products: [], error: e.message })); }, []);
  if (!d) return <Loading text="Telefonieproducten ophalen..." />;
  if (d.error) return <Msg kind="warn">{d.error}</Msg>;
  const lijst = d.products.filter((x) => (oud || !x.old) && (!q || `${x.kind} ${x.name}`.toLowerCase().includes(q.toLowerCase())));
  const soorten = [...new Set(lijst.map((x) => x.kind))];
  return (
    <>
      <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <div className="ts-zoek" style={{ flex: 1, minWidth: 220 }}><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek (bijv. gebruiker, mobiel, 5 GB, nummer)..." /></div>
        <span>Aantal <Aantal value={n} onChange={setN} /></span>
        <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={oud} onChange={(e) => setOud(e.target.checked)} />ook oudere producten</label>
      </div>
      <div className="or-keuzes">{soorten.map((s) => (
        <div key={s}><div className="hint" style={{ margin: '6px 0 2px', fontWeight: 700 }}>{s}</div>
          {lijst.filter((x) => x.kind === s).map((x) => (
            <div key={x.key} className="or-keuze" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <span style={{ flex: 1 }}>{x.name}</span><span className="hint" style={{ margin: 0 }}>{x.price ? `${eur(x.price)}/mnd` : 'prijs invullen'}</span>
              <Btn s onClick={() => erbij({ naam: x.name, omschrijving: x.group === 'Mobiel' ? 'mobiel (IPOne)' : 'vaste telefonie (IPOne)', aantal: Number(n) || 1, prijs: x.price || 0, periode: 'maand', iponeKey: x.key }, 'T')}>+ Toevoegen</Btn>
            </div>))}</div>))}
        {!lijst.length && <div className="hint">Niets gevonden.</div>}</div>
    </>);
}

function ProductPaneel({ erbij, erbijMeer }) {
  const [prods, setProds] = useState(null);
  const [q, setQ] = useState('');
  const [n, setN] = useState(1);
  const [nieuw, setNieuw] = useState(null);
  const [magMaken, setMagMaken] = useState(false);
  const [importeren, setImporteren] = useState(false);
  const laadProds = () => api('vr.overzicht', {}, { quiet: true }).then((r) => { setProds(r.products || []); setMagMaken(!!r.canEdit); }).catch(() => setProds([]));
  useEffect(() => { laadProds(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!prods) return <Loading text="Producten ophalen..." />;
  if (importeren) {
    return <ProductImport offerte onAnnuleer={() => setImporteren(false)} onKlaar={(x) => {
      const ok = (x.results || []).filter((r) => !r.error && r.productId);
      erbijMeer(ok.map((r) => ({ naam: r.product.name, omschrijving: [r.product.model, r.product.sku].filter(Boolean).join(' · '), aantal: r.qty || 1,
        prijs: Number(r.price) || 0, periode: 'eenmalig', productId: r.productId })), 'P');
      toast(`${ok.length} product(en) toegevoegd aan de offerte${x.created ? ` (${x.created} nieuw aangemaakt in Autotask)` : ''}. Vergeet niet op te slaan.`, 'g');
      setImporteren(false); laadProds();
    }} />;
  }
  const naam = (p) => [p.brand, p.name].filter(Boolean).join(' ');
  const gevonden = q.trim() ? prods.filter((p) => `${p.brand} ${p.name} ${p.model} ${p.sku}`.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 20) : prods.slice(0, 8);
  const metProduct = (p) => { const oms = [p.model, p.sku].filter(Boolean).join(' · '); erbij({ naam: naam(p), omschrijving: oms, aantal: Number(n) || 1, prijs: p.price || 0, periode: 'eenmalig', productId: p.id, productNaam: naam(p), productOms: oms }, 'P'); };
  const maak = async (inAutotask) => {
    const b = { ...nieuw, cost: Number(nieuw.cost || 0), price: Number(nieuw.price || 0) };
    let id = null;
    if (inAutotask) {
      const r = await act('vr.product.opslaan', b, { msg: 'Product aanmaken in Autotask...' });
      if (!r) return;
      id = r.id;
      setProds([...prods, { id, brand: b.brand, name: b.name, model: b.model, price: b.price, cost: b.cost, stock: 0 }]);
    }
    metProduct({ id, brand: b.brand, name: b.name, model: b.model, sku: '', price: b.price });
    setNieuw(null); setQ('');
  };
  if (nieuw) {
    const z = (k) => (e) => setNieuw({ ...nieuw, [k]: e.target.value });
    return (
      <>
        <b>Nieuw product</b>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
          {[['brand', 'Merk', 130], ['name', 'Product', 240], ['model', 'Type / artikelnr.', 150], ['cost', 'Inkoop', 100], ['price', 'Verkoop', 100]].map(([k, l, w]) => (
            <div key={k}><label className="f">{l}</label><input value={nieuw[k]} type={k === 'cost' || k === 'price' ? 'number' : 'text'} step="0.01" onChange={z(k)} style={{ width: w }} autoFocus={k === 'name'} /></div>))}
          <div><label className="f">Aantal</label><Aantal value={n} onChange={setN} /></div>
        </div>
        <div className="btns" style={{ marginTop: 8 }}>
          {magMaken && <Btn s v="p" disabled={!nieuw.name.trim() || nieuw.price === ''} onClick={() => maak(true)}>Aanmaken in Autotask en toevoegen</Btn>}
          <Btn s disabled={!nieuw.name.trim()} onClick={() => maak(false)}>Alleen in de offerte</Btn>
          <Btn s onClick={() => setNieuw(null)}>Annuleren</Btn></div>
        {!magMaken && <div className="hint">Producten in Autotask aanmaken doet sales; hier komt het product alleen in de offerte.</div>}
      </>);
  }
  return (
    <>
      <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        <div className="ts-zoek" style={{ flex: 1, minWidth: 220 }}><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek in de producten (merk, product, type)..." /></div>
        <span>Aantal <Aantal value={n} onChange={setN} /></span>
        <Btn s icon={Plus} onClick={() => setNieuw({ brand: '', name: q.trim(), model: '', cost: '', price: '' })}>Nieuw product</Btn>
        {magMaken && <Btn s icon={FileUp} onClick={() => setImporteren(true)} title="Pakbon, factuur, orderbevestiging of webshopbestelling (PDF, foto, Excel, CSV of tekst): alle producten in een keer">Importeren uit pakbon / factuur / webshop</Btn>}
      </div>
      <div className="or-keuzes">{gevonden.map((p) => (
        <div key={p.id} className="or-keuze" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <span style={{ flex: 1 }}><b>{naam(p)}</b>{p.model ? <span className="hint" style={{ margin: 0 }}> · {p.model}</span> : null}</span>
          <span className="hint" style={{ margin: 0 }}>{p.stock > 0 ? `${p.stock} op voorraad` : 'niet op voorraad'}</span>
          <b>{eur(p.price)}</b>
          <Btn s onClick={() => metProduct(p)}>+ Toevoegen</Btn>
        </div>))}
        {q.trim() && !gevonden.length && <div className="hint">Niet gevonden. <button className="linkknop" onClick={() => setNieuw({ brand: '', name: q.trim(), model: '', cost: '', price: '' })}>Als nieuw product toevoegen</button></div>}
      </div>
    </>);
}

function ArbeidPaneel({ erbij, tarieven, zetTarieven, klus }) {
  const [niveau, setNiveau] = useState('l2');
  const [uren, setUren] = useState(4);
  const [wat, setWat] = useState('');
  const [maand, setMaand] = useState(false);
  const label = { l1: 'Level 1 support', l2: 'Level 2 support' };
  return (
    <>
      <div className="sm-pakketten" style={{ marginBottom: 8 }}>
        {['l1', 'l2'].map((k) => (
          <button key={k} type="button" className={`sm-pakket${niveau === k ? ' on' : ''}`} onClick={() => setNiveau(k)}>
            <b>{label[k]} · {eur(tarieven[k])} per uur</b>
            <span>{k === 'l1' ? 'Eerste lijn: vragen, storingen, gebruikers, werkplekken uitrollen' : 'Tweede lijn: servers, netwerk, security, migraties en projecten'}</span>
          </button>))}
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div style={{ flex: 1, minWidth: 220 }}><label className="f">Werkzaamheden</label><input autoFocus value={wat} onChange={(e) => setWat(e.target.value)} placeholder="bijv. migratie en inrichting" style={{ width: '100%' }} /></div>
        <div><label className="f">Uren</label><Aantal value={uren} onChange={setUren} step={0.25} w={90} /></div>
        {!klus && <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="checkbox" checked={maand} onChange={(e) => setMaand(e.target.checked)} />vaste uren per maand</label>}
        <Btn v="p" disabled={!(Number(uren) > 0)} onClick={() => erbij({ naam: `${label[niveau]}${wat.trim() ? `: ${wat.trim()}` : ''}`, omschrijving: `${eur(tarieven[niveau])} per uur${maand ? ', per maand' : ''}`,
          aantal: Number(uren), prijs: tarieven[niveau], periode: maand ? 'maand' : 'eenmalig', niveau, unit: 'uur' }, 'L')}>Arbeid toevoegen ({eur((Number(uren) || 0) * tarieven[niveau])}{maand ? '/mnd' : ''})</Btn>
      </div>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
        <span className="hint" style={{ margin: 0 }}>Tarieven in deze offerte (ook vermeld op de offerte voor werk buiten het pakket):</span>
        <span>L1 <input type="number" step="0.5" value={tarieven.l1} onChange={(e) => zetTarieven({ l1: Number(e.target.value) || 0 })} style={{ width: 90 }} /></span>
        <span>L2 <input type="number" step="0.5" value={tarieven.l2} onChange={(e) => zetTarieven({ l2: Number(e.target.value) || 0 })} style={{ width: 90 }} /></span>
      </div>
    </>);
}
