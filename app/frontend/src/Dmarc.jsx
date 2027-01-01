// E-mailbeveiliging (DMARC via EasyDMARC): alle klanten en domeinen in één overzicht, problemen in gewone taal,
// falende afzenders per domein en een PDF-rapportage per klant.
import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, XCircle, Building2, ChevronDown, ChevronRight, Copy, FileText, Info, KeyRound, MailCheck, RefreshCw, Search, ShieldCheck, Ticket, Users } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { zetTab } from './store.jsx';
import { naarM365 } from './koppelingen.js';
import { nieuwTicketSnel } from './SnelTicket.jsx';
import { Btn, Card, Chip, Loading, SearchBox, Tabs, csv } from './ui.jsx';
import { Avatar, Hero, Kpi, Samenvatting, TeDoen } from './Rijk.jsx';

const Inky = lazy(() => import('./Inky.jsx'));

const ST = { ok: ['In orde', 'g'], warn: ['Aandacht', 'o'], err: ['Actie nodig', 'r'] };
const REC = { valid: ['In orde', 'g'], warning: ['Waarschuwing', 'o'], 'no-record': ['Ontbreekt', 'r'], unknown: ['Onbekend', 'mu'] };
const POL = { reject: 'g', quarantine: 'g', none: 'o', missing: 'r' };
const nl = (n) => (n || 0).toLocaleString('nl-NL');
const pc = (v) => `${String(v).replace('.', ',')}%`;
// Geslaagd/gefaald als één gesplitste balk met percentages en aantallen.
function Verdeling({ passed, failed, pct, breed }) {
  const tot = (passed || 0) + (failed || 0);
  if (!tot || pct == null) {
    return (
      <span className="hint" style={{ margin: 0 }} title="EasyDMARC heeft in deze periode geen DMARC-rapporten ontvangen voor deze domeinen. Meestal staat in het DMARC-record (rua=mailto:...) nog niet het rapportadres van EasyDMARC, of er wordt (bijna) niet gemaild vanaf het domein.">
        geen rapporten ontvangen <small>(controleer rua in het DMARC-record)</small></span>);
  }
  const fout = Math.round((100 - pct) * 10) / 10;
  return (
    <div style={{ minWidth: breed ? 320 : 220 }}>
      <div style={{ display: 'flex', height: breed ? 14 : 10, borderRadius: 6, overflow: 'hidden', background: 'var(--bg)' }}>
        <i style={{ width: `${pct}%`, background: 'var(--gr)' }} title={`${nl(passed)} geslaagd`} />
        <i style={{ width: `${fout}%`, background: 'var(--rd)' }} title={`${nl(failed)} gefaald`} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 12.5, marginTop: 3 }}>
        <span style={{ color: 'var(--gr)' }}><b>{pc(pct)}</b> geslaagd <span className="hint">({nl(passed)})</span></span>
        <span style={{ color: fout ? 'var(--rd)' : 'var(--mu)' }}><b>{pc(fout)}</b> gefaald <span className="hint">({nl(failed)})</span></span>
      </div>
    </div>);
}
const balk = (v) => (v == null ? <span className="hint">-</span> : (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
    <span className="bar" style={{ width: 70, minWidth: 70 }}><i style={{ width: `${v}%`, background: v >= 95 ? 'var(--gr)' : v >= 80 ? 'var(--or)' : 'var(--rd)' }} /></span>
    <b style={{ fontSize: 12.5 }}>{v}%</b></span>));

// E-mailbeveiliging: tabblad EasyDMARC (uitgaand: DMARC) en INKY (inkomend: spam/phishing)
export default function EmailBeveiliging() {
  const [tab, setTab] = useState(() => localStorage.getItem('m365.mailbev') || 'easydmarc');
  const kies = (k) => { setTab(k); localStorage.setItem('m365.mailbev', k); };
  return (
    <div className="klanten breed">
      <Tabs value={tab} onChange={kies} tabs={[['easydmarc', 'EasyDMARC (uitgaand)', MailCheck], ['inky', 'INKY (inkomend)', ShieldCheck]]} />
      <div style={{ marginTop: 10 }}>
        {tab === 'inky' ? <Suspense fallback={<Loading text="INKY openen..." />}><Inky /></Suspense> : <Dmarc />}
      </div>
    </div>);
}

