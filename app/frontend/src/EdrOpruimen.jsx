// Bewaking > Datto EDR > Opruimen: apparaten die niet meer in Datto RMM staan of lang niet gezien zijn. De collega kiest de reden(en),
// vinkt aan wat weg mag en laat de rest staan. Verwijderen (directie en sales) gaat via edr.opruimen, zie h_edropruim.py.
import { useEffect, useState } from 'react';
import { Clock, Download, Laptop, PartyPopper, Server, Trash2, Unlink, Wifi } from 'lucide-react';
import { act, api } from './api.js';
import { askType, Msg, toast } from './overlays.jsx';
import { Btn, Chip, csv, Leeg, Loading, SearchBox, Vernieuw } from './ui.jsx';
import { Hero } from './Rijk.jsx';

const DAGEN = [30, 60, 90, 120, 180, 365];
const STIL_NA = 30;    // tot 30 dagen stil haalt Datto de agent van de computer, daarna kan alleen de regel uit de lijst (zelfde grens als de backend)
const PORTIE = 25;     // per keer verwijderen: zo zie je de voortgang en duurt geen enkele aanvraag te lang
const isServer = (x) => /server/i.test(x.os || '');
const vanComputer = (x) => (x.seenDays == null ? x.active : x.seenDays < STIL_NA);
const dagTekst = (n) => (n == null ? 'laatst gezien onbekend' : n === 0 ? 'vandaag gezien' : n === 1 ? '1 dag niet gezien' : `${n} dagen niet gezien`);
const aantal = (n) => `${n} ${n === 1 ? 'apparaat' : 'apparaten'}`;

async function verwijderen(lijst) {
  const n = lijst.length;
  const per = {};
  lijst.forEach((x) => { per[x.klant] = (per[x.klant] || 0) + 1; });
  const klanten = Object.entries(per).sort((a, b) => b[1] - a[1]);
  const wat = n <= 20 ? lijst.map((x) => x.hostname).join(', ')
    : `Bij ${klanten.length} klant(en): ${klanten.slice(0, 12).map(([k, a]) => `${k} (${a})`).join(', ')}${klanten.length > 12 ? ` en nog ${klanten.length - 12} klant(en)` : ''}`;
  const agentEraf = lijst.filter(vanComputer);
  const uitLijst = n - agentEraf.length;
  const servers = lijst.filter(isServer);
  const namen = (l) => `${l.slice(0, 10).map((x) => x.hostname).join(', ')}${l.length > 10 ? ` en nog ${l.length - 10}` : ''}`;
  const tekst = [`${aantal(n)} verwijderen uit Datto EDR?`, wat,
    uitLijst > 0 && `${aantal(uitLijst)} ${uitLijst === 1 ? 'is' : 'zijn'} ${STIL_NA} dagen of langer stil: direct weg uit Datto EDR, de licentie komt vrij.`,
    agentEraf.length > 0 && `Let op: ${aantal(agentEraf.length)} ${agentEraf.length === 1 ? 'is' : 'zijn'} de laatste ${STIL_NA} dagen nog gezien (${namen(agentEraf)}). Daar haalt Datto EDR de beveiliging van de computer af zodra die aan staat.`,
    servers.length > 0 && `Let op: hier ${servers.length === 1 ? 'zit een server' : `zitten ${servers.length} servers`} bij: ${namen(servers)}.`,
    'Dit is niet terug te draaien.'].filter(Boolean).join('\n\n');
  if (!await askType(tekst, 'VERWIJDER', 'Verwijderen')) return null;
  const uit = { gone: [], requested: [], errors: [], stop: false };
  for (let i = 0; i < n; i += PORTIE) {
    // eslint-disable-next-line no-await-in-loop
    const r = await act('edr.opruimen', { ids: lijst.slice(i, i + PORTIE).map((x) => x.id), more: i + PORTIE < n, before: { gone: uit.gone.length, requested: uit.requested.length } },
      { msg: n > PORTIE ? `Verwijderen uit Datto EDR: ${i} van ${n}...` : 'Verwijderen uit Datto EDR...' });
    if (!r) { uit.stop = true; break; }   // de foutmelding staat al op het scherm
    uit.gone.push(...r.gone); uit.requested.push(...r.requested); uit.errors.push(...r.errors);
  }
  return uit;
}

