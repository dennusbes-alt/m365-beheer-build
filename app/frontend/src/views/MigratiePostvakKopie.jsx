// Postvakken M365 -> M365 kopiëren ZONDER licentie (v2.90). Backend: h_postvakkopie.py. Gebruikt dezelfde twee tijdelijke apps als OneDrive/SharePoint.
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, Calendar, CheckCircle2, Contact, FolderInput, Hash, Inbox, Mail, Play, RefreshCw, Square } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { AllesVink, Btn, Chip, Loading, SearchBox } from '../ui.jsx';
import { AppKaart } from './MigratieBestanden.jsx';

const mb = (n) => (n > 1073741824 ? `${(n / 1073741824).toFixed(1)} GB` : `${Math.round(n / 1048576)} MB`);

export default function MigratiePostvakKopie({ bron }) {
  const [s, setS] = useState(null);
  const [fout, setFout] = useState('');
  const laad = () => { setFout(''); return api('pk.status', { source: bron }, { quiet: true }).then(setS).catch((e) => setFout(e.message)); };
  useEffect(() => { laad(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (fout && !s) return <><Msg kind="err">{fout}</Msg><Btn icon={RefreshCw} onClick={laad}>Opnieuw</Btn></>;
  if (!s) return <Loading text="Beide omgevingen controleren..." />;
  const app = async (b) => { if (await act('fk.app', { bron: b }, { msg: 'Aanmaken (kan een halve minuut duren)...' })) laad(); };
  const klaar = s.doel.app && !s.doel.missing.length && s.bron.app && !s.bron.missing.length;
  if (s.job && (['bezig', 'wacht'].includes(s.job.state) || s.job.items.length)) return <Voortgang s={s} laad={laad} />;
  return <div className="ct-stappen">
    <AppKaart nr={1} titel="Lees-app voor de bron" wie={s.source.name} uitleg="Leest mail, agenda's en contactpersonen in de bron (alleen lezen). De bron geeft toestemming via de link; ook zonder GDAP."
      st={s.bron} rollen={['User.Read.All', 'Mail.Read', 'Calendars.Read', 'Contacts.Read']} maak={() => app(true)} weg={null} laad={laad} />
    <AppKaart nr={2} titel="Schrijf-app in deze klant" wie={s.target.name} uitleg="Dezelfde tijdelijke migratie-app als voor PST en OneDrive (één toestemming voor alles)."
      st={s.doel} rollen={['User.Read.All', 'Mail.ReadWrite', 'Calendars.ReadWrite', 'Contacts.ReadWrite']} maak={() => app(false)} weg={null} laad={laad} />
    <div className={`ct-stap${klaar ? '' : ' dicht'}`}><span className="ct-nr">3</span><div className="ct-inhoud"><b>Postvakken en opties</b>
      {klaar ? <Koppelen bron={bron} laad={laad} /> : <span className="hint" style={{ margin: 0 }}>Eerst stap 1 en 2 (met toestemming).</span>}</div></div>
  </div>;
}

function Keuze({ aan, onClick, icon: I, t, u }) {
  return <button type="button" className={aan ? 'on' : ''} onClick={onClick}><I size={16} /><b>{t}</b><small>{u}</small></button>;
}

function Koppelen({ bron, laad }) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [doelU, setDoelU] = useState({});
  const [vink, setVink] = useState([]);
  const [q, setQ] = useState('');
  const [tel, setTel] = useState({});
  const [o, setO] = useState({ mail: true, calendar: true, contacts: true, since: '', deleted: false, junk: false, subfolder: '' });
  const [periode, setPeriode] = useState('alles');
  const [plek, setPlek] = useState('zelfde');
  const [herhaal, setHerhaal] = useState(0);
  const zet = (k, w) => setO((x) => ({ ...x, [k]: w }));
  useEffect(() => { api('pk.sources', { source: bron }, { quiet: true }).then((r) => { setD(r); setDoelU(r.userMap); setVink(Object.keys(r.userMap)); }).catch((e) => setFout(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const lijst = useMemo(() => (d?.users || []).filter((u) => !q || `${u.name} ${u.upn}`.toLowerCase().includes(q.toLowerCase())), [d, q]);
  const tellen = async (u) => { setTel((t) => ({ ...t, [u.id]: 'bezig' })); const r = await api('pk.count', { source: bron, user: u.id }, { quiet: true }).catch(() => null); setTel((t) => ({ ...t, [u.id]: r })); };
  const start = async () => {
    const items = d.users.filter((u) => vink.includes(u.id)).map((u) => ({ src: u.id, dst: doelU[u.id], label: `${u.name} → ${d.targetUsers.find((x) => x.id === doelU[u.id])?.upn || '?'}` }));
    const zonder = items.filter((i) => !i.dst);
    if (zonder.length) { toast(`Kies een doel voor: ${zonder.map((i) => i.label.split(' →')[0]).join(', ')}`, 'e'); return; }
    if (!items.length) { toast('Kies minimaal één postvak.', 'e'); return; }
    if (!o.mail && !o.calendar && !o.contacts) { toast('Kies mail, agenda of contactpersonen.', 'e'); return; }
    const opties = { ...o, since: periode === 'vanaf' ? o.since : '', subfolder: plek === 'map' ? (o.subfolder || 'Oude mailbox') : '' };
    const wat = [o.mail && 'mail', o.calendar && 'agenda', o.contacts && 'contactpersonen'].filter(Boolean).join(', ');
    if (!(await ask(`${items.length} postvak(ken) kopiëren (${wat}${opties.since ? `, vanaf ${opties.since}` : ''})${herhaal ? ` en elke ${herhaal} minuten opnieuw tot je stopt` : ''}? Laat de app openstaan.`, 'Starten'))) return;
    if (await act('pk.start', { source: bron, items, options: opties, repeat: herhaal }, { msg: 'Starten (apps aanmelden)...' })) laad();
  };
  if (fout) return <Msg kind="err">{fout}</Msg>;
  if (!d) return <Loading text="Postvakken van beide omgevingen ophalen..." />;
  return <>
    <datalist id="pk-doelu">{d.targetUsers.map((u) => <option key={u.id} value={u.upn} />)}</datalist>
    <div className="ap-blok"><b><Inbox size={14} /> Postvakken (bron naar doel)</b>
      <span className="hint" style={{ margin: 0 }}>Gekoppeld op dezelfde naam vóór de @ of dezelfde weergavenaam. Pas het doel aan waar nodig; de doelgebruiker moet al een postvak hebben (licentie met Exchange Online).</span>
      <div className="btns"><div style={{ flex: 1 }}><SearchBox value={q} onChange={setQ} placeholder="Zoek gebruiker..." /></div><AllesVink ids={lijst.map((u) => u.id)} value={vink} onChange={setVink} /></div>
      <div className="list ct-lijst">{lijst.map((u) => {
        const doel = d.targetUsers.find((x) => x.id === doelU[u.id]);
        const t = tel[u.id];
        return <div key={u.id} className={`li${vink.includes(u.id) ? ' on' : ''}`}>
          <input type="checkbox" checked={vink.includes(u.id)} onChange={() => setVink((v) => (v.includes(u.id) ? v.filter((x) => x !== u.id) : [...v, u.id]))} />
          <span className="m"><b>{u.name}</b><small>{u.upn}{u.enabled === false ? ' · uitgeschakeld' : ''}{t && t !== 'bezig' ? ` · ${t.total.toLocaleString('nl-NL')} berichten in ${t.folders.length} mappen` : ''}</small></span>
          <Btn s icon={Hash} title="Berichten tellen" onClick={() => tellen(u)}>{t === 'bezig' ? '...' : 'Tellen'}</Btn><ArrowRight size={14} />
          <input className="ct-doel" list="pk-doelu" defaultValue={doel?.upn || ''} placeholder="gebruiker in deze klant"
            onChange={(e) => { const x = d.targetUsers.find((y) => y.upn.toLowerCase() === e.target.value.trim().toLowerCase() || (y.mail || '').toLowerCase() === e.target.value.trim().toLowerCase()); setDoelU({ ...doelU, [u.id]: x?.id || '' }); }} />
          {!doelU[u.id] && <Chip k="o">geen doel</Chip>}</div>;
      })}</div></div>
    <div className="ap-blok"><b>Wat gaat er over?</b>
      <div className="up-wie">
        <Keuze aan={o.mail} onClick={() => zet('mail', !o.mail)} icon={Mail} t="Mail" u="Alle mappen met submappen, gelezen/ongelezen, vlaggen, bijlagen" />
        <Keuze aan={o.calendar} onClick={() => zet('calendar', !o.calendar)} icon={Calendar} t="Agenda's" u="Afspraken en reeksen, zonder uitnodigingen te versturen" />
        <Keuze aan={o.contacts} onClick={() => zet('contacts', !o.contacts)} icon={Contact} t="Contactpersonen" u="Met alle mappen" />
      </div>
      <div className="up-wie">
        <Keuze aan={periode === 'alles'} onClick={() => setPeriode('alles')} icon={Inbox} t="Alles" u="De hele geschiedenis" />
        <Keuze aan={periode === 'vanaf'} onClick={() => { setPeriode('vanaf'); if (!o.since) zet('since', new Date(Date.now() - 365 * 864e5).toISOString().slice(0, 10)); }} icon={Calendar} t="Vanaf een datum" u="Bijv. alleen het laatste jaar" />
      </div>
      {periode === 'vanaf' && <label className="f">Vanaf<input type="date" value={o.since} onChange={(e) => zet('since', e.target.value)} /></label>}
      <div className="up-wie">
        <Keuze aan={plek === 'zelfde'} onClick={() => setPlek('zelfde')} icon={Inbox} t="In dezelfde mappen" u="Postvak IN blijft Postvak IN, eigen mappen op dezelfde plek" />
        <Keuze aan={plek === 'map'} onClick={() => setPlek('map')} icon={FolderInput} t="In een aparte map" u="Alles onder één map, bijv. als het doelpostvak al in gebruik is" />
      </div>
      {plek === 'map' && <label className="f">Naam van de map<input value={o.subfolder} placeholder="Oude mailbox" onChange={(e) => zet('subfolder', e.target.value)} /></label>}
      <div className="btns">
        <label className="ck"><input type="checkbox" checked={o.deleted} onChange={(e) => zet('deleted', e.target.checked)} /> Verwijderde items meenemen</label>
        <label className="ck"><input type="checkbox" checked={o.junk} onChange={(e) => zet('junk', e.target.checked)} /> Ongewenste e-mail meenemen</label>
      </div></div>
    <div className="ap-blok"><b><RefreshCw size={14} /> Synchroniseren tot de overstap</b>
      <div className="up-wie">
        {[[0, 'Eén keer', 'Later opnieuw starten = alleen wat nieuw is'], [15, 'Elk kwartier', 'Tot je op Stoppen klikt'], [60, 'Elk uur', 'Tot je op Stoppen klikt'], [240, 'Elke 4 uur', 'Voor grote omgevingen']].map(([m, t, u]) =>
          <Keuze key={m} aan={herhaal === m} onClick={() => setHerhaal(m)} icon={m ? RefreshCw : Play} t={t} u={u} />)}
      </div>
      <span className="hint" style={{ margin: 0 }}>Er komt niets dubbel: wat al in het doel staat wordt overgeslagen. Niet mee: online archief, regels, rechten op gedeelde postvakken en Teams-chats.</span></div>
    <div className="btns"><Btn v="p" icon={Mail} disabled={!vink.length} onClick={start}>Kopiëren starten ({vink.length})</Btn></div>
  </>;
}

function Voortgang({ s, laad }) {
  const [j, setJ] = useState(s.job);
  const t = useRef(null);
  useEffect(() => {
    const haal = () => api('pk.job', {}, { quiet: true, nobusy: true }).then((r) => { if (r.job) setJ(r.job); if (['bezig', 'wacht'].includes(r.job?.state)) t.current = setTimeout(haal, 3000); }).catch(() => { t.current = setTimeout(haal, 6000); });
    if (['bezig', 'wacht'].includes(j.state)) t.current = setTimeout(haal, 2000);
    return () => clearTimeout(t.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const tot = j.totals;
  const pct = tot.total ? Math.min(100, Math.round(((tot.done + tot.skipped + tot.failed) * 100) / tot.total)) : 0;
  const loopt = ['bezig', 'wacht'].includes(j.state);
  return <div className="ct-stappen">
    <div className="ap-blok"><div className="ap-bkop"><b><Mail size={14} /> {j.state === 'wacht' ? `Wacht op de volgende ronde (${j.next})` : loopt ? `Bezig, ronde ${j.round}` : `Klaar (${j.state})`}</b>
      <span>{loopt ? <Btn s v="d" icon={Square} onClick={async () => { if (await ask('Kopiëren stoppen? Opnieuw starten gaat verder waar het was (niets dubbel).', 'Stoppen', true)) act('pk.stop', {}, { msg: 'Stoppen...' }); }}>Stoppen</Btn>
        : <Btn s v="p" icon={RefreshCw} onClick={() => { s.job = null; laad(); }}>Opnieuw synchroniseren / andere postvakken</Btn>}</span></div>
      <div className="dr-balk"><i style={{ width: `${pct}%` }} /></div>
      <div className="hint" style={{ margin: 0 }}>{tot.done.toLocaleString('nl-NL')} gekopieerd · {tot.skipped.toLocaleString('nl-NL')} stond er al · {tot.failed} fout · {mb(tot.bytes)} · gestart {j.started}{j.ended ? `, klaar ${j.ended}` : ''}{j.repeat ? ` · elke ${j.repeat} min` : ''}</div>
      <div className="list ct-lijst">{j.items.map((it, i) => <div key={i} className="li"><span className="m"><b>{it.label}</b>
        <small>{it.total ? `${(it.done + it.skipped + it.failed).toLocaleString('nl-NL')} van ${it.total.toLocaleString('nl-NL')} · ${mb(it.bytes)}` : it.state === 'wacht' ? 'wacht' : 'mappen ophalen...'}{it.folder ? ` · nu: ${it.folder}` : ''}</small></span>
        <Chip k={it.state.startsWith('klaar') ? 'g' : it.state === 'fout' ? 'r' : it.state === 'bezig' ? 'b' : 'mu'}>{it.state.startsWith('klaar') && !it.failed ? <><CheckCircle2 size={12} /> klaar</> : it.state}</Chip>{it.failed > 0 && <Chip k="r">{it.failed} fout</Chip>}</div>)}</div></div>
    {j.errors.length > 0 && <div className="ap-blok"><b>Niet gekopieerd ({j.errors.length})</b><div className="dr-fouten">{j.errors.map((e, i) => <div key={i}><b>{e.source}</b> {e.folder && <code>{e.folder}</code>} {e.item && <i>{e.item}</i>} {e.error}</div>)}</div></div>}
  </div>;
}
