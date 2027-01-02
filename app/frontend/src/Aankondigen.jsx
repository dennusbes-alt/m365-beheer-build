// Uitleg aan medewerkers van een klant per product (ak.*, v2.148): phishingsimulatie, BullPhish ID-training, wachtwoordmanager
// (MyGlue) en de onderdelen uit de projectuitleg. Eén venster (aankondigen) vanuit de projecttaak, de wachtwoordmanager en
// Microsoft 365 > Uitleg aan medewerkers; daar ook het overzicht van verstuurde en geplande berichten (AankondigingenLijst).
import { useEffect, useMemo, useState } from 'react';
import { CalendarClock, CheckCircle2, Eye, FileText, Layers, Megaphone, Send, Trash2, UserPlus, Users, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, CheckList, Chip, Loading } from './ui.jsx';

let PRODUCTEN = null;
export const productInfo = async () => {
  if (!PRODUCTEN) PRODUCTEN = api('ak.producten', {}, { quiet: true }).catch(() => { PRODUCTEN = null; return { items: [] }; });
  return PRODUCTEN;
};
export const producten = async () => (await productInfo()).items || [];
// Welk product past bij een projecttaak (op de titel)
export const productVoorTaak = (lijst, titel) => (/inky/i.test(titel || '') && (lijst || []).find((p) => p.key === (/handtekening/i.test(titel) ? 'w:handtekening' : 'w:inky')))
  || (lijst || []).find((p) => p.eigen && p.taak && new RegExp(p.taak, 'i').test(titel || ''))
  || (lijst || []).find((p) => !p.eigen && p.taak && new RegExp(p.taak, 'i').test(titel || ''));

const morgen9 = () => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); return d; };
const isoLokaal = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

// klant: {companyId?, company?, tid?} (leeg = de geopende klant in Microsoft 365 beheer); extra: {projectId, taskId}
// products: meerdere onderwerpen in één mail; aan: e-mailadressen die vooraf gekozen zijn; ticket: {id, number} (notitie en tijd op het ticket)
export function aankondigen({ product, products, klant = {}, extra = {}, velden = {}, aan, ticket }) {
  return openModal((close) => <Venster product={product} products={products} klant={klant} extra={extra} begin={velden} aanBegin={aan} ticket={ticket} close={close} />, { wide: true });
}

// Vanuit een ticket: uitleg aan de contactpersoon (of de nieuwe medewerker), standaard meerdere onderwerpen
export function uitlegTicket(t, { products, aan } = {}) {
  const mail = aan || (t.contact?.email ? [t.contact.email] : []);
  return aankondigen({ products: products || [], klant: { companyId: t.companyId, company: t.company }, aan: mail, ticket: { id: t.id, number: t.number } });
}

