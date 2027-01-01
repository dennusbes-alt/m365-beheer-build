// Een handtekening die al in gebruik is overnemen: uit een e-mail kopieren en plakken. De app leest hem terug naar een ontwerp (handtekeningLezen.js),
// laat de oude ernaast zien en zegt van elke regel waar hij gebleven is.
import { useMemo, useRef, useState } from 'react';
import { ClipboardPaste } from 'lucide-react';
import { Msg } from './overlays.jsx';
import { Btn, Card, Kies } from './ui.jsx';
import { leesHandtekening, net, ontleedPlak, origineel, rtfBeelden, watMist } from './handtekeningLezen.js';

/** Plakveld. klaar({html, gelezen, beelden: [{nr, src, alt, platform, plek, b, h}], bestand}) */
export function Plakken({ users, f, letters, klaar }) {
  const [fout, setFout] = useState('');
  const [bezig, setBezig] = useState(false);
  const plak = async (e) => {
    e.preventDefault(); if (bezig) return;
    const k = e.clipboardData; const kaal = k.getData('text/plain'); const rtf = k.getData('text/rtf');
    const veilig = (r) => r.replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const html = k.getData('text/html') || (net(kaal) ? kaal.split(/\r?\n/).map((r) => `<p>${veilig(r)}</p>`).join('') : '');   // alleen tekst: de regels herkennen kan ook zonder opmaak
    const bestand = [...k.files].find((x) => x.type.startsWith('image/')) || null;
    if (!html) { setFout(bestand ? 'Dit is een plaatje. Selecteer de handtekening in de e-mail als tekst en kopieer hem dan.' : 'Er staat niets op het klembord. Kopieer eerst de handtekening uit een e-mail.'); return; }
    const x = ontleedPlak(html);
    const gelezen = leesHandtekening(x, users, f, letters);
    if (!gelezen) { setFout('Hier herkent de app geen handtekening in. Kopieer de hele handtekening, van de groet tot en met de laatste regel.'); return; }
    const uitRtf = x.beelden.some((b) => /^file:/i.test(b.src)) ? rtfBeelden(rtf) : []; let n = 0;   // Outlook voor Windows
    x.beelden.forEach((b) => { if (/^file:/i.test(b.src)) { b.src = uitRtf[n] || ''; n += 1; } });
    setFout(''); setBezig(true);
    try { await klaar({ html, gelezen, beelden: x.beelden, bestand }); } finally { setBezig(false); }
  };
  return (
    <>
      <div className="ht-plak" contentEditable suppressContentEditableWarning role="textbox" tabIndex={0} aria-label="Plak hier de handtekening" aria-busy={bezig} onPaste={plak} onDrop={(e) => e.preventDefault()}
        onBeforeInput={(e) => e.preventDefault()} onKeyDown={(e) => { if (!e.ctrlKey && !e.metaKey && e.key !== 'Tab') e.preventDefault(); }}>
        <ClipboardPaste size={18} /> {bezig ? 'Handtekening overnemen...' : 'Klik hier en druk op Ctrl+V'}
      </div>
      {fout && <Msg kind="warn">{fout}</Msg>}
    </>);
}

/** De klant heeft al een handtekening in INKY en de app kent het ontwerp nog niet. */
export function AlInInky({ naam, users, f, letters, klaar, nieuw, naarGegevens, informeren, terug }) {
  return (
    <>
      <p style={{ marginTop: 0 }}>De handtekening van {naam} staat al in INKY. Je hoeft hier niets te maken. Telefoonnummers en functies van medewerkers houd je bij op het tweede tabblad; INKY haalt ze uit Microsoft 365.</p>
      <div className="btns" style={{ marginBottom: 14 }}><Btn s v="p" onClick={naarGegevens}>Naar de medewerkers</Btn>{informeren && <Btn s onClick={informeren}>Medewerkers informeren</Btn>}<Btn s onClick={nieuw}>Toch een nieuw ontwerp maken</Btn><Btn s onClick={terug}>Staat toch niet in INKY</Btn></div>
      <b>Wil je hem ook hier kunnen bewerken?</b>
      <p className="hint" style={{ margin: '4px 0 8px' }}>Open een e-mail van iemand van deze klant, selecteer de hele handtekening (met het logo), kopieer hem en plak hem hier. De app neemt de gegevens, indeling, kleuren en het logo over.</p>
      <Plakken users={users} f={f} letters={letters} klaar={klaar} />
    </>);
}

