// INKY > Instellingen: hoe staat INKY bij deze klant, in gewone taal, en per onderdeel aanpassen (h_inkybeleid.py, keuzes in h_inkykeuzes.py).
// Niets gaat vanzelf: elke knop zet wijzigingen klaar, onderin staat wat er verandert en pas bij Opslaan gaat het naar INKY.
import { useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, ArrowRight, Ban, CheckCircle2, ChevronLeft, Copy, History, Image as Beeld, Inbox, LayoutList, Lightbulb, LogIn, MessageSquareText, PanelTop, Plus, RefreshCw, RotateCcw, Save, ShieldCheck,
  SlidersHorizontal, Undo2, Users, Wrench, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, askType, openModal, toast } from './overlays.jsx';
import { Btn, Card, Chip, Leeg, Loading, SearchBox, SubNav } from './ui.jsx';
import { opMaat } from './views/Huisstijl.jsx';

const SPAM = ['Extreem streng', 'Heel streng', 'Streng', 'Iets strenger', 'Gemiddeld', 'Iets soepeler', 'Soepel', 'Heel soepel', 'Bijna alles doorlaten'];
const ICOON = { nu: LayoutList, banner: PanelTop, streng: ShieldCheck, bezorging: Inbox, uitzondering: Ban, tekst: MessageSquareText, log: History };
const wortel = (k) => k.split('.')[0];
const gelijk = (a, b) => (Array.isArray(a) || Array.isArray(b) ? JSON.stringify([...(a || [])].map(String).sort()) === JSON.stringify([...(b || [])].map(String).sort()) : (a ?? '') === (b ?? ''));
const landNaam = (() => { try { const n = new Intl.DisplayNames(['nl'], { type: 'region' }); return (c) => n.of(c) || c; } catch { return (c) => c; } })();
const LANDEN = 'AF AL DZ AR AM AU AT AZ BD BY BE BO BA BR BG KH CM CA CL CN CO CD CI HR CU CY CZ DK EC EG EE ET FI FR GE DE GH GR HK HU IS IN ID IR IQ IE IL IT JP JO KZ KE KR KW KG LV LB LY LT LU MY MT MX MD MN MA NG KP MK NO PK PA PE PH PL PT QA RO RU SA SN RS SG SK SI ZA ES LK SD SE CH SY TW TZ TH TN TR UA AE GB US UY UZ VE VN YE ZW'.split(' ');

// ---------------------------------------------------------------- zelfde regels als in h_inkybeleid.punten / strengheid
const raak = (slecht, x) => (slecht[0] === '!' ? !slecht.slice(1).some((s) => (s ?? null) === (x ?? null)) : slecht.includes(x));
const puntenVan = (w, K) => K.punten.filter((p) => Object.entries(p.als).every(([k, s]) => k in w && raak(s, w[k])));
const strengVan = (w, K) => {
  const af = (p) => Object.entries(K.profiel[p].zet).filter(([k, v]) => w[k] != null && !gelijk(w[k], v)).length;
  const best = w.useInkyResultsForDelivery === false ? 'soepel' : ['advies', 'streng', 'soepel'].reduce((a, p) => (af(p) < af(a) ? p : a));
  return { profiel: best, afwijkend: af(best) };
};
const naamVan = (K, k) => {
  if (k === 'defaultOU') return 'Stille stand';
  const v = K.veld[k] || K.velden.find((x) => x.url === k);
  if (!v) return k;
  return `${v.l}${v.url === k ? ' (link)' : ''}${v.kant ? (v.kant === 'External' ? ' (van buiten)' : ' (van collega’s)') : ''}`;
};
const zeg = (K, k, x, talen = []) => {
  const v = K.veld[k];
  if (k === 'defaultOU') return x === 'NONE' ? 'Uit' : 'Aan';
  if (!v) return x || 'leeg';
  if (v.s === 'aan') return x ? 'Aan' : 'Uit';
  if (v.s === 'keuze') return v.o.find((o) => o[0] === x)?.[1] || String(x ?? 'onbekend');
  if (v.s === 'schaal') return SPAM[+String(x || '').slice(5)] || 'onbekend';
  if (v.s === 'taal') return talen.find((t) => t[0] === x)?.[1] || x;
  if (v.s === 'getal') return v.k === 'newlyRegisteredDomainAgeThreshold' && !x ? 'Niet controleren' : `${x} ${v.eenheid}`;
  if (v.s === 'landen') return (x || []).length ? x.map(landNaam).join(', ') : 'geen';
  if (v.s === 'lijst') return !(x || []).length ? 'geen' : x.length < 4 ? x.join(', ') : `${x.slice(0, 2).join(', ')} en nog ${x.length - 2}`;
  return x ? (x.length > 60 ? `${x.slice(0, 57)}...` : x) : 'leeg';
};

// ---------------------------------------------------------------- voorbeeld van de balken (beweegt mee met wat je kiest)
const BALK = [
  { k: 'bekend', t: 'Bekende afzender', wie: 'Extern (post@accountant.nl)', n: 'NEUTRAL', kl: 'blauw' }, { k: 'nieuw', t: 'Onbekende afzender', wie: 'Extern (info@onbekend.nl)', n: 'NEUTRAL', kl: 'grijs' },
  { k: 'geel', t: 'Verdachte e-mail', wie: 'Let op: extern (info@aanbieding.nl)', n: 'CAUTION', kl: 'geel', reden: 'Eerste keer dat deze afzender mailt' },
  { k: 'rood', t: 'Gevaarlijke e-mail', wie: 'Gevaar: extern (bank@nepbank.nl)', n: 'DANGER', kl: 'rood', reden: 'Mogelijk phishing, verdachte link' }];
