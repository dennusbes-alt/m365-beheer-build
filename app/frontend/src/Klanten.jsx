// Klantenoverzicht: eerste scherm na inloggen, en (compact) het wisselvenster.
import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, ArrowLeft, ChevronRight, Clock, History, Home, RefreshCw, ShieldAlert, ShieldCheck, ShieldPlus, ShieldX, Star, Users, X, SearchX } from 'lucide-react';
import { Hero, Kpi } from './Rijk.jsx';
import { act } from './api.js';
import { useAtNamen } from './koppelingen.js';
// GDAP-onderdelen pas laden als ze nodig zijn (houdt het startbestand klein)
const gdap = () => import('./GdapNieuw.jsx');
const nieuweGdap = (x) => gdap().then((m) => m.nieuweGdap(x));
const onboarding = (x) => gdap().then((m) => m.onboarding(x));
const Ontbrekend = lazy(() => gdap().then((m) => ({ default: m.Ontbrekend })));
import { Avatar, Btn, Chip, SearchBox, cx, datum, Leeg } from './ui.jsx';

const FILTERS = [
  ['alle', 'Alle klanten'],
  ['fav', 'Favorieten'],
  ['recent', 'Recent'],
  ['verloopt', 'GDAP verloopt binnenkort'],
  ['beperkt', 'Beperkte rechten'],
  ['geen', 'Geen toegang'],
];