/** Een handtekening van een medewerker als begin van het ontwerp, op het tabblad Ontwerp. */
export function Overnemen({ users, f, letters, klaar }) {
  return (
    <Card title="Bestaande handtekening overnemen" icon={ClipboardPaste}>
      <ol className="ht-hoe">
        <li>Open een e-mail van iemand van deze klant.</li>
        <li>Selecteer de hele handtekening, tot en met de laatste regel en met de plaatjes erbij. Druk op Ctrl+C.</li>
        <li>Klik in het vak hieronder en druk op Ctrl+V.</li>
      </ol>
      <Plakken users={users} f={f} letters={letters} klaar={klaar} />
      <p className="hint">De app neemt alles over: namen, nummers, adressen, links, social media, het logo en de kleine lettertjes. Daarna zie je de oude naast een paar mooiere. Er verandert niets bij de klant.</p>
    </Card>);
}

/** De oude handtekening zoals hij echt was. Het kader voert niets uit en laadt niets. */
export function Oud({ oud }) {
  const vak = useRef(null); const [hoog, setHoog] = useState(160);
  const doc = useMemo(() => origineel(oud.html, oud.beelden), [oud.html, oud.beelden]);
  const meet = () => { const d = vak.current?.contentDocument; if (d?.body) setHoog(Math.min(900, d.documentElement.scrollHeight + 4)); };
  return <iframe ref={vak} className="ht-oud" title="De oude handtekening" sandbox="allow-same-origin" srcDoc={doc} onLoad={meet} style={{ minHeight: hoog }} />;
}