function Venster({ product: begin, products: beginLijst, klant, extra, begin: beginVelden, aanBegin, ticket, close }) {
  const [info, setInfo] = useState(null);
  const [keuze, setKeuze] = useState(beginLijst?.length ? beginLijst : begin ? [begin] : []);
  const [veel, setVeel] = useState(!!ticket || (beginLijst || []).length > 1);
  const [d, setD] = useState(null);
  const [aan, setAan] = useState([]);
  const [los, setLos] = useState([]);   // e-mailadressen die (nog) niet in de lijst staan, bijv. een nieuwe medewerker zonder licentie
  const [losNieuw, setLosNieuw] = useState('');
  const [afd, setAfd] = useState('');
  const [cc, setCc] = useState(!ticket);
  const [velden, setVelden] = useState(beginVelden || {});
  const [tekst, setTekst] = useState('');
  const [subject, setSubject] = useState('');
  const [hl, setHl] = useState(true);
  const [wanneer, setWanneer] = useState('nu');
  const [moment, setMoment] = useState(isoLokaal(morgen9()));
  const [voorbeeld, setVoorbeeld] = useState(null);
  const [pdfs, setPdfs] = useState(null);   // {files: [{name, url}], i}: handleidingen in het voorbeeldvenster (niet in Adobe)
  const pdfSluiten = () => { pdfs?.files.forEach((f) => URL.revokeObjectURL(f.url)); setPdfs(null); };
  const pdfBekijken = async () => {
    const r = await act('ak.handleiding', { products: ordenen(keuze), klant: d.klant, velden, preview: true }, { quiet: true, label: 'Handleiding maken' });
    if (!r?.files) return;
    pdfs?.files.forEach((f) => URL.revokeObjectURL(f.url));
    setVoorbeeld(null);
    setPdfs({ i: 0, files: r.files.map((f) => ({ name: f.name, url: URL.createObjectURL(new Blob([Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0))], { type: 'application/pdf' })) })) });
  };
  const pdfOpslaan = async () => {
    const r = await act('ak.handleiding', { products: ordenen(keuze), klant: d.klant, velden }, { label: 'Handleiding opslaan' });
    if (r?.names) toast(`${r.names.length === 1 ? r.names[0] : r.names.length + ' handleidingen'} opgeslagen in Downloads.`, 'g');
  };
  const [bezig, setBezig] = useState(false);
  const [bevestig, setBevestig] = useState('');   // één venster tegelijk: bevestigen gebeurt in dit venster zelf
  useEffect(() => { productInfo().then(setInfo); }, []);
  const lijst = info?.items || [];
  const heeft = keuze.length > 0;
  useEffect(() => {   // medewerkers één keer ophalen (bij het eerste onderwerp); daarna rekent het venster zelf
    if (!heeft || d) return;
    api('ak.voorbereiden', { products: keuze, ...klant }, { quiet: true }).then((r) => {
      setD(r);
      if (r.labelplan) setVelden((v) => (v.labelplan ? v : { ...v, labelplan: r.labelplan }));   // v2.154: uitleg met de echte labels van de klant
      const voor = (aanBegin || []).map((m) => m.toLowerCase());
      if (voor.length) {
        const bekend = r.medewerkers.filter((m) => voor.includes(m.mail.toLowerCase())).map((m) => m.mail);
        setAan(bekend);
        setLos(voor.filter((m) => !bekend.some((b) => b.toLowerCase() === m)));
      } else if (!ticket) setAan(r.medewerkers.map((m) => m.mail));
    }).catch((e) => setD({ error: e.message }));
  }, [heeft]); // eslint-disable-line react-hooks/exhaustive-deps

  const afdelingen = useMemo(() => [...new Set((d?.medewerkers || []).map((m) => m.department).filter(Boolean))].sort(), [d]);
  const items = (d?.medewerkers || []).filter((m) => !afd || m.department === afd).map((m) => ({ v: m.mail, l: m.name, s: [m.mail, m.department, m.job].filter(Boolean).join(' · ') }));
  const wissel = (k, on) => { setVoorbeeld(null); setKeuze((x) => (on ? [...x.filter((y) => y !== k), k] : x.filter((y) => y !== k))); };
  // volgorde in de mail: per groep (starten, veilig aanmelden, dagelijks werken, thuiswerken, overig), hulp vragen als laatste
  const gIdx = (p) => (p.key === 'w:hulp' ? 99 : Math.max(0, (info?.groups || []).findIndex((g) => g.k === p.groep)));
  const ordenen = (ks) => lijst.map((p, i) => [p, i]).filter(([p]) => ks.includes(p.key)).sort((a, b) => gIdx(a[0]) - gIdx(b[0]) || a[1] - b[1]).map(([p]) => p.key);
  const gekozen = ordenen(keuze).map((k) => lijst.find((p) => p.key === k)).filter(Boolean);
  const alleVelden = useMemo(() => { const g = new Set(); return gekozen.flatMap((p) => p.velden || []).filter((v) => (g.has(v.k) ? false : g.add(v.k))); }, [keuze, info]); // eslint-disable-line react-hooks/exhaustive-deps
  const metHl = gekozen.filter((p) => p.handleiding).length;
  const body = () => ({ products: ordenen(keuze), velden, extra: tekst, handleiding: hl, subject: keuze.length > 1 ? subject : '' });
  const toon = async () => {
    const r = await act('ak.voorbeeld', { ...body(), klant: d.klant }, { quiet: true });
    if (r) { pdfSluiten(); setVoorbeeld(r); }
  };
  const losErbij = () => {
    const m = losNieuw.trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(m)) { toast('Vul een geldig e-mailadres in.', 'e'); return; }
    if (!los.includes(m)) setLos([...los, m]);
    setLosNieuw('');
  };
  const ontvangers = () => [...(d?.medewerkers || []).filter((m) => aan.includes(m.mail)), ...los.map((m) => ({ mail: m, name: '' }))];
  const versturen = async () => {
    const ontv = ontvangers();
    const when = wanneer === 'gepland' ? Math.round(new Date(moment).getTime() / 1000) : 0;
    if (when && when * 1000 < Date.now() + 5 * 60000) { toast('Kies een moment minstens 5 minuten vanaf nu.', 'e'); return; }
    const titel = keuze.length === 1 ? `"${gekozen[0]?.title}"` : `${keuze.length} onderwerpen in één mail`;
    const wat = `${titel}${hl && metHl ? ` met ${metHl} handleiding${metHl > 1 ? 'en' : ''}` : ''} ${when ? `op ${new Date(when * 1000).toLocaleString('nl-NL', { dateStyle: 'medium', timeStyle: 'short' })} ` : 'nu '}versturen aan ${ontv.length === 1 ? ontv[0].mail : `${ontv.length} medewerker(s)`} van ${d.klant}${cc && d.contact ? `, kopie aan ${d.contact.name}` : ''}?`;
    if (bevestig !== wat) { setBevestig(wat); return; }
    setBevestig(''); setBezig(true);
    const r = await act('ak.versturen', { ...body(), ...klant, aan: ontv, cc: cc && d.contact ? [d.contact.mail] : [], when, ...extra, ...(ticket ? { ticketId: ticket.id } : {}) },
      { msg: when ? 'Inplannen...' : `Versturen aan ${ontv.length} medewerker(s)...` });
    setBezig(false);
    if (!r) return;
    toast(r.text, r.errors?.length ? 'e' : 'g');
    close({ ...r, n: ontv.length, planned: !!when });
  };
  const groepen = (info?.groups || []).map((g) => ({ ...g, l: g.l.replace('{klant}', d?.klant || klant.company || 'de klant'), items: lijst.filter((p) => p.groep === g.k) })).filter((g) => g.items.length);
  const n = ontvangers().length;
  return (
    <div className="ak">
      <div className="ak-kop"><Megaphone size={20} /><div><h3>Uitleg aan medewerkers{ticket ? ` · ticket ${ticket.number || ''}` : ''}</h3>
        <span>Een persoonlijke e-mail ("Beste Anna,") vanuit jouw mailbox, met per onderwerp een handleiding stap voor stap als bijlage. Antwoorden gaan naar de servicedesk.</span></div></div>
      {!veel ? <div className="ak-rij"><span>Onderwerp</span>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select style={{ flex: 1 }} value={keuze[0] || ''} onChange={(e) => { setVoorbeeld(null); setKeuze(e.target.value ? [e.target.value] : []); }}>
            <option value="">Kies waar de uitleg over gaat...</option>
            {groepen.map((g) => <optgroup key={g.k} label={g.l}>{g.items.map((p) => <option key={p.key} value={p.key}>{p.title}</option>)}</optgroup>)}
          </select>
          <Btn s icon={Layers} onClick={() => setVeel(true)} title="Meerdere onderwerpen in één mail, met alle handleidingen">Meerdere onderwerpen</Btn></div></div>
        : <div className="ak-onderwerpen">
          <div className="ak-sub"><Layers size={14} /> Onderwerpen <small>({keuze.length} gekozen{keuze.length > 1 ? ', samen in één mail' : ''})</small>
            {info?.nieuw && <button type="button" className="ak-link" onClick={() => { setVoorbeeld(null); setKeuze([...new Set([...keuze, ...info.nieuw])]); }}><UserPlus size={13} /> Nieuwe medewerker</button>}
            {keuze.length > 0 && <button type="button" className="ak-link" onClick={() => setKeuze([])}>Niets</button>}</div>
          <div className="ak-groepen">{groepen.map((g) => <div key={g.k} className="ak-groep"><b>{g.l}</b>
            {g.items.map((p) => <label key={p.key} className={keuze.includes(p.key) ? 'aan' : ''}><input type="checkbox" checked={keuze.includes(p.key)} onChange={(e) => wissel(p.key, e.target.checked)} />
              <span>{p.title}</span>{p.handleiding && <FileText size={12} className="ak-pdf" />}</label>)}</div>)}</div>
        </div>}
      {heeft && !d && <Loading text="Medewerkers ophalen uit Microsoft 365..." />}
      {d?.error && <Msg kind="err">{d.error}</Msg>}
      {d && !d.error && heeft && <>
        {keuze.length === 1 && d.eerder?.length > 0 && d.products?.[0]?.key === keuze[0] && <Msg kind="info">Eerder over dit onderwerp: {d.eerder.map((x) => `${x.status === 'gepland' ? 'gepland' : 'verstuurd'} ${new Date((x.when || x.at) * 1000).toLocaleDateString('nl-NL')} (${(x.aan || []).length || x.sent || 0})`).join(', ')}.</Msg>}
        <div className="ak-twee">
          <div>
            <div className="ak-sub"><Users size={14} /> Aan wie <small>({d.medewerkers.length} medewerkers met een licentie bij {d.klant})</small></div>
            {afdelingen.length > 1 && <div className="ak-afd">
              <button type="button" className={!afd ? 'aan' : ''} onClick={() => setAfd('')}>Iedereen</button>
              {afdelingen.map((a) => <button key={a} type="button" className={afd === a ? 'aan' : ''} onClick={() => setAfd(a)}>{a}</button>)}</div>}
            <CheckList items={items} value={aan} onChange={setAan} height={ticket ? 170 : 230} placeholder="Zoek medewerker..." />
            <div className="ak-los">{los.map((m) => <span key={m} className="chip">{m}<button type="button" onClick={() => setLos(los.filter((x) => x !== m))}><X size={11} /></button></span>)}
              <input value={losNieuw} onChange={(e) => setLosNieuw(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && losErbij()} placeholder="Ander e-mailadres (bijv. nieuwe medewerker)" />
              <Btn s onClick={losErbij} disabled={!losNieuw.trim()}>Toevoegen</Btn></div>
            <label className="ak-cc"><input type="checkbox" checked={cc && !!d.contact} disabled={!d.contact} onChange={(e) => setCc(e.target.checked)} />
              {d.contact ? <>Kopie aan de contactpersoon: <b>{d.contact.name}</b> ({d.contact.mail})</> : 'Geen contactpersoon bekend in Autotask (geen kopie).'}</label>
          </div>
          <div>
            <div className="ak-sub"><Eye size={14} /> Wat er in staat</div>
            <div className="ak-samen">
              {keuze.length === 1 ? <><b>{gekozen[0]?.title}</b><small>Wat is het? · Waarom? · Wat merk je? · Wat moet je doen? · Hulp nodig?</small></>
                : <><b>Eén mail met {keuze.length} onderwerpen</b><ol>{gekozen.map((p) => <li key={p.key}>{p.title}</li>)}</ol>
                  <small>Per onderwerp volledig uitgelegd (wat, waarom, wat merk je, wat moet je doen), in deze volgorde.</small></>}</div>
            {keuze.length > 1 && <label className="ak-rij"><span>Onderwerpregel (optioneel)</span>
              <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder={keuze.includes('w:welkom') ? `Welkom bij ${d.klant}: alles om goed te starten` : `Uitleg voor je werk bij ${d.klant}`} /></label>}
            {alleVelden.map((v) => <label key={v.k} className="ak-rij"><span>{v.l}</span>
              {v.opties ? <select value={velden[v.k] || v.opties[0]} onChange={(e) => setVelden({ ...velden, [v.k]: e.target.value })}>{v.opties.map((o) => <option key={o}>{o}</option>)}</select>
                : <input value={velden[v.k] || ''} onChange={(e) => setVelden({ ...velden, [v.k]: e.target.value })} />}</label>)}
            <label className="ak-rij kol"><span>Eigen toevoeging (optioneel)</span>
              <textarea rows={3} value={tekst} onChange={(e) => setTekst(e.target.value)} placeholder="Bijv. 'Donderdag om 10:00 lopen we langs om te helpen.'" /></label>
            {metHl > 0 && <div className="ak-hl">
              <label><input type="checkbox" checked={hl} onChange={(e) => setHl(e.target.checked)} /> <FileText size={14} /> <b>{metHl > 1 ? `${metHl} handleidingen (PDF) meesturen` : 'Handleiding (PDF) meesturen'}</b></label>
              <small>Stap voor stap, met plaatjes van het scherm, voorbeelden en veelgestelde vragen. De mail zelf blijft de duidelijke aankondiging.</small>
            </div>}
            <div className="ak-hl-knoppen"><Btn s icon={Eye} onClick={toon}>Voorbeeld bekijken</Btn>
              {metHl > 0 && <Btn s icon={FileText} onClick={pdfBekijken}>{metHl > 1 ? 'Handleidingen bekijken' : 'Handleiding bekijken'}</Btn>}</div>
          </div>
        </div>
        {voorbeeld && <div className="ak-vb"><div className="ak-vb-kop"><span>Voorbeeld: <b>{voorbeeld.onderwerp}</b>{voorbeeld.attachments ? ` · ${voorbeeld.attachments} bijlage(n)` : ''}</span><button type="button" onClick={() => setVoorbeeld(null)}><X size={14} /></button></div>
          <iframe title="Voorbeeld" sandbox="" srcDoc={voorbeeld.html} /></div>}
        {pdfs && <div className="ak-vb ak-pdfvb"><div className="ak-vb-kop">
          <span className="ak-pdf-tabs">{pdfs.files.map((f, i) => <button type="button" key={f.url} className={i === pdfs.i ? 'aan' : ''} onClick={() => setPdfs({ ...pdfs, i })}>{f.name.replace(/^Handleiding - /, '').replace(/\.pdf$/, '')}</button>)}</span>
          <span className="ak-pdf-knoppen"><Btn s icon={FileText} onClick={pdfOpslaan}>Opslaan in Downloads</Btn><button type="button" onClick={pdfSluiten}><X size={14} /></button></span></div>
          <iframe title="Handleiding" src={pdfs.files[pdfs.i].url} /></div>}
        <div className="ak-wanneer">
          <label><input type="radio" checked={wanneer === 'nu'} onChange={() => setWanneer('nu')} /> Nu versturen</label>
          <label><input type="radio" checked={wanneer === 'gepland'} onChange={() => setWanneer('gepland')} /> Inplannen op</label>
          <input type="datetime-local" value={moment} disabled={wanneer !== 'gepland'} onChange={(e) => setMoment(e.target.value)} />
          {wanneer === 'gepland' && <small>De app van een ingelogde collega verstuurt hem op dat moment. Handig voor een nieuwe medewerker: plan op de eerste werkdag.</small>}
        </div>
      </>}
      {bevestig && <Msg kind="warn">{bevestig} Klik nogmaals om te bevestigen.</Msg>}
      <div className="ak-knoppen"><Btn onClick={() => (bevestig ? setBevestig('') : close(null))}>{bevestig ? 'Terug' : 'Annuleren'}</Btn>
        <Btn v="p" icon={wanneer === 'gepland' ? CalendarClock : Send} disabled={!d || d.error || !heeft || !n || bezig} onClick={versturen}>
          {bevestig ? 'Ja, bevestigen' : wanneer === 'gepland' ? 'Inplannen' : `Versturen aan ${n}`}</Btn></div>
    </div>);
}