export default function Klanten({ klanten, huidig, onPick, onRefresh, onTerug, onClose, onOverzicht, compact, user, ververst, onRegelAlles, klus, magOnboarden, sales }) {
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('alle');
  const [fav, setFav] = useState([]);
  const [recent, setRecent] = useState([]);
  const [kb, setKb] = useState(0);
  const atNaam = useAtNamen();
  const [gen, setGen] = useState(0);   // Vernieuwen: ook de ontbrekende klanten opnieuw
  const lijstRef = useRef(null);

  useEffect(() => {
    act('prefs.get', {}, { nobusy: true, quiet: true }).then((p) => { if (p) { setFav(p.fav); setRecent(p.recent); } });
  }, []);

  const favSet = useMemo(() => new Set(fav), [fav]);
  const regelbaar = useMemo(() => klanten.filter((k) => k.access === false && k.fixable).length, [klanten]);
  const telling = useMemo(() => ({
    alle: klanten.length,
    fav: klanten.filter((k) => favSet.has(k.id)).length,
    recent: klanten.filter((k) => recent.includes(k.id)).length,
    verloopt: klanten.filter((k) => k.days != null && k.days <= 30).length,
    beperkt: klanten.filter((k) => k.missing && k.missing.length).length,
    geen: klanten.filter((k) => k.access === false).length,
  }), [klanten, favSet, recent]);

  const lijst = useMemo(() => {
    const t = q.trim().toLowerCase();
    let l = klanten.filter((k) => !t || k.name.toLowerCase().includes(t) || (k.domain || '').toLowerCase().includes(t) || k.id.toLowerCase().startsWith(t)
      || (atNaam[k.id] || k.atName || '').toLowerCase().includes(t));   // ook op de naam in Autotask (klantkoppeling)
    if (filter === 'fav') l = l.filter((k) => favSet.has(k.id));
    if (filter === 'recent') l = recent.map((id) => l.find((k) => k.id === id)).filter(Boolean);
    if (filter === 'verloopt') l = l.filter((k) => k.days != null && k.days <= 30);
    if (filter === 'beperkt') l = l.filter((k) => k.missing && k.missing.length);
    if (filter === 'geen') l = l.filter((k) => k.access === false);
    if (filter !== 'recent') {
      // eigen tenant bovenaan, dan favorieten, dan alfabetisch
      l = [...l].sort((a, b) => (b.own - a.own) || (favSet.has(b.id) - favSet.has(a.id)) || a.name.localeCompare(b.name, 'nl'));
    }
    return l;
  }, [klanten, q, filter, favSet, recent, atNaam]);

  useEffect(() => { setKb(0); }, [q, filter]);
  // Aangewezen klant (muis of pijltjestoetsen) na een korte pauze alvast stil openen: klikken gaat dan sneller
  useEffect(() => {
    const k = lijst[kb];
    if (!k || k.id === huidig) return undefined;
    const t = setTimeout(() => act('tenant.prefetch', { ids: [k.id] }, { quiet: true }), 450);
    return () => clearTimeout(t);
  }, [kb, lijst, huidig]);
  useEffect(() => {
    const el = lijstRef.current && lijstRef.current.querySelector('.kb');
    if (el) el.scrollIntoView({ block: 'nearest' });
  }, [kb]);

  const toets = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setKb((i) => Math.min(lijst.length - 1, i + 1)); }
    if (e.key === 'ArrowUp') { e.preventDefault(); setKb((i) => Math.max(0, i - 1)); }
    if (e.key === 'Enter' && lijst[kb]) { e.preventDefault(); onPick(lijst[kb]); }
  };
  const ster = async (e, k) => {
    e.stopPropagation();
    const on = !favSet.has(k.id);
    setFav((f) => (on ? [...f, k.id] : f.filter((x) => x !== k.id)));
    act('prefs.fav', { id: k.id, on }, { nobusy: true });
  };

  const rij = (k, i) => {
    const verloopt = k.days != null && k.days <= 30;
    const st = k.access === false ? 'r' : (verloopt || (k.missing && k.missing.length)) ? 'o' : 'g';
    return (
      <div key={k.id} className={cx('krow', `st-${st}`, i === kb && 'kb', k.id === huidig && 'cur')} data-naast={`m365:${k.id}:users`} onClick={() => onPick(k)} onMouseMove={() => setKb(i)}>
        <button className={cx('star', favSet.has(k.id) && 'on')} onClick={(e) => ster(e, k)} title={favSet.has(k.id) ? 'Uit favorieten' : 'Favoriet maken'}>
          <Star size={17} fill={favSet.has(k.id) ? 'currentColor' : 'none'} />
        </button>
        <Avatar name={k.name} sq size={compact ? 36 : 42} />
        <div className="m">
          <b>{k.name}{k.own && <Chip k="mu"><Home size={11} />eigen tenant</Chip>}{k.id === huidig && <Chip k="g">huidige klant</Chip>}</b>
          <small>{k.domain || k.id}{(atNaam[k.id] || k.atName) && (atNaam[k.id] || k.atName).toLowerCase() !== k.name.toLowerCase() && <> · in Autotask: <b>{atNaam[k.id] || k.atName}</b></>}</small>
        </div>
        <div className="meta">
          {k.access === false && k.pending && !k.fixable && (
            <Chip k="o" title={`Nieuwe GDAP-relatie '${k.pending.name}' ${k.pending.text}.` + (k.pending.link ? ' Open de klant voor de goedkeuringslink.' : '')}>
              <Clock size={12} />Nieuwe GDAP-relatie: {k.pending.status === 'approvalPending' ? 'wacht op goedkeuring' : k.pending.status === 'activating' ? 'wordt geactiveerd' : 'nog niet verstuurd'}</Chip>
          )}
          {k.access === false && k.fixable && (
            <Chip k="o" title="Er is nog geen GDAP-toewijzing voor jou. De app regelt de toewijzing (AdminAgents) en de koppeling automatisch bij openen; de eerste keer duurt dat 1 tot 2 minuten.">
              <ShieldAlert size={12} />Geen toegang: wordt automatisch geregeld</Chip>
          )}
          {k.access === false && !k.fixable && !k.pending && (
            <button type="button" className="chip r" style={{ cursor: 'pointer', border: 0 }} onClick={(e) => { e.stopPropagation(); nieuweGdap({ name: k.name, tenantId: k.id }).then((ok) => { if (ok && onRefresh) onRefresh(); }); }}
              title="De huidige GDAP-relatie bevat niet de rollen die nodig zijn. Klik: de app maakt een nieuwe relatie aan met de juiste rollen en geeft de goedkeuringslink voor de klant.">
              <ShieldAlert size={12} />Geen toegang: nieuwe GDAP-relatie aanmaken</button>
          )}
          {k.missing && k.missing.length > 0 && (
            <Chip k="o" title={'Ontbrekende GDAP-rollen voor: ' + k.missing.join(', ')}><ShieldAlert size={12} />Beperkt: {k.missing.join(', ')}</Chip>
          )}
          {k.end && (
            <Chip k={verloopt ? 'r' : 'mu'} title={'GDAP-relatie loopt tot ' + datum(k.end)}>
              {verloopt ? <AlertTriangle size={12} /> : <Clock size={12} />}GDAP {verloopt ? `verloopt over ${k.days} dagen` : 'tot ' + datum(k.end)}
            </Chip>
          )}
          {!compact && k.roles && k.roles.length > 0 && <Chip title={k.roles.join('\n')}>{k.roles.length} {k.roles.length === 1 ? 'rol' : 'rollen'}</Chip>}
          {!compact && st === 'g' && <span className="kst g"><ShieldCheck size={13} />toegang</span>}
        </div>
        <ChevronRight size={18} className="go" />
      </div>
    );
  };

  // v2.156: kijkpad 'kies een klant': eerst zoeken, dan meldingen (tussen), dan de lijst (meldingen stonden eerst boven het zoekveld)
  const inhoud = (tussen) => (
    <>
      <div className="kzoek">
        <SearchBox value={q} onChange={setQ} placeholder="Zoek klant op naam, domein of tenant-ID..." autoFocus onKeyDown={toets} />
        {onRefresh && <Btn icon={RefreshCw} onClick={() => { setGen((g) => g + 1); onRefresh(); }} title="Lijst opnieuw ophalen uit het partnerportaal">Vernieuwen</Btn>}
      </div>
      <div className={cx('filters', !compact && 'alleen-smal')}>
        {FILTERS.map(([k, l]) => (
          <button key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}<span>{telling[k]}</span></button>
        ))}
      </div>
      {tussen}
      <div className="klist" ref={lijstRef} style={compact ? { maxHeight: '52vh', overflow: 'auto' } : undefined}>
        {lijst.map(rij)}
        {!lijst.length && <Leeg icon={SearchX} titel={q ? `Geen klant gevonden voor '${q}'` : 'Geen klanten in deze selectie'}
          uitleg={q ? 'Zoek op een deel van de naam, het domein (bijv. voorbeeld.nl) of de tenant-ID. Staat de klant er echt niet bij, dan heeft Justdata nog geen GDAP-relatie: de directie maakt die met de Onboardinglink.' : 'Kies een andere tegel bovenin om alle klanten te zien.'}>
          <Btn s onClick={() => { setQ(''); setFilter('alle'); }}>Alle klanten tonen</Btn></Leeg>}
      </div>
      <div className="kbd-hint"><span><kbd>↑</kbd> <kbd>↓</kbd> kiezen</span><span><kbd>Enter</kbd> openen</span><span><kbd>Esc</kbd> sluiten</span>
        <span style={{ marginLeft: 'auto' }}>{ververst && <span className="ververst"><span className="spin" />Lijst bijwerken... </span>}{klanten.length - 1} klanten met een GDAP-relatie</span></div>
    </>
  );

  if (compact) {
    return (
      <div>
        <div className="headrow" style={{ marginBottom: 2 }}>
          <h3 className="m" style={{ margin: 0 }}>Wissel van klant</h3>
          {onOverzicht && <Btn s onClick={onOverzicht}>Volledig overzicht</Btn>}
          <Btn s onClick={onClose} icon={X} title="Sluiten (Esc)" aria-label="Sluiten" />
        </div>
        {inhoud(null)}
      </div>
    );
  }
  return (
    <div className="klanten breed">
      <Hero icon={Users} titel="Microsoft 365 beheer: kies een klant"
        sub={<>{user && user.name ? `Welkom ${user.name.split(' ')[0]}. ` : ''}De klanten waarmee Justdata een actieve GDAP-relatie heeft (zoals in het Microsoft 365-partnerportaal).</>}
        acties={<>{onTerug && <Btn icon={ArrowLeft} onClick={onTerug}>Terug naar huidige klant</Btn>}
          {magOnboarden && <Btn icon={ShieldPlus} onClick={async () => { if (await onboarding({ sales })) { setGen((g) => g + 1); onRefresh?.(); } }}
            title="GDAP-link voor een nieuwe klant (definitief, 2 jaar en automatisch verlengd) of tijdelijke toegang (3 maanden)">Onboardinglink</Btn>}</>}>
        <Kpi icon={Users} n={telling.alle} l="klanten" s="met GDAP-relatie" k="c" on={filter === 'alle'} onClick={() => setFilter('alle')} />
        <Kpi icon={Star} n={telling.fav} l="favorieten" k="o" on={filter === 'fav'} onClick={() => setFilter(filter === 'fav' ? 'alle' : 'fav')} />
        <Kpi icon={History} n={telling.recent} l="recent geopend" k="b" on={filter === 'recent'} onClick={() => setFilter(filter === 'recent' ? 'alle' : 'recent')} />
        <Kpi icon={Clock} n={telling.verloopt} l="GDAP verloopt" s="binnen 30 dagen" k={telling.verloopt ? 'r' : 'g'} on={filter === 'verloopt'} onClick={() => setFilter(filter === 'verloopt' ? 'alle' : 'verloopt')} />
        <Kpi icon={ShieldAlert} n={telling.beperkt} l="beperkte rechten" k={telling.beperkt ? 'o' : 'g'} on={filter === 'beperkt'} onClick={() => setFilter(filter === 'beperkt' ? 'alle' : 'beperkt')} />
        <Kpi icon={ShieldX} n={telling.geen} l="geen toegang" k={telling.geen ? 'r' : 'g'} on={filter === 'geen'} onClick={() => setFilter(filter === 'geen' ? 'alle' : 'geen')} />
      </Hero>
      {inhoud(<div className="kmeld">
      {klus && klus.bezig ? (
        <div className="updbalk">
          <span className="spin" />
          <div style={{ flex: 1 }}>
            <b>Toegang regelen: {klus.klaar} van {klus.totaal} klanten</b> (3 tegelijk, per klant 1 tot 2 minuten). Je kunt intussen gewoon verder werken.
            <div className="bar" style={{ marginTop: 6 }}><i style={{ width: `${klus.totaal ? (klus.klaar / klus.totaal) * 100 : 0}%` }} /></div>
          </div>
        </div>
      ) : regelbaar > 0 && onRegelAlles ? (
        <div className="updbalk">
          <ShieldAlert size={18} style={{ flex: 'none' }} />
          <div style={{ flex: 1 }}><b>Bij {regelbaar} {regelbaar === 1 ? 'klant' : 'klanten'} heb je nog geen toegang.</b> De app kan de GDAP-toewijzing (AdminAgents, zonder Global Administrator) en de koppeling voor je regelen.</div>
          <Btn s v="p" icon={ShieldAlert} onClick={onRegelAlles}>Toegang regelen voor {regelbaar}</Btn>
        </div>
      ) : null}
      {klus && !klus.bezig && klus.fouten && klus.fouten.length > 0 && (
        <div className="msg warn" style={{ marginTop: 12 }}>
          <AlertTriangle size={17} />
          <div><b>Bij {klus.fouten.length} klant(en) lukte het niet:</b>{klus.fouten.slice(0, 8).map((f) => <div key={f.name}>{f.name}: {f.error}</div>)}</div>
        </div>
      )}
      {/* v2.157: ontbrekende klanten oplossen (nieuwe GDAP-relatie) kan alleen de directie: voor de rest is het ruis bij het kiezen */}
      {magOnboarden && <Suspense fallback={null}><Ontbrekend gen={gen} /></Suspense>}
      </div>)}
    </div>
  );
}