export default function EdrOpruimen({ kop, openApparaat }) {
  const [d, setD] = useState(null);
  const [q, setQ] = useState('');
  const [geenRmm, setGeenRmm] = useState(true);
  const [oud, setOud] = useState(true);
  const [dagen, setDagen] = useState(90);
  const [metServers, setMetServers] = useState(false);
  const [sel, setSel] = useState(() => new Set());
  const [magWeg, setMagWeg] = useState(false);
  const [bezig, setBezig] = useState(false);
  const laad = (freshRmm) => api('edr.apparaten', { fresh: true, freshRmm: !!freshRmm }, { quiet: true }).then((x) => { setD(x); return x; })
    .catch((e) => { setD((o) => ({ ...(o || {}), devices: o?.devices || [], error: e.message })); return null; });
  useEffect(() => {
    laad(true);
    api('app.rol', {}, { quiet: true }).then((x) => setMagWeg(!!(x?.admin || x?.sales))).catch(() => {});
  }, []);
  if (!d) return <div className="klanten breed"><h2 style={{ margin: '0 0 8px' }}>Datto EDR</h2>{kop}<Loading text="Datto EDR vergelijken met Datto RMM..." /></div>;
  if (d.configured === false) return <div className="klanten breed"><h2>Datto EDR</h2><Msg kind="info">Datto EDR is nog niet gekoppeld (Instellingen &gt; Datto EDR).</Msg></div>;

  const alle = (d.devices || []).filter((x) => x.id);
  const isWeg = (x) => x.inRmm === false;
  const isOud = (x) => x.seenDays != null && x.seenDays >= dagen;   // geen datum van Datto: nooit op grond van tijd voorstellen
  const past = (x) => (geenRmm && isWeg(x)) || (oud && isOud(x));
  // Reden om een apparaat niet mee te nemen met 'alles selecteren'; zelf aanvinken kan wel
  const twijfel = (x) => (x.elders ? `Er staat nog een computer met deze naam in Datto RMM, bij ${x.elders}`
    : x.inRmm && x.rmm && x.rmm.seenDays != null && x.rmm.seenDays < STIL_NA && isOud(x) ? 'Datto RMM ziet deze computer nog wel: kijk eerst of EDR daar kapot is'
      : '');
  const kandidaten = alle.filter(past);
  const zoek = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const getoond = kandidaten.filter((x) => (metServers || !isServer(x)) && zoek.every((w) => `${x.hostname} ${x.klant} ${x.ip} ${x.os}`.toLowerCase().includes(w)));
  const servers = kandidaten.filter(isServer).length;
  const veilig = getoond.filter((x) => !twijfel(x) && !x.marked);
  const overgeslagen = getoond.length - veilig.length;
  const alles = veilig.length > 0 && veilig.every((x) => sel.has(x.id));
  const gekozen = getoond.filter((x) => sel.has(x.id));   // alleen wat in beeld is, gaat weg
  const groepen = {};
  getoond.forEach((x) => { (groepen[x.klant] = groepen[x.klant] || []).push(x); });
  const namen = Object.keys(groepen).sort((a, b) => a.localeCompare(b, 'nl'));
  const vink = (ids, aan) => setSel((s) => { const n = new Set(s); ids.forEach((i) => { if (aan) n.add(i); else n.delete(i); }); return n; });
  const anders = (fn) => { setSel(new Set()); fn(); };   // een andere keuze begint met een lege selectie
  const tel = (f) => alle.filter(f).length;

  const weg = async () => {
    const ids = new Set(gekozen.map((x) => x.id));
    setBezig(true);
    try {
      const r = await act('edr.apparaten', { fresh: true, freshRmm: true }, { msg: 'Laatste stand ophalen uit Datto EDR en Datto RMM...' });
      if (!r) return;
      setD(r);
      const nu = (r.devices || []).filter((x) => ids.has(x.id));
      const lijst = nu.filter(past);
      if (nu.length > lijst.length) toast(`${aantal(nu.length - lijst.length)} intussen weer gezien of terug in Datto RMM: blijft staan.`);
      if (!lijst.length) { setSel(new Set()); return; }
      const uit = await verwijderen(lijst);
      if (!uit) return;
      setSel(new Set());
      const na = await laad(false);
      const nog = new Set((na?.devices || []).map((x) => x.id));
      const echtWeg = uit.gone.filter((i) => !nog.has(i)).length;
      if (na && echtWeg < uit.gone.length) toast(`${aantal(uit.gone.length - echtWeg)} staat nog in Datto EDR. Klik over een paar minuten op Vernieuwen.`, 'e');
      if (uit.errors.length) toast(`${uit.errors.length} niet gelukt: ${uit.errors.slice(0, 5).join('; ')}`, 'e');
    } finally { setBezig(false); }
  };
  const exporteer = () => csv(`edr-opruimen-${new Date().toISOString().slice(0, 10)}.csv`, [['Klant', 'Computer', 'In Datto RMM', 'Laatst gezien door EDR', 'Dagen niet gezien', 'Besturingssysteem', 'IP', 'Let op'],
    ...getoond.map((x) => [x.klant, x.hostname, x.inRmm == null ? 'onbekend' : x.inRmm ? 'ja' : 'nee', x.lastSeen || 'onbekend', x.seenDays ?? '', x.os, x.ip, twijfel(x)])]);
  const tegel = (I, n, l, sub, aan, klik) => (
    <button type="button" className={'db-tegel' + (aan ? ' on' : '')} onClick={klik}><I size={20} /><b>{n}</b><span>{l}</span><small>{sub}</small></button>);

  return (
    <div className="klanten breed">
      <Hero icon={Trash2} titel="Datto EDR · Opruimen" sub={`Apparaten die niet meer in Datto RMM staan of lang niet gezien zijn. Jij kiest wat weg mag.${d.at ? ` Bijgewerkt ${d.at}.` : ''}`}
        acties={<Vernieuw onClick={() => { setSel(new Set()); return laad(true); }} />}>
        {tegel(Unlink, d.rmmOk ? tel(isWeg) : '?', 'Niet in Datto RMM', geenRmm && !oud ? 'alleen deze getoond' : 'klik: alleen deze', geenRmm && !oud, () => anders(() => { setGeenRmm(true); setOud(geenRmm && !oud); }))}
        {tegel(Clock, tel(isOud), 'Lang niet gezien', oud && !geenRmm ? 'alleen deze getoond' : `${dagen} dagen of langer`, oud && !geenRmm, () => anders(() => { setOud(true); setGeenRmm(oud && !geenRmm); }))}
        <div className="db-tegel" style={{ cursor: 'default' }}><Wifi size={20} /><b>{d.rmmOk ? tel((x) => isWeg(x) && x.seenDays === 0) : '?'}</b><span>Niet in RMM, wel vandaag gezien</span></div>
        <div className="db-tegel" style={{ cursor: 'default' }}><Laptop size={20} /><b>{alle.length}</b><span>Alle apparaten in EDR</span></div>
      </Hero>
      {kop}
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.rmmOk && !d.error && <Msg kind="warn">Datto RMM gaf geen apparatenlijst. De app kan nu niet zien wat niet meer in RMM staat; alleen &quot;lang niet gezien&quot; werkt. Klik op Vernieuwen om het opnieuw te proberen.</Msg>}
      <div className="card rmm-opruim">
        <div className="m"><b>Wat wil je opruimen?</b>
          <div className="hint" style={{ margin: 0 }}>{aantal(getoond.length)} bij {namen.length} klant(en).{!metServers && servers > 0 ? ` ${servers} server(s) staan er niet bij.` : ''}</div></div>
        <label><input type="checkbox" checked={geenRmm} disabled={!d.rmmOk} onChange={(e) => anders(() => setGeenRmm(e.target.checked))} /> Niet meer in Datto RMM</label>
        <label><input type="checkbox" checked={oud} onChange={(e) => anders(() => setOud(e.target.checked))} /> Niet gezien in</label>
        <label><select aria-label="Aantal dagen niet gezien" value={dagen} disabled={!oud} onChange={(e) => anders(() => setDagen(Number(e.target.value)))}>{DAGEN.map((n) => <option key={n} value={n}>{n === 365 ? '1 jaar' : `${n} dagen`}</option>)}</select></label>
        <label><input type="checkbox" checked={metServers} onChange={(e) => anders(() => setMetServers(e.target.checked))} /> Ook servers</label>
        <Btn s icon={Download} disabled={!getoond.length} onClick={exporteer}>CSV</Btn>
      </div>
      <SearchBox value={q} onChange={(w) => anders(() => setQ(w))} placeholder="Zoek computer, klant, IP of besturingssysteem..." />
      {getoond.length > 0 && <div className="btns sdq-bulk" style={{ alignItems: 'center', marginTop: 8 }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, margin: 0 }}><input type="checkbox" checked={alles} disabled={!veilig.length} onChange={(e) => (e.target.checked ? vink(veilig.map((x) => x.id), true) : setSel(new Set()))} /> Alles selecteren ({veilig.length})</label>
        {overgeslagen > 0 && <span className="hint" style={{ margin: 0 }}>{aantal(overgeslagen)} overgeslagen (met een opmerking of al aangevraagd); die kun je zelf aanvinken.</span>}
        {gekozen.length > 0 && <><b>{gekozen.length} gekozen</b>
          {magWeg ? <Btn s v="d" icon={Trash2} disabled={bezig} onClick={weg}>Verwijderen uit Datto EDR</Btn> : <span className="hint" style={{ margin: 0 }}>Verwijderen kan alleen de directie of sales.</span>}
          <button type="button" className="linkknop" onClick={() => setSel(new Set())}>selectie wissen</button></>}
      </div>}
      <div className="mk-groepen" style={{ marginTop: 8, maxHeight: 'none' }}>
        {namen.map((n) => {
          const g = groepen[n];
          return (
            <div key={n} className="mk-groep">
              <label className="mk-kop" style={{ margin: 0 }}>
                <input type="checkbox" title="Alle apparaten van deze klant selecteren" checked={g.every((x) => sel.has(x.id))} onChange={(e) => vink(g.map((x) => x.id), e.target.checked)} />
                <b>{n}</b><span className="hint" style={{ margin: 0 }}>{aantal(g.length)}</span>
              </label>
              <div className="list" style={{ border: 0, borderRadius: 0, margin: 0 }}>{[...g].sort((a, b) => (b.seenDays ?? 1e6) - (a.seenDays ?? 1e6)).map((x) => {
                const t = twijfel(x);
                return (
                  <label key={x.id} className="li" style={{ margin: 0, fontWeight: 'inherit' }}>
                    <input type="checkbox" checked={sel.has(x.id)} onChange={(e) => vink([x.id], e.target.checked)} />
                    {isServer(x) ? <Server size={15} /> : <Laptop size={15} />}
                    <span className="m"><button type="button" className="linkknop" onClick={(e) => { e.preventDefault(); openApparaat(x.hostname); }}><b>{x.hostname}</b></button>
                      <div className="hint" style={{ margin: 0 }}>{[x.os, x.ip, x.lastSeen && `laatst ${x.lastSeen}`].filter(Boolean).join(' · ')}</div>
                      {t && <div className="hint" style={{ margin: 0, color: 'var(--or)' }}>{t}.</div>}</span>
                    {x.marked && <Chip k="b" title="Datto EDR haalt de agent eraf zodra de computer aan staat">verwijderen aangevraagd</Chip>}
                    {x.inRmm === false && <Chip k="r">niet in Datto RMM</Chip>}
                    {x.inRmm && <Chip k="g">in Datto RMM</Chip>}
                    <Chip k={x.seenDays === 0 ? 'g' : isOud(x) ? 'o' : 'mu'}>{dagTekst(x.seenDays)}</Chip>
                  </label>);
              })}</div>
            </div>);
        })}
        {!getoond.length && !d.error && <Leeg klein icon={PartyPopper} titel={geenRmm || oud ? 'Niets om op te ruimen' : 'Kies hierboven wat je wilt opruimen'} uitleg={geenRmm || oud ? 'Met deze keuze is er geen apparaat dat weg kan.' : 'Vink "Niet meer in Datto RMM" of "Niet gezien in" aan.'} />}
      </div>
    </div>);
}