// Korte titel per soort probleem (h_dmarc._domein: code) en de volgorde in 'Wat moet er gebeuren'
const TITEL = { dmarc: 'Geen DMARC-record', spf: 'Geen SPF-record', falen: 'Mail faalt DMARC', beleid: 'DMARC aanscherpen', dkim: 'DKIM aanzetten', dkimwarn: 'DKIM controleren', spfwarn: 'SPF-record verbeteren',
  rua: 'Geen DMARC-rapporten', verif: 'Domein verifiëren in EasyDMARC' };
const VOLG = ['dmarc', 'spf', 'falen', 'beleid', 'dkim', 'dkimwarn', 'spfwarn', 'rua', 'verif'];
const GEEN_ACTIE = ['basis', 'erft'];   // alleen uitleg bij het domein, niets te doen
const LVL = { err: 0, warn: 1, info: 2 };
const kopieer = (t) => navigator.clipboard.writeText(t).then(() => toast('Gekopieerd.', 'g')).catch(() => toast('Kopiëren lukte niet.', 'e'));
const afzenders = (o, x, dagen) => openModal(() => (
  <><h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Users size={18} />Wie faalt er? {x.domain}</h3>
    <div className="hint" style={{ marginTop: 0 }}>{o.name} · laatste {dagen} dagen · {nl(x.failed)} van {nl(x.volume)} berichten haalden DMARC niet</div>
    <Domein x={x} dagen={dagen} direct /></>), { wide: true });

