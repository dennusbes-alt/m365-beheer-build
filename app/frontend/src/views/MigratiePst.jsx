// PST-import (v2.90): PST-bestanden van deze computer rechtstreeks in het juiste postvak, zonder Outlook. Backend: h_pst.py.
// Per PST zie je welke map waar terechtkomt (Postvak IN -> Postvak IN, submappen blijven eronder).
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, CalendarDays, CheckCircle2, ChevronRight, Contact, Copy, ExternalLink, FileArchive, FolderOpen, Inbox, Mail, Play, RefreshCw, Square, Trash2, X } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, toast } from '../overlays.jsx';
import { Btn, Chip, Loading } from '../ui.jsx';

const mb = (n) => (n > 1073741824 ? `${(n / 1073741824).toFixed(1)} GB` : `${Math.max(1, Math.round(n / 1048576))} MB`);
const DOEL = { inbox: 'Postvak IN', sentitems: 'Verzonden items', deleteditems: 'Verwijderde items', drafts: 'Concepten', junkemail: 'Ongewenste e-mail', archive: 'Archief', calendar: 'Agenda', contacts: 'Contactpersonen' };
const ICOON = { mail: Mail, agenda: CalendarDays, contacten: Contact };

export default function MigratiePst() {
  const [s, setS] = useState(null);
  const [job, setJob] = useState(undefined);
  const laad = () => Promise.all([api('mig.app', {}, { quiet: true }).then(setS).catch((e) => setS({ fout: e.message })), api('pst.job', {}, { quiet: true }).then((r) => setJob(r.job)).catch(() => setJob(null))]);
  useEffect(() => { laad(); }, []);
  if (!s || job === undefined) return <Loading text="Controleren..." />;
  if (s.fout) return <Msg kind="err">{s.fout}</Msg>;
  if (job && (job.state === 'bezig' || job.items.length)) return <Voortgang j0={job} opnieuw={() => { setJob(null); laad(); }} />;
  const ok = s.app && !['Mail.ReadWrite'].some((r) => s.missing.includes(r));
  return <div className="ct-stappen">
    <div className="ct-uitleg"><p><b>PST-bestanden direct in het juiste postvak</b>, zonder Outlook en zonder in te loggen als de gebruiker. Postvak IN komt in Postvak IN, Verzonden items in Verzonden items, en submappen blijven op hun plek. Berichten komen binnen als gewone mail met de oorspronkelijke datum, gelezen/ongelezen, vlaggen en bijlagen.</p>
      <p className="hint" style={{ margin: 0 }}>De PST wordt rechtstreeks vanaf deze computer gelezen (ook grote bestanden). Laat de app openstaan tot het klaar is. Opnieuw starten slaat al geïmporteerde berichten over.</p></div>
    <AppStap s={s} laad={laad} ok={ok} />
    <div className={`ct-stap${ok ? '' : ' dicht'}`}><span className="ct-nr">2</span><div className="ct-inhoud"><b>PST-bestanden en postvakken</b>
      {ok ? <Bestanden gestart={laad} /> : <span className="hint" style={{ margin: 0 }}>Eerst stap 1.</span>}</div></div>
  </div>;
}

function AppStap({ s, laad, ok }) {
  const maak = async () => { if (await act('mig.app', { create: true }, { msg: 'Tijdelijke app aanmaken...' })) laad(); };
  const nodig = ['Mail.ReadWrite', 'Calendars.ReadWrite', 'Contacts.ReadWrite'];
  return <div className={`ct-stap${ok ? ' klaar' : ''}`}><span className="ct-nr">{ok ? <CheckCircle2 size={20} /> : 1}</span><div className="ct-inhoud">
    <b>Tijdelijke migratie-app in deze klant</b>
    <span className="hint" style={{ margin: 0 }}>Beheerders mogen via GDAP niet in postvakken van gebruikers schrijven; deze app wel. Dezelfde app als voor Google Drive en OneDrive/SharePoint. Verwijder hem na de migratie.</span>
    {s.app && <div className="ct-checks">{nodig.map((r) => <span key={r} className={`ct-vink${s.consented.includes(r) ? ' ok' : ''}`}>{s.consented.includes(r) ? <CheckCircle2 size={14} /> : '○'} {r}</span>)}</div>}
    {s.app && nodig.some((r) => s.missing.includes(r)) && <div className="ct-handmatig"><Msg kind="warn">Toestemming nodig van een <b>globale beheerder</b> van de klant. Open de link en log in met zo'n account, of stuur de link door.</Msg>
      <div className="btns"><Btn s icon={ExternalLink} onClick={() => act('open.url', { url: s.consentUrl }, { quiet: true })}>Link openen</Btn><Btn s icon={Copy} onClick={() => navigator.clipboard.writeText(s.consentUrl).then(() => toast('Link gekopieerd.', 'g'))}>Link kopiëren</Btn><Btn s icon={RefreshCw} onClick={laad}>Opnieuw controleren</Btn></div></div>}
    <div className="btns">{!s.app ? <Btn v="p" icon={Play} onClick={maak}>App aanmaken</Btn>
      : <Btn s v="dl" icon={Trash2} onClick={async () => { if (await ask('Tijdelijke migratie-app verwijderen? Doe dit na alle migraties.', 'Verwijderen', true) && await act('mig.app', { remove: true }, { msg: 'Verwijderen...' })) laad(); }}>App verwijderen</Btn>}</div>
  </div></div>;
}

