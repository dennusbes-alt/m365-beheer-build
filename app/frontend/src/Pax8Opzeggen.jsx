// Begeleid opzeggen en minderen van Pax8-abonnementen. Overal te gebruiken: opzeggen([{id, remove?}], {kiezen, ticketId}).
// Per abonnement kiest de app wat kan: per direct (7-dagenvenster of geen termijn), per einde termijn (jaar/maand), of minderen
// klaarzetten tot direct na de verlenging. Tijdlijn per abonnement, besparing en tot wanneer de klant nog betaalt.
import { useEffect, useState } from 'react';
import { AlertTriangle, CalendarClock, CheckCircle2, Clock, FileText, Minus, Plus, RefreshCw, Trash2, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';
import { KoppelRegel } from './ActiefTicket.jsx';

const eur = (n) => (n == null ? '' : new Intl.NumberFormat('nl-NL', { style: 'currency', currency: 'EUR' }).format(n));
const nl = (d) => (d ? String(d).slice(0, 10).split('-').reverse().join('-') : '');
const dagenTot = (d) => (d ? Math.round((new Date(d) - new Date(new Date().toISOString().slice(0, 10))) / 864e5) : 0);
const kort = (t) => String(t || '').replace(/\s*\[New Commerce Experience\]\s*/i, '');

export async function opzeggen(items, opt = {}) {
  return openModal((close) => <Wizard items={items} kiezen={!!opt.kiezen} ticketId={opt.ticketId} requestId={opt.requestId} titel={opt.titel} close={close} />, { wide: true });
}

// Vanuit een ticket (wie mag opzeggen): alle lopende Pax8-abonnementen van de klant van het ticket in de wizard, niets voorgeselecteerd.
export async function zelfOpzeggen(t) {
  const st = await api('px.inkoop.start', {}, { msg: 'Pax8-klant zoeken...' }).catch((e) => { toast(e.message || String(e), 'r'); return null; });
  if (!st) return null;
  const k = (st.companies || []).find((x) => x.autotaskId != null && String(x.autotaskId) === String(t.companyId));
  if (!k) { toast(`${t.company || 'Deze klant'} is in Pax8 niet gekoppeld aan het Autotask-bedrijf. Koppel hem in Pax8 > Bestellen (Niet gekoppeld).`, 'o'); return null; }
  const r = await api('px.inkoop.abonnementen', { companyId: k.id }, { msg: 'Licenties ophalen bij Pax8...' }).catch((e) => { toast(e.message || String(e), 'r'); return null; });
  const subs = (r?.subscriptions || []).filter((s) => s.status !== 'PendingCancel' && !s.endingOn && s.qty > 0);
  if (!subs.length) { toast(`${k.name} heeft geen lopende licenties in Pax8.`, 'o'); return null; }
  return opzeggen(subs.map((s) => ({ id: s.id })), { kiezen: true, ticketId: t.id, requestId: t.requestId, titel: `Opzeggen of minderen bij ${k.name} (ticket ${t.number || t.id})` });
}

// Hoeveel van deze licentie in Microsoft 365 van de klant in gebruik is (balk), zodat je ziet welke het meest gebruikt wordt.
function Gebruik({ s, meest }) {
  if (s.used == null) return <span className="oz-gebruik onbekend" title="Microsoft 365 van deze klant is niet te lezen of de licentie is daar niet gevonden">gebruik onbekend</span>;
  const tot = Math.max(s.total || 0, s.used || 0, 1);
  return (
    <span className="oz-gebruik" title={`${s.used} van ${s.total} toegewezen aan medewerkers in Microsoft 365; ${s.free} vrij`}>
      {meest && <span className="oz-meest">meest gebruikt</span>}
      <span className="oz-gbalk"><i style={{ width: `${Math.round((s.used / tot) * 100)}%` }} /></span>
      <small><b>{s.used}</b> in gebruik{s.free > 0 ? ` · ${s.free} vrij` : ''}</small>
    </span>);
}

function Optie({ aan, kies, titel, uitleg, children }) {
  return (
    <div className={`oz-optie${aan ? ' aan' : ''}`} role="radio" aria-checked={aan} tabIndex={0} onClick={kies} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); kies(); } }}>
      <span className="oz-rondje" />
      <span className="oz-optie-t"><b>{titel}</b>{uitleg && <small>{uitleg}</small>}{children && <span onClick={(e) => e.stopPropagation()}>{children}</span>}</span>
    </div>);
}

