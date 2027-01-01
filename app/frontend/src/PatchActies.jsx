// Patchbeheer: de vensters om iets te doen: servers bijwerken en herstarten, een update terugdraaien of weer vrijgeven (via Datto RMM),
// en de update-ring van de app in Intune pauzeren of terugdraaien. Alles vraagt eerst om een bevestiging; de server controleert het nog een keer.
import { useState } from 'react';
import { Undo2 } from 'lucide-react';
import { act } from './api.js';
import { ask, Msg, openModal, toast } from './overlays.jsx';
import { dagNl } from './PatchDelen.jsx';

const pl = (n, e, m) => `${n} ${n === 1 ? e : m}`;
const isoDag = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
const avond = () => { const x = new Date(); if (x.getHours() >= 21) x.setDate(x.getDate() + 1); return [isoDag(x), '22:00']; };
const toekomst = ([d, t]) => !!d && !!t && new Date(`${d}T${t}`).getTime() > Date.now() + 5 * 60000;

function Moment({ keuze, setKeuze, m, setM, later }) {
  return (
    <>
      <div className="wu-kies" role="radiogroup">
        {later && <label className="chk"><input type="radio" name="ptcw" checked={keuze === 'later'} onChange={() => setKeuze('later')} /><span>{later}</span></label>}
        {later && <label className="chk"><input type="radio" name="ptcw" checked={keuze === 'op'} onChange={() => setKeuze('op')} /><span>Herstarten op</span></label>}
        <input type="date" aria-label="Datum" value={m[0]} disabled={keuze !== 'op'} onChange={(e) => setM([e.target.value, m[1]])} />
        <input type="time" aria-label="Tijd" value={m[1]} disabled={keuze !== 'op'} onChange={(e) => setM([m[0], e.target.value])} />
      </div>
      {keuze === 'op' && !toekomst(m) && <div className="hint" style={{ color: 'var(--rd)' }}>Kies een moment in de toekomst.</div>}
    </>);
}

const Namen = ({ rij }) => <div className="wu-lijst">{rij.map((x) => <div key={x.id}><b>{x.name}</b>{x.org ? ` · ${x.org}` : ''}{x.extra && <small>{x.extra}</small>}</div>)}</div>;

// uitslag van wu.controle, wu.server.doe en wu.terug in één melding
function meld(r, wat) {
  const delen = [r.started ? `${wat} gestart op ${pl(r.started, 'computer', 'computers')}` : '', r.waiting ? `${pl(r.waiting, 'computer staat uit en volgt', 'computers staan uit en volgen')} vanzelf` : '', r.busy ? `${r.busy} ${r.busy === 1 ? 'is' : 'zijn'} nog bezig met een eerdere opdracht` : '',
    r.offline?.length ? `niet online: ${r.offline.slice(0, 4).join(', ')}` : ''].filter(Boolean);
  if (r.errors?.length) toast(`Datto: ${typeof r.errors[0] === 'string' ? r.errors[0] : r.errors[0].text || 'niet gelukt'}`, 'e');
  if (delen.length) toast(`${delen.join('; ')}.`, r.started || r.waiting ? 'g' : 'e');
}

export async function controleer(ids, klaar) {
  const r = await act('wu.controle', { ids }, { msg: 'Opdracht aan Datto geven...' });
  if (r) { meld(r, 'Controle'); klaar(); }
}