const UITLEG = { geel: 'Je hebt nog niet eerder e-mail van deze afzender gekregen.', rood: 'Deze e-mail lijkt op een poging om gegevens te stelen. Klik nergens op.' };
const NIV = { NEUTRAL: 0, CAUTION: 1, DANGER: 2, NONE: 3 };
function Voorbeeld({ w, logo }) {
  const b = (k) => w[`bannerConfiguration.${k}`];
  const groot = b('verbosityLevel');
  return (<div className="ikb-vb">{BALK.map((x) => {
    const toon = NIV[x.n] >= NIV[w.minimumThreatLevelToInjectExternally] && w.minimumThreatLevelToInjectExternally !== 'NONE';
    const kl = x.kl === 'blauw' && !b('useNeutralKnownColor') ? 'grijs' : x.kl;
    const knop = b('useFooterButtons') ? 'knop' : '';
    const links = <span className={`ikb-links ${knop}`}>{w.reportingQuickActionLinks ? <><u>Veilig</u><u>Spam</u><u>Phishing</u><u>Meer...</u></> : <u>Deze e-mail melden</u>}{w.faqAnchorText && <u>{w.faqAnchorText}</u>}{w.brandingAnchorText && <u>{w.brandingAnchorText}</u>}</span>;
    return (<figure key={x.k}><figcaption>{x.t}</figcaption>
      {!toon ? <div className="ikb-geen">{w.alwaysInjectAtLeastLinks ? <>Geen balk, wel een regeltje: <u>Deze e-mail melden</u></> : 'Geen balk'}</div> : <>
        <div className={`ikb-balk ${kl}`}>
          {b('includeImageLeft') && <i aria-hidden="true">{x.kl === 'rood' ? '✕' : x.kl === 'geel' ? '!' : '✓'}</i>}
          <span className="ikb-tx"><b>{x.wie}</b>{x.reden && groot !== 'micro' && <span>{x.reden}</span>}{x.reden && groot === 'verbose' && <span>{x.k === 'geel' && w.firstTimeSenderCustomText ? w.firstTimeSenderCustomText : UITLEG[x.k]}</span>}{x.reden && <u>Details</u>}
            {b('footerLinksInsideBanner') && links}</span>
          {b('includeImageRight') && (logo ? <img src={logo} alt="" /> : <em>logo</em>)}</div>
        {!b('footerLinksInsideBanner') && links}</>}
    </figure>); })}
    <p className="hint">Dit is een voorbeeld om te kiezen. De precieze tekst komt van INKY.</p></div>);
}

