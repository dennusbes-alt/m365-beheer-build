import { useEffect, useMemo, useRef, useState } from 'react';
import { Building2, Clock, ContactRound, FolderKanban, History, LayoutGrid, MonitorSmartphone, PackagePlus, Search, Ticket, User, UsersRound } from 'lucide-react';
import { act } from './api.js';
import { useAtNamen } from './koppelingen.js';
import { getUsers, openBedrijf, openTicket } from './store.jsx';

// Zoekbalk bovenin (v2.125): klapt uit tot een zoekvenster met filters per onderdeel, sorteren (relevantie, meest recent, oudste,
// A-Z) en 'alleen open'. Zonder zoekvraag: je open tickets en wat je recent opende (ook na een herstart, zk.recent), zodat je na
// even weg te zijn geweest met één klik terug bent. Schermen, functies en klanten zoeken in het geheugen (meteen); gebruikers,
// groepen en apparaten van de open klant uit de caches; Autotask (tickets, bedrijven, contactpersonen, projecten) en de
// bestellijst via zk.zoek.
const norm = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
const past = (q, ...velden) => { const w = norm(q).split(/\s+/).filter(Boolean); const t = norm(velden.join(' ')); return w.every((x) => t.includes(x)); };
const bedrijf = (s) => norm(s).replace(/\b(b\.?\s?v\.?|n\.?\s?v\.?|v\.?o\.?f\.?|holding)(?=\s|$)/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
const SOORT = {
  user: 'medewerker gebruiker account persoon collega user',
  group: 'groep team postvak gedeeld distributielijst mailbox group',
  device: 'apparaat laptop pc computer telefoon device intune',
};
const FILTERS = [
  ['alles', 'Alles'], ['tickets', 'Tickets'], ['companies', 'Bedrijven'], ['contacts', 'Contactpersonen'], ['projects', 'Projecten'],
  ['orders', 'Bestellingen'], ['m365', 'Microsoft 365'], ['functies', 'Functies en schermen'],
];
const SORT = [['rel', 'Meest passend'], ['recent', 'Meest recent'], ['oud', 'Oudste eerst'], ['az', 'A-Z']];
const PER_GROEP = 5;

function wanneer(ts) {
  if (!ts) return '';
  const d = new Date(ts);   // ISO met Z of tijdzone (Autotask is UTC)
  if (Number.isNaN(d.getTime())) return '';
  const dagen = Math.floor((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  const tijd = d.toLocaleTimeString('nl-NL', { hour: '2-digit', minute: '2-digit' });
  if (dagen <= 0) return `vandaag ${tijd}`;
  if (dagen === 1) return `gisteren ${tijd}`;
  if (dagen < 7) return `${dagen} dagen geleden`;
  return d.toLocaleDateString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric' });
}
const naarProject = (id) => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'projecten', project: id } }));
const naarVoorraad = () => window.dispatchEvent(new CustomEvent('jd-start', { detail: { tab: 'voorraad' } }));