function Bestanden({ gestart }) {
  const [pst, setPst] = useState([]);   // [{path, name, size, scan?, user, deleted, junk, fout?}]
  const [pad, setPad] = useState('');
  const [gebruikers, setGebruikers] = useState([]);
  const voeg = async (lijst) => {
    const nieuw = lijst.filter((f) => !pst.some((p) => p.path === f.path)).map((f) => ({ ...f, user: '', deleted: true, junk: false, scan: null }));
    setPst((o) => [...o, ...nieuw]);
    for (const f of nieuw) {
      try {
        const r = await api('pst.scan', { path: f.path }, { quiet: true }); // eslint-disable-line no-await-in-loop
        setGebruikers(r.users);
        setPst((o) => o.map((p) => (p.path === f.path ? { ...p, scan: r, user: p.user || r.user, size: r.size, name: r.name } : p)));
      } catch (e) { setPst((o) => o.map((p) => (p.path === f.path ? { ...p, fout: e.message } : p))); }
    }
  };
  const kies = async () => { try { const r = await api('pst.kies', {}, { quiet: true }); if (r.files.length) voeg(r.files); } catch (e) { toast(e.message, 'e'); } };
  const zet = (path, x) => setPst((o) => o.map((p) => (p.path === path ? { ...p, ...x } : p)));
  const klaar = pst.filter((p) => p.scan && p.user);
  const start = async () => {
    const items = klaar.map((p) => ({ path: p.path, user: p.user, options: { deleted: p.deleted, junk: p.junk } }));
    const tot = klaar.reduce((n, p) => n + p.scan.total, 0);
    if (!(await ask(`${items.length} PST-bestand(en) met ${tot.toLocaleString('nl-NL')} items importeren?\n\n${klaar.map((p) => `${p.name}  →  ${p.user}`).join('\n')}\n\nLaat de app openstaan tot het klaar is.`, 'Importeren starten'))) return;
    if (await act('pst.start', { items }, { msg: 'Import starten...' })) gestart();
  };
  return <>
    <datalist id="pst-gebruikers">{gebruikers.map((u) => <option key={u} value={u} />)}</datalist>
    <div className="btns"><Btn v="p" icon={FolderOpen} onClick={kies}>PST-bestanden kiezen</Btn>
      <span className="hint" style={{ margin: 0 }}>of plak het pad:</span><input value={pad} onChange={(e) => setPad(e.target.value)} placeholder="C:\Export\jan.pst" style={{ flex: 1, minWidth: 200 }} />
      <Btn s disabled={!pad.trim()} onClick={() => { voeg([{ path: pad.trim().replace(/^"|"$/g, ''), name: pad.trim().split(/[\\/]/).pop(), size: 0 }]); setPad(''); }}>Toevoegen</Btn></div>
    {pst.map((p) => <div key={p.path} className="pst-kaart">
      <div className="pst-kop"><span className="ap-dic"><FileArchive size={20} /></span><div className="pst-naam"><b>{p.name}</b><small>{p.path} · {p.size ? mb(p.size) : ''}</small></div>
        {p.scan && <><ArrowRight size={16} /><input className="ct-doel" list="pst-gebruikers" value={p.user} placeholder="postvak (gebruiker)" onChange={(e) => zet(p.path, { user: e.target.value.trim() })} /></>}
        <button type="button" className="pe-weg" title="Weghalen" onClick={() => setPst(pst.filter((x) => x.path !== p.path))}><X size={14} /></button></div>
      {p.fout ? <Msg kind="err">{p.fout}</Msg> : !p.scan ? <Loading text="PST lezen (mappen en aantallen)..." /> : <>
        <div className="pst-feiten"><Chip k="b">{p.scan.total.toLocaleString('nl-NL')} items</Chip>{p.scan.owner && <Chip k="mu">lijkt van {p.scan.owner}</Chip>}
          {!p.user && <Chip k="o">kies het postvak</Chip>}
          <label className="ap-vink"><input type="checkbox" checked={p.deleted} onChange={(e) => zet(p.path, { deleted: e.target.checked })} /> Verwijderde items meenemen</label>
          <label className="ap-vink"><input type="checkbox" checked={p.junk} onChange={(e) => zet(p.path, { junk: e.target.checked })} /> Ongewenste e-mail meenemen</label></div>
        <Mappen mappen={p.scan.folders} opties={p} />
      </>}
    </div>)}
    {pst.length > 0 && <div className="btns"><Btn v="p" icon={Play} disabled={!klaar.length} onClick={start}>{klaar.length} PST importeren</Btn>
      {pst.some((p) => p.scan && !p.user) && <span className="hint" style={{ margin: 0 }}>Kies bij elke PST het postvak.</span>}</div>}
  </>;
}