// ---------- servers bijwerken of herstarten ----------
function Server({ soort, dev, close }) {
  const [keuze, setKeuze] = useState('op');
  const [m, setM] = useState(avond);
  const [bezig, setBezig] = useState(false);
  const aan = dev.filter((x) => x.online);
  const uit = dev.filter((x) => !x.online);
  const installeren = soort === 'installeren';
  const dcs = aan.filter((x) => x.m?.dc);
  const dubbelDc = new Set(dcs.map((x) => x.org)).size < dcs.length;
  const krap = installeren ? aan.filter((x) => x.m?.free != null && x.m.free < 10) : [];
  const op = keuze === 'op';
  const doe = async () => { setBezig(true); const r = await act('wu.server.doe', { ids: aan.map((x) => x.id), mode: soort, when: op ? m.join('T') : '' }); setBezig(false); if (r) close(r); };
  const wat = pl(aan.length, 'server', 'servers');
  return (
    <>
      <h3>{installeren ? 'Server nu bijwerken' : 'Herstart plannen'}</h3>
      {aan.length ? <div>{installeren ? <>De app installeert nu alle beveiligingsupdates op <b>{wat}</b>. Dat duurt meestal een half uur tot anderhalf uur.</> : <><b>{wat}</b> {aan.length === 1 ? 'herstart' : 'herstarten'} op het gekozen moment.</>}</div> : <Msg kind="warn">{dev.length === 1 ? 'Deze server is' : 'Deze servers zijn'} nu niet online. Probeer het opnieuw als Datto RMM {dev.length === 1 ? 'hem' : 'ze'} weer ziet.</Msg>}
      <Namen rij={aan.map((x) => ({ ...x, extra: [x.m?.dc && 'domeincontroller', installeren && x.m && `${pl(x.m.sec, 'beveiligingsupdate', 'beveiligingsupdates')} te gaan`, x.m?.free != null && `${Math.round(x.m.free)} GB vrij`].filter(Boolean).join(' · ') }))} />
      {uit.length > 0 && aan.length > 0 && <div className="hint">Niet online, dus overgeslagen: {uit.map((x) => x.name).join(', ')}.</div>}
      {aan.length > 0 && <>
        <label className="f">{installeren ? 'Wanneer mag de server herstarten?' : 'Wanneer?'}</label>
        <Moment keuze={keuze} setKeuze={setKeuze} m={m} setM={setM} later={installeren ? 'Later, ik plan de herstart zelf' : ''} />
        {installeren && <div className="hint">{op ? 'De updates werken pas na deze herstart. Tot dan blijft de server gewoon draaien.' : 'De updates werken pas na een herstart. De server blijft tot die tijd op de lijst "Herstart nodig" staan.'}</div>}
        {op && <Msg kind="warn">Controleer of er op dat moment geen back-up of andere taak loopt en of de klant het weet. De server is dan enkele minuten niet bereikbaar.</Msg>}
        {op && dubbelDc && <Msg kind="warn">Je koos meer dan één domeincontroller van dezelfde klant. Herstart die na elkaar, anders kan niemand aanmelden.</Msg>}
        {krap.length > 0 && <Msg kind="warn">Weinig schijfruimte op {krap.map((x) => `${x.name} (${Math.round(x.m.free)} GB)`).join(', ')}. Onder 5 GB installeert de app niets.</Msg>}</>}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>Annuleren</button>
        {aan.length > 0 && <button type="button" className="btn p" disabled={bezig || (op && !toekomst(m))} onClick={doe}>{bezig ? 'Starten...' : installeren ? `${wat} bijwerken` : `Herstart plannen voor ${wat}`}</button>}
      </div>
    </>);
}

export async function serverDoe(soort, dev, klaar) {
  const r = await openModal((close) => <Server soort={soort} dev={dev} close={close} />, { wide: true });
  if (r) { meld(r, soort === 'installeren' ? 'Bijwerken' : 'Herstart plannen'); klaar(); }
}

export async function herstartIntrekken(dev, klaar) {
  if (!await ask(`De geplande herstart van ${dev.map((x) => x.name).join(', ')} gaat dan niet door. Updates die al geïnstalleerd zijn, werken pas na een latere herstart.`, 'Intrekken', false, 'Geplande herstart intrekken?')) return;
  const r = await act('wu.server.doe', { ids: dev.map((x) => x.id), mode: 'annuleer' });
  if (r) { meld(r, 'Intrekken'); klaar(); }
}

// ---------- terugdraaien en vrijgeven ----------
const schoon = (k) => String(k || '').trim().replace(/^kb/i, '');
function Terug({ dev, kb, bekend, close }) {
  const mee = dev.filter((x) => x.uid && x.owner !== 'personal');
  const niet = dev.filter((x) => !mee.includes(x));
  const [nr, setNr] = useState(kb ? schoon(kb) : '');
  const [waarom, setWaarom] = useState('');
  const [keuze, setKeuze] = useState('op');
  const [m, setM] = useState(avond);
  const [bezig, setBezig] = useState(false);
  const goed = /^\d{6,8}$/.test(schoon(nr));
  const srv = mee.filter((x) => x.server).length;
  const doe = async () => { setBezig(true); const r = await act('wu.terug', { ids: mee.map((x) => x.id), kb: schoon(nr), mode: 'terugdraaien', why: waarom.trim(), when: keuze === 'op' ? m.join('T') : '' }); setBezig(false); if (r) close(r); };
  return (
    <>
      <h3>Update terugdraaien</h3>
      {!mee.length ? <Msg kind="warn">{dev.length === 1 ? 'Deze computer staat' : 'Deze computers staan'} niet in Datto RMM. Terugdraaien kan dan alleen voor de hele klant tegelijk, via Intune: open de klant en kies Instellingen.</Msg> : <>
        <div>De app verwijdert de update van {mee.length === 1 ? <b>{mee[0].name}</b> : <b>{pl(mee.length, 'computer', 'computers')}</b>} en houdt hem daarna tegen, zodat Windows hem niet opnieuw installeert.</div>
        {mee.length > 1 && <Namen rij={mee} />}
        {niet.length > 0 && <div className="hint">Niet in Datto RMM, dus overgeslagen: {niet.map((x) => x.name).join(', ')}.</div>}
        <label className="f" htmlFor="ptc-kb">Welke update?</label>
        {bekend.length > 0 && <div className="ptc-kbs">{bekend.map((x) => <button key={x.kb} type="button" className={schoon(nr) === x.kb ? 'on' : ''} onClick={() => setNr(x.kb)}><b>KB{x.kb}</b><small>{x.tekst}</small></button>)}</div>}
        <input id="ptc-kb" type="text" value={nr} maxLength={12} placeholder="KB-nummer, bijvoorbeeld KB5135566" onChange={(e) => setNr(e.target.value)} style={{ maxWidth: 320 }} />
        {nr && !goed && <div className="hint" style={{ color: 'var(--rd)' }}>Een KB-nummer heeft zes tot acht cijfers.</div>}
        <label className="f" htmlFor="ptc-waarom">Waarom draai je hem terug?</label>
        <input id="ptc-waarom" type="text" value={waarom} maxLength={200} placeholder="Bijvoorbeeld: printen werkt niet meer sinds deze update" onChange={(e) => setWaarom(e.target.value)} />
        <label className="f">Wanneer herstarten? De update is pas na de herstart echt weg.</label>
        <Moment keuze={keuze} setKeuze={setKeuze} m={m} setM={setM} later="Later, dat regel ik zelf" />
        <Msg kind="warn">Zolang je de update tegenhoudt, mist {mee.length === 1 ? 'deze computer' : 'elke computer'} ook de beveiliging die erin zit. Geef hem weer vrij zodra het probleem is opgelost.{srv ? ' Bij een server: controleer eerst de back-up.' : ''}</Msg>
        {mee.some((x) => x.beheer === 'datto') && <div className="hint">Werkt Datto RMM deze {mee.length === 1 ? 'computer' : 'computers'} bij met een eigen patchbeleid? Keur de update daar dan ook af, anders kan Datto hem alsnog terugzetten.</div>}
        <div className="hint">Staat een computer uit, dan gebeurt het zodra hij weer online is. Niet elke update kan worden verwijderd; je ziet de uitslag per computer.</div></>}
      <div className="foot">
        <button type="button" className="btn" onClick={() => close(null)}>{mee.length ? 'Annuleren' : 'Sluiten'}</button>
        {mee.length > 0 && <button type="button" className="btn p" disabled={bezig || !goed || waarom.trim().length < 5 || (keuze === 'op' && !toekomst(m))} onClick={doe}><Undo2 size={15} />{bezig ? 'Starten...' : 'Terugdraaien'}</button>}
      </div>
    </>);
}

