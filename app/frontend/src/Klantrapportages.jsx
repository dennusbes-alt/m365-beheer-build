// Klantrapportages (Management, alleen directie, v2.99): per klant rapporten over een maand, kwartaal, halfjaar of jaar.
// Elk onderdeel los te bekijken en als PDF te exporteren, onderdelen samen te voegen tot bundels, en per klant automatisch
// per periode te mailen aan een contactpersoon (backend h_klantrapportage.py, planner elke 15 minuten).
import { useEffect, useRef, useState } from 'react';
import { CalendarClock, CheckCircle2, Copy, FileText, Layers, Mail, Pause, Pencil, Play, Plus, RefreshCw, Search, Send, Trash2 } from 'lucide-react';
import { act, api } from './api.js';
import { ask, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading, MeerMenu } from './ui.jsx';
import { nl } from './Grafiek.jsx';
import Schrijfhulp from './Schrijfhulp.jsx';

const lees = (k, s) => { try { return localStorage.getItem(k) || s; } catch { return s; } };
const zet = (k, v) => { try { localStorage.setItem(k, String(v)); } catch { /* geen opslag */ } };
const FREQ = { M: 'Elke maand', K: 'Elk kwartaal', H: 'Elk halfjaar', J: 'Elk jaar' };
const uur = (h) => nl(h, h && h % 1 ? 1 : 0);

// Kerncijfers per onderdeel voor het voorbeeld in het scherm (de PDF heeft er meer).
function Cijfers({ k, x }) {
  const t = [];
  const z = (l, n, s) => t.push([l, n, s]);
  if (k === 'tickets') { z('Binnengekomen', nl(x.kpi.created), `vorige periode ${nl(x.prev.created)}`); z('Opgelost', nl(x.kpi.completed), `${nl(x.kpi.open)} nog open`); z('Uren', uur(x.kpi.hours)); z('Binnen een dag', x.kpi.within1 == null ? '-' : `${x.kpi.within1}%`); }
  if (k === 'projecten') { z('Lopend', nl(x.kpi.active)); z('Afgerond', nl(x.kpi.completed)); z('Uren', uur(x.kpi.hours)); z('Over einddatum', nl(x.kpi.late)); }
  if (k === 'apparaten') { z('Apparaten', nl(x.kpi.total)); z('Werkplekken', nl(x.kpi.workstations)); z('Servers', nl(x.kpi.servers)); z('Langer dan 30 dagen offline', nl(x.kpi.stale)); }
  if (k === 'backup') { z('Systemen', nl(x.kpi.total)); z('In orde', nl(x.kpi.ok)); z('Aandacht', nl(x.kpi.warn)); z('Niet gelukt', nl(x.kpi.err)); }
  if (k === 'beveiliging') {
    if (x.av) z('Beschermd (antivirus)', `${nl(x.av.protectedPct || 0)}%`, `${nl(x.av.geen + x.av.verouderd)} zonder`);
    if (x.patch) z('Bijgewerkt', `${nl(x.patch.okPct || 0)}%`, `${nl(x.patch.achter)} achter`);
    if (x.edr) z('Datto EDR', nl(x.edr.devices), `${nl(x.edr.openAlerts)} open meldingen`);
    if (x.siem) z('SIEM-gebeurtenissen', nl(x.siem.total), `${nl(x.siem.critical)} belangrijk`);
    if (x.darkweb) z('Dark web-lekken', nl(x.darkweb.found), `${nl(x.darkweb.high)} met wachtwoord`);
    if (x.email) z('DMARC', x.email.pct == null ? '-' : `${nl(x.email.pct)}%`, 'e-mail echt en veilig');
  }
  if (k === 'm365') { z('Licenties', nl(x.kpi.bought)); z('In gebruik', nl(x.kpi.assigned)); z('Gebruikers', nl(x.kpi.users), `${nl(x.kpi.actief + x.kpi.nieuw)} actief`); z('Mogelijk minder', nl(x.kpi.saving)); }
  if (k === 'bullphish') { z('Deelnemers', nl(x.kpi.users || 0)); z('Training afgerond', `${nl(x.kpi.completionRate || 0)}%`); z('Klikratio', `${nl(x.kpi.clickRate || 0)}%`); z('Extra aandacht', nl(x.kpi.riskUsers || 0)); }
  return <div className="rp-cijfers">{t.map(([l, n, s]) => <div key={l}><span>{l}</span><b>{n}</b>{s && <small>{s}</small>}</div>)}</div>;
}