// ---------------------------------------------------------------- invoer per soort
function Keuze({ v, x, zet }) {
  const o = v.o.find((y) => y[0] === x);
  return (<div className="ikb-keuze"><div className="schakel" role="group" aria-label={v.l}>{v.o.map((y) => <button key={String(y[0])} type="button" className={y[0] === x ? 'on' : ''} aria-pressed={y[0] === x} onClick={() => zet(y[0])}>{y[1]}</button>)}</div>
    {!o && x != null && <p className="hint">Nu: {String(x)} (door INKY zelf ingesteld)</p>}{o?.[2] && <p className="hint">{o[2]}</p>}</div>);
}
const PLEK = { afzender: 'leverancier.nl of post@leverancier.nl', host: 'leverancier.nl', ip: '192.0.2.10', mail: 'helpdesk@voorbeeld.nl', tenant: 'leverancier', tld: 'xyz' };
function Lijst({ v, x, zet }) {
  const [t, setT] = useState('');
  const erbij = () => { const n = t.split(/[,;\s]+/).filter(Boolean); if (n.length) zet([...new Set([...(x || []), ...n])]); setT(''); };
  return (<div className="ikb-lijst">
    {(x || []).length > 0 && <div className="ikb-items">{x.map((y) => <span key={y}>{y}<button type="button" aria-label={`${y} weghalen`} onClick={() => zet(x.filter((z) => z !== y))}><X size={13} /></button></span>)}</div>}
    <form onSubmit={(e) => { e.preventDefault(); erbij(); }}><input aria-label={v.l} value={t} placeholder={PLEK[v.vorm]} onChange={(e) => setT(e.target.value)} onBlur={erbij} /><Btn s type="submit" icon={Plus}>Toevoegen</Btn></form>
    {!(x || []).length && <p className="hint">Nog niets ingevuld. Je mag er ook meer tegelijk plakken.</p>}</div>);
}
function Landen({ v, x, zet }) {
  const over = LANDEN.filter((c) => !(x || []).includes(c)).sort((a, b) => landNaam(a).localeCompare(landNaam(b), 'nl'));
  return (<div className="ikb-lijst">{(x || []).length > 0 && <div className="ikb-items">{x.map((y) => <span key={y}>{landNaam(y)}<button type="button" aria-label={`${landNaam(y)} weghalen`} onClick={() => zet(x.filter((z) => z !== y))}><X size={13} /></button></span>)}</div>}
    <select aria-label={v.l} value="" onChange={(e) => e.target.value && zet([...(x || []), e.target.value])}><option value="">Land toevoegen...</option>{over.map((c) => <option key={c} value={c}>{landNaam(c)}</option>)}</select></div>);
}
// "klant.nl: pakket.nl, ander.nl;" als regels
const regels = (t) => String(t || '').split(/[;\n]+/).filter((r) => r.trim()).map((r) => { const [a, ...b] = r.split(':'); return [a.trim(), b.join(':').trim()]; });
function Koppel({ x, zet, domeinen }) {
  const rij = regels(x);
  const maak = (r) => zet(r.length ? `${r.map(([a, b]) => `${a}: ${b}`).join('; ')};` : '');
  const [eigen, setEigen] = useState(domeinen[0] || ''); const [ander, setAnder] = useState('');
  const erbij = () => {
    if (!eigen.trim() || !ander.trim()) return;
    const i = rij.findIndex((r) => r[0].toLowerCase() === eigen.trim().toLowerCase());
    maak(i < 0 ? [...rij, [eigen.trim(), ander.trim()]] : rij.map((r, j) => (j === i ? [r[0], `${r[1]}, ${ander.trim()}`] : r))); setAnder('');
  };
  return (<div className="ikb-lijst">
    {rij.map(([a, b], i) => <div className="ikb-koppel" key={a + i}><span><b>{b.split(/[,\s]+/).filter(Boolean).join(', ')}</b> mag mailen namens <b>{a}</b></span><Btn s icon={X} onClick={() => maak(rij.filter((_, j) => j !== i))} title="Weghalen">Weghalen</Btn></div>)}
    <form className="ikb-koppelnieuw" onSubmit={(e) => { e.preventDefault(); erbij(); }}><input aria-label="Domein van het systeem" placeholder="pakket.nl" value={ander} onChange={(e) => setAnder(e.target.value)} /><span>mag mailen namens</span>
      <input aria-label="Domein van de klant" list="ikb-dom" placeholder="klant.nl" value={eigen} onChange={(e) => setEigen(e.target.value)} /><datalist id="ikb-dom">{domeinen.map((d) => <option key={d} value={d} />)}</datalist><Btn s type="submit" icon={Plus} disabled={!eigen.trim() || !ander.trim()}>Toevoegen</Btn></form></div>);
}
function Invoer({ v, w, zet, talen, domeinen }) {
  const x = w[v.k]; const z = (n) => zet({ [v.k]: n });
  if (v.s === 'aan') return <div className="schakel" role="group" aria-label={v.l}><button type="button" className={x ? 'on' : ''} aria-pressed={!!x} onClick={() => z(true)}>Aan</button><button type="button" className={x ? '' : 'on'} aria-pressed={!x} onClick={() => z(false)}>Uit</button></div>;
  if (v.s === 'keuze') return <Keuze v={v} x={x} zet={z} />;
  if (v.s === 'schaal') { const n = +String(x || 'INDEX4').slice(5); return (<div className="ikb-schaal"><b>{SPAM[n]}</b><input type="range" min="0" max="8" step="1" value={8 - n} aria-label={v.l} aria-valuetext={SPAM[n]} onChange={(e) => z(`INDEX${8 - e.target.value}`)} /><div><span>Soepel</span><span>Gemiddeld</span><span>Streng</span></div></div>); }
  if (v.s === 'taal') return <select aria-label={v.l} value={x || ''} onChange={(e) => z(e.target.value)}>{!talen.some((t) => t[0] === x) && <option value={x || ''}>{x || 'Kies...'}</option>}{talen.map(([c, l]) => <option key={c} value={c}>{l}</option>)}</select>;
  if (v.s === 'getal') return <div className="ikb-getal"><input type="number" aria-label={v.l} min={v.min} max={v.max} value={x ?? ''} onChange={(e) => z(e.target.value === '' ? '' : +e.target.value)} /> {v.eenheid}</div>;
  if (v.s === 'landen') return <Landen v={v} x={x} zet={z} />;
  if (v.s === 'koppel') return <Koppel x={x} zet={z} domeinen={domeinen} />;
  if (v.s === 'lijst') return <Lijst v={v} x={x} zet={z} />;
  return (<div className="ikb-tekst"><textarea rows={2} maxLength={600} aria-label={v.l} value={x || ''} onChange={(e) => z(e.target.value)} />{v.url && <input aria-label={`Link bij ${v.l}`} placeholder="Link met meer uitleg (https://...), mag leeg" value={w[v.url] || ''} onChange={(e) => zet({ [v.url]: e.target.value })} />}</div>);
}

const Bron = ({ b, org, erf, aan }) => (b === 'eigen' ? <span className="ikb-bron eigen">{org ? 'Ingesteld voor alle klanten' : 'Eigen keuze van deze klant'}{aan ? <> · <b>gaat terug naar de standaard</b></> : <button type="button" onClick={erf}>Standaard volgen</button>}</span>
  : <span className="ikb-bron">{b === 'hoofd' ? 'Volgt de standaard voor alle klanten' : 'Standaard van INKY'}</span>);