/** Update van één of meer computers halen. dev: rijen uit het overzicht; r: laatste meting van één computer (voor de lijst met updates). */
export async function terugdraaien({ dev, kb, d, r, klaar }) {
  const lijst = new Map();
  (r?.done || []).forEach((x) => x.kb && lijst.set(schoon(x.kb), `geïnstalleerd op ${dagNl(x.date)}`));
  if (!r) (d?.releases || []).slice(0, 2).forEach((x) => x.kb.forEach((k) => lijst.set(schoon(k), `update van ${dagNl(x.release)}`)));
  const bekend = [...lijst].slice(0, 6).map(([k, tekst]) => ({ kb: k, tekst }));
  const x = await openModal((close) => <Terug dev={dev} kb={kb} bekend={bekend} close={close} />, { wide: true });
  if (x) { meld(x, 'Terugdraaien'); klaar(); }
}

export async function vrijgeven(dev, kb, klaar) {
  if (!await ask(`KB${schoon(kb)} mag dan weer op ${dev.map((x) => x.name).join(', ')}. Windows installeert hem op het volgende patchmoment.`, 'Vrijgeven', false, 'Update vrijgeven?')) return;
  const r = await act('wu.terug', { ids: dev.map((x) => x.id), kb: schoon(kb), mode: 'vrijgeven' });
  if (r) { meld(r, 'Vrijgeven'); klaar(); }
}

// ---------- Intune: hele klant ----------
const RING = {
  pauze: ['Updates pauzeren', (k) => `Alle computers van ${k} die via Intune updates krijgen, slaan nieuwe maandupdates over. Microsoft hervat dit zelf na 35 dagen. Updates die er al op staan blijven staan.`, 'Pauzeren'],
  terug: ['Laatste maandupdate terugdraaien', (k) => `Alle computers van ${k} die via Intune updates krijgen, verwijderen de laatste maandupdate zodra ze zich melden.\n\nMoet een computer daarvoor herstarten, dan doet Windows dat meteen en kan de gebruiker het niet uitstellen. Waarschuw de klant dus eerst.\n\nNieuwe updates staan daarna stil, tot je hervat of tot er 35 dagen voorbij zijn.`, 'Terugdraaien'],
  hervat: ['Updates hervatten', (k) => `De computers van ${k} krijgen weer gewoon updates via Intune, ook de update die eerder is teruggedraaid.`, 'Hervatten'],
};
export async function ringDoe(r, wat, klaar) {
  const [titel, tekst, knop] = RING[wat];
  if (!await ask(tekst(r.name), knop, wat === 'terug', `${titel}?`)) return;
  if (await act('wu.ring', { key: r.key, what: wat })) { toast({ pauze: 'Updates gepauzeerd.', terug: 'Intune geeft de opdracht door zodra de computers zich melden.', hervat: 'Updates hervat.' }[wat], 'g'); klaar(); }
}
