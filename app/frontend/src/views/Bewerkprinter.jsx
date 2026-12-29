// Printers > Bewerkprinter (prt.bw.*, v2.169): een printer die niets afdrukt, zodat Loftware Designer op ARM-laptops een etiketformaat krijgt.
// Eén keer klaarzetten in Intune, daarna gebruikers aan- en uitvinken. Backend: h_bewerkprinter.py.
import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, CircleAlert, CircleDashed, FolderOpen, Laptop, Pencil, Printer, RefreshCw, Tag, Trash2, Upload } from 'lucide-react';
import { act, api } from '../api.js';
import { Msg, ask, askType, openModal } from '../overlays.jsx';
import { Btn, Field, Kies, Leeg, Loading, MAX_RIJEN, Meer, MeerMenu, SearchBox, dt } from '../ui.jsx';
import { toonKlus } from '../Klus.jsx';

const STAAT = { ok: [CheckCircle2, 'ok'], fout: [CircleAlert, 'fout'], wacht: [CircleDashed, 'wacht'] };
const n = (x, een, veel) => `${x} ${x === 1 ? een : veel}`;
const goedeMaat = (w, h) => /^\d+$/.test(w) && /^\d+$/.test(h);

function Maat({ w, h, zet }) {
  return (<div className="bwp-maat">
    <Field label="Breedte (mm)" value={w} onChange={(v) => zet({ w: v })} inputMode="numeric" />
    <Field label="Hoogte (mm)" value={h} onChange={(v) => zet({ h: v })} inputMode="numeric" />
  </div>);
}

function Klaarzetten({ app, model, klaar, dicht }) {
  const [s, setS] = useState({ pad: '', w: String(app?.width || 55), h: String(app?.height || 100) });
  const zet = (x) => setS((o) => ({ ...o, ...x }));
  const kies = async () => { const r = await act('prt.bw.kies', {}, { quiet: true }); if (r?.path) zet({ pad: r.path }); };
  const start = async () => {
    const r = await act('prt.bw.maak', { path: s.pad, width: s.w, height: s.h }, { msg: 'Driver controleren...' });
    if (!r) return;
    dicht?.();
    toonKlus(r, { kolommen: [['tekst', 'Resultaat']], naKlaar: () => klaar() });   // ook als het venster eerder dichtgaat
  };
  return (<>
    <label className="f" htmlFor="bwp-zip">Zip met de driver van Loftware ({model})</label>
    <div className="bwp-pad"><input id="bwp-zip" value={s.pad} onChange={(e) => zet({ pad: e.target.value })} placeholder="tsc-driver.zip" /><Btn icon={FolderOpen} onClick={kies}>Bladeren</Btn></div>
    <Maat w={s.w} h={s.h} zet={zet} />
    <div className={dicht ? 'foot' : 'btns'} style={dicht ? undefined : { marginTop: 16 }}>
      {dicht && <Btn onClick={dicht}>Annuleren</Btn>}
      <Btn v="p" icon={Upload} disabled={!s.pad.trim() || !goedeMaat(s.w, s.h)} onClick={start}>{app?.ready ? 'Bijwerken in Intune' : 'Klaarzetten in Intune'}</Btn>
    </div>
  </>);
}

function Formaat({ app, close }) {
  const [s, setS] = useState({ w: String(app.width), h: String(app.height) });
  const ok = async () => { if (await act('prt.bw.formaat', { width: s.w, height: s.h }, { msg: 'Formaat wijzigen...' })) close(true); };
  return (<>
    <h3><Tag size={18} /> Etiketformaat</h3>
    <Maat w={s.w} h={s.h} zet={(x) => setS((o) => ({ ...o, ...x }))} />
    <div className="hint">Geldt voor iedereen die de printer heeft. Laptops nemen het over zodra ze weer bij Intune kijken, meestal binnen een dag.</div>
    <div className="foot"><Btn onClick={() => close(false)}>Annuleren</Btn><Btn v="p" disabled={!goedeMaat(s.w, s.h)} onClick={ok}>Opslaan</Btn></div>
  </>);
}