// ---------------------------------------------------------------- een klant
function Klant({ id, K, naar, terug, teams, ander }) {
  const [d, setD] = useState(null); const [fout, setFout] = useState('');
  const [dr, setDr] = useState({}); const [erf, setErf] = useState([]); const [wat, setWat] = useState([]);
  const [tab, setTab] = useState('nu'); const [meer, setMeer] = useState(false); const [spring, setSpring] = useState('');
  const ref = useRef(null);
  const ververs = (n) => { setD(n); setDr({}); setErf([]); setWat([]); };
  const laad = () => api('ik.beleid.lees', { teamId: id }, { quiet: true }).then((n) => { setFout(''); ververs(n); }).catch((e) => { setFout(e.message); if (/log .*in/i.test(e.message)) ander(); });
  useEffect(() => { laad(); }, [id]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!spring) return;
    const e = ref.current?.querySelector(`[data-veld="${spring}"]`);
    if (e) { e.scrollIntoView({ block: 'center' }); e.classList.add('ikb-op'); setTimeout(() => e.classList.remove('ikb-op'), 2500); e.querySelector('input,select,button,textarea')?.focus({ preventScroll: true }); }
    setSpring('');
  }, [spring, tab, meer]);
  const w = useMemo(() => ({ ...(d?.w || {}), ...dr }), [d, dr]);
  if (fout && !d) return <Msg kind="err">{fout} <Btn s icon={RefreshCw} onClick={laad}>Opnieuw</Btn></Msg>;
  if (!d) return <Loading text="Instellingen uit INKY ophalen..." />;
  const org = d.team.org;
  const zet = (n, reden) => {
    setDr((o) => Object.fromEntries(Object.entries({ ...o, ...n }).filter(([k, x]) => !gelijk(x, d.w[k]))));
    setErf((o) => o.filter((k) => !Object.keys(n).some((x) => wortel(x) === k)));
    if (reden) setWat((o) => [...new Set([...o, reden])]);
  };
  const ga = (k) => { const v = K.veld[k]; if (v.meer) setMeer(true); setTab(v.g); setSpring(k); };
  const punten = puntenVan(w, K); const streng = strengVan(w, K); const open = Object.keys(dr).length + erf.length;
  const nuStreng = strengVan(d.w, K); const nuPunten = puntenVan(d.w, K).length;   // zoals het echt in INKY staat
  const klacht = (k) => {
    const n = { ...(k.zet || {}) };
    if (k.stap) { const s = Math.min(8, Math.max(0, +String(w.spamSensitivity || 'INDEX4').slice(5) + k.stap)); if (k.stap < 0 ? s >= 2 : s <= 6) n.spamSensitivity = `INDEX${s}`; }
    if (k.veld) { ga(k.veld); return; }
    const anders = Object.entries(n).filter(([f, x]) => !gelijk(x, w[f]));
    if (anders.length) { zet(n, k.t); toast('Klaargezet. Kijk onderin wat er verandert en sla op.', 'g'); } else toast('Dit staat al goed bij deze klant.');
  };
  const doe = (actie, extra, msg) => act(actie, { teamId: id, ...extra }, { msg }).then((r) => { if (r?.team) ververs(r); return r; });
  const opslaan = async () => {
    if (org && !await askType('Je wijzigt de standaard van INKY. Dit geldt meteen voor elke klant die hier geen eigen keuze heeft.', 'ALLE KLANTEN', 'Voor alle klanten opslaan')) return;
    const r = await doe('ik.beleid.zet', { versie: d.w.lastModified, zet: dr, erf, wat: wat.join(', ') }, `Instellingen van ${d.team.name} opslaan...`);
    if (r?.team) { if (r.anders?.length) toast(`Opgeslagen, maar INKY liet dit anders: ${r.anders.join(', ')}.`, 'e'); else toast(`Opgeslagen bij ${d.team.name}.`, 'g'); } else laad0();
  };
  const laad0 = () => api('ik.beleid.lees', { teamId: id }, { quiet: true }).then(setD).catch(() => {});   // na een weigering: verse stand, de klaargezette wijzigingen blijven staan
  const n = (g) => Object.keys(dr).filter((k) => (K.veld[k] || K.velden.find((v) => v.url === k))?.g === g).length;
  return (<div className="ikb" ref={ref}>
    <div className="ikb-kop">
      <div><Btn s icon={ChevronLeft} onClick={terug}>Alle klanten</Btn><h2>{d.team.name}</h2>
        <p>{org ? 'Wat je hier kiest geldt voor elke klant zonder eigen keuze.' : nuPunten ? `${nuPunten} ${nuPunten === 1 ? 'punt vraagt' : 'punten vragen'} aandacht` : 'Alles staat goed'}</p></div>
      <Meter s={nuStreng} K={K} />
      <div className="btns"><Btn s icon={Copy} onClick={() => overnemen({ K, teams: teams.filter((t) => t.id !== id), w, zet })}>Overnemen van andere klant</Btn><Btn s icon={RefreshCw} onClick={laad}>Vernieuwen</Btn></div>
    </div>
    <SubNav value={tab} onChange={setTab} items={[['nu', 'Zo staat het nu', ICOON.nu, punten.length], ...K.groepen.map((g) => [g.k, g.l, ICOON[g.k], n(g.k), g.h]), ['log', 'Logboek', ICOON.log]]} />
    {tab === 'nu' && <Nu {...{ d, w, K, punten, streng, zet, ga, setTab, klacht, naar, org, doe }} />}
    {K.groepen.filter((g) => g.k === tab).map((g) => <Groep key={g.k} {...{ g, d, w, K, zet, meer, setMeer, erf, setErf, org, doe }} />)}
    {tab === 'log' && <Logboek {...{ d, K, doe, id }} />}
    {open > 0 && <div className="ikb-bewaar" role="region" aria-label="Klaargezette wijzigingen">
      <div><b>{open} {open === 1 ? 'wijziging' : 'wijzigingen'} nog niet opgeslagen</b>
        <ul>{Object.entries(dr).map(([k, x]) => <li key={k}><span>{naamVan(K, k)}</span><s>{zeg(K, k, d.w[k], d.talen)}</s><ArrowRight size={13} /><b>{zeg(K, k, x, d.talen)}</b><button type="button" aria-label={`${naamVan(K, k)} niet wijzigen`} onClick={() => setDr((o) => { const y = { ...o }; delete y[k]; return y; })}><X size={13} /></button></li>)}
          {erf.map((k) => <li key={k}><span>{naamVan(K, K.velden.find((v) => wortel(v.k) === k)?.k || k)}</span><b>volgt weer de standaard</b><button type="button" aria-label="Niet wijzigen" onClick={() => setErf((o) => o.filter((y) => y !== k))}><X size={13} /></button></li>)}</ul></div>
      <div className="btns"><Btn icon={Undo2} onClick={() => { setDr({}); setErf([]); setWat([]); }}>Niet wijzigen</Btn><Btn v="p" icon={Save} onClick={opslaan}>Opslaan in INKY</Btn></div></div>}
  </div>);
}

