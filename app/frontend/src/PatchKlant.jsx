// Patchbeheer: de eigen pagina van één klant: werkplekken, servers, instellingen (Intune of Datto RMM) en het verloop.
import { useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, KeyRound, LineChart, MonitorUp, Pause, Play, Server, Settings2, Undo2, Wrench, XCircle } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Loading, SubNav } from './ui.jsx';
import { StatusPill } from './Rijk.jsx';
import { dagNl } from './PatchDelen.jsx';
import PatchLijst, { LEEG } from './PatchLijst.jsx';
import { Lijn, pct, Verdeling } from './PatchGrafiek.jsx';
import { ringDoe } from './PatchActies.jsx';
import { klantActie, METHODE, NIVEAU, pc, serverMoment, taak, taakActie, WAT, werktijd } from './PatchInstellen.jsx';

const DOOR = [['intune', 'Intune'], ['datto', 'Datto RMM, eigen beleid'], ['lokaal', 'Datto RMM, ingesteld door de app'], ['wacht', 'Staat klaar tot hij online is'], ['geen', 'Niemand'], ['onbekend', 'Niet te bepalen'], ['prive', 'Privéapparaat']];
const ACT = { installeren: 'Updates geïnstalleerd', herstart: 'Herstart gepland', annuleer: 'Herstart ingetrokken', terugdraaien: 'Update teruggedraaid', vrijgeven: 'Update vrijgegeven' };
const standen = (rij) => rij.reduce((o, x) => ({ ...o, [x.status]: (o[x.status] || 0) + 1 }), {});

export function Taken({ r, may, doe }) {
  return r.tasks.map((t) => { const a = taakActie(t); return (
    <div key={t.kind} className={`wub-taak ${t.kind}`}>
      <div><b>{WAT[t.kind][0]}</b><div>{t.text}</div>{t.errors.length > 0 && <div className="wu-lijst">{t.errors.map((x) => <div key={x}>{x}</div>)}</div>}{t.names.length > 0 && <details><summary>Welke computers?</summary>{t.names.join(', ')}</details>}</div>
      {a === 'instellen' && may && <Btn s v="p" icon={Settings2} onClick={() => doe(a)}>Instellen</Btn>}{a === 'gdap' && may && <Btn s icon={KeyRound} onClick={() => doe(a)}>Nieuwe GDAP-relatie</Btn>}{a === 'lezen' && <Btn s icon={Wrench} onClick={() => doe(a)}>Toegang herstellen</Btn>}
    </div>); });
}

function Verloop({ r }) {
  const [v, setV] = useState(null);
  const [fout, setFout] = useState('');
  useEffect(() => { let aan = true; api('wu.klant', { key: r.key }, { quiet: true }).then((x) => aan && setV(x)).catch((e) => aan && setFout(e.message)); return () => { aan = false; }; }, [r.key]);
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!v) return <Loading text="Verloop ophalen..." />;
  return (
    <div className="ptc-kolommen">
      <div>
        <section className="ptc-kaart"><h3>Bijgewerkt per dag</h3><Lijn dagen={v.days} /></section>
        <section className="ptc-kaart"><h3>Opdrachten vanuit de app</h3>{!v.acts.length ? <div className="ptc-leeg klein">Nog geen opdrachten.</div> : <div className="ptc-log">{v.acts.map((a, i) => <div key={i}>{a.ok ? <CheckCircle2 size={16} color="#1b8a55" /> : <XCircle size={16} color="#c0392b" />}<div><b>{a.name}: {ACT[a.mode] || a.mode}{a.kb ? ` (KB${a.kb})` : ''}</b><span>{a.text}</span><small>{dagNl(a.at.slice(0, 10))} om {a.at.slice(11, 16)}{a.by && ` door ${a.by}`}</small></div></div>)}</div>}</section>
      </div>
      <div><section className="ptc-kaart"><h3>Per maandupdate</h3>{!v.months.length ? <div className="ptc-leeg klein">Hier komt per maandupdate hoeveel computers hem hebben en hoe lang dat duurde.</div>
        : <table className="ptc-tab"><thead><tr><th>Update van</th><th>Staat op</th><th className="r">Gemiddeld na</th></tr></thead><tbody>{v.months.map((m) => <tr key={m.release}><td>{dagNl(m.release)}</td><td>{m.n} van {m.total}</td><td className="r">{m.days == null ? '-' : `${m.days} dagen`}</td></tr>)}</tbody></table>}</section></div>
      {v.error && <Msg kind="warn">{v.error}</Msg>}
    </div>);
}

