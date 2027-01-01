// Patchbeheer: één computer of server. Wat ontbreekt, wat staat erop, wat mislukte, wie regelt het, per maand wanneer hij bij was, en wat wij deden.
import { useEffect, useState } from 'react';
import { ArrowLeft, CalendarClock, CheckCircle2, RefreshCw, RotateCcw, Ticket, Undo2, XCircle, Zap } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Loading, MeerMenu } from './ui.jsx';
import { StatusPill } from './Rijk.jsx';
import { BEHEER, dagNl, gezien, kortV, STAND } from './PatchDelen.jsx';
import { controleer, herstartIntrekken, serverDoe, terugdraaien, vrijgeven } from './PatchActies.jsx';
import { patchNu } from './RmmMeldingen.jsx';
import { nieuwTicketSnel } from './SnelTicket.jsx';

const SOORT = { security: ['Beveiliging', 'r'], other: ['Overig', 'gb'], upgrade: ['Nieuwe Windows-versie', 'b'], driver: ['Stuurprogramma', 'mu'] };
const WAT = { controle: 'Gecontroleerd', installeren: 'Updates geïnstalleerd', herstart: 'Herstart gepland', annuleer: 'Herstart ingetrokken', terugdraaien: 'Update teruggedraaid', vrijgeven: 'Update vrijgegeven' };
const BEZIG = { controle: 'De app kijkt nu wat er ontbreekt', installeren: 'De updates worden nu geïnstalleerd', herstart: 'De herstart wordt ingepland', annuleer: 'De geplande herstart wordt ingetrokken', terugdraaien: 'De update wordt teruggedraaid', vrijgeven: 'De update wordt vrijgegeven' };
const CODE = { '0x80070070': 'te weinig schijfruimte', '0x80070643': 'installatie afgebroken', '0x80073712': 'beschadigde Windows-onderdelen', '0x800f081f': 'bronbestanden ontbreken', '0x800f0831': 'een eerdere update ontbreekt', '0x800f0922': 'te weinig ruimte of geen verbinding', '0x80070005': 'geen toegang', '0x80240034': 'downloaden mislukt', '0x80072ee2': 'geen verbinding met Microsoft', '0x8024402c': 'geen verbinding met Microsoft', '0x80240022': 'installeren mislukt', '0x800705b4': 'duurde te lang', '0x80070020': 'bestand in gebruik' };
const moment = (s) => (s ? `${dagNl(s.slice(0, 10))}${s.length > 10 ? ` om ${s.slice(11, 16)}` : ''}` : '-');
const Regel = ({ l, children }) => (children || children === 0 ? <div className="ptc-feit"><span>{l}</span><b>{children}</b></div> : null);

function Kaart({ titel, n, children, leeg }) {
  return <section className="ptc-kaart"><h3>{titel}{n > 0 && <em>{n}</em>}</h3>{n === 0 ? <div className="ptc-leeg klein">{leeg}</div> : children}</section>;
}