function Laptops({ l }) {
  if (!l.length) return <span className="bwp-geen">nog geen laptop bekend bij Intune</span>;
  return l.map((d) => {
    const [I, k] = STAAT[d.state] || [Laptop, ''];
    const cpu = d.cpu === 'arm' ? 'ARM' : d.cpu === 'intel' ? 'Intel/AMD' : 'processor onbekend';
    return (<span key={d.id} className={`bwp-lt ${k}`} title={d.seen ? `Laatst gezien door Intune: ${dt(d.seen)}` : undefined}>
      <I size={15} /><span><b>{d.name}</b> <small>{cpu}{d.current ? '' : `, nu in gebruik bij ${d.by}`}</small>{d.text && <em>{d.text}{d.state === 'wacht' && d.seen ? ` (laatst gezien ${dt(d.seen)})` : ''}</em>}</span></span>);
  });
}

export default function Bewerkprinter() {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [q, setQ] = useState('');
  const [toon, setToon] = useState('');
  const [wil, setWil] = useState({});   // alleen de verschillen: {gebruiker: true | false}
  const [bezig, setBezig] = useState(false);
  const laad = (fresh = true) => api('prt.bw.stand', { fresh }, { quiet: true }).then((r) => { setD(r); setFout(''); }).catch((e) => setFout(e.message));
  useEffect(() => { laad(false); }, []);
  const arm = (u) => u.laptops.some((l) => l.current && l.cpu !== 'intel');
  const users = useMemo(() => d?.users || [], [d]);
  const filter = toon || (users.some(arm) ? 'arm' : 'alle');
  const lijst = useMemo(() => {
    const z = q.trim().toLowerCase();
    return users.filter((u) => (z ? [u.name, u.upn, ...u.laptops.map((l) => l.name)].some((x) => x.toLowerCase().includes(z))
      : filter === 'alle' || (filter === 'aan' ? u.on : arm(u) || u.on)));
  }, [users, q, filter]);
  if (fout && !d) return <><Msg kind="err">{fout}</Msg><Btn s icon={RefreshCw} onClick={() => laad()}>Opnieuw proberen</Btn></>;
  if (!d) return <Loading text="Gebruikers en laptops ophalen..." />;
  if (!d.intune) return <Leeg icon={Printer} titel="Geen Intune bij deze klant" uitleg="De bewerkprinter wordt via Intune op de laptops gezet." />;

  const { app } = d;
  if (!app?.ready) return (<div className="card bwp-start">
    <h3><Printer size={18} /> Bewerkprinter klaarzetten</h3>
    <p>Op ARM-laptops opent Loftware Designer labels als A4. Met de printer {d.printer} klopt het etiketformaat weer. Hij is alleen om te bewerken en drukt niets af.</p>
    <Klaarzetten app={app} model={d.model} klaar={laad} />
  </div>);

  const erbij = users.filter((u) => !u.on && wil[u.id] === true);
  const eraf = users.filter((u) => u.on && wil[u.id] === false);
  const vink = (u, aan) => setWil((o) => { const x = { ...o }; if (aan === u.on) delete x[u.id]; else x[u.id] = aan; return x; });
  const toepassen = async () => {
    if (eraf.length && !await ask(`De printer weghalen bij ${eraf.length > 3 ? `${eraf.length} gebruikers` : eraf.map((u) => u.name).join(', ')}? Hij verdwijnt dan van hun laptop.`, 'Weghalen', true)) return;
    setBezig(true);
    try {
      const r = await act('prt.bw.gebruikers', { add: erbij.map((u) => u.id), remove: eraf.map((u) => u.id) }, { msg: 'Gebruikers bijwerken...' });
      if (r) { await laad(); setWil(Object.fromEntries(r.failed.filter((i) => i in wil).map((i) => [i, wil[i]]))); }
    } finally { setBezig(false); }
  };
  const bijwerken = () => openModal((close) => <><h3><Upload size={18} /> Driver opnieuw klaarzetten</h3><Klaarzetten app={app} model={d.model} klaar={laad} dicht={() => close()} /></>);
  const formaat = async () => { if (await openModal((close) => <Formaat app={app} close={close} />)) laad(); };
  const aan = users.filter((u) => u.on).length;
  const nogBezig = users.filter((u) => !u.on && u.laptops.some((l) => l.state === 'wacht')).length;
  const weg = async () => {
    if (!await askType(`De bewerkprinter uit Intune halen?${nogBezig ? ` Bij ${n(nogBezig, 'gebruiker', 'gebruikers')} is hij nog niet van de laptop gehaald; daar blijft hij dan staan.` : ''}`, 'VERWIJDER')) return;
    if (await act('prt.bw.weg', {}, { msg: 'Uit Intune halen...' })) laad();
  };
  return (<div className="bwp">
    <div className="bwp-kop">
      <Printer size={20} />
      <div><b>{d.printer}</b><span>{app.width} x {app.height} mm{app.driver ? `, driver ${app.driver}` : ''}. Drukt niets af.</span></div>
      <Btn s icon={Pencil} onClick={formaat}>Formaat wijzigen</Btn>
      <Btn s icon={RefreshCw} onClick={() => laad()}>Vernieuwen</Btn>
      <MeerMenu items={[{ icon: Upload, label: 'Driver opnieuw klaarzetten', onClick: bijwerken }, { icon: Trash2, label: aan ? 'Uit Intune halen (vink eerst iedereen uit)' : 'Uit Intune halen', v: 'd', disabled: !!aan, onClick: weg }]} />
    </div>
    {fout && <Msg kind="err">{fout}</Msg>}
    {app.outdated && <Msg kind="warn">Deze versie van de app zet de printer beter neer. Werk hem bij; je hebt de zip met de driver nodig. <Btn s icon={Upload} onClick={bijwerken}>Bijwerken</Btn></Msg>}
    {d.unread && <Msg kind="warn">Microsoft geeft nu niet door op welke laptops de printer staat. Aan- en uitvinken werkt wel. ({d.unread})</Msg>}
    <div className="bwp-filter">
      <SearchBox value={q} onChange={setQ} placeholder="Zoek op gebruiker of laptop..." />
      <div role="radiogroup" aria-label="Welke gebruikers">
        <Kies on={!q && filter === 'arm'} onClick={() => { setQ(''); setToon('arm'); }}>Met ARM-laptop ({users.filter((u) => arm(u) || u.on).length})</Kies>
        <Kies on={!q && filter === 'aan'} onClick={() => { setQ(''); setToon('aan'); }}>Krijgt de printer ({aan})</Kies>
        <Kies on={!q && filter === 'alle'} onClick={() => { setQ(''); setToon('alle'); }}>Iedereen ({users.length})</Kies>
      </div>
    </div>
    <div className="list bwp-lijst">
      {lijst.slice(0, MAX_RIJEN).map((u) => { const v = wil[u.id] ?? u.on; return (
        <label key={u.id} className={`li${v !== u.on ? ' gewijzigd' : ''}`}>
          <input type="checkbox" checked={v} disabled={bezig} onChange={(e) => vink(u, e.target.checked)} />
          <span className="m"><b>{u.name}</b><small>{u.upn}</small></span>
          <span className="bwp-lts"><Laptops l={u.laptops} /></span>
        </label>); })}
      {!lijst.length && <div className="li empty">{q ? 'Niets gevonden' : filter === 'aan' ? 'Nog niemand krijgt de printer' : 'Geen gebruikers'}</div>}
      <Meer totaal={lijst.length} />
    </div>
    {(erbij.length > 0 || eraf.length > 0) && <div className="bwp-voet">
      <span>{[erbij.length && `${n(erbij.length, 'gebruiker krijgt', 'gebruikers krijgen')} de printer`, eraf.length && `bij ${n(eraf.length, 'gebruiker', 'gebruikers')} gaat hij weg`].filter(Boolean).join(', ')}</span>
      <Btn disabled={bezig} onClick={() => setWil({})}>Ongedaan maken</Btn><Btn v="p" disabled={bezig} onClick={toepassen}>Toepassen</Btn>
    </div>}
  </div>);
}