function Instellingen({ r, may, doe, ring, rijen }) {
  const s = r.set;
  const inRing = rijen.filter((x) => x.beheer === 'intune').length;
  return (
    <div className="ptc-kolommen">
      <div>
        <section className="ptc-kaart"><h3>Patchbeheer</h3>
          {r.nvt ? <Msg kind="info">Wij beheren hier geen updates: {r.nvt.reason} ({r.nvt.by || 'onbekend'}, {r.nvt.at}).</Msg> : !s ? <div className="ptc-leeg klein">Nog niet ingesteld vanuit de app.{may ? ' Kies of de werkplekken via Intune of via Datto RMM lopen.' : ''}</div> : <>
            <div className="ptc-feit"><span>Werkplekken via</span><b>{METHODE[s.method] || 'Intune, en anders Datto RMM'}</b></div>
            <div className="ptc-feit"><span>Hoe snel</span><b>{(NIVEAU[s.level]?.[0] || s.level).replace(' (aanbevolen)', '')}</b></div>
            <div className="ptc-feit"><span>Werktijd zonder herstart</span><b>{werktijd(s)}</b></div>
            <div className="ptc-feit"><span>Stuurprogramma's</span><b>{s.drivers === false ? 'nee' : 'ja'}</b></div>
            <div className="ptc-feit"><span>Servers (via Datto RMM)</span><b>{serverMoment(s.server)}</b></div>
            <div className="ptc-feit"><span>Ingesteld</span><b>{s.at} door {s.by || 'onbekend'}</b></div></>}
          {may && <div className="ptc-knoppen">{r.nvt ? <Btn onClick={() => doe('welvt')}>Toch beheren</Btn> : <><Btn v={s ? '' : 'p'} icon={Settings2} onClick={() => doe('instellen')}>{s ? 'Aanpassen' : 'Instellen'}</Btn>{s && <Btn icon={Undo2} onClick={() => doe('uit')}>Stoppen</Btn>}{!s && r.state !== 'ok' && <Btn onClick={() => doe('nvt')}>Niet van toepassing</Btn>}</>}</div>}
        </section>
        {r.ring && <section className="ptc-kaart"><h3>Alle Intune-werkplekken tegelijk {r.ring !== 'aan' && <StatusPill k="o">{r.ring === 'pauze' ? 'Gepauzeerd' : 'Update teruggedraaid'}</StatusPill>}</h3>
          <div>Geeft een maandupdate problemen, dan zet je hem hier voor {inRing === 1 ? 'de computer' : `alle ${inRing} computers`} via Intune stil of draai je hem terug. Voor één computer of server doe je dat bij die computer zelf.</div>
          {may && <div className="ptc-knoppen">{r.ring === 'aan' ? <><Btn icon={Pause} onClick={() => ring('pauze')}>Updates pauzeren</Btn><Btn icon={Undo2} onClick={() => ring('terug')}>Laatste maandupdate terugdraaien</Btn></> : <><Btn v="p" icon={Play} onClick={() => ring('hervat')}>Updates hervatten</Btn>{r.ring === 'pauze' && <Btn icon={Undo2} onClick={() => ring('terug')}>Laatste maandupdate terugdraaien</Btn>}</>}</div>}</section>}
      </div>
      <div>
        <section className="ptc-kaart"><h3>Wie regelt nu de updates</h3>{DOOR.filter(([k]) => r.by[k]).map(([k, l]) => <div key={k} className="ptc-feit"><span>{l}</span><b>{r.by[k]}</b></div>)}{!r.total && <div className="ptc-leeg klein">Geen computers bekend.</div>}
          {r.noIntune && <div className="hint">{r.noIntune}</div>}
          {r.audit > 0 && <div className="hint">Bij {pc(r.audit)} staat het eigen beleid in Datto op alleen controleren. {r.noIntune ? '' : 'Dat is goed: de updates lopen daar via Intune of de instellingen van Justdata.'}</div>}</section>
        {r.policies.length > 0 && <section className="ptc-kaart"><h3>Datto-beleid dat niets installeert</h3>{r.policies.map((p) => <div key={p.name + p.why} className="ptc-feit"><span>{p.name} ({p.why})</span><b>{pc(p.n)}</b></div>)}</section>}
      </div>
    </div>);
}