export default function Zoeken({ schermen, functies = [], klanten, klant, justdata, onKlant, onOpen }) {
  const atNaam = useAtNamen();
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [actief, setActief] = useState(0);
  const [filter, setFilter] = useState('alles');
  const [sort, setSort] = useState('rel');
  const [alleenOpen, setAlleenOpen] = useState(false);
  const [data, setData] = useState({});          // gegevens van de open klant
  const [at, setAt] = useState({ q: '', bezig: false });
  const [rec, setRec] = useState(null);           // {recent, mine}
  const veld = useRef(null);
  const tid = klant && klant.tenantId;

  useEffect(() => {
    const k = (e) => {
      const inVeld = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable;
      if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') || (e.key === '/' && !inVeld)) {
        e.preventDefault(); veld.current?.focus(); veld.current?.select();
      }
    };
    addEventListener('keydown', k);
    return () => removeEventListener('keydown', k);
  }, []);

  const geladen = useRef('');
  const laadKlant = () => {
    if (!tid || geladen.current === tid) return;
    geladen.current = tid;
    setData({});
    const o = { quiet: true, nobusy: true };
    getUsers(false).then((u) => setData((d) => ({ ...d, users: u || [] }))).catch(() => {});
    act('groups.list', { fresh: false }, o).then((r) => setData((d) => ({ ...d, groups: (r && r.groups) || [] })));
    act('dev.list', { fresh: false }, o).then((r) => setData((d) => ({ ...d, devices: (r && r.devices) || [] })));
  };
  useEffect(() => { geladen.current = ''; setData({}); }, [tid]);
  const laadRecent = () => { if (justdata) act('zk.recent', {}, { quiet: true, nobusy: true }).then((r) => r && setRec(r)); };

  // Autotask en bestellingen: pas na 300 ms stilstand en vanaf 2 tekens
  useEffect(() => {
    if (!justdata || q.trim().length < 2) { setAt({ q: '', bezig: false }); return undefined; }
    const z = q.trim();
    setAt((a) => ({ ...a, bezig: true }));
    let oud = false;   // intussen verder getypt: dit antwoord niet meer gebruiken
    const t = setTimeout(() => {
      act('zk.zoek', { q: z, open: alleenOpen }, { quiet: true, nobusy: true })
        .then((r) => { if (!oud) setAt({ ...(r || { failed: ['Autotask'] }), q: z, bezig: false }); });
    }, 300);
    return () => { oud = true; clearTimeout(t); };
  }, [q, justdata, alleenOpen]); // eslint-disable-line react-hooks/exhaustive-deps

  // Alle treffers als groepen: [sleutel, titel, items]; elk item {key, icon, label, sub, ts, run, open?}
  const groepen = useMemo(() => {
    const z = q.trim();
    const uit = [];
    if (!z) {   // geen zoekvraag: je open tickets en recent geopend
      if (rec) {
        const mijn = (rec.mine || []).map((x) => ({ key: 'm' + x.id, icon: Ticket, label: x.label, sub: x.sub, ts: x.ts, open: true, late: x.late, run: () => openTicket(x.id) }));
        const ic = { ticket: Ticket, company: Building2, project: FolderKanban };
        const run = (x) => (x.kind === 'ticket' ? () => openTicket(x.id) : x.kind === 'company' ? () => openBedrijf(x.id) : () => naarProject(x.id));
        const recent = (rec.recent || []).map((x) => ({ key: 'r' + x.kind + x.id, icon: ic[x.kind] || History, label: x.label, sub: x.sub, ts: x.ts, soort: x.kind, run: run(x) }));
        uit.push(['recent', 'Recent geopend', recent.filter((x) => filter === 'alles' || (filter === 'tickets' && x.soort === 'ticket')
          || (filter === 'companies' && x.soort === 'company') || (filter === 'projects' && x.soort === 'project'))]);
        if (['alles', 'tickets'].includes(filter)) uit.push(['tickets', 'Mijn open tickets', mijn]);
      }
      return uit.filter(([, , l]) => l.length);
    }
    let fun = null;
    let funEerst = false;
    if (['alles', 'functies'].includes(filter)) {
      const f = functies.filter((x) => past(z, x.label, x.keywords, x.sub)).sort((a, b) => (past(z, b.label) - past(z, a.label))).slice(0, 12);
      const s = schermen.filter((x) => past(z, x.label, x.group) && !f.some((y) => y.label === x.label)).slice(0, 8);
      const l = [...f.map((x) => ({ key: 'f' + x.key, icon: x.icon || LayoutGrid, label: x.label, sub: x.sub, run: x.run })),
        ...s.map((x) => ({ key: 's' + x.key, icon: x.icon || LayoutGrid, label: x.label, sub: x.group, run: x.run }))];
      if (l.length) fun = ['functies', 'Functies en schermen', l];
      funEerst = l.some((x) => norm(x.label).startsWith(norm(z)));   // je typt de naam van een scherm: dat bovenaan; anders eerst de tickets
    }
    if (fun && funEerst) uit.push(fun);
    if (justdata && ['alles', 'tickets'].includes(filter)) {
      // je eigen open en recent geopende tickets staan er meteen; zolang Autotask nog zoekt blijven de vorige treffers die nog passen
      const l = (at.tickets || []).filter((x) => (!alleenOpen || x.open) && (at.q === z || past(z, x.number, x.title, x.company, x.contact, x.assigned))).map((x) => ({
        key: 't' + x.id, id: x.id, icon: Ticket, label: `${x.number} ${x.title}`, ts: x.ts, open: x.open,
        sub: [x.company, x.contact, x.status, x.assigned && `bij ${x.assigned}`, x.inText && 'gevonden in de omschrijving'].filter(Boolean).join(' · '), run: () => openTicket(x.id) }));
      const heb = new Set(l.map((x) => String(x.id)));
      const eigen = [];
      [...(rec?.mine || []), ...(rec?.recent || []).filter((x) => x.kind === 'ticket' && !alleenOpen)].forEach((x) => {
        if (heb.has(String(x.id)) || !past(z, x.label, x.sub)) return;
        heb.add(String(x.id));
        eigen.push({ key: 't' + x.id, icon: Ticket, label: x.label, sub: [x.sub, x.open ? 'jouw ticket' : 'recent geopend'].filter(Boolean).join(' · '), ts: x.ts, late: x.late, run: () => openTicket(x.id) });
      });
      if (l.length || eigen.length) uit.push(['tickets', 'Tickets', [...eigen, ...l]]);
    }
    const k = (klanten || []).filter((x) => past(z, x.name, x.domain, atNaam[x.id] || '', 'klant'));
    if (['alles', 'companies'].includes(filter)) {
      const l = k.slice(0, 20).map((x) => ({ key: 'k' + x.id, icon: Building2, label: x.name, sub: ['Microsoft 365', x.domain].filter(Boolean).join(' · '), run: () => onKlant(x) }));
      const extra = (at.companies || []).filter((c) => past(z, c.name) && !k.some((x) => bedrijf(x.name) === bedrijf(c.name)));
      l.push(...extra.map((c) => ({ key: 'c' + c.id, icon: Building2, label: c.name, sub: ['Klantkaart', c.sub].filter(Boolean).join(' · '), ts: c.ts, run: () => openBedrijf(c.id) })));
      if (l.length) uit.push(['companies', 'Bedrijven', l]);
    }
    if (fun && !funEerst) uit.push(fun);
    if (justdata && ['alles', 'contacts'].includes(filter) && at.contacts?.length) {
      uit.push(['contacts', 'Contactpersonen', at.contacts.filter((x) => at.q === z || past(z, x.name, x.company, x.sub)).map((x) => ({ key: 'p' + x.id, icon: ContactRound, label: x.name, ts: x.ts,
        sub: [x.company, x.sub].filter(Boolean).join(' · '), run: x.companyId != null ? () => openBedrijf(x.companyId) : null }))]);
    }
    if (justdata && ['alles', 'projects'].includes(filter) && at.projects?.length) {
      uit.push(['projects', 'Projecten', at.projects.filter((x) => at.q === z || past(z, x.name, x.number, x.company)).map((x) => ({ key: 'j' + x.id, icon: FolderKanban, label: x.name, ts: x.ts,
        sub: [x.number, x.company, x.status].filter(Boolean).join(' · '), run: () => naarProject(x.id) }))]);
    }
    if (justdata && ['alles', 'orders'].includes(filter) && at.orders?.length) {
      uit.push(['orders', 'Bestellingen', at.orders.filter((x) => at.q === z || past(z, x.what, x.ticketNumber, x.company, x.track)).map((x) => ({ key: 'o' + x.id, icon: PackagePlus, label: x.what, ts: x.ts, open: ['open', 'besteld'].includes(x.status),
        sub: [x.statusLabel, x.ticketNumber && `ticket ${x.ticketNumber}`, x.company, x.track && `track & trace ${x.track}`].filter(Boolean).join(' · '),
        run: x.ticketId ? () => openTicket(x.ticketId) : naarVoorraad }))]);
    }
    if (tid && ['alles', 'm365'].includes(filter)) {
      const naam = klant.tenant;
      const u = (data.users || []).filter((x) => past(z, x.name, x.upn, x.title, x.dept, SOORT.user)).slice(0, 25);
      const g = (data.groups || []).filter((x) => past(z, x.name, x.mail, x.type, SOORT.group)).slice(0, 25);
      const d = (data.devices || []).filter((x) => past(z, x.name, x.upn, x.user, x.serial, x.model, x.os, SOORT.device)).slice(0, 25);
      const l = [...u.map((x) => ({ key: 'u' + x.id, icon: User, label: x.name, sub: `Gebruiker · ${x.upn}${x.on === false ? ' · geblokkeerd' : ''}`, run: () => onOpen('users', { soort: 'user', id: x.id, q: x.name }) })),
        ...g.map((x) => ({ key: 'g' + x.id, icon: UsersRound, label: x.name, sub: [x.type || 'Groep', x.mail].filter(Boolean).join(' · '), run: () => onOpen('groepen', { soort: 'group', id: x.id, q: x.name }) })),
        ...d.map((x) => ({ key: 'd' + x.id, icon: MonitorSmartphone, label: x.name, sub: ['Apparaat', x.user || x.upn, x.serial].filter(Boolean).join(' · '), run: () => onOpen('apparaten', { soort: 'device', id: x.id, q: x.name }) }))];
      if (l.length) uit.push(['m365', `Microsoft 365 bij ${naam}`, l]);
    }
    return uit.filter(([, , l]) => l.length);
  }, [q, schermen, functies, klanten, tid, data, at, justdata, atNaam, filter, alleenOpen, rec]); // eslint-disable-line react-hooks/exhaustive-deps

  // sorteren binnen elke groep; bij 'Alles' per groep de eerste 5 met 'alle tonen'
  const getoond = useMemo(() => groepen.map(([s, titel, l]) => {
    let r = [...l];
    if (sort === 'recent') r.sort((a, b) => String(b.ts || '').localeCompare(String(a.ts || '')));
    else if (sort === 'oud') r.sort((a, b) => String(a.ts || '9').localeCompare(String(b.ts || '9')));
    else if (sort === 'az') r.sort((a, b) => String(a.label).localeCompare(String(b.label), 'nl'));
    const max = s === 'tickets' ? 8 : s === 'functies' ? 4 : PER_GROEP;
    const kort = filter === 'alles' && r.length > max + 1;
    return [s, titel, kort ? r.slice(0, max) : r, r.length, kort];
  }), [groepen, sort, filter]);
  const tellers = useMemo(() => {
    if (!q.trim()) return {};
    const t = {};
    groepen.forEach(([s, , l]) => { t[s] = (t[s] || 0) + l.length; });
    return t;
  }, [groepen, q]);

  const plat = getoond.flatMap(([, , l]) => l).filter((x) => x.run);
  useEffect(() => { setActief(0); }, [q, filter, sort]);
  const kies = (x) => { if (!x || !x.run) return; x.run(); setQ(''); setOpen(false); veld.current?.blur(); };
  const toets = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActief((a) => Math.min(a + 1, plat.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActief((a) => Math.max(a - 1, 0)); }
    else if (e.key === 'Enter') { e.preventDefault(); kies(plat[actief]); }
    else if (e.key === 'Escape') { setQ(''); setOpen(false); veld.current?.blur(); }
    else if (e.key === 'Tab' && open) {   // Tab = volgend filter, Shift+Tab = vorig
      e.preventDefault();
      const i = FILTERS.findIndex(([k]) => k === filter);
      setFilter(FILTERS[(i + (e.shiftKey ? FILTERS.length - 1 : 1)) % FILTERS.length][0]);
    }
  };
  const laadt = q.trim() && ((tid && ['alles', 'm365'].includes(filter) && (!data.users || !data.groups || !data.devices)) || at.bezig);
  const zichtbaar = FILTERS.filter(([k]) => (k === 'm365' ? !!tid : true) && (justdata || ['alles', 'companies', 'm365', 'functies'].includes(k)));

  return (
    <div className="gzoek" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
      <Search size={16} className="gz-ic" />
      <input ref={veld} value={q} placeholder={justdata ? 'Zoek ticket, klant, contactpersoon, project, bestelling...' : 'Zoek scherm, klant, gebruiker, apparaat...'}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => { setOpen(true); laadKlant(); laadRecent(); }} onKeyDown={toets} />
      <kbd>Ctrl F</kbd>
      {open && (q.trim() || justdata) && (
        <div className="gz-res gz-groot" tabIndex={-1}>
          <div className="gz-balk" onMouseDown={(e) => { if (e.target.tagName !== 'SELECT') e.preventDefault(); }}>
            <div className="gz-filters">{zichtbaar.map(([k, l]) => (
              <button key={k} type="button" className={'gz-f' + (filter === k ? ' on' : '')} onClick={() => setFilter(k)}>
                {l}{q.trim() && k !== 'alles' && tellers[k] != null ? <em>{tellers[k]}</em> : null}</button>))}</div>
            <div className="gz-opties">
              {justdata && <label className="gz-chk"><input type="checkbox" checked={alleenOpen} onChange={(e) => setAlleenOpen(e.target.checked)} /> Alleen open</label>}
              <select value={sort} onChange={(e) => setSort(e.target.value)} title="Sorteren">{SORT.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
            </div>
          </div>
          <div className="gz-lijst">
            {!q.trim() && <div className="gz-tip"><Clock size={13} /> Waar was je gebleven? Je open tickets en wat je laatst opende. Typ om te zoeken; Tab wisselt van onderdeel.</div>}
            {getoond.map(([s, titel, l, n, kort]) => (
              <div key={s + titel}>
                <div className="gz-grp">{titel}<span>{n}</span>{kort && <button type="button" className="gz-meer" onMouseDown={(e) => e.preventDefault()} onClick={() => setFilter(s === 'recent' ? 'alles' : s)}>Alle {n} tonen</button>}</div>
                {l.map((x) => {
                  const i = plat.indexOf(x);
                  const I = x.icon;
                  return (
                    <button key={x.key} type="button" className={'gz-it' + (i === actief ? ' on' : '') + (x.run ? '' : ' uit') + (x.open === false ? ' dicht' : '')} disabled={!x.run}
                      onMouseEnter={() => i >= 0 && setActief(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => kies(x)}>
                      <I size={16} style={{ flex: 'none' }} />
                      <span className="gz-t"><b>{x.label}</b>{x.sub && <small>{x.sub}</small>}</span>
                      {x.late && <span className="gz-chip r">te laat</span>}
                      {x.open === false && <span className="gz-chip">afgerond</span>}
                      {x.ts && <span className="gz-tijd">{wanneer(x.ts)}</span>}
                    </button>
                  );
                })}
              </div>
            ))}
            {laadt && <div className="gz-leeg"><span className="spin" style={{ width: 12, height: 12, borderWidth: 2 }} /> Nog aan het zoeken...</div>}
            {!laadt && q.trim() && at.failed?.length > 0 && <div className="gz-leeg">Niet alles kon worden doorzocht ({at.failed.join(', ')}). Probeer het zo nog eens.</div>}
            {!laadt && q.trim() && !at.failed?.length && !groepen.length && <div className="gz-leeg">Niets gevonden voor "{q.trim()}"{filter !== 'alles' ? ' in dit onderdeel' : ''}.{filter !== 'alles' && <button type="button" className="gz-meer" onMouseDown={(e) => e.preventDefault()} onClick={() => setFilter('alles')}>Overal zoeken</button>}</div>}
            {!q.trim() && !groepen.length && <div className="gz-leeg">{rec ? 'Nog niets recent geopend. Typ een klant, ticketnummer, bedrijf of functie (bijvoorbeeld: wachtwoord resetten).' : 'Ophalen...'}</div>}
            {q.trim() && !tid && filter === 'm365' && <div className="gz-leeg" style={{ fontSize: 12 }}>Gebruikers, groepen en apparaten vind je hier zodra je een klant hebt geopend.</div>}
          </div>
        </div>
      )}
    </div>
  );
}