function KlantKiezer({ opties, bedrijf, onKies }) {
  const [zoek, setZoek] = useState('');
  const [gevonden, setGevonden] = useState(null);
  const tm = useRef(null);
  const zoeken = (q) => {
    setZoek(q);
    clearTimeout(tm.current);
    if (q.trim().length < 2) { setGevonden(null); return; }
    tm.current = setTimeout(() => api('mg.kwartalen', { q }, { quiet: true }).then((x) => setGevonden(x.companies)).catch(() => {}), 350);
  };
  const lijst = gevonden || opties?.companies || [];
  return (
    <>
      <select value={bedrijf ? String(bedrijf.id) : ''} onChange={(e) => { const b = lijst.find((x) => String(x.id) === e.target.value); if (b) { onKies(b); setGevonden(null); setZoek(''); } }}>
        <option value="" disabled>{gevonden ? `${gevonden.length} gevonden, kies een klant` : 'Kies een klant'}</option>
        {bedrijf && !lijst.some((x) => x.id === bedrijf.id) && <option value={String(bedrijf.id)}>{bedrijf.name}</option>}
        {lijst.map((b) => <option key={b.id} value={String(b.id)}>{b.name}</option>)}
      </select>
      <div style={{ position: 'relative' }}>
        <Search size={15} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--mu)' }} />
        <input value={zoek} onChange={(e) => zoeken(e.target.value)} placeholder="Andere klant zoeken" style={{ paddingLeft: 32 }} />
      </div>
    </>);
}