const SOORT = { app: 'WhatsApp', fax: 'Fax', mobiel: 'Mobiel', vast: 'Telefoon' };
/** Waar is alles uit de oude handtekening gebleven? Nummers zijn te verplaatsen; wat niet past, staat er met de reden bij. */
export function Meegenomen({ oud, f, persoon, zetNummer, zetIcoon, platforms, setF }) {
  const { gelezen: L, nummers } = oud; const mist = watMist(L, f, persoon); const leeg = f.socials.filter((s) => !s.url);
  const { iconen = [], partners = 0, overig = [] } = oud; const plaatje = (nr) => <img src={oud.beelden[nr]} alt="" style={{ maxHeight: 28, maxWidth: 120, verticalAlign: 'middle' }} />;
  const onzeker = L.links.filter((x) => !x.heel && (f.ctaUrl === x.url || f.voettekst.includes(`[${x.t}](${x.url})`)));
  const zetLink = (x, w) => setF({ ...(f.ctaUrl === x.url ? { ctaUrl: w } : {}), voettekst: f.voettekst.replace(`[${x.t}](${x.url})`, `[${x.t}](${w})`), ...(f.banner?.url === x.url ? { banner: { ...f.banner, url: w } } : {}) });
  return (
    <div className="ht-meegenomen">
      {nummers.length > 0 && <><b>Van wie zijn deze nummers?</b>
        <p className="hint" style={{ margin: '2px 0 6px' }}>Een nummer van het bedrijf staat bij iedereen hetzelfde. Een eigen nummer haalt INKY per medewerker uit Microsoft 365.</p>
        <table className="adm"><tbody>{nummers.map((x, i) => <tr key={x.c + x.soort}><td>{x.label && x.label.length > 2 ? x.label : SOORT[x.soort]}</td><td><b>{x.t}</b></td>
          <td>{x.soort === 'app' || x.soort === 'fax' ? 'van het bedrijf' : <div className="btns"><Kies on={x.van === 'bedrijf'} onClick={() => zetNummer(i, 'bedrijf')}>Van het bedrijf</Kies><Kies on={x.van === 'persoon'} onClick={() => zetNummer(i, 'persoon')}>Eigen nummer</Kies></div>}</td></tr>)}</tbody></table></>}
      {iconen.length > 0 && <><p style={{ margin: '12px 0 4px' }}><b>Kloppen deze icoontjes?</b> In de oude handtekening stond er geen naam of link bij; de app kijkt naar de kleur.</p>
        {iconen.map((x, i) => <div key={x.nr} className="ht-social"><span>{plaatje(x.nr)}</span><select value={x.p} aria-label="Welk platform is dit?" onChange={(e) => zetIcoon(i, e.target.value)}><option value="">Kies het platform...</option>{platforms.map((p) => <option key={p}>{p}</option>)}</select></div>)}</>}
      {onzeker.length > 0 && <><p style={{ margin: '12px 0 4px' }}><b>Van deze links is alleen de website bekend.</b> De e-mailbeveiliging heeft de rest van het adres verborgen. Plak hier de juiste pagina.</p>
        {onzeker.map((x) => <div key={x.t + x.url} className="ht-social"><span>{x.t}</span><input type="text" placeholder={x.url} aria-label={`Adres van ${x.t}`} onBlur={(e) => { const w = e.target.value.trim(); if (/^https?:\/\/[^\s()]+$/i.test(w)) zetLink(x, w); }} /></div>)}</>}
      {partners > 1 && <p className="hint">De {partners} losse logo&apos;s onderaan staan samen in een afbeelding, omdat INKY daar maar een plaatje met een link toelaat. De aparte links per logo vervallen dus.</p>}
      {overig.length > 0 && <Msg kind="warn">Niet meegenomen, want INKY heeft maar plek voor een logo en een plaatje onderaan: {overig.map((nr) => <span key={nr} style={{ marginRight: 8 }}>{plaatje(nr)}</span>)}</Msg>}
      {L.dagen && <p className="hint">De werkdagen zijn per medewerker anders. Ze staan nu als eigen veld in het ontwerp; vraag ze uit met &apos;Lijst voor de klant&apos; bij Gegevens van medewerkers. Wil je ze niet, haal het veld Werkdagen dan uit het ontwerp.</p>}
      {leeg.length > 0 && <><p style={{ margin: '12px 0 4px' }}><b>Van deze social media ontbreekt de link.</b> Zonder link komt het icoontje niet in de handtekening.</p>
        {leeg.map((s) => <div key={s.p} className="ht-social"><span>{s.p}</span><input type="text" placeholder={`Adres van de ${s.p}-pagina`} aria-label={`Adres ${s.p}`} onBlur={(e) => { const w = e.target.value.trim(); if (w) setF({ socials: f.socials.map((y) => (y.p === s.p ? { ...y, url: w } : y)) }); }} /></div>)}</>}
      {mist.length > 0 && <Msg kind="warn">Nog niet in het ontwerp: {mist.join(' / ')}. <button type="button" className="ht-maak" onClick={() => setF({ voettekst: [f.voettekst, ...mist].filter(Boolean).join('\n') })}>Onderaan toevoegen</button></Msg>}
      {(L.niet.length > 0 || L.groet.length > 0) && <p className="hint">Bewust niet overgenomen: {[...L.niet.map((x) => `"${x.t}" (${x.reden})`), ...(L.groet.length ? ['de groet (die typt iedereen zelf in de e-mail)'] : [])].join(', ')}.</p>}
      {persoon.name.includes('|') && <p className="hint">In Microsoft 365 heet deze medewerker &quot;{persoon.name}&quot;. INKY neemt die naam precies zo over. Wil je de bedrijfsnaam niet achter de naam, pas dan de weergavenaam in Microsoft 365 aan.</p>}
    </div>);
}
