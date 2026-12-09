// Dashboard voor het scherm (tv) in de zaak (v2.129.0, backend h_scherm 'tv.data'). Alleen kijken: geen knoppen, geen klantnamen of onderwerpen,
// geen alarmkleuren. Eigen opmaak (Scherm.css, voorvoegsel jdtv-) die meeschaalt met het scherm. Wordt apart geladen.
import { useEffect, useRef, useState } from 'react';
import { api, START_FOUT } from './api.js';
import logo from './assets/logo-wit.png';
import './Scherm.css';

const nl = (n) => (n == null ? '-' : Number(n).toLocaleString('nl-NL'));
const duur = (m) => (m == null ? '' : m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} u ${String(m % 60).padStart(2, '0')}` : `${Math.floor(m / 1440)} d`);
// Voornaam is genoeg; heten er twee hetzelfde (of is het een functie), dan de hele naam
const korte = (namen) => {
  const eerste = (n) => n.split(/\s+/)[0];
  const tel = {};
  namen.forEach((n) => { tel[eerste(n)] = (tel[eerste(n)] || 0) + 1; });
  return (n) => (tel[eerste(n)] > 1 ? n : eerste(n));
};

function Klok() {
  const [nu, setNu] = useState(() => new Date());
  useEffect(() => { const t = setInterval(() => setNu(new Date()), 1000); return () => clearInterval(t); }, []);
  return (
    <div className="jdtv-klok">
      <div className="jdtv-datum">{nu.toLocaleDateString('nl-NL', { weekday: 'long', day: 'numeric', month: 'long' })}</div>
      <div className="jdtv-tijd">{nu.toLocaleTimeString('nl-NL', { hour: '2-digit', minute: '2-digit' })}</div>
    </div>);
}

// Het scherm niet laten uitgaan zolang het dashboard open is
function useWakker() {
  useEffect(() => {
    let slot = null; let weg = false;
    const vraag = () => {
      if (weg || document.visibilityState !== 'visible' || !navigator.wakeLock) return;
      navigator.wakeLock.request('screen').then((s) => { slot = s; }).catch(() => {});
    };
    vraag();
    document.addEventListener('visibilitychange', vraag);
    return () => { weg = true; document.removeEventListener('visibilitychange', vraag); slot?.release().catch(() => {}); };
  }, []);
}

function Trend({ dagen }) {
  const W = 900; const H = 210; const boven = 26; const onder = 30;
  const mx = Math.max(4, ...dagen.flatMap((d) => [d.created, d.resolved]));
  const vak = W / dagen.length; const b = Math.min(26, vak * 0.3); const ph = H - boven - onder;
  const staaf = (x, v, k) => {
    const h = Math.max(v ? 4 : 0, (ph * v) / mx); const y = H - onder - h; const r = Math.min(4, h);
    return <path className={k} d={`M${x},${H - onder}V${y + r}Q${x},${y} ${x + r},${y}H${x + b - r}Q${x + b},${y} ${x + b},${y + r}V${H - onder}Z`} />;
  };
  return (
    <svg className="jdtv-trend" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Nieuwe en opgeloste vragen per werkdag">
      {[0.5, 1].map((f) => <line key={f} className="jdtv-lijn" x1="0" x2={W} y1={H - onder - ph * f} y2={H - onder - ph * f} />)}
      <line className="jdtv-as" x1="0" x2={W} y1={H - onder} y2={H - onder} />
      {dagen.map((d, i) => {
        const m = vak * (i + 0.5); const laatste = i === dagen.length - 1;
        return (
          <g key={d.label}><title>{`${d.label}: ${d.created} nieuw, ${d.resolved} opgelost`}</title>
            <rect x={vak * i} y="0" width={vak} height={H} fill="transparent" />
            {staaf(m - b - 1, d.created, 'jdtv-nieuw')}{staaf(m + 1, d.resolved, 'jdtv-op')}
            <text className="jdtv-wa" x={m - b / 2 - 1} y={H - onder - (ph * d.created) / mx - 7}>{d.created}</text>
            <text className="jdtv-wa" x={m + b / 2 + 1} y={H - onder - (ph * d.resolved) / mx - 7}>{d.resolved}</text>
            <text className={laatste ? 'jdtv-dag nu' : 'jdtv-dag'} x={m} y={H - 8}>{laatste ? 'vandaag' : d.label}</text>
          </g>);
      })}
    </svg>);
}

// Vaste volgorde en kleur per stap; de kolomkoppen zijn tegelijk de legenda
const STAPPEN = [['todo', 'Niet opgepakt'], ['busy', 'Bezig'], ['planned', 'Gepland'], ['waiting', 'Wacht op reactie']];

function Team({ team, naam }) {
  const max = Math.max(1, ...team.map((x) => x.open));
  const som = (k) => team.reduce((t, x) => t + x[k], 0);
  return (
    <div className="jdtv-team" style={{ '--rijen': team.length }}>
      <div className="jdtv-tr kop"><span>Medewerker</span><span className="r">Open</span><span />
        {STAPPEN.map(([k, l]) => <span key={k} className="r"><i className={'st-' + k} />{l}</span>)}
        <span className="r">Vandaag opgelost</span><span className="r">Afspraak</span></div>
      <div className="jdtv-tb">{team.map((x) => (
        <div key={x.name} className={'jdtv-tr' + (x.open ? '' : ' vrij')}>
          <b className="nm">{x.rest ? x.name : naam(x.name)}</b>
          <strong className="r">{x.open}</strong>
          <div className="jdtv-balk" role="img" aria-label={STAPPEN.map(([k, l]) => `${l} ${x[k]}`).join(', ')}>
            {STAPPEN.map(([k]) => x[k] > 0 && <i key={k} className={'st-' + k} style={{ width: `${(100 * x[k]) / max}%` }} />)}</div>
          {STAPPEN.map(([k]) => <span key={k} className={'r' + (x[k] ? '' : ' nul')}>{x[k]}</span>)}
          <span className={'r op' + (x.done ? '' : ' nul')}>{x.done}</span>
          <span className={'r afs' + (x.nextNow ? ' nu' : '')}>{x.next || ''}</span>
        </div>))}</div>
      <div className="jdtv-tr som"><b>Samen</b><strong className="r">{som('open')}</strong><span />
        {STAPPEN.map(([k]) => <span key={k} className="r">{som(k)}</span>)}<span className="r">{som('done')}</span><span /></div>
    </div>);
}

function Verdelen({ n }) {
  return (
    <section className="jdtv-verdeel">
      <h2>Nog te verdelen</h2>
      {n.free === 0 ? <div className="alles"><b>Alles is verdeeld</b><p>Elk ticket heeft een collega.</p></div> : <>
        <div className="groot">{nl(n.free)}</div>
        <p>{n.free === 1 ? 'ticket heeft' : 'tickets hebben'} nog geen collega{n.freeToday ? `, ${nl(n.freeToday)} van vandaag` : ''}</p>
        <dl>{[['Eerste lijn', n.freeL1], ['Tweede lijn', n.freeL2], ['Overig', n.freeOther]].filter(([, v]) => v > 0).map(([l, v]) => <div key={l}><dt>{l}</dt><dd>{nl(v)}</dd></div>)}</dl>
        <h3>Als eerste oppakken</h3>
        <ul>{n.queue.slice(0, n.callsFree || (n.freeL1 && n.freeL2 && n.freeOther) ? 3 : 5).map((q) => <li key={q.number}><b>{q.number}</b><span>{q.prio === 'met voorrang' ? 'met voorrang' : q.today ? 'van vandaag' : q.kind}</span></li>)}</ul></>}
      <div className="opgepakt"><b>{nl(n.todo)}</b><span>wel op naam,<br />nog niet opgepakt</span></div>
      {n.callsFree > 0 && <p className="afspraak">{n.callsFree} {n.callsFree === 1 ? 'afspraak' : 'afspraken'} nog zonder collega</p>}
    </section>);
}

const leeg = (t) => <p className="jdtv-leeg">{t}</p>;
const gaAanmelden = () => { location.href = '/aanmelden'; };

export default function Scherm({ tv }) {
  const [d, setD] = useState(null);
  const [weg, setWeg] = useState(false);
  const mislukt = useRef(Date.now());
  const versie = useRef('');
  useWakker();
  useEffect(() => {
    let stop = false; let t = null; let ronde = 0;
    const haal = async () => {
      const r = ++ronde;   // een nieuwere ronde neemt het over: nooit twee lussen naast elkaar
      let pauze = 20000;
      try {
        // Nooit blijven wachten op een antwoord dat niet komt (netwerk weg, pc uit slaapstand)
        const x = await Promise.race([api('tv.data', {}, { quiet: true, nobusy: true }), new Promise((_, nee) => { setTimeout(() => nee(new Error('geen antwoord')), 25000); })]);
        if (stop || r !== ronde) return;
        if (versie.current && x.version !== versie.current) { location.reload(); return; }   // app bijgewerkt: nieuwe pagina laden
        versie.current = x.version;
        setD(x); setWeg(false);
        if (!x.nu || !x.trend || !x.planning) pauze = 2000;
        if (x.nu && !x.relogin && !(x.problem && x.age > 900)) mislukt.current = Date.now();
        // Aanmelding verlopen of al een kwartier geen gegevens: het scherm meldt zichzelf opnieuw aan
        if (tv && Date.now() - mislukt.current > (x.relogin ? 60000 : 15 * 60000)) { gaAanmelden(); return; }
      } catch { if (!stop && r === ronde) setWeg(true); }
      if (!stop && r === ronde) t = setTimeout(haal, pauze);
    };
    haal();
    const nu = () => { if (document.visibilityState === 'visible') { clearTimeout(t); haal(); } };   // scherm weer aan of netwerk terug: meteen verversen
    window.addEventListener('online', nu); document.addEventListener('visibilitychange', nu);
    return () => { stop = true; clearTimeout(t); window.removeEventListener('online', nu); document.removeEventListener('visibilitychange', nu); };
  }, [tv]);

  const n = d?.nu; const tr = d?.trend;
  const naam = korte((n?.team || []).filter((x) => !x.rest).map((x) => x.name));
  const oud = weg || (d?.age ?? 0) > 600;
  return (
    <div className="jdtv">
      <div className="jdtv-kop"><img src={logo} alt="Justdata" /><h1>Servicedesk</h1><Klok /></div>

      <main className="jdtv-hoofd">
        <section className="jdtv-ploeg">
          <header><h2>Tickets per medewerker</h2>{n && <p><b>{nl(n.open)}</b> open, waarvan <b>{nl(n.assigned)}</b> op naam en <b>{nl(n.free)}</b> te verdelen</p>}</header>
          {!n ? leeg('Gegevens worden opgehaald...') : !n.team.length ? leeg('Nog geen tickets op naam.') : <Team team={n.team} naam={naam} />}
        </section>
        {n ? <Verdelen n={n} /> : <section className="jdtv-verdeel"><h2>Nog te verdelen</h2></section>}
      </main>

      <div className="jdtv-onder">
        <section className="jdtv-dagcijfers"><h2>Vandaag</h2>
          <div><span><b>{nl(n?.created)}</b>binnengekomen</span><span><b>{nl(n?.resolved)}</b>opgelost</span><span><b>{nl(n?.calls)}</b>{n?.calls === 1 ? 'afspraak' : 'afspraken'}</span></div></section>
        <section className="jdtv-ktrend"><header><h2>Laatste tien werkdagen</h2><div className="jdtv-legenda"><span><i className="a" />Binnengekomen</span><span><i className="b" />Opgelost</span></div></header>
          {tr ? <Trend dagen={tr.days} /> : leeg('Gegevens worden opgehaald...')}</section>
        <section className="jdtv-service"><h2>Onze service</h2>
          <dl><div><dt>Eerste reactie, meestal binnen</dt><dd>{tr?.responseMin == null ? '-' : duur(tr.responseMin)}</dd></div>
            <div><dt>Opgelost binnen een dag</dt><dd>{tr?.sameDayPct == null ? '-' : `${tr.sameDayPct}%`}</dd></div>
            <div><dt>Binnen de afspraak</dt><dd>{tr?.slaPct == null ? '-' : `${tr.slaPct}%`}</dd></div>
            <div><dt>Opgelost deze week</dt><dd>{nl(tr?.weekResolved)}</dd></div></dl></section>
      </div>

      <div className="jdtv-voet">
        <span>{d?.backup ? <>Back-ups in orde: <b>{nl(d.backup.ok)}</b></> : ''}</span>
        <span>{n ? <>Automatische bewaking: <b>{nl(n.monitoring.open)}</b> open, <b>{nl(n.monitoring.resolved)}</b> vandaag afgehandeld</> : ''}</span>
        <span>{oud ? 'Verbinding wordt hersteld · ' : ''}{d?.at ? `Vernieuwt vanzelf, laatst om ${d.at}` : ''}{d?.version ? ` · v${d.version}` : ''}</span>
      </div>
    </div>);
}

// Aanmelden op het scherm zelf (Linux): bekend account = vanzelf door naar Microsoft en terug
export function SchermLogin({ bekend }) {
  const [over, setOver] = useState(bekend ? (START_FOUT ? 30 : 3) : null);
  useEffect(() => {
    if (over == null) return undefined;
    if (over <= 0) { gaAanmelden(); return undefined; }
    const t = setTimeout(() => setOver(over - 1), 1000);
    return () => clearTimeout(t);
  }, [over]);
  return (
    <div className="jdtv jdtv-login"><div>
      <img src={logo} alt="Justdata" /><h1>Justdata beheer</h1>
      {over != null ? <p>Aanmelden over {over} seconden...</p> : <p>Log in met het account voor dit scherm en kies daarna <b>Ja</b> bij 'Aangemeld blijven?'.</p>}
      <button type="button" autoFocus onClick={gaAanmelden}>Nu aanmelden</button>
      {bekend && <button type="button" className="stil" onClick={() => { location.href = '/aanmelden?ander=1'; }}>Ander account</button>}
      {START_FOUT && <p className="jdtv-fout">{START_FOUT}</p>}
    </div></div>);
}