const Meter = ({ s, K }) => (<div className="ikb-meter" title={K.profiel[s.profiel].h}>
  <span>{['soepel', 'advies', 'streng'].map((p) => <i key={p} className={p === s.profiel ? 'on' : ''}>{K.profiel[p].l}</i>)}</span>
  <small>{s.afwijkend ? `met ${s.afwijkend} ${s.afwijkend === 1 ? 'eigen afwijking' : 'eigen afwijkingen'}` : 'precies volgens deze stand'}</small></div>);

const SAMEN = {   // wat je per onderdeel meteen ziet
  banner: ['bannerConfiguration.verbosityLevel', 'minimumThreatLevelToInjectExternally', 'minimumThreatLevelToInjectInternally', 'defaultLanguageCode', 'bannerConfiguration.includeImageRight'],
  streng: ['spamSensitivity', 'enableSenderProfiling', 'enableInternalNameMatching', 'enableVipSpoofingChecks', 'linkRewritingDisallowContinue', 'qrCodeResultsEnabled'],
  bezorging: ['useInkyResultsForDelivery', 'deliveryMappingCautionNonSpamExternal', 'deliveryMappingCautionSpamExternal', 'deliveryMappingDangerExternal', 'deliveryMappingDangerHiExternal'],
  uitzondering: ['knownExternalSenders', 'allowedSenderDomains', 'internalIPRanges', 'rewriteLinksHostExceptions', 'trustedMicrosoftSharingTenants'],
  tekst: ['reportingQuickActionLinks', 'userSpecificAllowListOffered', 'firstTimeSenderCustomText', 'sensitiveContentMoneyText', 'customReportMappingPhish'],
};
function Nu({ d, w, K, punten, streng, zet, ga, setTab, klacht, naar, org, doe }) {
  const kl = { hoog: 'r', midden: 'o', laag: 'mu' };
  const orde = { hoog: 0, midden: 1, laag: 2 };
  return (<div className="ikb-nu">
    {d.leer?.aan && <Msg kind="info">INKY leert deze klant nog kennen{d.leer.tot ? ` tot ${new Date(d.leer.tot * 1000).toLocaleDateString('nl-NL')}` : ''}. Zolang dat duurt geeft INKY geen melding bij een nieuwe afzender. <Btn s onClick={() => doe('ik.beleid.leer', { dagen: 0 })}>Nu stoppen</Btn></Msg>}
    {punten.length > 0 ? <Card title="Dit vraagt aandacht" icon={AlertTriangle} className="ikb-punten" right={punten.length > 1 && <Btn s icon={Wrench} onClick={() => zet(Object.assign({}, ...punten.map((p) => p.zet)), 'Aandachtspunten')}>Alles goed zetten</Btn>}>
      {[...punten].sort((a, b) => orde[a.e] - orde[b.e]).map((p) => <div className="ikb-punt" key={p.k}><Chip k={kl[p.e]}>{{ hoog: 'Belangrijk', midden: 'Beter', laag: 'Tip' }[p.e]}</Chip><span><b>{p.t}</b><small>{p.h}</small></span><Btn s icon={Wrench} onClick={() => zet(p.zet, p.t)}>Goed zetten</Btn></div>)}</Card>
      : <Msg kind="ok"><CheckCircle2 size={16} style={{ verticalAlign: -3 }} /> Alle belangrijke instellingen staan goed.</Msg>}
    {d.vips === 0 && <Msg kind="warn">De VIP-lijst van deze klant is leeg. INKY waarschuwt dus niet als iemand zich voordoet als de directeur. <Btn s onClick={() => naar('vips', { teamId: d.team.id })}>Namen invullen</Btn></Msg>}
    <Card title="Hoe streng is INKY?" icon={ShieldCheck}>
      <div className="ikb-standen">{['soepel', 'advies', 'streng'].map((p) => {
        const af = Object.entries(K.profiel[p].zet).filter(([k, v]) => w[k] != null && !gelijk(w[k], v)).length; const on = streng.profiel === p && !af;
        return (<button type="button" key={p} className={on ? 'on' : ''} aria-pressed={on} onClick={() => zet(K.profiel[p].zet, `Stand ${K.profiel[p].l}`)}><b>{K.profiel[p].l}{on && <CheckCircle2 size={16} />}</b><span>{K.profiel[p].h}</span><small>{on ? 'Zo staat het nu' : `${af} ${af === 1 ? 'instelling verandert' : 'instellingen veranderen'}`}</small></button>); })}</div>
    </Card>
    <div className="ikb-onderdelen">{K.groepen.map((g) => { const I = ICOON[g.k]; return (<section key={g.k}><header><I size={17} /><b>{g.l}</b><Btn s onClick={() => setTab(g.k)}>Aanpassen</Btn></header>
      <dl>{SAMEN[g.k].map((k) => <button type="button" key={k} onClick={() => ga(k)} title="Aanpassen"><dt>{K.veld[k].l}</dt><dd>{k.startsWith('deliveryMapping') && !w.useInkyResultsForDelivery ? 'Alleen een balk' : zeg(K, k, w[k], d.talen)}</dd></button>)}</dl></section>); })}</div>
    <Card title="Ik heb last van..." icon={Lightbulb}><p className="hint" style={{ marginTop: 0 }}>Kies wat de klant meldt. De app zet de juiste instelling klaar; je ziet eerst wat er verandert.</p>
      <div className="ikb-klachten">{K.klachten.map((k) => <div key={k.k}><span><b>{k.t}</b><small>{k.h}</small></span><span className="btns"><Btn s onClick={() => klacht(k)}>{k.veld ? 'Invullen' : 'Klaarzetten'}</Btn>{k.naar && !org && <Btn s onClick={() => naar(k.naar, { teamId: d.team.id })}>{k.naarT}</Btn>}</span></div>)}</div></Card>
    {d.tips?.length > 0 && <Card title={`Voorstellen van INKY (${d.tips.length})`} icon={Lightbulb}>
      {d.tips.map((t) => <div className="ikb-punt" key={t.key}><Chip k={t.zeker ? 'g' : 'mu'}>{t.zeker ? 'Zeker' : 'Mogelijk'}</Chip><span title={t.origineel}><b>{t.titel}</b><small>{t.uitleg}</small></span>
        <span className="btns"><Btn s v="p" onClick={async () => { if (!t.alle || await ask('Dit voorstel geldt voor alle klanten. Doorvoeren?', 'Voor alle klanten')) { const r = await doe('ik.beleid.tip', { key: t.key, titel: t.titel }, 'Doorvoeren in INKY...'); if (r) toast('Doorgevoerd.', 'g'); } }}>{t.doe}</Btn><Btn s onClick={() => doe('ik.beleid.tip', { key: t.key, weg: true })}>Niet doen</Btn></span></div>)}</Card>}
  </div>);
}

