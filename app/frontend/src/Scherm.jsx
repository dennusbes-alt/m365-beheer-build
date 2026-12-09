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

function Getal({ label, waarde, sub, hoofd }) {
  return <div className={'jdtv-getal' + (hoofd ? ' hoofd' : '')}><span>{label}</span><b>{nl(waarde)}</b><small>{sub}</small></div>;
}

function Kaart({ titel, rechts, children, className = '' }) {
  return <section className={'jdtv-kaart ' + className}><header><h2>{titel}</h2>{rechts}</header>{children}</section>;
}

function Trend({ dagen }) {
  const W = 1120; const H = 250; const boven = 26; const onder = 30;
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

function Meter({ pct, label }) {
  const r = 42; const o = 2 * Math.PI * r;
  return (
    <div className="jdtv-meter">
      <svg viewBox="0 0 100 100" role="img" aria-label={`${label}: ${pct == null ? 'onbekend' : pct + '%'}`}>
        <circle className="jdtv-mb" cx="50" cy="50" r={r} />
        {pct != null && pct > 0 && <circle className="jdtv-mv" cx="50" cy="50" r={r} strokeDasharray={`${(o * pct) / 100} ${o}`} transform="rotate(-90 50 50)" />}
        <text x="50" y="58">{pct == null ? '-' : `${pct}%`}</text>
      </svg>
      <span>{label}</span>
    </div>);
}

const leeg = (t) => <p className="jdtv-leeg">{t}</p>;
const gaAanmelden = () => { location.href = '/aanmelden'; };

export default function Scherm({ tv }) {
  const [d, setD] = useState(null);
  const [weg, setWeg] = useState(false);
  const mislukt = useRef(Date.now());
  useWakker();
  useEffect(() => {
    let stop = false; let t = null;
    const haal = async () => {
      let pauze = 20000;
      try {
        const x = await api('tv.data', {}, { quiet: true, nobusy: true });
        if (stop) return;
        setD(x); setWeg(false);
        if (!x.nu || !x.trend || !x.planning) pauze = 2000;
        if (x.nu && !x.relogin && !(x.problem && x.age > 900)) mislukt.current = Date.now();
        // Aanmelding verlopen of al een kwartier geen gegevens: het scherm meldt zichzelf opnieuw aan
        if (tv && Date.now() - mislukt.current > (x.relogin ? 60000 : 15 * 60000)) { gaAanmelden(); return; }
      } catch { if (!stop) setWeg(true); }
      if (!stop) t = setTimeout(haal, pauze);
    };
    haal();
    return () => { stop = true; clearTimeout(t); };
  }, [tv]);

  const n = d?.nu; const tr = d?.trend; const pl = d?.planning;
  const naam = korte((n?.team || []).map((x) => x.name));
  const team = (n?.team || []).slice(0, 8);
  const maxT = Math.max(1, ...team.map((x) => x.open));
  const calls = (pl?.calls || []);
  const eerst = Math.max(0, Math.min(calls.findIndex((c) => c.state !== 'klaar'), calls.length - 5));   // wat nu en straks komt
  const toon = calls.slice(eerst === -1 ? Math.max(0, calls.length - 5) : eerst).slice(0, 5);
  const oud = weg || (d?.age ?? 0) > 600;
  return (
    <div className="jdtv">
      <div className="jdtv-kop"><img src={logo} alt="Justdata" /><div><h1>Servicedesk</h1><p>Zo staan we er vandaag voor</p></div><Klok /></div>

      <div className="jdtv-getallen">
        <Getal hoofd label="Opgelost vandaag" waarde={n?.resolved} sub={tr ? `${nl(tr.weekResolved)} deze week` : ''} />
        <Getal label="Nieuw vandaag" waarde={n?.created} sub="binnengekomen vragen" />
        <Getal label="In behandeling" waarde={n ? n.active - n.free : null} sub={n ? `${nl(n.today)} staan voor vandaag op de planning` : ''} />
        <Getal label="Op te pakken" waarde={n?.free} sub="nog zonder collega" />
        <Getal label="Wacht op reactie" waarde={n?.waiting} sub="klant, leverancier of collega" />
      </div>

      <div className="jdtv-midden">
        <Kaart titel="Laatste tien werkdagen" className="jdtv-ktrend" rechts={<div className="jdtv-legenda"><span><i className="a" />Nieuw</span><span><i className="b" />Opgelost</span></div>}>
          {tr ? <Trend dagen={tr.days} /> : leeg('Gegevens worden opgehaald...')}
        </Kaart>
        <Kaart titel="Onze service" className="jdtv-kservice">
          <div className="jdtv-meters"><Meter pct={tr?.slaPct} label="binnen afspraak" /><Meter pct={tr?.sameDayPct} label="binnen een dag klaar" /></div>
          <div className="jdtv-reactie"><b>{tr?.responseMin == null ? '-' : duur(tr.responseMin)}</b><span>gebruikelijke eerste reactie</span></div>
        </Kaart>
      </div>

      <div className="jdtv-onder">
        <Kaart titel="Ons team" className="jdtv-kteam" rechts={<span className="jdtv-sub">op naam, waarvan bezig · vandaag opgelost</span>}>
          {!n ? leeg('Gegevens worden opgehaald...') : !team.length ? leeg('Nog geen vragen op naam.') : (
            <div className="jdtv-team">{team.map((x) => (
              <div key={x.name} className="jdtv-rij"><b>{naam(x.name)}</b>
                <div className="jdtv-balk"><i style={{ width: `${(100 * x.open) / maxT}%` }}><u style={{ width: `${x.open ? (100 * x.busy) / x.open : 0}%` }} /></i></div>
                <span className="jdtv-n">{x.open}</span><span className="jdtv-k">{x.busy} bezig</span><span className="jdtv-af">{x.done ? `${x.done} klaar` : '-'}</span></div>))}
            </div>)}
        </Kaart>
        <Kaart titel="Planning vandaag" rechts={calls.length ? <span className="jdtv-sub">{calls.length} {calls.length === 1 ? 'afspraak' : 'afspraken'}</span> : null}>
          {!pl ? leeg('Gegevens worden opgehaald...') : !calls.length ? leeg('Geen afspraken gepland.') : (
            <ul className="jdtv-lijst">{toon.map((c, i) => (
              <li key={i} className={'s-' + c.state}><b>{c.from}</b><span>{c.who || 'Nog in te delen'}<small>{c.number}{c.to ? ` · tot ${c.to}` : ''}</small></span>
                <em>{c.state === 'nu' ? 'nu bezig' : c.state === 'klaar' ? 'klaar' : 'straks'}</em></li>))}</ul>)}
        </Kaart>
        <Kaart titel="Op te pakken" rechts={n && n.free > 5 ? <span className="jdtv-sub">5 van {n.free}</span> : null}>
          {!n ? leeg('Gegevens worden opgehaald...') : !n.queue.length ? leeg('Alles is opgepakt.') : (
            <ul className="jdtv-lijst">{n.queue.slice(0, 5).map((q) => (
              <li key={q.number}><span>{q.number}<small>{q.kind} · {q.prio}</small></span><em>{q.minutes == null || q.minutes >= 1440 ? 'ligt klaar' : duur(q.minutes)}</em></li>))}</ul>)}
        </Kaart>
      </div>

      <div className="jdtv-voet">
        <span>{d?.backup ? <>Back-ups in orde: <b>{nl(d.backup.ok)}</b></> : 'Back-ups worden dagelijks gecontroleerd'}</span>
        <span>{n ? <>Automatische bewaking: <b>{nl(n.monitoring.resolved)}</b> meldingen afgehandeld vandaag, <b>{nl(n.monitoring.open)}</b> in behandeling</> : ''}</span>
        <span>{oud ? 'Verbinding wordt hersteld · ' : ''}{d?.at ? `Bijgewerkt om ${d.at}` : ''}{d?.version ? ` · v${d.version}` : ''}</span>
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