const ST = { verstuurd: ['Verstuurd', 'g'], gepland: ['Gepland', 'b'], bezig: ['Bezig', 'b'], fout: ['Niet gelukt', 'r'], geannuleerd: ['Geannuleerd', 'mu'] };

// Overzicht per klant (geopende klant) of van alle klanten (alle)
export function AankondigingenLijst({ alle = false, gen = 0 }) {
  const [d, setD] = useState(null);
  const lees = () => api('ak.lijst', { alle, vers: true }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { lees(); }, [gen]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading />;
  if (d.error) return <Msg kind="err">{d.error}</Msg>;
  if (!d.items.length) return <div className="hint">Nog niets verstuurd of gepland.</div>;
  const annuleer = async (x) => {
    if (!await ask(`Geplande uitleg "${x.title}" voor ${x.klant} annuleren?`, 'Annuleren', true)) return;
    if (await act('ak.annuleren', { id: x.id })) { toast('Geannuleerd.', 'g'); lees(); }
  };
  return (
    <div className="ak-lijst">
      {d.items.map((x) => (
        <div key={x.id} className="ak-item">
          <Chip k={ST[x.status]?.[1]}>{ST[x.status]?.[0] || x.status}</Chip>
          <div className="ak-item-m"><b>{x.title}</b>
            <small>{alle && `${x.klant} · `}{new Date((x.when || x.at) * 1000).toLocaleString('nl-NL', { dateStyle: 'medium', timeStyle: 'short' })} · {x.status === 'verstuurd' ? `${x.sent} van ${x.aantal}` : x.aantal} medewerker(s) · door {x.by}
              {x.errors?.length ? ` · ${x.errors.length} fout(en): ${x.errors[0]}` : ''}</small></div>
          {x.status === 'verstuurd' && !x.errors?.length && <CheckCircle2 size={16} className="ak-ok" />}
          {x.status === 'gepland' && <Btn s icon={Trash2} onClick={() => annuleer(x)}>Annuleren</Btn>}
        </div>))}
    </div>);
}

// Microsoft 365 > Gebruikers > Uitleg aan medewerkers (geopende klant)
export default function Aankondigingen() {
  const [lijst, setLijst] = useState([]);
  const [gen, setGen] = useState(0);
  useEffect(() => { producten().then(setLijst); }, []);
  const start = async (key) => { const r = await aankondigen({ product: key }); if (r) setGen((g) => g + 1); };
  return (
    <div className="ak-scherm">
      <div className="lab-kop"><Megaphone size={20} /><div><h2>Uitleg aan medewerkers</h2>
        <span>Laat medewerkers weten wat er verandert en wat ze moeten doen. Medewerkers die het weten, doen ook mee.</span></div></div>
      <div className="ak-tegels">
        {lijst.filter((p) => p.eigen).map((p) => (
          <button key={p.key} type="button" className="ak-tegel" onClick={() => start(p.key)}><Megaphone size={18} /><b>{p.title}</b><span>Uitleg sturen of inplannen</span></button>))}
        <button type="button" className="ak-tegel mu" onClick={() => start('')}><Megaphone size={18} /><b>Ander onderwerp</b><span>MFA, labels, BitLocker, Windows Hello ...</span></button>
      </div>
      <h3 className="ak-h3">Verstuurd en gepland</h3>
      <AankondigingenLijst gen={gen} />
    </div>);
}