// ---------------------------------------------------------------- een onderdeel aanpassen
function Groep({ g, d, w, K, zet, meer, setMeer, erf, setErf, org, doe }) {
  const velden = K.velden.filter((v) => v.g === g.k);
  const kaarten = [...new Set(velden.map((v) => v.kaart))];
  const verborgen = velden.filter((v) => v.meer && !gelijk(w[v.k], undefined)).length;
  const terug = (v) => setErf((o) => [...new Set([...o, wortel(v.k)])]);
  const logo = async (e) => {
    const f = e.target.files?.[0]; e.target.value = ''; if (!f) return;
    try { const r = await opMaat(f, 240, 48, 30, 'contain'); if (r.type !== 'PNG') throw new Error('Dit logo is te ingewikkeld. Kies een PNG of SVG met weinig kleuren.'); await doe('ik.beleid.logo', { beeld: r.url }, 'Logo naar INKY sturen...'); } catch (x) { toast(x.message, 'e'); }
  };
  const rij = (v) => (<div className={`ikb-rij${v.s === 'aan' || v.s === 'getal' || v.s === 'taal' ? ' kort' : ''}`} key={v.k} data-veld={v.k}>
    <div><b>{v.l}</b>{v.h && <p>{v.h}</p>}<Bron b={d.bron[wortel(v.k)]} org={org} erf={() => terug(v)} aan={erf.includes(wortel(v.k))} /></div>
    <Invoer v={v} w={w} zet={zet} talen={d.talen} domeinen={d.team.domains} /></div>);
  return (<div className="ikb-groep"><p className="ikb-wat">{g.h}</p>
    {g.k === 'banner' && <Card title="Zo ziet het eruit" icon={PanelTop} className="ikb-plak"><Voorbeeld w={w} logo={d.logo?.eigen ? d.logo.beeld : ''} /></Card>}
    {kaarten.map((t) => {
      const alle = velden.filter((v) => v.kaart === t && (!v.meer || meer));
      if (!alle.length) return null;
      const tabel = alle.filter((v) => v.rij); const los = alle.filter((v) => !v.rij);
      return (<Card key={t} title={t}>
        {los.map(rij)}
        {t === 'Grootte en inhoud' && w['bannerConfiguration.includeImageRight'] && <div className="ikb-rij kort"><div><b>Logo in de balk</b><p>{d.logo?.eigen ? 'Deze klant heeft een eigen logo.' : 'Nu staat het standaardlogo er. Kies een liggend logo; de app maakt het op maat.'}</p></div>
          <div className="btns">{d.logo?.beeld && <img className="ikb-logo" src={d.logo.beeld} alt="Huidig logo" />}<label className="btn s"><Beeld size={15} /> Logo kiezen<input type="file" accept="image/*" hidden onChange={logo} /></label>{d.logo?.eigen && <Btn s icon={X} onClick={() => doe('ik.beleid.logo', { beeld: '' })}>Weghalen</Btn>}</div></div>}
        {tabel.length > 0 && <fieldset className="ikb-tabel" disabled={!w.useInkyResultsForDelivery}><div className="k"><span>Soort e-mail</span><span>Van buiten</span><span>Van collega’s</span></div>
          {[...new Set(tabel.map((v) => v.rij))].map((r) => { const [a, b] = ['External', 'Internal'].map((k) => tabel.find((v) => v.rij === r && v.kant === k)); return (<div key={r} data-veld={a.k}><span><b>{a.l}</b>{a.h && <small>{a.h}</small>}</span>
            {[a, b].map((v) => { const adv = K.profiel.advies.zet[v.k]; return (<span key={v.k}><select aria-label={`${v.l} ${v.kant === 'External' ? 'van buiten' : 'van collega’s'}`} value={w[v.k] || ''} onChange={(e) => zet({ [v.k]: e.target.value })}>{!v.o.some((o) => o[0] === w[v.k]) && <option value={w[v.k] || ''}>Zoals INKY bepaalt</option>}{v.o.map((o) => <option key={o[0]} value={o[0]}>{o[1]}</option>)}</select>
              {adv && adv !== w[v.k] && <small>Advies: {zeg(K, v.k, adv)}</small>}</span>); })}</div>); })}
          {!w.useInkyResultsForDelivery && <p className="hint">Zet hierboven eerst aan dat INKY bepaalt waar e-mail terechtkomt.</p>}</fieldset>}
      </Card>); })}
    {g.k === 'streng' && d.leer && <Card title="Nieuwe klant"><div className="ikb-rij kort"><div><b>INKY de klant laten leren kennen</b><p>Zet dit aan op de eerste dag. INKY leert wie er normaal mailt en geeft zolang geen melding bij een nieuwe afzender.</p></div>
      <div className="btns">{d.leer.aan ? <Btn s onClick={() => doe('ik.beleid.leer', { dagen: 0 })}>Stoppen</Btn> : <><Btn s onClick={() => doe('ik.beleid.leer', { dagen: 7 })}>1 week</Btn><Btn s onClick={() => doe('ik.beleid.leer', { dagen: 14 })}>2 weken</Btn></>}</div></div></Card>}
    {velden.some((v) => v.meer) && <Btn icon={SlidersHorizontal} onClick={() => setMeer(!meer)} aria-expanded={meer}>{meer ? 'Minder instellingen tonen' : `Meer instellingen (${verborgen})`}</Btn>}
  </div>);
}