function Dmarc() {
  const [d, setD] = useState(null);
  const [dagen, setDagen] = useState(30);
  const [filter, setFilter] = useState('alle');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState({});
  const [instellen, setInstellen] = useState(false);
  const timer = useRef(null);
  const bezig = useRef(0);   // mislukte pogingen op rij terwijl het ophalen nog loopt
  const laad = async (fresh, dg = dagen) => {
    clearTimeout(timer.current);
    try {
      const x = await api('dm.overzicht', { fresh: !!fresh, days: dg }, { quiet: true });
      setD(x);
      bezig.current = x.busy ? 1 : 0;
      if (x.busy) timer.current = setTimeout(() => laad(false, dg), 2000);
    } catch (e) {
      if (bezig.current && bezig.current < 6) {   // een hapering tijdens het ophalen: blijven vragen, anders blijft het scherm op 'Bezig' staan
        bezig.current += 1;
        timer.current = setTimeout(() => laad(false, dg), 4000);
        return;
      }
      bezig.current = 0;
      toast(e.message, 'e');
      setD((o) => (o?.configured ? { ...o, busy: false, error: e.message } : { configured: false, problem: e.message }));
    }
  };
  useEffect(() => { laad(false); return () => clearTimeout(timer.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const orgs = useMemo(() => (d && d.orgs ? d.orgs.filter((o) => (filter === 'err' ? o.status === 'err' : filter === 'warn' ? o.status === 'warn' : filter === 'ok' ? o.status === 'ok' : true))
    .filter((o) => !q || `${o.name} ${o.domains.map((x) => x.domain).join(' ')}`.toLowerCase().includes(q.toLowerCase())) : []), [d, filter, q]);
  // Alle acties over alle klanten en domeinen, belangrijkste eerst
  const acties = useMemo(() => (d?.orgs || []).flatMap((o) => o.domains.flatMap((x) => x.problems.filter((p) => p.code && !GEEN_ACTIE.includes(p.code)).map((p) => ({
    key: `${o.id}|${x.domain}|${p.code}`, level: p.level, code: p.code, org: o.name,
    titel: p.code === 'falen' && x.failPct != null ? `${pc(x.failPct)} van de mail faalt DMARC` : TITEL[p.code] || p.text,
    waar: `${o.name} · ${x.domain}`, tekst: p.text, actie: p.action,
    knoppen: [
      p.code === 'falen' && { l: 'Wie faalt er?', icon: Users, onClick: () => afzenders(o, x, d.days) },
      (p.code === 'dkim' || p.code === 'dkimwarn') && { l: 'DKIM in Microsoft 365', icon: KeyRound, title: 'Opent Bedreigingsbeheer > DKIM bij deze klant', onClick: () => { zetTab('bedreiging', 'dkim'); naarM365({ company: o.name, email: `postmaster@${x.domain}`, view: 'bedreiging' }); } },
      (p.code === 'dmarc' || p.code === 'spf' || p.code === 'beleid') && { l: 'Kopiëren', icon: Copy, onClick: () => kopieer(p.action) },
      { l: 'Ticket', icon: Ticket, title: 'Nieuw ticket voor deze klant, ingevuld', onClick: () => nieuwTicketSnel({ klant: o.name, soort: 'service',
        titel: `E-mailbeveiliging: ${(p.code === 'falen' ? 'falende mail' : TITEL[p.code] || 'DMARC').toLowerCase()} ${x.domain}`.slice(0, 250),
        tekst: `${p.text}\n\nTe doen: ${p.action}\n\nBron: EasyDMARC (laatste ${d.days} dagen).` }) },
    ] }))))
    .sort((a, b) => LVL[a.level] - LVL[b.level] || VOLG.indexOf(a.code) - VOLG.indexOf(b.code) || a.org.localeCompare(b.org, 'nl')), [d]);

  if (!d) return <Loading text="E-mailbeveiliging openen..." />;
  if (!d.configured && d.problem && !instellen) {
    return <div><Msg kind="warn">{d.problem}</Msg><Btn icon={RefreshCw} onClick={() => { setD(null); laad(true); }}>Opnieuw proberen</Btn></div>;
  }
  if (!d.configured || instellen) {
    if (!d.admin || !instellen) return <div><Msg kind="info">E-mailbeveiliging is nog niet gekoppeld aan EasyDMARC. De directie koppelt dit bij Instellingen &gt; E-mailbeveiliging.</Msg></div>;
    return <div><Koppeling ingesteld={d.configured} onKlaar={() => { setInstellen(false); laad(true); }} onTerug={d.configured ? () => setInstellen(false) : null} /></div>;
  }
  const alle = d.orgs || [];
  const doms = alle.flatMap((o) => o.domains.map((x) => ({ ...x, org: o.name })));
  const tel = (k) => alle.filter((o) => o.status === k).length;
  const totVol = alle.reduce((a, o) => a + (o.volume || 0), 0);
  const totOk = alle.reduce((a, o) => a + (o.passed || 0), 0);
  const totFout = alle.reduce((a, o) => a + (o.failed || 0), 0);
  const gemComp = totOk + totFout ? Math.round(totOk / (totOk + totFout) * 1000) / 10 : null;
  const gemFout = gemComp == null ? null : Math.round((100 - gemComp) * 10) / 10;
  const telCode = (c) => acties.filter((a) => a.code === c).length;
  const klaarVoorAanscherpen = doms.filter((x) => x.problems.some((p) => p.code === 'beleid' && /^Klaar/.test(p.action || ''))).length;
  const ergste = [...doms].filter((x) => x.failed).sort((a, b) => b.failed - a.failed)[0];
  const regels = [
    `${alle.length} klanten met ${doms.length} domeinen in EasyDMARC: ${tel('err') ? `${tel('err')} met actie nodig, ` : ''}${tel('warn') ? `${tel('warn')} met aandachtspunten, ` : ''}${tel('ok')} helemaal in orde.`,
    totVol ? `In de laatste ${d.days} dagen is er ${nl(totVol)} keer gemaild uit naam van deze domeinen; ${pc(gemComp)} haalde de DMARC-controle, ${nl(totFout)} berichten niet.${ergste ? ` De meeste falende mail komt van ${ergste.domain} (${ergste.org}, ${nl(ergste.failed)} berichten).` : ''}` : null,
    [telCode('dmarc') && `${telCode('dmarc')} domein(en) zonder DMARC`, telCode('spf') && `${telCode('spf')} zonder SPF`, telCode('beleid') && `${telCode('beleid')} nog op alleen monitoren${klaarVoorAanscherpen ? ` (${klaarVoorAanscherpen} klaar om aan te scherpen)` : ''}`,
      telCode('dkim') && `${telCode('dkim')} zonder DKIM`].filter(Boolean).join(', ').replace(/^(.)/, (m) => m.toUpperCase()).replace(/(.+)$/, '$1.') || null,
  ];
  const rapport = async (o) => { await act('dm.rapport', { orgId: o.id }, { msg: `Rapport voor ${o.name} opstellen...` }); };
  const export_ = () => csv(`dmarc-overzicht-${new Date().toISOString().slice(0, 10)}.csv`, [
    ['Klant', 'Domein', 'Status', 'Beleid', 'Geslaagd %', 'Gefaald %', 'Geslaagd (berichten)', 'Gefaald (berichten)', 'Berichten', 'SPF', 'DKIM', 'DMARC', 'SPF geslaagd %', 'DKIM geslaagd %', 'Problemen', 'Te doen'],
    ...alle.flatMap((o) => o.domains.map((x) => [o.name, x.domain, ST[x.status][0], x.policyText, x.compliance ?? '', x.failPct ?? '', x.passed || 0, x.failed || 0, x.volume, x.spf, x.dkim, x.dmarc, x.spfPass ?? '', x.dkimPass ?? '',
      x.problems.map((p) => p.text).join(' | '), x.problems.map((p) => p.action).filter(Boolean).join(' | ')]))]);
  const kiesFilter = (k) => setFilter(filter === k ? 'alle' : k);

  return (
    <div>
      <Hero icon={MailCheck} titel="EasyDMARC: uitgaande mail" sub={<>{d.busy ? `Bezig met ophalen... ${d.done} van ${d.total || '?'} klanten` : `Bijgewerkt om ${d.at}`} · mag er namens het domein gemaild worden, en wordt misbruik tegengehouden? · laatste {d.days} dagen</>}
        acties={<><select value={dagen} onChange={(e) => { setDagen(+e.target.value); laad(true, +e.target.value); }} style={{ width: 'auto' }}>
            {[7, 30, 90].map((n) => <option key={n} value={n}>Laatste {n} dagen</option>)}</select>
          <Btn s onClick={export_}>CSV</Btn>
          <Btn s icon={RefreshCw} disabled={d.busy} onClick={() => laad(true)}>{d.busy ? 'Bezig...' : 'Vernieuwen'}</Btn></>}>
        <Kpi icon={XCircle} n={tel('err')} l="Klanten: actie nodig" s="geen DMARC/SPF of veel falende mail" k={tel('err') ? 'r' : 'g'} on={filter === 'err'} onClick={() => kiesFilter('err')} />
        <Kpi icon={AlertTriangle} n={tel('warn')} l="Klanten: aandacht" s="bijv. DMARC nog op monitoren" k={tel('warn') ? 'o' : 'g'} on={filter === 'warn'} onClick={() => kiesFilter('warn')} />
        <Kpi icon={CheckCircle2} n={tel('ok')} l="Klanten in orde" s={`${alle.length} klanten · ${doms.length} domeinen`} k="g" on={filter === 'ok'} onClick={() => kiesFilter('ok')} />
        <Kpi icon={ShieldCheck} n={gemComp == null ? '-' : pc(gemComp)} l="Geslaagd (alle mail)" s={`${nl(totOk)} van ${nl(totVol)} berichten`} k="g" />
        <Kpi icon={MailCheck} n={gemFout == null ? '-' : pc(gemFout)} l="Gefaald (alle mail)" s={`${nl(totFout)} berichten haalden DMARC niet`} k={gemFout == null ? 'c' : gemFout <= 5 ? 'g' : gemFout <= 20 ? 'o' : 'r'} />
      </Hero>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {d.busy && !alle.length ? <Loading text="Klanten en domeinen ophalen bij EasyDMARC..." /> : <>
        <Samenvatting icon={Info} regels={regels} k={tel('err') ? 'r' : tel('warn') ? 'o' : 'g'} />
        <TeDoen items={acties} leeg="Niets te doen: alle domeinen zijn goed ingesteld." />
      </>}

      <div className="cd-balk">
        <div className="ts-zoek cd-zoek"><Search size={15} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Zoek klant of domein..." /></div>
        <div className="rk-pills" style={{ margin: 0 }}>{[['alle', 'Alle klanten'], ['err', 'Actie nodig'], ['warn', 'Aandacht'], ['ok', 'In orde']].map(([k, l]) => <button type="button" key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}</div>
        <span className="hint" style={{ margin: '0 0 0 auto' }}>{orgs.length} klant(en) · klik open voor de domeinen</span>
      </div>
      <div className="cd-lijst">
        {orgs.map((o) => {
          const isOpen = open[o.id];
          return (
            <div key={o.id} className={`cd-kaart bk-kaart b-${o.status}${isOpen ? ' open' : ''}`}>
              <div className="cd-rij" onClick={() => setOpen((x) => ({ ...x, [o.id]: !x[o.id] }))}>
                <Avatar t={o.name} />
                <span className="cd-naam"><b>{o.name}</b>
                  <small>{o.domains.length} domein{o.domains.length === 1 ? '' : 'en'}{o.counts.err ? ` · ${o.counts.err} actie nodig` : ''}{o.counts.warn ? ` · ${o.counts.warn} aandacht` : ''}</small>
                  {o.error && <small style={{ color: 'var(--rd)' }}>{o.error}</small>}</span>
                <span className="bk-status"><Chip k={ST[o.status][1]}>{ST[o.status][0]}</Chip></span>
                <span className="dm-kaart-verd"><Verdeling passed={o.passed} failed={o.failed} pct={o.compliance} /></span>
                <span className="bk-acties" onClick={(e) => e.stopPropagation()}><Btn s icon={FileText} onClick={() => rapport(o)}>Rapport (PDF)</Btn></span>
                {isOpen ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
              </div>
              {isOpen && <div className="cd-detail">
                {o.domains.map((x) => <Domein key={x.domain} x={x} dagen={d.days} />)}
                {!o.domains.length && <div className="hint">Geen domeinen bij deze klant in EasyDMARC.</div>}</div>}
            </div>);
        })}
        {!orgs.length && <div className="rk-leeg"><MailCheck size={34} /><b>Geen klanten in deze selectie</b><span>Kies een ander filter of wis het zoeken.</span></div>}
        <div className="hint"><b>Geslaagd</b> = mail die de DMARC-controle haalt (SPF of DKIM klopt en hoort bij het afzenderdomein). <b>Gefaald</b> = mail uit naam van het domein die de controle niet haalt: een eigen dienst die niet goed is ingesteld, of iemand die het domein misbruikt (spoofing). Klik een klant open voor de domeinen; "Wie faalt er?" laat zien welke afzender het is.</div>
      </div>
    </div>
  );
}

function Domein({ x, dagen, direct = false }) {
  const [afz, setAfz] = useState(null);
  const [laden, setLaden] = useState(false);
  const toon = async () => {
    setLaden(true);
    try { setAfz(await api('dm.afzenders', { domain: x.domain, days: dagen }, { quiet: true })); } catch (e) { setAfz({ error: e.message, senders: [] }); }
    setLaden(false);
  };
  useEffect(() => { if (direct) toon(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (direct) {
    return afz ? <Afzenders afz={afz} /> : <Loading text="Afzenders ophalen bij EasyDMARC..." />;
  }
  return (
    <div className="card" style={{ margin: '10px 0 0', boxShadow: 'none' }}>
      <div className="headrow">
        <div className="m"><h3 style={{ margin: 0 }}>{x.domain} <Chip k={ST[x.status][1]}>{ST[x.status][0]}</Chip>{x.type === 'parked' && <Chip k="mu">geparkeerd</Chip>}</h3>
          <div className="btns" style={{ marginTop: 6 }}>
            <Chip k={POL[x.policy] || 'mu'}>DMARC: {x.policyText}{x.inherited ? ` (via ${x.inherited})` : ''}</Chip>
            {['spf', 'dkim'].map((k) => <Chip key={k} k={(REC[x[k]] || ['', 'mu'])[1]}>{k.toUpperCase()}: {(REC[x[k]] || [x[k]])[0]}</Chip>)}
          </div>
          {x.volume > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 24, alignItems: 'flex-start', marginTop: 10 }}>
              <div><div className="hint" style={{ margin: '0 0 3px' }}>DMARC ({nl(x.volume)} berichten)</div><Verdeling passed={x.passed} failed={x.failed} pct={x.compliance} breed /></div>
              <div><div className="hint" style={{ margin: '0 0 3px' }}>SPF geslaagd</div>{balk(x.spfPass)}</div>
              <div><div className="hint" style={{ margin: '0 0 3px' }}>DKIM geslaagd</div>{balk(x.dkimPass)}</div>
            </div>)}
        </div>
        {x.volume > 0 && (x.compliance ?? 100) < 100 && !afz && <Btn s icon={Users} onClick={toon} disabled={laden}>{laden ? 'Ophalen...' : 'Wie faalt er?'}</Btn>}
      </div>
      {x.problems.map((p, i) => (
        <div key={i} style={{ display: 'flex', gap: 6, fontSize: 13, marginTop: 6, color: p.level === 'err' ? 'var(--rd)' : p.level === 'warn' ? 'var(--or)' : 'var(--mu)' }}>
          <AlertTriangle size={14} style={{ flex: 'none', marginTop: 2 }} /><span>{p.text}{p.action && <><br /><span style={{ color: 'var(--navy)' }}><b>Te doen:</b> {p.action}</span></>}</span></div>))}
      {!x.problems.length && <div className="hint" style={{ marginBottom: 0 }}><CheckCircle2 size={13} style={{ verticalAlign: -2, color: 'var(--gr)' }} /> Alles in orde: DMARC houdt misbruik tegen en SPF/DKIM kloppen.</div>}
      {afz && <Afzenders afz={afz} />}
    </div>
  );
}

function Afzenders({ afz }) {
  return (
    <div style={{ marginTop: 10 }}>
      {afz.error && <Msg kind="warn">{afz.error}</Msg>}
      {afz.partial && <Msg kind="warn">Niet alle rapportregels konden worden opgehaald; de aantallen zijn een ondergrens. Kies een kortere periode voor het hele beeld.</Msg>}
      {!afz.error && !afz.senders.length && <Msg kind="ok">Geen falende afzenders gevonden in deze periode.</Msg>}
      {afz.senders.length > 0 && (
        <table>
          <thead><tr><th>Afzender (dienst/server)</th><th className="r">Berichten</th><th>Waarom faalt het</th><th>Details</th></tr></thead>
          <tbody>{afz.senders.map((s) => (
            <tr key={s.name}><td><b>{s.name}</b></td><td className="r">{s.count.toLocaleString('nl-NL')}</td><td><small>{s.reason}</small></td>
              <td><small className="hint">{[...s.ips, ...s.countries].join(', ')}{s.from.length ? ` · ${s.from.join(', ')}` : ''}</small></td></tr>))}</tbody>
        </table>)}
      {afz.senders.length > 0 && <div className="hint">{afz.senders[0].advice}</div>}
    </div>);
}

// Instellingen > E-mailbeveiliging
export function DmarcKoppeling() {
  const [d, setD] = useState(null);
  const laad = () => api('dm.status', {}, { quiet: true }).then(setD).catch((e) => setD({ problem: e.message }));
  useEffect(() => { laad(); }, []);
  return d ? <>{d.problem && <Msg kind="warn">{d.problem}</Msg>}<Koppeling ingesteld={!!d.configured} onKlaar={laad} onTerug={null} /></> : <Loading text="Koppeling ophalen..." />;
}

function Koppeling({ ingesteld, onKlaar, onTerug }) {
  const [a, setA] = useState('');
  const [b, setB] = useState('');
  const opslaan = async () => {
    if (!a || !b) return toast('Vul beide velden in.', 'e');
    if (await act('dm.keys.set', { a, b }, { msg: 'Verbinding met EasyDMARC testen...' })) onKlaar();
  };
  return (
    <>
      <div className="headrow"><h2 style={{ margin: 0 }}>E-mailbeveiliging: koppeling</h2>{onTerug && <Btn s onClick={onTerug}>Terug naar overzicht</Btn>}</div>
      <Card title="EasyDMARC" icon={KeyRound} right={ingesteld ? <Chip k="g">gekoppeld</Chip> : <Chip k="mu">niet gekoppeld</Chip>}>
        <div className="hint" style={{ marginTop: 0 }}>Maak in EasyDMARC (Account Console &gt; API Client management) een API-client aan en vul Client-ID en secret in. Ze worden eerst getest en daarna gedeeld met alle Justdata-collega's (alleen jij kunt ze wijzigen).</div>
        <div className="row">
          <div><label className="f">Client-ID</label><input type="password" autoComplete="off" value={a} onChange={(e) => setA(e.target.value)} placeholder={ingesteld ? '(ongewijzigd)' : ''} /></div>
          <div><label className="f">Client secret</label><input type="password" autoComplete="off" value={b} onChange={(e) => setB(e.target.value)} /></div>
        </div>
        <div className="btns" style={{ marginTop: 10 }}><Btn v={ingesteld ? '' : 'p'} onClick={opslaan}>{ingesteld ? 'Vervangen' : 'Testen en koppelen'}</Btn>
          {ingesteld && <Btn v="dl" onClick={async () => { if (await ask('EasyDMARC-koppeling verwijderen voor iedereen?', 'Verwijderen', true)) { await act('dm.keys.delete', {}); onKlaar(); } }}>Verwijderen</Btn>}</div>
      </Card>
    </>
  );
}

