// Microsoft 365 > Apparaten > Android-tablets: kiosk met meerdere apps via Managed Home Screen (tablet.*, v2.170).
// Ook sets die iemand eerder in Intune maakte, staan hier en zijn te wijzigen.
import { useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert, FileText, List, Lock, LockOpen, Pencil, Plus, QrCode, RefreshCw, TabletSmartphone, Trash2, Wifi, WifiOff, Wrench, X } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, askType, ask, openModal, toast } from '../overlays.jsx';
import { Btn, Leeg, Loading, dt } from '../ui.jsx';
import { Hero, Kpi } from '../Rijk.jsx';
import { toonKlus } from '../Klus.jsx';
import TabletMaken from './TabletMaken.jsx';

const n = (x, een, veel) => `${x} ${x === 1 ? een : veel}`;
const STAAT = { ok: 'Ingesteld', fout: 'Fout', botst: 'Botst met ander beleid', nvt: 'Niet van toepassing', wacht: 'Nog niet gemeld' };

const naamVan = (x) => (x.eigen ? x.spec.name : x.name);   // zonder het voorvoegsel dat de app in Intune gebruikt

// ---------------------------------------------------------------- QR-code met de stappen
function Code({ set, profielen, close }) {
  const [pid, setPid] = useState(set.inschrijving?.id || '');
  const [q, setQ] = useState(null);
  const laad = () => { setQ(null); if (pid) api('tablet.qr', { inschrijf: pid }, { quiet: true }).then(setQ).catch((e) => setQ({ fout: e.message })); };
  useEffect(laad, [pid]);
  const verlopen = q && !q.fout && (!q.qr || !q.token || (q.expires && new Date(q.expires) < new Date()));
  const pdf = async () => { const r = await act('tablet.pdf', { id: set.id, inschrijf: pid }, { msg: 'Instructie maken...' }); if (r) toast(`Opgeslagen in Downloads: ${r.path.split(/[\\/]/).pop()}`, 'g'); };
  const nieuw = async () => {
    if (!await ask('Een nieuwe QR-code maken? De oude code werkt daarna niet meer. Tablets die al zijn ingeschreven, blijven gewoon werken.', 'Nieuwe code')) return;
    if (await act('in.android.token', { id: pid, name: q.name, days: 365 }, { msg: 'Nieuwe code maken...' })) laad();
  };
  return (<>
    <h3>Tablet inschrijven</h3>
    {!set.inschrijving && <><label className="f" htmlFor="tab-prof">Met welk inschrijfprofiel komt een tablet in deze set?</label>
      <select id="tab-prof" value={pid} onChange={(e) => setPid(e.target.value)}><option value="">Kies een profiel</option>{profielen.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
      <div className="hint">De app kan dit niet uit Intune afleiden. Controleer of tablets met dit profiel in de groep &apos;{set.wie}&apos; komen.</div></>}
    {pid && !q && <Loading text="QR-code ophalen..." />}
    {q?.fout && <Msg kind="warn">{q.fout}</Msg>}
    {verlopen && <Msg kind="warn">Deze code is verlopen of ingetrokken. Maak een nieuwe.</Msg>}
    {q && !q.fout && <div className="tab-code">
      {!verlopen && <div><img src={q.qr} alt="QR-code om een tablet in te schrijven" /><b>{q.token}</b><small>Geldig tot {dt(q.expires)}</small></div>}
      <div><b>Met de QR-code</b><ol className="kio-stappen"><li>Zet een nieuwe of gewiste tablet aan.</li><li>Tik zes keer op dezelfde plek van het welkomstscherm.</li><li>Kies wifi als de tablet daarom vraagt, en scan de code.</li></ol>
        <b>Gaat de camera niet open?</b><ol className="kio-stappen"><li>Loop door tot de tablet om een Google-account vraagt.</li><li>Typ daar <b>afw#setup</b> en tik op Volgende.</li><li>Scan daarna de code, of typ hem over.</li></ol></div>
    </div>}
    <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn>{q && !q.fout && <Btn icon={RefreshCw} onClick={nieuw}>Nieuwe code</Btn>}{q && !q.fout && !verlopen && <Btn v="p" icon={FileText} onClick={pdf}>Instructie voor de medewerker</Btn>}</div>
  </>);
}

function Alles({ set, close }) {
  const [r, setR] = useState(null);
  useEffect(() => { api('tablet.alles', { id: set.id }, { quiet: true }).then(setR).catch((e) => setR({ fout: e.message })); }, [set.id]);
  return (<><h3>Alle instellingen van {naamVan(set)}</h3>
    {!r ? <Loading text="Instellingen ophalen..." /> : r.fout ? <Msg kind="warn">{r.fout}</Msg> : <div className="tab-alles">{r.groepen.map((g) => <section key={g.titel}><h4>{g.titel}</h4><dl>{g.regels.map((x) => <div key={x.l}><dt>{x.l}</dt><dd>{x.v}</dd></div>)}</dl></section>)}</div>}
    <div className="hint">Dit staat nu in Intune. Wat hier niet bij staat, is niet ingesteld.</div>
    <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div></>);
}

// ---------------------------------------------------------------- een set
function Set_({ x, d, laad, aanpassen }) {
  const s = x.spec;
  const naam = naamVan(x);
  const fix = x.problemen.filter((p) => p.fix);
  const wifi = x.problemen.some((p) => p.wifi);
  const herstel = async () => {
    if (!await ask(`'${naam}' herstellen?\n\n${fix.map((p) => p.text).join('\n')}\n\nDe app past alleen dit aan. De andere instellingen blijven zoals ze zijn.`, 'Herstellen')) return;
    const k = await act('tablet.herstel', { id: x.id, wifi }, { msg: 'Starten...' });
    if (k) { await toonKlus(k, { kolommen: [['tekst', 'Uitkomst']] }); laad(true); }
  };
  const weg = async () => {
    if (!await askType(`De set '${naam}' verwijderen? ${x.tablets.length ? `${n(x.tablets.length, 'tablet verliest', 'tablets verliezen')} dan het startscherm met de gekozen apps.` : 'Er zijn geen tablets in deze set.'}`, 'VERWIJDER')) return;
    if (await act('tablet.weg', { id: x.id }, { msg: 'Verwijderen...' })) laad(true);
  };
  const rechten = [[s.wifi && !wifi, 'Wifi kiezen'], [s.zaklamp, 'Zaklamp'], [s.volume, 'Volume'], [s.bluetooth, 'Bluetooth'], [s.bestanden, 'Mijn bestanden'], [s.camera !== 'uit', s.camera === 'apps' ? 'Camera in apps' : 'Camera']];
  return (<section className="kio-deel tab-set">
    <h3>{naam}</h3>
    <div className="hint" style={{ marginTop: 0 }}>{!x.wie ? 'Aan niemand toegewezen' : x.eigen ? 'Gemaakt met de app' : `Voor ${x.wie}`}{x.enkel ? '. Dit is een kiosk met één app; bij aanpassen wordt het er een met meer apps' : ''}{x.eigen ? '' : '. Gemaakt in Intune'}{x.netwerken.length ? `. Vast netwerk: ${x.netwerken.join(', ')}` : ''}.</div>
    <div className="btns"><Btn v="p" icon={QrCode} onClick={() => openModal((close) => <Code set={x} profielen={d.profielen} close={close} />, { wide: true })}>Tablet inschrijven</Btn><Btn icon={Pencil} onClick={() => aanpassen(x)}>Aanpassen</Btn>
      <Btn icon={List} onClick={() => openModal((close) => <Alles set={x} close={close} />, { wide: true })}>Alle instellingen</Btn>{x.eigen && <Btn icon={Trash2} onClick={weg}>Verwijderen</Btn>}</div>
    {x.problemen.length > 0 && <Msg kind="warn"><ul className="kio-let">{x.problemen.map((p) => <li key={p.text}>{p.text}</li>)}</ul>{fix.length > 0 && <div className="btns" style={{ marginTop: 8 }}><Btn s v="p" icon={Wrench} onClick={herstel}>Herstellen</Btn></div>}</Msg>}
    <div className="tab-open">{['pin', 'wachtwoord'].includes(s.slot?.soort) ? <Lock size={16} aria-hidden="true" /> : <LockOpen size={16} aria-hidden="true" />}<span><b>Openen:</b> {x.slot}.{x.merken?.some((m) => m.geregeld) ? ` Rechten van het startscherm gaan vanzelf bij ${x.merken.filter((m) => m.geregeld).map((m) => m.naam).join(' en ')}.` : ''}</span></div>
    <div className="tab-stand">{rechten.map(([aan, l]) => <span key={l} className={aan ? 'aan' : ''}>{aan ? <CheckCircle2 size={15} /> : <X size={15} />}{l}</span>)}</div>
    <label className="f">{n(s.apps.length, 'app', 'apps')} op het startscherm</label>
    <div className="tab-apps">{s.apps.map((a) => <span key={a.pkg} title={a.pkg}>{a.name}</span>)}{s.tegels.flatMap((t) => (t.items || [t])).filter((t) => t.k === 'w').map((t) => <span key={t.link + t.name} title={t.link}>{t.name}</span>)}</div>
    <label className="f">{x.tablets.length ? n(x.tablets.length, 'tablet', 'tablets') : 'Tablets'}</label>
    {x.tablets.length ? <div className="tw"><table><thead><tr><th>Naam</th><th>Model</th><th>Serienummer</th><th>Android</th><th>Laatst gezien</th><th>Kiosk</th></tr></thead><tbody>{x.tablets.map((t) => <tr key={t.id}><td>{t.name}</td><td>{t.model}</td><td>{t.serial}</td><td>{t.os}</td><td>{dt(t.sync)}</td><td>{STAAT[t.state]}</td></tr>)}</tbody></table></div>
      : <div className="hint" style={{ marginTop: 0 }}>Nog geen tablets ingeschreven. Begin met één tablet en probeer daarop wifi, de zaklamp en de apps uit.</div>}
  </section>);
}

export default function Tablets() {
  const [d, setD] = useState(null);
  const [maak, setMaak] = useState(null);
  const laad = (fresh) => api('tablet.stand', { fresh }, { quiet: true }).then(setD).catch((e) => setD((oud) => (oud && !oud.error ? oud : { error: e.message })));
  useEffect(() => { laad(false); }, []);
  if (!d) return <Loading text="Android-tablets van deze klant ophalen..." />;
  const SUB = 'Tablets met een vast startscherm: alleen de apps en rechten die jij kiest.';
  const ververs = <Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Vernieuwen</Btn>;
  const kop = (acties, rest) => <Hero icon={TabletSmartphone} titel="Android-tablets" sub={SUB} acties={acties}>{rest}</Hero>;
  if (d.error) return <>{kop(ververs)}<Msg kind="warn">{d.error}</Msg></>;
  if (!d.intune) return <>{kop(ververs)}<Msg kind="info">Deze klant heeft geen licentie met Intune. Dat zit in Microsoft 365 Business Premium.</Msg></>;
  if (maak) return <TabletMaken d={d} set={maak.id ? maak : null} terug={() => setMaak(null)} klaar={() => { setMaak(null); setD(null); laad(true); }} />;
  const tablets = new Set(d.sets.flatMap((x) => x.tablets.map((t) => t.id))).size;
  const dicht = d.sets.filter((x) => !x.spec.wifi || x.problemen.some((p) => p.wifi)).length;
  const punten = d.sets.reduce((a, x) => a + x.problemen.length, 0);
  return (<>
    {kop(<><Btn v="p" icon={Plus} disabled={!d.gekoppeld} onClick={() => setMaak({})}>Nieuwe set</Btn>{ververs}</>, d.sets.length > 0 && <>
      <Kpi icon={TabletSmartphone} n={tablets} l={tablets === 1 ? 'tablet' : 'tablets'} k="b" />
      <Kpi icon={dicht ? WifiOff : Wifi} n={`${d.sets.length - dicht} van ${d.sets.length}`} l="sets: zelf wifi kiezen kan" k={dicht ? 'r' : 'g'} />
      <Kpi icon={CircleAlert} n={punten} l="punten om te herstellen" k={punten ? 'o' : 'g'} />
    </>)}
    {!d.gekoppeld && <Msg kind="warn">Google Play is bij deze klant nog niet aan Intune gekoppeld. Dat is eenmalig en kan alleen in het beheercentrum van Intune: Apparaten &gt; Android &gt; Inschrijving &gt; Beheerde Google Play. Daarna kun je hier een set maken.</Msg>}
    {d.proffout && <Msg kind="warn">De inschrijfprofielen zijn niet opgehaald: {d.proffout}</Msg>}
    {d.sets.map((x) => <Set_ key={x.id} x={x} d={d} laad={laad} aanpassen={setMaak} />)}
    {!d.sets.length && <Leeg icon={TabletSmartphone} titel="Nog geen tablets ingericht" uitleg="Kies de apps en wat de medewerker mag. De app maakt alles in Intune en geeft een QR-code met uitleg om tablets in te schrijven." />}
  </>);
}