function PeriodeKiezer({ opties, soort, setSoort, periode, setPeriode }) {
  return (
    <>
      <select value={soort} onChange={(e) => { setSoort(e.target.value); setPeriode((opties.periods[e.target.value][1] || opties.periods[e.target.value][0]).key); }} style={{ minWidth: 0 }}>
        {Object.entries(opties.kinds).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <select value={periode} onChange={(e) => setPeriode(e.target.value)} style={{ minWidth: 0 }}>
        {(opties.periods[soort] || []).map((q) => <option key={q.key} value={q.key}>{q.label}{q.current ? ' (lopend)' : ''}</option>)}
      </select>
    </>);
}

function Onderdelen({ opties, delen, setDelen }) {
  const zet1 = (k) => setDelen(delen.includes(k) ? delen.filter((x) => x !== k) : opties.parts.map((o) => o.key).filter((x) => x === k || delen.includes(x)));
  return (
    <div className="rp-delen">
      {opties.parts.map((o) => (
        <button type="button" key={o.key} className={'rp-deel' + (delen.includes(o.key) ? ' aan' : '')} onClick={() => zet1(o.key)} aria-pressed={delen.includes(o.key)}>
          <span className="rp-vink">{delen.includes(o.key) && <CheckCircle2 size={15} />}</span>
          <span><b>{o.label}</b><small>{o.desc}</small></span>
        </button>))}
    </div>);
}

export default function Klantrapportages({ tabs }) {
  const [opties, setOpties] = useState(null);
  const [w, setW] = useState(() => lees('rp.w', 'maken'));
  const [plan, setPlan] = useState(null);   // bewerken of nieuw (vooringevuld)
  const laadOpties = () => api('mg.rp.opties', {}, { quiet: true }).then(setOpties).catch((e) => toast(e.message, 'e'));
  useEffect(() => { laadOpties(); }, []);
  const kiesW = (x) => { if (x !== w) laadOpties(); setW(x); zet('rp.w', x); };   // verversen: een collega kan intussen iets hebben gepland
  const naarPlan = (p) => { setPlan(p); kiesW('planning'); };
  return (
    <>
      <div className="mg-hero">
        <div className="mg-top">
          <div><h2>Klantrapportages</h2>
            <div className="mg-sub">Rapporten voor de klant per maand, kwartaal, halfjaar of jaar. Elk onderdeel los als PDF, samengevoegd als bundel, of automatisch per e-mail.</div></div>
        </div>
        {tabs}
        <div className="rp-wissel">
          <button type="button" className={w === 'maken' ? 'aan' : ''} onClick={() => kiesW('maken')}><FileText size={15} />Rapport maken</button>
          <button type="button" className={w === 'bundels' ? 'aan' : ''} onClick={() => kiesW('bundels')}><Layers size={15} />Bundels{opties ? ` (${opties.bundles.length})` : ''}</button>
          <button type="button" className={w === 'planning' ? 'aan' : ''} onClick={() => kiesW('planning')}><CalendarClock size={15} />Automatisch versturen{opties ? ` (${opties.plans.length})` : ''}</button>
        </div>
      </div>
      {!opties ? <Loading text="Klanten en instellingen ophalen..." />
        : opties.configured === false ? <div className="mg-kaart"><div className="hint">{opties.error ? `De klantenlijst uit Autotask is nu niet op te halen: ${opties.error}` : 'Autotask is niet gekoppeld.'}</div></div>
          : w === 'bundels' ? <Bundels opties={opties} setOpties={setOpties} />
            : w === 'planning' ? <Planning opties={opties} setOpties={setOpties} herlaad={laadOpties} plan={plan} setPlan={setPlan} />
              : <Maken opties={opties} setOpties={setOpties} naarPlan={naarPlan} />}
    </>);
}

// ================================================================ rapport maken en bekijken
function Maken({ opties, setOpties, naarPlan }) {
  const [bedrijf, setBedrijf] = useState(() => { try { return JSON.parse(lees('rp.klant', 'null')); } catch { return null; } });
  const [soort, setSoort] = useState(() => lees('rp.soort', 'K'));
  const [periode, setPeriode] = useState(() => (opties.periods[lees('rp.soort', 'K')][1] || opties.periods.K[1]).key);
  const [delen, setDelen] = useState(() => { try { return JSON.parse(lees('rp.delen', 'null')) || opties.parts.map((o) => o.key); } catch { return opties.parts.map((o) => o.key); } });
  const [d, setD] = useState(null);
  const [laden, setLaden] = useState(false);
  const [bundel, setBundel] = useState('');
  useEffect(() => { zet('rp.soort', soort); }, [soort]);
  useEffect(() => { zet('rp.delen', JSON.stringify(delen)); }, [delen]);
  const kies = (b) => { setBedrijf(b); zet('rp.klant', JSON.stringify(b)); setD(null); };
  const laad = async (fresh = false) => {
    if (!bedrijf || !delen.length) return;
    setLaden(true);
    try { setD(await api('mg.rp.data', { companyId: bedrijf.id, company: bedrijf.name, period: periode, parts: delen, fresh }, { quiet: true })); } catch (e) { toast(e.message, 'e'); }
    setLaden(false);
  };
  const titel = bundel ? opties.bundles.find((b) => b.id === bundel)?.name : '';
  const pdf = (parts, t) => act('mg.rp.pdf', { companyId: bedrijf.id, company: bedrijf.name, period: periode, parts, title: t || '' }, { msg: 'Rapport opstellen...' });
  const kiesBundel = (id) => { setBundel(id); const b = opties.bundles.find((x) => x.id === id); if (b) { setDelen(b.parts); setD(null); } };
  const alsBundel = async () => {
    const naam = await openModal((close) => <NaamVraag close={close} />);
    if (!naam) return;
    const r = await act('mg.rp.bundel.opslaan', { name: naam, parts: delen });
    if (r) { setOpties({ ...opties, bundles: r.bundles }); setBundel(r.id); toast('Bundel opgeslagen.'); }
  };
  const per = d?.period;
  return (
    <>
      <div className="mg-kaart rp-maak">
        <div className="mg-kies" style={{ margin: 0 }}>
          <KlantKiezer opties={opties} bedrijf={bedrijf} onKies={kies} />
          <PeriodeKiezer opties={opties} soort={soort} setSoort={setSoort} periode={periode} setPeriode={setPeriode} />
          <select value={bundel} onChange={(e) => (e.target.value ? kiesBundel(e.target.value) : setBundel(''))} style={{ minWidth: 0 }}>
            <option value="">Eigen keuze onderdelen</option>
            {opties.bundles.map((b) => <option key={b.id} value={b.id}>Bundel: {b.name}</option>)}
          </select>
        </div>
        <Onderdelen opties={opties} delen={delen} setDelen={(x) => { setDelen(x); setBundel(''); setD(null); }} />
        <div className="btns" style={{ marginTop: 12 }}>
          <Btn v="p" icon={FileText} disabled={!bedrijf || !delen.length || laden} onClick={() => laad(false)}>{laden ? 'Ophalen...' : 'Rapport bekijken'}</Btn>
          <Btn icon={FileText} disabled={!bedrijf || !delen.length} onClick={() => pdf(delen, titel)}>Direct als PDF</Btn>
          <MeerMenu s={false} items={[
            { icon: Layers, label: 'Als bundel opslaan', disabled: !delen.length || !!bundel, onClick: alsBundel },
            { icon: CalendarClock, label: 'Automatisch versturen', disabled: !bedrijf || !delen.length, onClick: () => naarPlan({ companyId: bedrijf.id, company: bedrijf.name, kind: soort, bundleId: bundel, parts: bundel ? [] : delen, day: 3, active: true, sender: 'servicedesk' }) },
          ]} />
        </div>
      </div>
      {!bedrijf ? <div className="mg-kaart mg-leeg"><FileText size={42} /><div>Kies hierboven een klant, een periode en de onderdelen.</div></div>
        : laden && !d ? <Loading text="Gegevens van de klant ophalen..." />
          : d && (
            <>
              <div className="rp-kop">
                <div><h3>{d.company.name}</h3><span>{per.label[0].toUpperCase() + per.label.slice(1)}{per.range !== per.label ? ` · ${per.range}` : ''}{per.current ? ' (lopend)' : ''} · opgehaald {d.at}</span></div>
                <div className="btns" style={{ margin: 0 }}>
                  <Btn icon={RefreshCw} onClick={() => laad(true)} disabled={laden}>Vernieuwen</Btn>
                  <Btn v="p" icon={FileText} onClick={() => pdf(d.order, titel)}>PDF met alle {d.order.length} onderdelen</Btn>
                </div>
              </div>
              {d.order.map((k) => {
                const x = d.parts[k] || {};
                return (
                  <div key={k} className={'mg-kaart rp-blok' + (x.none ? ' leeg' : '')}>
                    <h3><span>{d.labels[k]}</span>{!x.none && <Btn s icon={FileText} onClick={() => pdf([k])}>PDF van dit onderdeel</Btn>}</h3>
                    {x.none ? <div className="hint" style={{ margin: 0 }}>{x.none}</div> : <>
                      <Cijfers k={k} x={x} />
                      {(x.summary || []).length > 0 && <ul className="rp-zinnen">{x.summary.map((s) => <li key={s}>{s}</li>)}</ul>}
                      {x.note && <div className="hint" style={{ margin: '6px 0 0' }}>{x.note}</div>}
                    </>}
                  </div>);
              })}
            </>)}
    </>);
}

function NaamVraag({ close, start = '' }) {
  const [n, setN] = useState(start);
  return (
    <div className="modal-body">
      <h3>Bundel opslaan</h3>
      <label className="f">Naam van de bundel</label>
      <input autoFocus value={n} onChange={(e) => setN(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && n.trim() && close(n.trim())} placeholder="Bijv. Maandrapportage beveiliging" style={{ width: '100%' }} />
      <div className="btns" style={{ marginTop: 14 }}><Btn v="p" disabled={!n.trim()} onClick={() => close(n.trim())}>Opslaan</Btn><Btn onClick={() => close(null)}>Annuleren</Btn></div>
    </div>);
}

// ================================================================ bundels
function Bundels({ opties, setOpties }) {
  const [bw, setBw] = useState(null);
  const lab = Object.fromEntries(opties.parts.map((o) => [o.key, o.label]));
  const opslaan = async () => {
    const r = await act('mg.rp.bundel.opslaan', { id: bw.std ? '' : bw.id, name: bw.name, parts: bw.parts, intro: bw.intro });
    if (r) { setOpties({ ...opties, bundles: r.bundles }); setBw(null); toast('Bundel opgeslagen.'); }
  };
  const weg = async (b) => {
    if (!(await ask(`Bundel "${b.name}" verwijderen?`, 'Verwijderen', true))) return;
    const r = await act('mg.rp.bundel.weg', { id: b.id });
    if (r) setOpties({ ...opties, bundles: r.bundles });
  };
  return (
    <>
      <div className="mg-kaart">
        <h3><span><Layers size={17} />Rapportagebundels</span><Btn s v="p" icon={Plus} onClick={() => setBw({ id: '', name: '', parts: ['tickets'], intro: '' })}>Nieuwe bundel</Btn></h3>
        <p className="mg-uitleg">Een bundel is een vaste combinatie van onderdelen (bijv. een maandrapport met tickets en beveiliging). Gebruik hem bij 'Rapport maken' of bij automatisch versturen.
          De tekst bij een bundel komt in de e-mail aan de klant, tenzij de planning een eigen tekst heeft.</p>
        <div className="rp-bundels">
          {opties.bundles.map((b) => (
            <div key={b.id} className="rp-bundel">
              <div className="rp-bundel-kop"><b>{b.name}</b>{b.std && <Chip k="mu">voorbeeld</Chip>}</div>
              <div className="rp-chips">{b.parts.map((p) => <Chip key={p} k="b">{lab[p]}</Chip>)}</div>
              {b.intro && <p className="hint" style={{ margin: '6px 0 0' }}>{b.intro}</p>}
              <div className="btns" style={{ margin: '8px 0 0' }}>
                <Btn s icon={Pencil} onClick={() => setBw({ ...b, intro: b.intro || '' })}>Bewerken</Btn>
                <Btn s icon={Copy} onClick={() => setBw({ ...b, id: '', std: false, name: `${b.name} (kopie)`, intro: b.intro || '' })}>Kopiëren</Btn>
                {!b.std && <Btn s icon={Trash2} onClick={() => weg(b)}>Verwijderen</Btn>}
              </div>
            </div>))}
        </div>
      </div>
      {bw && (
        <div className="mg-kaart">
          <h3><span>{bw.id && !bw.std ? `Bundel bewerken: ${bw.name}` : 'Nieuwe bundel'}</span></h3>
          {bw.std && <div className="hint">Dit is een voorbeeldbundel; opslaan maakt er een eigen bundel van.</div>}
          <label className="f">Naam</label>
          <input value={bw.name} onChange={(e) => setBw({ ...bw, name: e.target.value })} placeholder="Bijv. Maandrapportage" style={{ width: '100%', maxWidth: 420 }} />
          <label className="f">Onderdelen</label>
          <Onderdelen opties={opties} delen={bw.parts} setDelen={(x) => setBw({ ...bw, parts: x })} />
          <label className="f">Tekst in de e-mail (optioneel)</label>
          <textarea rows={4} value={bw.intro} onChange={(e) => setBw({ ...bw, intro: e.target.value })} style={{ width: '100%' }}
            placeholder="Bijv. Hierbij ontvangt u het maandoverzicht van uw IT-omgeving. In de bijlage ziet u ..." />
          <Schrijfhulp tekst={bw.intro} soort="klant" onVervang={(v) => setBw({ ...bw, intro: v })} />
          <div className="btns" style={{ marginTop: 12 }}><Btn v="p" disabled={!bw.name.trim() || !bw.parts.length} onClick={opslaan}>Opslaan</Btn><Btn onClick={() => setBw(null)}>Annuleren</Btn></div>
        </div>)}
    </>);
}

// ================================================================ automatisch versturen
function Planning({ opties, setOpties, herlaad, plan, setPlan }) {
  const lab = Object.fromEntries(opties.parts.map((o) => [o.key, o.label]));
  const bundelNaam = (p) => (p.bundleId ? (opties.bundles.find((b) => b.id === p.bundleId)?.name || 'Bundel (verwijderd)') : (p.parts || []).map((x) => lab[x]).join(', '));
  const zetPlannen = (plans) => setOpties({ ...opties, plans });
  const sturen = async (p, test) => {
    if (!test && !(await ask(`Het rapport over de laatst afgeronde periode nu versturen aan ${p.to.join(', ')}?`, 'Versturen'))) return;
    const r = await act('mg.rp.plan.nu', { id: p.id, test }, { msg: test ? 'Proefrapport maken en naar jou sturen...' : 'Rapport maken en versturen...' });
    if (r) { toast(test ? `Proef verstuurd naar ${r.to.join(', ')} (${r.period}).` : `Verstuurd naar ${r.to.join(', ')} (${r.period}).`); if (!test) herlaad(); }
  };
  const aanUit = async (p) => {
    const r = await act('mg.rp.plan.opslaan', { ...p, to: p.to.join(', '), cc: (p.cc || []).join(', '), active: !p.active });
    if (r) zetPlannen(r.plans);
  };
  const weg = async (p) => {
    if (!(await ask(`De automatische rapportage voor ${p.company} stoppen en verwijderen?`, 'Verwijderen', true))) return;
    const r = await act('mg.rp.plan.weg', { id: p.id });
    if (r) zetPlannen(r.plans);
  };
  const lijst = [...opties.plans].sort((a, b) => (a.company || '').localeCompare(b.company || ''));
  return (
    <>
      {plan && <PlanForm opties={opties} start={plan} klaar={(plans) => { if (plans) zetPlannen(plans); setPlan(null); }} />}
      <div className="mg-kaart">
        <h3><span><CalendarClock size={17} />Automatisch versturen</span>{!plan && <Btn s v="p" icon={Plus} onClick={() => setPlan({ kind: 'M', day: 3, active: true, sender: 'servicedesk', bundleId: opties.bundles[0]?.id || '', parts: [] })}>Nieuwe planning</Btn>}</h3>
        <p className="mg-uitleg">Na afloop van elke periode maakt de app het rapport en mailt het als PDF aan de contactpersoon, met een nette e-mail.
          Dat gebeurt door een app van een collega met een Justdata-login die op dat moment openstaat (elk kwartier gekeken, één keer per periode).
          Afzender: {opties.sender ? <b>{opties.sender}</b> : 'jouw eigen postvak (er is geen servicedeskpostvak ingesteld)'}; antwoorden van de klant gaan naar het servicedeskpostvak.</p>
        {!lijst.length ? <div className="hint" style={{ margin: 0 }}>Nog geen automatische rapportages. Maak er een met 'Nieuwe planning' of via 'Rapport maken'.</div> : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%' }} className="rp-plannen">
              <thead><tr><th>Klant</th><th>Rapport</th><th>Hoe vaak</th><th>Aan</th><th>Volgende</th><th>Laatst verstuurd</th><th /></tr></thead>
              <tbody>
                {lijst.map((p) => (
                  <tr key={p.id} className={p.active ? '' : 'rustig'}>
                    <td><b>{p.company}</b>{!p.active && <> <Chip k="mu">gepauzeerd</Chip></>}</td>
                    <td>{p.title || bundelNaam(p)}{p.title && <div className="hint" style={{ margin: 0 }}>{bundelNaam(p)}</div>}</td>
                    <td>{FREQ[p.kind]}<div className="hint" style={{ margin: 0 }}>op dag {p.day} na afloop</div></td>
                    <td>{p.contactName && <div>{p.contactName}</div>}<span className="hint" style={{ margin: 0 }}>{p.to.join(', ')}</span></td>
                    <td>{p.next}</td>
                    <td>{p.lastSent ? <>{p.lastSent}<div className="hint" style={{ margin: 0 }}>{p.lastSentPeriod}</div></> : '-'}
                      {p.lastError && <div style={{ color: 'var(--rd)', fontSize: 12 }}>{p.lastError}</div>}</td>
                    <td><div className="btns" style={{ margin: 0, flexWrap: 'nowrap' }}>
                      <Btn s icon={Pencil} onClick={() => setPlan(p)} title="Bewerken" />
                      <Btn s icon={Mail} onClick={() => sturen(p, true)} title="Proef naar mijzelf sturen" />
                      <Btn s icon={Send} onClick={() => sturen(p, false)} title="Nu versturen (laatst afgeronde periode)" />
                      <Btn s icon={p.active ? Pause : Play} onClick={() => aanUit(p)} title={p.active ? 'Pauzeren' : 'Hervatten'} />
                      <Btn s icon={Trash2} onClick={() => weg(p)} title="Verwijderen" />
                    </div></td>
                  </tr>))}
              </tbody>
            </table>
          </div>)}
      </div>
    </>);
}

function PlanForm({ opties, start, klaar }) {
  const [v, setV] = useState({ title: '', message: '', contactId: null, contactName: '', ...start,
    to: Array.isArray(start.to) ? start.to.join(', ') : (start.to || ''), cc: Array.isArray(start.cc) ? start.cc.join(', ') : (start.cc || '') });
  const [contacten, setContacten] = useState(null);
  const z = (k) => (e) => setV({ ...v, [k]: e?.target ? (e.target.type === 'checkbox' ? e.target.checked : e.target.value) : e });
  const bedrijf = v.companyId != null ? { id: v.companyId, name: v.company } : null;
  useEffect(() => {
    if (v.companyId == null) { setContacten(null); return; }
    setContacten(null);
    api('at.contacten', { companyId: v.companyId, companyName: v.company }, { quiet: true }).then((r) => setContacten(r.contacts || [])).catch(() => setContacten([]));
  }, [v.companyId]); // eslint-disable-line react-hooks/exhaustive-deps
  const kiesContact = (id) => {
    const c = (contacten || []).find((x) => String(x.id) === String(id));
    setV({ ...v, contactId: c ? c.id : null, contactName: c ? c.name : '', to: c?.email || v.to });
  };
  const eigen = !v.bundleId;
  const opslaan = async () => {
    const r = await act('mg.rp.plan.opslaan', { ...v, parts: eigen ? v.parts : [] });
    if (r) { toast('Planning opgeslagen.'); klaar(r.plans); }
  };
  const voorbeeld = async () => {
    const b = opties.bundles.find((x) => x.id === v.bundleId);
    const r = await api('mg.rp.mailvoorbeeld', { company: v.company, contactName: v.contactName, message: v.message || b?.intro || '', title: v.title || b?.name || '', kind: v.kind, parts: eigen ? v.parts : b?.parts || [] }, { quiet: true }).catch((e) => toast(e.message, 'e'));
    if (r) openModal((close) => (
      <div className="modal-body">
        <h3>Voorbeeld e-mail</h3>
        <div className="hint" style={{ margin: '0 0 8px' }}>Onderwerp: <b>{r.subject}</b> · met het rapport als PDF-bijlage</div>
        <iframe title="Voorbeeld e-mail" srcDoc={r.html} sandbox="" style={{ width: '100%', height: 520, border: '1px solid var(--bd)', borderRadius: 6, background: '#f1f5f9' }} />
        <div className="foot"><Btn onClick={() => close()}>Sluiten</Btn></div>
      </div>), { wide: true });
  };
  const klopt = v.companyId != null && v.to.trim() && (v.bundleId || (v.parts || []).length);
  const bundel = opties.bundles.find((x) => x.id === v.bundleId);
  return (
    <div className="mg-kaart rp-planform">
      <h3><span><CalendarClock size={17} />{v.id ? `Planning bewerken: ${v.company}` : 'Nieuwe automatische rapportage'}</span></h3>
      <div className="rp-grid">
        <div>
          <label className="f">Klant</label>
          <div className="mg-kies" style={{ margin: 0 }}><KlantKiezer opties={opties} bedrijf={bedrijf} onKies={(b) => setV({ ...v, companyId: b.id, company: b.name, contactId: null, contactName: '', to: '' })} /></div>
          <label className="f">Contactpersoon van de klant</label>
          <select value={v.contactId != null ? String(v.contactId) : ''} onChange={(e) => kiesContact(e.target.value)} disabled={!contacten} style={{ width: '100%' }}>
            <option value="">{v.companyId == null ? 'Kies eerst een klant' : !contacten ? 'Contactpersonen ophalen...' : 'Kies een contactpersoon (of vul hieronder een adres in)'}</option>
            {(contacten || []).map((c) => <option key={c.id} value={c.id}>{c.name}{c.email ? ` (${c.email})` : ' (geen e-mail)'}</option>)}
          </select>
          <label className="f">Aan (e-mailadres)</label>
          <input value={v.to} onChange={z('to')} placeholder="naam@klant.nl" style={{ width: '100%' }} />
          <label className="f">Kopie aan (optioneel)</label>
          <input value={v.cc} onChange={z('cc')} placeholder="Meerdere adressen scheiden met een komma" style={{ width: '100%' }} />
        </div>
        <div>
          <label className="f">Hoe vaak</label>
          <div className="mg-kies" style={{ margin: 0 }}>
            <select value={v.kind} onChange={z('kind')}>{Object.entries(FREQ).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
            <select value={v.day} onChange={(e) => setV({ ...v, day: Number(e.target.value) })} title="Dag van de maand na afloop van de periode">
              {Array.from({ length: 28 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>op dag {n} na afloop</option>)}
            </select>
          </div>
          <div className="hint" style={{ margin: '4px 0 0' }}>Bijv. elk kwartaal op dag 3: het rapport over juli t/m september gaat op 3 oktober (vanaf 08:00) de deur uit.</div>
          <label className="f">Rapport</label>
          <select value={v.bundleId || ''} onChange={(e) => setV({ ...v, bundleId: e.target.value, parts: e.target.value ? [] : (v.parts?.length ? v.parts : ['tickets']) })} style={{ width: '100%' }}>
            {opties.bundles.map((b) => <option key={b.id} value={b.id}>Bundel: {b.name}</option>)}
            <option value="">Eigen keuze onderdelen</option>
          </select>
          {bundel && <div className="rp-chips" style={{ marginTop: 6 }}>{bundel.parts.map((p) => <Chip key={p} k="b">{opties.parts.find((o) => o.key === p)?.label}</Chip>)}</div>}
          <label className="f">Titel (optioneel)</label>
          <input value={v.title} onChange={z('title')} placeholder={bundel?.name || `${opties.kinds[v.kind]}rapportage`} style={{ width: '100%' }} />
          <label className="f">Afzender</label>
          <select value={v.sender || 'servicedesk'} onChange={z('sender')} style={{ width: '100%' }}>
            <option value="servicedesk">Servicedeskpostvak{opties.sender ? ` (${opties.sender})` : ' (niet ingesteld: dan jouw postvak)'}</option>
            <option value="ik">Mijn eigen postvak{opties.me ? ` (${opties.me})` : ''}</option>
          </select>
        </div>
      </div>
      {eigen && <><label className="f">Onderdelen</label><Onderdelen opties={opties} delen={v.parts || []} setDelen={(x) => setV({ ...v, parts: x })} /></>}
      <label className="f">Persoonlijke tekst in de e-mail (optioneel)</label>
      <textarea rows={4} value={v.message} onChange={z('message')} style={{ width: '100%' }}
        placeholder={bundel?.intro || 'Leeg = een standaardtekst: "Hierbij ontvangt u de ... van Justdata over ... In de bijlage leest u ..."'} />
      <Schrijfhulp tekst={v.message} soort="klant" onVervang={(t) => setV({ ...v, message: t })} />
      <Check checked={v.active !== false} onChange={(x) => setV({ ...v, active: x })}>Actief (uitvinken = gepauzeerd)</Check>
      <div className="btns" style={{ marginTop: 12 }}>
        <Btn v="p" disabled={!klopt} onClick={opslaan}>Opslaan</Btn>
        <Btn icon={Mail} onClick={voorbeeld} disabled={v.companyId == null}>Voorbeeld e-mail</Btn>
        <Btn onClick={() => klaar(null)}>Annuleren</Btn>
      </div>
      {!v.id && <div className="hint" style={{ margin: '8px 0 0' }}>De al afgeronde periode wordt niet alsnog verstuurd; gebruik daarvoor na het opslaan de knop 'Nu versturen'.</div>}
    </div>);
}