function Tijdlijn({ s, keuze }) {
  const a = s.advice || {};
  const doel = keuze.when === 'nu' ? new Date().toISOString().slice(0, 10) : keuze.when === 'einde' ? (a.date || s.commitmentEnd) : keuze.when;
  const d = Math.max(0, dagenTot(doel));
  const pct = Math.min(100, Math.max(3, (d / 365) * 100));
  return (
    <div className="oz-tijdlijn" title={d ? `Nog ${d} dagen` : 'Vandaag'}>
      <span className="oz-nu">vandaag</span>
      <div className="oz-balk"><i style={{ width: `${pct}%` }} className={d ? 'loopt' : 'direct'} /><b style={{ left: `${pct}%` }} /></div>
      <span className="oz-eind">{d ? <>{keuze.mode === 'minder' && !a.reduceNow ? 'verlaging na verlenging' : 'eraf per'} <b>{nl(doel)}</b> · nog {d} dagen betalen</> : <b>direct eraf</b>}</span>
    </div>);
}

function Wizard({ items, kiezen, ticketId, requestId, titel, close }) {
  const [d, setD] = useState(null);
  const [stap, setStap] = useState(1);
  const [keuze, setKeuze] = useState({});
  const [uit, setUit] = useState(null);
  useEffect(() => {
    api('px.inkoop.advies', { ids: items.map((x) => x.id) }, { msg: 'Stand en mogelijkheden ophalen bij Pax8...' }).then((r) => {
      setD(r);
      const k = {};
      r.subscriptions.forEach((s) => {
        if (s.error || s.status === 'PendingCancel' || s.endingOn || s.status === 'Cancelled') return;
        const it = items.find((x) => String(x.id) === String(s.id)) || {};
        const weg = Math.min(s.qty, it.remove || (kiezen ? 1 : s.qty));   // zelf kiezen: voorstel is er 1 minderen, niet alles
        k[s.id] = { on: !kiezen, mode: weg < s.qty ? 'minder' : 'opzeggen', qty: s.qty - weg, when: s.advice?.now ? 'nu' : 'einde' };
      });
      setKeuze(k);
    }).catch((e) => setD({ error: e.message || String(e) }));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Abonnementen ophalen..." />;
  if (d.error) return <><Msg kind="err">{d.error}</Msg><div className="foot"><button className="btn" onClick={() => close(null)}>Sluiten</button></div></>;
  const zet = (id, x) => setKeuze((k) => ({ ...k, [id]: { ...k[id], ...x } }));
  const subs = [...d.subscriptions].sort((a, b) => (b.used ?? -1) - (a.used ?? -1));
  const gekozen = subs.filter((s) => keuze[s.id]?.on);
  const weg = (s) => { const k = keuze[s.id]; return k.mode === 'opzeggen' ? s.qty : Math.max(0, s.qty - (k.qty || 0)); };
  const perStuk = (s) => (s.monthCost != null && s.qty ? s.monthCost / s.qty : null);
  const besparing = gekozen.reduce((a, s) => a + (perStuk(s) || 0) * weg(s), 0);
  const geldig = gekozen.length && gekozen.every((s) => keuze[s.id].mode === 'opzeggen' || (keuze[s.id].qty >= 1 && keuze[s.id].qty < s.qty));
  const uitvoeren = async () => {
    const r = await act('px.inkoop.opzeg.uitvoeren', { confirm: true, ticketId: ticketId || null, requestId: requestId || '',
      items: gekozen.map((s) => ({ id: s.id, product: s.product, mode: keuze[s.id].mode, qty: keuze[s.id].qty, when: keuze[s.id].when })) }, { msg: 'Doorgeven aan Pax8...' });
    if (r) { setUit(r.results); const ok = r.results.filter((x) => x.ok).length; toast(`${ok} van ${r.results.length} verwerkt.`, ok === r.results.length ? 'g' : 'o'); }
  };
  if (uit) return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} />Doorgegeven aan Pax8</h3>
      <div className="oz-uitkomst">{uit.map((x) => <div key={x.id} className={x.ok ? 'ok' : 'fout'}>{x.ok ? (x.planned ? <Clock size={15} /> : <CheckCircle2 size={15} />) : <XCircle size={15} />}<span>{x.text}</span></div>)}</div>
      {uit.some((x) => x.planned) && <div className="hint">Klaargezet = de app voert de verlaging zelf uit direct na de verlenging (zichtbaar in Pax8 &gt; Abonnementen &gt; Wat er nog gaat gebeuren).</div>}
      <div className="foot"><button className="btn p" onClick={() => close(true)}>Klaar</button></div>
    </>);
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Trash2 size={18} />{titel || 'Opzeggen of minderen'}</h3>
      <KoppelRegel wat="Het opzeggen of minderen" ticket={ticketId} />
      <div className="px-stappen">
        {[['Kiezen', stap === 1 ? 'nu' : 'klaar'], ['Overzicht en bevestigen', stap === 2 ? 'nu' : '']].map(([l, st], i) => (
          <div key={l} className={`px-stap ${st}`}><span className="px-stap-nr">{st === 'klaar' ? <CheckCircle2 size={16} /> : i + 1}</span><span className="px-stap-l">{l}</span></div>))}
      </div>
      {stap === 1 ? <div className="oz-lijst">
        {subs.map((s) => {
          const k = keuze[s.id];
          if (s.error) return <Msg key={s.id} kind="warn">{s.error}</Msg>;
          if (!k) return <div key={s.id} className="oz-kaart uit"><b>{kort(s.product)}</b> · {s.company}<span className="hint" style={{ margin: 0 }}> · {s.status === 'PendingCancel' || s.endingOn ? `al opgezegd, loopt af op ${nl(s.endingOn || s.commitmentEnd)}` : 'opgezegd'}</span></div>;
          const a = s.advice || {};
          return (
            <div key={s.id} className={`oz-kaart${k.on ? ' on' : ''}`}>
              <label className="oz-kop"><input type="checkbox" checked={k.on} onChange={(e) => zet(s.id, { on: e.target.checked })} />
                <span><b>{kort(s.product)}</b><small>{s.company} · {s.qty} stuks · <span className={`px-term t-${s.termLabel === 'maand-maand' ? 'mm' : /-jaar$/.test(s.termLabel) ? 'jj' : 'jm'}`}>{s.termLabel}</span>{s.monthCost != null ? ` · ${eur(s.monthCost)} inkoop p/m` : ''}</small></span>
                {s.planned && <span className="oz-chip">al klaargezet: naar {s.planned.to}</span>}
                <Gebruik s={s} meest={subs.some((y) => y.usageRank === 2) && s.usageRank === 1} /></label>
              {k.on && <>
                <div className={`oz-advies k-${a.kind}`}><CalendarClock size={15} /><span>{a.reason}</span></div>
                <div className="oz-vragen">
                  <div className="oz-vraag"><span className="oz-vraag-t">Wat wil je doen?</span>
                    {s.qty < 2 ? <div className="oz-enig"><CheckCircle2 size={15} />De licentie opzeggen (er is er maar 1, minderen kan dus niet).</div> : <>
                      <Optie aan={k.mode === 'opzeggen'} kies={() => zet(s.id, { mode: 'opzeggen' })} titel={`Alle ${s.qty} licenties opzeggen`} uitleg="Het abonnement stopt helemaal bij de klant." />
                      <Optie aan={k.mode === 'minder'} kies={() => zet(s.id, { mode: 'minder', qty: Math.max(1, Math.min(s.qty - 1, k.qty || s.qty - 1)) })} titel="Minderen (een deel opzeggen)"
                        uitleg="De klant houdt het abonnement, met minder licenties.">
                        {k.mode === 'minder' && <span className="oz-aantal">Eraf: <button className="btn s" onClick={() => zet(s.id, { qty: Math.min(s.qty - 1, k.qty + 1) })}><Minus size={12} /></button>
                          <input type="number" min={1} max={s.qty - 1} value={s.qty - k.qty} onChange={(e) => zet(s.id, { qty: s.qty - Math.max(1, Math.min(s.qty - 1, Number(e.target.value) || 1)) })} />
                          <button className="btn s" onClick={() => zet(s.id, { qty: Math.max(1, k.qty - 1) })}><Plus size={12} /></button> <small>van de {s.qty}; er blijven er {k.qty}</small></span>}
                      </Optie></>}
                  </div>
                  <div className="oz-vraag"><span className="oz-vraag-t">Wanneer gaat het in?</span>
                    {(() => {
                      const kanNu = a.now;
                      const eindDatum = a.date || s.commitmentEnd;
                      const kanEinde = !!eindDatum && !(a.now && !s.commitmentEnd);
                      if (k.mode === 'minder' && !a.reduceNow) return <div className="oz-enig"><Clock size={15} />Na de verlenging op {nl(eindDatum)}: Microsoft staat minderen alleen toe vlak na een verlenging. De app zet het klaar en voert het dan zelf uit.</div>;
                      if (kanNu && !kanEinde) return <div className="oz-enig"><CheckCircle2 size={15} />Per direct (de enige mogelijkheid: er loopt geen termijn).</div>;
                      if (!kanNu && kanEinde) return <div className="oz-enig"><Clock size={15} />Aan het einde van de termijn, op {nl(eindDatum)}. Tot dan betaalt de klant door (Microsoft staat eerder opzeggen niet toe).</div>;
                      return <>
                        {kanNu && <Optie aan={k.when === 'nu'} kies={() => zet(s.id, { when: 'nu' })} titel="Per direct" uitleg="Kan nu nog (binnen 7 dagen na bestellen of verlengen); Microsoft rekent naar rato." />}
                        {kanEinde && <Optie aan={k.when === 'einde'} kies={() => zet(s.id, { when: 'einde' })} titel={`Aan het einde van de termijn (${nl(eindDatum)})`} uitleg="Tot die datum blijft de licentie actief en betaalt de klant door." />}
                      </>;
                    })()}
                  </div>
                </div>
                <Tijdlijn s={s} keuze={k} />
              </>}
            </div>);
        })}
      </div> : <div className="oz-overzicht">
        <div className="oz-tegels">
          <div><b>{gekozen.reduce((a, s) => a + weg(s), 0)}</b><span>licenties eraf</span></div>
          <div><b>{eur(besparing)}</b><span>minder inkoop per maand</span></div>
          <div><b>{nl(gekozen.map((s) => (keuze[s.id].when === 'nu' && (keuze[s.id].mode === 'opzeggen' || s.advice?.reduceNow) ? d.today : s.advice?.date || s.commitmentEnd || d.today)).sort().slice(-1)[0])}</b><span>laatste ingangsdatum</span></div>
        </div>
        {gekozen.map((s) => {
          const k = keuze[s.id]; const a = s.advice || {};
          const direct = k.mode === 'opzeggen' ? k.when === 'nu' : a.reduceNow;
          return (
            <div key={s.id} className="oz-regel">
              {direct ? <CheckCircle2 size={15} className="g" /> : <Clock size={15} className="o" />}
              <span><b>{kort(s.product)}</b> bij {s.company}: {k.mode === 'opzeggen' ? `alle ${s.qty} opzeggen` : `van ${s.qty} naar ${k.qty}`}
                {' '}{direct ? 'per direct' : k.mode === 'minder' ? `(klaargezet; de app voert het uit direct na de verlenging op ${nl(a.date)})` : `per ${nl(a.date || s.commitmentEnd)}; tot dan betaalt de klant door`}.</span>
              {perStuk(s) != null && <em>{eur(perStuk(s) * weg(s))} p/m</em>}
            </div>);
        })}
        <Msg kind="info">Dit gaat echt naar Pax8. De app leest daarna in Pax8 na of de opzegging is vastgelegd en toont alles onder Pax8 &gt; Abonnementen &gt; Wat er nog gaat gebeuren. Een opzegging terugdraaien kan alleen in de Pax8-portal; klaargezette verlagingen annuleer je in de app.</Msg>
      </div>}
      <div className="foot"><button className="btn" onClick={() => (stap === 2 ? setStap(1) : close(null))}>{stap === 2 ? 'Terug' : 'Annuleren'}</button>
        {stap === 1 ? <Btn v="p" disabled={!geldig} onClick={() => setStap(2)}>Verder ({gekozen.length})</Btn> : <Btn v="d" icon={Trash2} onClick={uitvoeren}>Doorgeven aan Pax8</Btn>}</div>
    </>);
}