export default function PatchDetail({ x, d, st, terug, terugNaar, forceer, klaar, openKlant }) {
  const [p, setP] = useState(null);
  const [b, setB] = useState(null);
  const [fout, setFout] = useState('');
  const [alles, setAlles] = useState(false);
  const laad = () => api('wu.pc', { id: x.id }, { quiet: true }).then((r) => { setP(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { setP(null); setB(null); laad(); api('wu.patch', { id: x.id }, { quiet: true }).then(setB).catch(() => setB({ datto: false })); }, [x.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const loopt = !!p?.loop;
  useEffect(() => { if (!loopt) return undefined; const t = setInterval(laad, 5000); return () => clearInterval(t); }, [loopt]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (p) laad(); }, [x.status, x.reason]); // eslint-disable-line react-hooks/exhaustive-deps
  const na = () => { laad(); klaar(); };
  const r = p?.r;
  const mis = r?.missing || [];
  const sec = mis.filter((u) => u.kind === 'security');
  const mist = d.componentPatchMissing ? 'Zet eerst Justdata Patchbeheer klaar in Datto RMM.' : '';
  const kan = !!x.uid && x.owner !== 'personal' && !mist;
  const beleid = (b?.policies || []).filter((y) => y.on && !y.audit && y.uid);
  const bijwerken = x.server ? { onClick: () => serverDoe('installeren', [x], na), uit: !kan || loopt }
    : x.via && !['ok', 'held'].includes(x.status) ? { onClick: () => forceer([x.id]), uit: st?.force?.bezig } : x.uid && beleid.length ? { onClick: () => patchNu(x.uid, x.name, beleid[0].uid), uit: false } : null;
  const ticket = () => nieuwTicketSnel({ klant: x.org, titel: `Updates op ${x.name}: ${STAND[x.status][0].toLowerCase()}`, soort: 'incident',
    tekst: [`${x.server ? 'Server' : 'Computer'}: ${x.name}${x.user ? ` (${x.user})` : ''}`, `Windows: ${x.release} ${x.build}`, `Stand: ${x.reason}`, ...(sec.length ? ['', 'Ontbrekende beveiligingsupdates:', ...sec.map((u) => `- ${u.title}`)] : []), ...((r?.failed || []).length ? ['', 'Mislukt:', ...r.failed.map((u) => `- ${u.title} (${u.code})`)] : [])].join('\n') });
  const tijdlijn = [...(p?.acts || []).map((a) => ({ at: a.at, by: a.by, t: `${WAT[a.mode] || a.mode}${a.kb ? ` (KB${a.kb})` : ''}`, s: a.text, ok: a.ok })),
    ...(p?.rounds || []).map((a) => ({ at: a.at, by: a.by, t: a.kind === 'w11' ? `Upgrade naar ${kortV(a.version)} gepland` : a.kind === 'w11check' ? 'Controle op Windows 11' : 'Update geforceerd', s: a.error, ok: !a.error }))];
  const gedaan = r?.done || [];
  return (
    <div className="ptc-detail">
      <button type="button" className="linkknop ptc-terug" onClick={terug}><ArrowLeft size={15} /> {terugNaar}</button>
      <div className="ptc-kop">
        <div><h2>{x.name} <StatusPill k={STAND[x.status][1]}>{STAND[x.status][0]}</StatusPill></h2>
          <div className="ptc-mu"><button type="button" className="linkknop" onClick={() => openKlant(x.orgKey)}>{x.org}</button>{x.user && !x.server && ` · ${x.user}`} · {x.release || 'Windows'} {x.build}{x.m?.dc && ' · domeincontroller'} · {x.online ? 'online' : `laatst gezien: ${gezien(x)}`}</div>
          <p>{x.reason}</p></div>
        <div className="ptc-kop-k">
          <Btn icon={RefreshCw} disabled={!kan || !x.online || loopt} title={!x.uid ? 'Deze computer staat niet in Datto RMM; de stand komt uit Intune.' : mist || (!x.online ? 'De computer staat uit.' : 'Kijken wat er ontbreekt; er verandert niets')} onClick={() => controleer([x.id], na)}>Nu controleren</Btn>
          {d.may && bijwerken && <Btn v="p" icon={Zap} disabled={bijwerken.uit} title={mist} onClick={bijwerken.onClick}>Nu bijwerken</Btn>}
          <MeerMenu s={false} items={[d.may && { icon: CalendarClock, label: 'Herstart plannen', disabled: !kan || loopt, onClick: () => serverDoe('herstart', [x], na) }, d.may && { icon: RotateCcw, label: 'Geplande herstart intrekken', disabled: !kan || loopt, onClick: () => herstartIntrekken([x], na) },
            d.may && { icon: Undo2, label: 'Update terugdraaien', onClick: () => terugdraaien({ dev: [x], d, r, klaar: na }) }, { icon: Ticket, label: 'Ticket maken', onClick: ticket }].filter(Boolean)} />
        </div>
      </div>
      {loopt && <Msg kind="info"><span><span className="spin" /> {BEZIG[p.loop.mode] || 'Bezig'} ({p.loop.by || 'automatisch'}, {moment(p.loop.at)}). Je kunt gewoon verder werken.</span></Msg>}
      {p?.queue && <Msg kind="info">Staat klaar tot de computer online is: {(WAT[p.queue.mode] || '').toLowerCase()} KB{p.queue.kb} ({p.queue.by || 'onbekend'}, {moment(p.queue.at)}).</Msg>}
      {p?.miss && !loopt && <Msg kind="warn">De laatste controle lukte niet: {typeof p.miss === 'string' ? p.miss : p.miss.text}</Msg>}
      {(fout || p?.error) && <Msg kind="err">{fout || p.error}</Msg>}
      {!p && !fout ? <Loading text="Gegevens van deze computer ophalen..." /> : p && (
        <div className="ptc-kolommen">
          <div>
            {!r ? <Kaart titel="Updates" n={0} leeg={x.uid ? (x.server ? 'Nog niet gecontroleerd. Kies Nu controleren, of wacht tot de app het vanzelf doet.' : 'Nog niet tot op de update nagekeken. Kies Nu controleren om te zien wat er ontbreekt.') : 'Deze computer staat alleen in Intune. Daar is te zien welke Windows-versie erop staat, maar niet elke losse update.'} /> : <>
              <Kaart titel="Ontbreekt" n={mis.length} leeg="Er ontbreekt niets.">
                <table className="ptc-tab"><thead><tr><th>Update</th><th>Soort</th><th>Uitgebracht</th></tr></thead><tbody>{mis.map((u, i) => <tr key={i}><td>{u.title}{u.dl && <small>al gedownload</small>}</td><td><StatusPill k={(SOORT[u.kind] || SOORT.other)[1]}>{(SOORT[u.kind] || SOORT.other)[0]}</StatusPill></td><td>{dagNl(u.date)}</td></tr>)}</tbody></table></Kaart>
              {r.failed.length > 0 && <Kaart titel="Mislukt" n={r.failed.length}><table className="ptc-tab"><thead><tr><th>Update</th><th>Waarom</th><th>Datum</th></tr></thead><tbody>{r.failed.map((u, i) => <tr key={i}><td>{u.title}</td><td>{CODE[String(u.code).toLowerCase()] ? <>{CODE[String(u.code).toLowerCase()]}<small>{u.code}</small></> : <code>{u.code}</code>}</td><td>{dagNl(u.date)}</td></tr>)}</tbody></table></Kaart>}
              <Kaart titel="Geïnstalleerd" n={gedaan.length} leeg="Windows meldt geen geïnstalleerde updates.">
                <table className="ptc-tab"><thead><tr><th>Update</th><th>Datum</th><th /></tr></thead><tbody>{gedaan.slice(0, alles ? 99 : 6).map((u, i) => <tr key={i}><td>{u.title}</td><td>{dagNl(u.date)}</td><td className="r">{d.may && kan && u.kb && !p.held.some((h) => h.kb === u.kb) && <button type="button" className="linkknop" onClick={() => terugdraaien({ dev: [x], kb: u.kb, d, r, klaar: na })}>Terugdraaien</button>}</td></tr>)}</tbody></table>
                {gedaan.length > 6 && <button type="button" className="linkknop ptc-meer" onClick={() => setAlles(!alles)}>{alles ? 'Minder tonen' : `Alle ${gedaan.length} tonen`}</button>}</Kaart></>}
            <Kaart titel="Wat er is gedaan" n={tijdlijn.length} leeg="Nog geen opdrachten vanuit de app.">
              <div className="ptc-log">{tijdlijn.map((a, i) => <div key={i}>{a.ok ? <CheckCircle2 size={16} color="#1b8a55" /> : <XCircle size={16} color="#c0392b" />}<div><b>{a.t}</b>{a.s && <span>{a.s}</span>}<small>{moment(a.at)}{a.by && ` door ${a.by}`}</small></div></div>)}</div></Kaart>
          </div>
          <div>
            {p.held.length > 0 && <Kaart titel="Tegengehouden" n={p.held.length}>{p.held.map((h) => <div key={h.kb} className="ptc-held"><div><b>KB{h.kb}</b><small>{h.why || 'Op de computer zelf verborgen.'}{h.at && ` (${h.by || 'onbekend'}, ${moment(h.at)})`}</small></div>{d.may && kan && <Btn s disabled={loopt} onClick={() => vrijgeven([x], h.kb, na)}>Vrijgeven</Btn>}</div>)}</Kaart>}
            <Kaart titel="Wie regelt de updates">
              <div className="ptc-held"><div><StatusPill k={x.wacht ? 'b' : BEHEER[b?.beheer || x.beheer][1]}>{x.wacht ? 'Staat klaar tot hij online is' : BEHEER[b?.beheer || x.beheer][0]}</StatusPill><small>{b?.beheerWhy || x.beheerWhy}</small></div></div>
              <Regel l="Patchmoment">{x.when}</Regel>
              {(b?.policies || []).map((y, i) => <Regel key={i} l={`Datto-beleid ${y.name}`}>{!y.on ? 'uitgeschakeld' : y.audit ? 'controleert alleen' : y.past ? 'voorbij' : y.when || 'actief'}</Regel>)}
              {b?.pending?.length > 0 && <Regel l="Staan klaar in Datto">{b.pending.length}</Regel>}
              {b?.denied?.length > 0 && <Regel l="Niet goedgekeurd in Datto">{b.denied.length}</Regel>}</Kaart>
            {r && <Kaart titel="Gegevens">
              <Regel l="Laatst gecontroleerd">{moment(p.at)}</Regel><Regel l="Laatste herstart">{moment(r.boot)}</Regel><Regel l="Wacht op herstart">{r.reboot ? 'ja' : 'nee'}</Regel><Regel l="Vrij op de systeemschijf">{r.free != null && `${Math.round(r.free)} GB`}</Regel>
              <Regel l="Windows zocht zelf voor het laatst">{r.scan && moment(r.scan)}</Regel><Regel l="Updateserver (WSUS)">{r.wsus}</Regel><Regel l="Ondersteuning tot">{x.eos && dagNl(x.eos)}</Regel>
              {r.off && <div className="hint" style={{ color: 'var(--rd)' }}>Automatische updates staan op deze computer uit.</div>}{r.fout && <div className="hint" style={{ color: 'var(--rd)' }}>{r.fout}</div>}</Kaart>}
            <Kaart titel="Per maand" n={p.history.length} leeg="Hier komt per maandupdate te staan wanneer deze computer hem had.">
              {p.history.map((h) => <Regel key={h.release} l={`Update van ${dagNl(h.release)}`}>{h.before ? `uiterlijk ${dagNl(h.date)}` : `${dagNl(h.date)} (na ${Math.max(0, Math.round((new Date(h.date) - new Date(h.release)) / 864e5))} dagen)`}</Regel>)}</Kaart>
          </div>
        </div>)}
    </div>);
}