export default function PatchKlant({ r, rijen, d, st, terug, tab, setTab, openPc, forceer, herlaad, volg }) {
  const [f, setF] = useState(LEEG);
  const zet = (x) => setF((o) => ({ ...o, ...x }));
  const pcs = rijen.filter((x) => !x.server);
  const srv = rijen.filter((x) => x.server);
  const t = tab || (pcs.length || !srv.length ? 'pc' : 'server');
  const wissel = (k) => { setTab(k); setF(LEEG); };
  const doe = (a) => klantActie(r, a, { herlaad, volg });
  const kies = (k) => (status) => { setTab(k); setF({ ...LEEG, status }); };
  const rust = { d, st, f, zet, open: openPc, forceer, klaar: volg, metKlant: false, alle: rijen };
  return (
    <div className="ptc-detail">
      <button type="button" className="linkknop ptc-terug" onClick={terug}><ArrowLeft size={15} /> Alle klanten</button>
      <div className="ptc-kop">
        <div><h2>{r.name} <StatusPill k={WAT[r.state][1]}>{WAT[r.state][0]}</StatusPill></h2><div className="ptc-mu">{r.set ? `Werkplekken via ${METHODE[r.method] || 'Intune, en anders Datto RMM'}${r.servers ? `, servers via Datto RMM (${serverMoment(r.set.server)})` : ''}` : r.nvt ? r.nvt.reason : 'Nog niet ingesteld vanuit de app'}</div></div>
        {d.may && !r.nvt && <div className="ptc-kop-k"><Btn v={r.set ? '' : 'p'} icon={Settings2} disabled={st?.force?.bezig} onClick={() => doe('instellen')}>{r.set ? 'Instellingen aanpassen' : 'Patchbeheer instellen'}</Btn></div>}
      </div>
      <div className="ptc-duo">
        <section className="ptc-kaart"><h3>Werkplekken {pcs.length > 0 && <b className="ptc-groot">{pct(pcs.filter((x) => x.status === 'ok').length, pcs.length)}%</b>}</h3><Verdeling tel={standen(pcs)} onKies={kies('pc')} /></section>
        <section className="ptc-kaart"><h3>Servers {srv.length > 0 && <b className="ptc-groot">{pct(srv.filter((x) => x.status === 'ok').length, srv.length)}%</b>}</h3><Verdeling tel={standen(srv)} onKies={kies('server')} /></section>
      </div>
      {r.tasks.length > 0 && <Taken r={r} may={d.may} doe={doe} />}
      {r.silent?.length > 0 && <details className="wu-over ptc-stil"><summary>{pc(r.silent.length)} {r.silent.length === 1 ? 'is' : 'zijn'} al meer dan twee weken niet online geweest. Niet meer in gebruik? Haal ze dan uit Datto RMM.</summary>{r.silent.join(', ')}</details>}
      <SubNav value={t} onChange={wissel} items={[['pc', 'Werkplekken', MonitorUp, pcs.length], ['server', 'Servers', Server, srv.length], ['instellingen', 'Instellingen', Settings2], ['verloop', 'Verloop', LineChart]]} />
      {['pc', 'server'].includes(t) && <PatchLijst key={t} soort={t} {...rust} />}
      {t === 'instellingen' && <Instellingen r={r} may={d.may} doe={doe} rijen={rijen} ring={(w) => ringDoe(r, w, herlaad)} />}
      {t === 'verloop' && <Verloop r={r} />}
    </div>);
}
export const heeftTaak = (r, w) => (['ok', 'nvt'].includes(w) ? r.state === w : !!taak(r, w));