function Logboek({ d, K, doe }) {
  const terug = async (r, door) => {
    if (!door && !await ask('Deze wijziging terugdraaien? Alles wat hierin veranderde, gaat terug naar hoe het ervoor stond.', 'Terugdraaien')) return;
    const u = await doe('ik.beleid.terug', { id: r.id, ...(door ? { door: true } : {}) }, 'Terugdraaien...');
    if (u?.vraag) { if (await ask(u.vraag, 'Toch terugzetten')) terug(r, true); } else if (u) toast('Teruggedraaid.', 'g');
  };
  if (!d.log?.length) return <Leeg icon={History} titel="Nog niets gewijzigd via de app" uitleg="Elke wijziging die je hier opslaat komt in dit logboek, met de knop om hem terug te draaien." />;
  return (<Card title="Wat is er via de app gewijzigd?" icon={History}>{d.log.map((r) => <div className="ikb-log" key={r.id}><div><b>{new Date(r.at).toLocaleString('nl-NL', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}</b><small>{[r.by, r.wat].filter(Boolean).join(' · ')}</small></div>
    <ul>{(r.regels || []).map((x) => <li key={x.k}>{naamVan(K, x.k)}: <s>{zeg(K, x.k, x.van, d.talen)}</s> <ArrowRight size={12} /> <b>{zeg(K, x.k, x.naar, d.talen)}</b></li>)}</ul>{r.regels?.length > 0 && <Btn s icon={RotateCcw} onClick={() => terug(r)}>Terugdraaien</Btn>}</div>)}</Card>);
}

// ---------------------------------------------------------------- overnemen van een andere klant (nooit de uitzonderingen: die zijn per klant)
const overnemen = (p) => openModal((close) => <Overnemen {...p} close={close} />);
function Overnemen({ K, teams, w, zet, close }) {
  const [van, setVan] = useState(''); const [g, setG] = useState(['banner', 'streng', 'bezorging']); const [bezig, setBezig] = useState(false);
  const doe = async () => {
    setBezig(true);
    try {
      const r = await api('ik.beleid.lees', { teamId: van });
      const n = Object.fromEntries(K.velden.filter((v) => g.includes(v.g) && r.w[v.k] != null && !gelijk(r.w[v.k], w[v.k]) && v.s !== 'lijst').map((v) => [v.k, r.w[v.k]]));
      if (Object.keys(n).length) zet(n, `Overgenomen van ${r.team.name}`);
      toast(Object.keys(n).length ? `${Object.keys(n).length} instellingen klaargezet. Kijk ze na en sla op.` : 'Beide klanten staan al gelijk.', 'g'); close(true);
    } catch { setBezig(false); }
  };
  return (<><h3>Overnemen van een andere klant</h3><label className="f">Klant</label><select value={van} onChange={(e) => setVan(e.target.value)} autoFocus><option value="">Kies een klant...</option>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
    <div style={{ margin: '12px 0' }}>{K.groepen.filter((x) => !['uitzondering', 'tekst'].includes(x.k)).map((x) => <label className="chk" key={x.k}><input type="checkbox" checked={g.includes(x.k)} onChange={(e) => setG(e.target.checked ? [...g, x.k] : g.filter((y) => y !== x.k))} /><span>{x.l}</span></label>)}</div>
    <p className="hint">Uitzonderingen en eigen teksten gaan niet mee: die zijn voor elke klant anders.</p>
    <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" disabled={!van || !g.length || bezig} onClick={doe}>{bezig ? 'Ophalen...' : 'Klaarzetten'}</Btn></div></>);
}

// ---------------------------------------------------------------- alle klanten naast elkaar
function Alle({ K, kies, root }) {
  const [a, setA] = useState(null); const [q, setQ] = useState(''); const [alleen, setAlleen] = useState(false);
  const haal = (start) => api('ik.beleid.alle', start ? { start: true } : {}, { quiet: true }).then(setA).catch((e) => toast(e.message, 'e'));
  useEffect(() => { haal(); }, []);
  useEffect(() => { if (!a?.bezig) return undefined; const t = setInterval(() => haal(), 1500); return () => clearInterval(t); }, [a?.bezig]);
  if (!a) return <Loading />;
  const rijen = a.rijen.filter((r) => (!q || r.name.toLowerCase().includes(q.toLowerCase())) && (!alleen || r.fout || r.hoog.length)).sort((x, y) => (y.hoog?.length || 0) - (x.hoog?.length || 0) || (y.overig?.length || 0) - (x.overig?.length || 0) || x.name.localeCompare(y.name, 'nl'));
  return (<><div className="ikb-alle"><Btn v="p" icon={Users} disabled={a.bezig} onClick={() => haal(true)}>{a.bezig ? `${a.n} van ${a.tot} nagekeken...` : a.rijen.length ? 'Opnieuw nakijken' : `Alle ${a.klanten} klanten nakijken`}</Btn>
    <Btn icon={SlidersHorizontal} onClick={() => kies(root)}>Standaard voor alle klanten</Btn>
    {a.rijen.length > 0 && <><SearchBox value={q} onChange={setQ} placeholder="Klant zoeken..." /><label className="chk"><input type="checkbox" checked={alleen} onChange={(e) => setAlleen(e.target.checked)} /><span>Alleen belangrijke punten</span></label></>}</div>
    {a.fout && <Msg kind="warn">{a.fout}</Msg>}
    {!a.rijen.length && !a.bezig ? <Leeg icon={ShieldCheck} titel="Kies bovenin een klant" uitleg="Of laat de app alle klanten nakijken. Je ziet dan per klant hoe streng INKY staat en wat niet goed staat. Er wordt niets gewijzigd." />
      : <div className="tbl"><table className="vastkop"><thead><tr><th>Klant</th><th>Strengheid</th><th>Balk</th><th>Spamfilter</th><th>Taal</th><th>Wat niet goed staat</th></tr></thead><tbody>
        {rijen.map((r) => <tr key={r.id} className="tegelklik" tabIndex={0} onClick={() => kies(r.id)} onKeyDown={(e) => e.key === 'Enter' && kies(r.id)}><td><b>{r.name}</b></td>{r.fout ? <td colSpan={5} className="hint">{r.fout}</td> : <>
          <td>{K.profiel[r.streng.profiel].l}{r.streng.afwijkend > 0 && <small className="hint"> ({r.streng.afwijkend} anders)</small>}</td><td>{zeg(K, 'bannerConfiguration.verbosityLevel', r.balk)}</td><td>{zeg(K, 'spamSensitivity', r.spam)}</td><td>{r.taal}</td>
          <td>{r.hoog.map((t) => <Chip k="r" key={t}>{t}</Chip>)} {r.overig.length > 0 && <Chip k="o" title={r.overig.join('\n')}>{r.overig.length} {r.overig.length === 1 ? 'verbeterpunt' : 'verbeterpunten'}</Chip>}{!r.hoog.length && !r.overig.length && <Chip k="g">Goed</Chip>}</td></>}</tr>)}</tbody></table></div>}</>);
}

export default function InkyInstellingen({ klant, setKlant, teams, naar }) {
  const [s, setS] = useState(null); const [K, setK] = useState(null); const [alles, setAlles] = useState(false);
  const stand = (x = {}) => api('ik.beleid.stand', x, { quiet: true }).then((r) => {
    setS(r);
    if (r.keuzes) setK({ ...r.keuzes, root: r.root, veld: Object.fromEntries(r.keuzes.velden.map((v) => [v.k, v])) });
  }).catch((e) => setS({ fase: 'fout', fout: e.message, kan: true }));
  useEffect(() => { stand({ keuzes: true }); }, []);
  useEffect(() => { setAlles(false); }, [klant]);
  useEffect(() => { if (s?.fase !== 'inloggen') return undefined; const t = setInterval(() => stand(), 1000); return () => clearInterval(t); }, [s?.fase]);
  if (!s || (!K && s.fase !== 'fout')) return <Loading />;
  const start = async () => { const r = await act('ik.beleid.start', {}, { nobusy: true }); if (r) setS((o) => ({ ...o, ...r })); };
  if (!s.kan) return <Msg kind="info">De instellingen van INKY bekijken en wijzigen kan alleen in de app zelf, niet in een browser.</Msg>;
  if (s.fase !== 'klaar' || !K) return (<Card title="Instellingen van INKY per klant" icon={SlidersHorizontal} className="ikb-start">
    <p>Hier zie je in gewone taal hoe INKY bij een klant staat: de balken, hoe streng INKY is, waar e-mail terechtkomt en welke uitzonderingen er zijn. Wat niet goed staat, zet je met een knop goed.</p>
    <p>INKY laat dit alleen toe als je bent ingelogd. De app opent het inlogvenster van INKY; daar log je zelf in, zoals je gewend bent. Daarna verdwijnt het venster en kun je alle klanten bekijken.</p>
    {s.fout && <Msg kind="err">{s.fout}</Msg>}
    {s.fase === 'inloggen' ? <Msg kind="info"><span style={{ display: 'flex', gap: 10, alignItems: 'center' }}><span className="spin" aria-hidden="true" /><span role="status" style={{ flex: 1 }}>Log in bij INKY in het venster dat is geopend. Deze pagina gaat daarna vanzelf verder.</span><Btn s icon={X} onClick={() => api('ik.beleid.start', { stop: true }).then(() => stand())}>Stoppen</Btn></span></Msg>
      : <Btn v="p" icon={LogIn} onClick={start}>Inloggen bij INKY</Btn>}</Card>);
  const id = alles ? K.root : klant;
  return id ? <Klant key={id} {...{ id, K, naar, teams }} ander={() => stand()} terug={() => { setAlles(false); setKlant(''); }} />
    : <Alle K={K} root={K.root} kies={(t) => (t === K.root ? setAlles(true) : setKlant(t))} />;
}