function Mappen({ mappen, opties }) {
  const [open, setOpen] = useState(false);
  const top = Object.fromEntries(mappen.filter((m) => m.depth === 0).map((m) => [m.path, m.target]));
  const uit = (m) => { const t = top[m.path.split('/')[0]]; return m.skip || (t === 'deleteditems' && !opties.deleted) || (t === 'junkemail' && !opties.junk); };
  const doel = (m) => {
    const delen = m.path.split('/');
    const t = top[delen[0]];
    const kop = t ? DOEL[t] : delen[0];
    return [kop, ...delen.slice(1)].join(' › ');
  };
  const zicht = open ? mappen : mappen.filter((m) => m.depth === 0);
  return <div className="pst-mappen">
    <div className="pst-mrij kop"><span>In de PST</span><span /><span>In het postvak</span><span>Items</span></div>
    {zicht.map((m) => {
      const I = ICOON[m.kind] || Inbox;
      return <div key={m.path} className={`pst-mrij${uit(m) ? ' uit' : ''}`} style={{ paddingLeft: 8 + m.depth * 18 }}>
        <span><I size={14} />{m.name}</span><ChevronRight size={13} />
        <span>{uit(m) ? <i>{m.reason || 'niet geselecteerd'}</i> : <><b>{doel(m)}</b>{m.depth === 0 && !m.target && m.kind === 'mail' && <small> (nieuwe map)</small>}</>}</span>
        <span>{m.count ? m.count.toLocaleString('nl-NL') : ''}</span></div>;
    })}
    {mappen.some((m) => m.depth > 0) && <button type="button" className="linkknop" onClick={() => setOpen(!open)}>{open ? 'alleen hoofdmappen' : `alle ${mappen.length} mappen tonen`}</button>}
  </div>;
}

function Voortgang({ j0, opnieuw }) {
  const [j, setJ] = useState(j0);
  const t = useRef(null);
  useEffect(() => {
    const haal = () => api('pst.job', {}, { quiet: true, nobusy: true }).then((r) => { if (r.job) setJ(r.job); if (r.job?.state === 'bezig') t.current = setTimeout(haal, 2500); }).catch(() => { t.current = setTimeout(haal, 6000); });
    if (j.state === 'bezig') t.current = setTimeout(haal, 1500);
    return () => clearTimeout(t.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const tot = j.totals;
  const pct = tot.total ? Math.round(((tot.done + tot.skipped + tot.failed) * 100) / tot.total) : 0;
  return <div className="ct-stappen">
    <div className="ap-blok"><div className="ap-bkop"><b><FileArchive size={14} /> PST-import {j.state === 'bezig' ? 'loopt' : j.state}</b>
      <span>{j.state === 'bezig' ? <Btn s v="d" icon={Square} onClick={async () => { if (await ask('Import stoppen? Opnieuw starten slaat al geïmporteerde berichten over.', 'Stoppen', true)) act('pst.stop', {}, { msg: 'Stoppen...' }); }}>Stoppen</Btn>
        : <Btn s v="p" icon={Play} onClick={opnieuw}>Nieuwe import</Btn>}</span></div>
      <div className="dr-balk"><i style={{ width: `${pct}%` }} /></div>
      <div className="hint" style={{ margin: 0 }}>{tot.done.toLocaleString('nl-NL')} geïmporteerd · {tot.skipped.toLocaleString('nl-NL')} overgeslagen (al aanwezig) · {tot.failed} fout · {mb(tot.bytes)} · gestart {j.started}{j.ended ? `, klaar ${j.ended}` : ''}</div>
      <div className="list ct-lijst">{j.items.map((it, i) => <div key={i} className="li"><FileArchive size={15} /><span className="m"><b>{it.label}</b>
        <small>{it.total ? `${(it.done + it.skipped + it.failed).toLocaleString('nl-NL')} van ${it.total.toLocaleString('nl-NL')} items` : 'mappen klaarzetten...'}{it.folder ? ` · nu: ${it.folder}` : ''}{it.recurring ? ` · ${it.recurring} terugkerende afspraken niet meegenomen` : ''}</small></span>
        <Chip k={it.state.startsWith('klaar') ? 'g' : it.state === 'fout' ? 'r' : it.state === 'bezig' ? 'b' : 'mu'}>{it.state}</Chip>{it.failed > 0 && <Chip k="r">{it.failed} fout</Chip>}</div>)}</div></div>
    {j.errors.length > 0 && <div className="ap-blok"><b>Niet geïmporteerd ({j.errors.length})</b><div className="dr-fouten">{j.errors.map((e, i) => <div key={i}><b>{e.folder || e.source}</b> {e.item && <code>{e.item}</code>} {e.error}</div>)}</div></div>}
  </div>;
}