// Lijst met klaargezette verlagingen (Pax8 > Abonnementen)
export function Gepland({ ver }) {
  const [d, setD] = useState(null);
  const laad = () => api('px.inkoop.gepland', {}, { quiet: true }).then((r) => setD(r.planned)).catch(() => setD([]));
  useEffect(() => { laad(); }, [ver]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d || !d.length) return null;
  const weg = async (x) => { if (await act('px.inkoop.gepland.weg', { key: x.key }, { msg: 'Annuleren...' })) laad(); };
  return (
    <div className="oz-gepland">
      <b><Clock size={15} /> Klaargezet: {d.length} verlaging(en) na de verlenging</b>
      {d.map((x) => <div key={x.key}><span>{kort(x.product)} bij {x.company}: van {x.from} naar {x.to}, na {nl(x.due)} <small>(door {x.by})</small></span><Btn s onClick={() => weg(x)}>Annuleren</Btn></div>)}
    </div>);
}

// Alles wat nog gaat gebeuren met Pax8-abonnementen (Pax8 > Abonnementen, bovenaan)
const dagenNog = (d) => Math.max(0, Math.round((new Date(`${d}T12:00:00`) - new Date()) / 86400000));
export function Toekomst({ ver, compact }) {
  const [d, setD] = useState(null);
  const laad = () => api('px.inkoop.toekomst', {}, { quiet: true }).then(setD).catch(() => setD({ ending: [], unconfirmed: [], reductions: [], contract: [] }));
  useEffect(() => { laad(); }, [ver]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null;
  const { ending = [], unconfirmed = [], reductions = [], contract = [] } = d;
  if (!ending.length && !unconfirmed.length && !reductions.length && !contract.length) return null;
  const annuleer = async (x) => { if (await act('px.inkoop.gepland.weg', { key: x.key }, { msg: 'Annuleren...' })) laad(); };
  const STAND = {
    wacht: (x) => <span className="tk-stand wacht"><Clock size={13} />Wacht op de verlenging. De app geeft het door tussen {nl(x.from)} en {nl(x.until)}.</span>,
    nu: (x) => <span className="tk-stand nu"><RefreshCw size={13} />Wordt nu doorgegeven (tot en met {nl(x.until)}).{x.lastError ? ` Laatste poging ${x.lastTry}: ${x.lastError}` : ''}</span>,
    'te-laat': (x) => <span className="tk-stand laat"><XCircle size={13} />Niet gelukt voor {nl(x.until)}{x.lastError ? ` (${x.lastError})` : ''}. Pas het aantal zelf aan in Pax8 en annuleer dit dan.</span>,
  };
  return (
    <div className={`tk-blok${compact ? ' compact' : ''}`}>
      <div className="tk-kop"><CalendarClock size={17} /><b>Wat er nog gaat gebeuren</b><span>alles wat al is doorgegeven en op een latere datum ingaat</span></div>
      {ending.length > 0 && <div className="tk-groep">
        <div className="tk-gkop"><XCircle size={15} />Loopt af <em>{ending.length}</em><span>Opgezegd en nog actief tot de einddatum. Zo staat het in Pax8; tot die dag betaalt de klant door.</span></div>
        {ending.map((s) => (
          <div key={s.id} className="tk-rij">
            <span className="tk-wat"><b>{kort(s.product)}</b><small>{s.company} · {s.qty} licentie{s.qty === 1 ? '' : 's'}{s.by ? ` · opgezegd door ${s.by}` : ''}</small></span>
            <span className="tk-datum"><b>{nl(s.endingOn)}</b><small>nog {dagenNog(s.endingOn)} dagen</small></span>
            <span className="tk-ok" title="De einddatum staat zo in Pax8"><CheckCircle2 size={14} />vastgelegd in Pax8</span>
          </div>))}
      </div>}
      {unconfirmed.length > 0 && <div className="tk-groep let">
        <div className="tk-gkop"><AlertTriangle size={15} />Nog niet zichtbaar in Pax8 <em>{unconfirmed.length}</em><span>Doorgegeven, maar Pax8 laat (nog) geen einddatum zien. De app kijkt elke 30 minuten opnieuw; staat het er na een dag nog niet, controleer het dan in Pax8.</span></div>
        {unconfirmed.map((x) => (
          <div key={`${x.id}${x.at}`} className="tk-rij">
            <span className="tk-wat"><b>{kort(x.product)}</b><small>{x.company} · {x.qty} licentie{x.qty === 1 ? '' : 's'} · door {x.by} op {x.at}</small></span>
            <span className="tk-datum"><b>{nl(x.date)}</b><small>gevraagd</small></span>
            <span className="tk-let"><AlertTriangle size={14} />niet bevestigd</span>
          </div>))}
      </div>}
      {reductions.length > 0 && <div className="tk-groep">
        <div className="tk-gkop"><Clock size={15} />Klaargezet: minder licenties na de verlenging <em>{reductions.length}</em><span>Pax8 kan een verlaging niet vooruit plannen. De app geeft hem zelf door direct na de verlenging, en controleert daarna in Pax8 of het nieuwe aantal klopt. Dit gebeurt zolang iemand met Pax8-rechten de app open heeft.</span></div>
        {reductions.map((x) => (
          <div key={x.key} className={`tk-rij st-${x.state}`}>
            <span className="tk-wat"><b>{kort(x.product)}</b><small>{x.company} · van {x.from} naar {x.to} ({x.from - x.to} eraf) · door {x.by}</small>{STAND[x.state]?.(x)}</span>
            <span className="tk-datum"><b>{nl(x.due)}</b><small>verlenging</small></span>
            <Btn s onClick={() => annuleer(x)}>Annuleren</Btn>
          </div>))}
      </div>}
      {contract.length > 0 && <div className="tk-groep">
        <div className="tk-gkop"><FileText size={15} />Contract in Autotask wordt aangepast <em>{contract.length}</em><span>Bij een opzegging per einde termijn blijft de licentie tot die dag op het contract; daarna haalt de app hem eraf (en zet het bij de maandwijzigingen).</span></div>
        {contract.map((x) => (
          <div key={x.key} className="tk-rij">
            <span className="tk-wat"><b>{x.klant}</b><small>{(x.lines || []).map((l) => `${l.delta > 0 ? '+' : ''}${l.delta} ${kort(l.productName)}`).join(', ')}</small></span>
            <span className="tk-datum"><b>{nl(x.due)}</b><small>nog {dagenNog(x.due)} dagen</small></span>
          </div>))}
      </div>}
    </div>);
}
