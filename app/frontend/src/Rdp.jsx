// Extern bureaublad (RDP) vanuit het consolevenster (v2.82). Het beeld staat in een eigen Justdata-venster; hier start en volg je het.
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AppWindow, KeyRound, MonitorPlay, RefreshCw, Square, UserRound } from 'lucide-react';
import { api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check } from './ui.jsx';
import { maat } from './Verkenner.jsx';

const Q = { quiet: true, nobusy: true, tenant: '' };
function Aanwijzen({ alles, begin, org, close }) {
  const [s, setS] = useState(() => new Set(begin));
  const [q, setQ] = useState('');
  const l = alles.filter((x) => `${x.name} ${x.user} ${x.resource} ${x.category}`.toLowerCase().includes(q.trim().toLowerCase()));
  return <><h3>Wachtwoorden voor RDP bij {org}</h3><div className="hint">Vink alleen de roterende serverwachtwoorden aan. Dit geldt voor alle servers van deze klant en voor iedereen met consolerechten. De wachtwoorden zelf zie je hier niet.</div>
    <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.stopPropagation()} placeholder="Zoeken op naam of gebruiker" style={{ width: '100%', margin: '8px 0' }} />
    <div className="list" style={{ maxHeight: 340 }}>{l.slice(0, 200).map((x) => <label key={x.id} className="li"><input type="checkbox" checked={s.has(x.id)} onChange={() => setS((o) => { const n = new Set(o); if (n.has(x.id)) n.delete(x.id); else n.add(x.id); return n; })} /><span className="m"><b>{x.name}</b><small>{[x.user, x.resource, x.category].filter(Boolean).join(' · ')}</small></span></label>)}</div>
    <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="button" className="btn p" onClick={() => close([...s])}>Opslaan ({s.size})</button></div></>;
}

export default function Rdp({ id, aan, computer }) {
  const [info, setInfo] = useState(null);
  const [fout, setFout] = useState('');
  const [st, setSt] = useState({ open: false });
  const [f, setF] = useState({ user: '', klembord: true, vol: false, windows: false });
  const [bezig, setBezig] = useState(false);
  const [ww, setWw] = useState(null);   // roterende wachtwoorden uit IT Glue (zonder het wachtwoord zelf)
  const [kiesWw, setKiesWw] = useState('');
  const laadWw = () => { setWw(null); api('con.rdp.wachtwoorden', { id }, Q).then((r) => { setWw(r); const m = r.items.filter((x) => x.match); if (m.length === 1) kies(m[0]); }).catch((e) => setWw({ items: [], fout: e.message })); };
  const wijsAan = async () => { const ids = await openModal((close) => <Aanwijzen alles={ww.all} begin={ww.items.filter((x) => x.chosen).map((x) => x.id)} org={ww.org} close={close} />, { wide: true }); if (!ids) return; try { await api('con.rdp.aanwijzen', { id, ids }, Q); laadWw(); } catch (e) { toast(e.message, 'e'); } };
  const kies = (x) => { setKiesWw(x ? x.id : ''); setF((o) => ({ ...o, user: x ? (x.login || x.user) : '' })); };
  const laad = () => { setInfo(null); setFout(''); api('con.rdp.info', { id }, Q).then((r) => { setInfo(r); if (r.server) laadWw(); }).catch((e) => setFout(e.message)); };
  const peil = () => api('con.rdp.stand', { id }, Q).then(setSt).catch(() => {});
  useEffect(() => { if (aan && !info) { laad(); peil(); } }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!st.open) return undefined; const t = setInterval(peil, 1500); return () => clearInterval(t); }, [st.open]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = async () => { setBezig(true); try { await api('con.rdp.start', { id, user: f.user.trim(), klembord: f.klembord, vol: f.vol, app: f.windows ? 'windows' : 'justdata', ww: kiesWw || undefined }, Q).then((r) => r.copied && toast('Het wachtwoord staat 45 seconden op het klembord: plak het met Cmd+V.', 'g')); await peil(); } catch (e) { toast(e.message, 'e'); } finally { setBezig(false); } };
  const tonen = () => api('con.rdp.tonen', { id }, Q).catch((e) => toast(e.message, 'e'));
  const sluit = () => api('con.rdp.stop', { id }, Q).then(() => setTimeout(peil, 1300)).catch(() => {});
  const kan = info && info.aan && info.poortOpen;
  return (
    <div className="vk rdp"><div className="rdp-kaart">
      <div className="rdp-kop"><span><MonitorPlay size={30} /></span><div><h2>Extern bureaublad</h2><div>{computer} · versleuteld via Justdata beheer, zonder Agent Browser en zonder open poort</div></div></div>
      {fout && <Msg kind="warn">{fout}</Msg>}
      {!info && !fout && <div className="vk-leeg"><span className="spin" />Controleren of extern bureaublad aan staat...</div>}
      {info && !kan && <Msg kind="warn">{!info.aan ? 'Extern bureaublad staat uit op deze computer. Zet het in Windows aan (Instellingen > Systeem > Extern bureaublad) en controleer opnieuw.' : `Extern bureaublad staat aan, maar poort ${info.poort} reageert niet. Controleer de service Remote Desktop Services (TermService).`}</Msg>}
      {info && !info.server && kan && <Msg kind="info">Dit is geen server: meld je je hier aan, dan wordt het scherm van de medewerker vergrendeld. Gebruik bij een werkplek liever Meekijken.</Msg>}
      {info?.sessies?.length > 0 && <div className="rdp-sessies"><b>Nu aangemeld</b>{info.sessies.map((s) => <div key={s}><UserRound size={14} /> {s}</div>)}</div>}
      {st.open ? <>
        <div className={`rdp-stand${st.verbonden ? ' aan' : ''}`}><i />{st.verbonden ? `Verbonden · ${maat(st.in)} ontvangen, ${maat(st.uit)} verstuurd` : st.fout || 'Het venster wordt geopend. Meld je daar aan.'}</div>
        <div className="btns">{!st.mac && <Btn v="p lg" icon={AppWindow} onClick={tonen}>Venster tonen</Btn>}<Btn icon={Square} onClick={sluit}>Verbinding sluiten</Btn></div></>
        : <>
          {info?.server && (ww === null ? <div className="hint"><span className="spin" /> Roterende wachtwoorden zoeken in IT Glue...</div> : ww.fout ? <Msg kind="warn">IT Glue: {ww.fout} <button type="button" className="linkknop" onClick={laadWw}>opnieuw</button></Msg> : <div className="rdp-ww">
            <label className="f">Automatisch aanmelden met een roterend wachtwoord uit IT Glue</label>
            {ww.reason && <Msg kind="warn">{ww.reason}</Msg>}
            {ww.items.length > 0 && <div className="list" style={{ maxHeight: 210 }}>
              <div className={`li${!kiesWw ? ' on' : ''}`} onClick={() => kies(null)}><UserRound size={16} /><span className="m"><b>Zelf aanmelden</b><small>Wachtwoord typen, bijvoorbeeld uit Keeper</small></span></div>
              {ww.items.map((x) => <div key={x.id} className={`li${kiesWw === x.id ? ' on' : ''}`} onClick={() => kies(x)}><KeyRound size={16} /><span className="m"><b>{x.name}</b><small>{[x.login || x.user, x.resource, x.updated && `gewijzigd ${x.updated}`].filter(Boolean).join(' · ')}</small></span>{x.match && <em>deze server</em>}</div>)}
            </div>}
            {ww.directie && ww.all?.length > 0 && <button type="button" className="linkknop" onClick={wijsAan}>Wachtwoorden aanwijzen die hier te kiezen zijn</button>}</div>)}
          <label className="f">Gebruikersnaam{kiesWw ? '' : ' (optioneel)'}</label><input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && kan) start(); }} placeholder="DOMEIN\beheerder of beheerder@domein.nl" style={{ width: '100%' }} />
          <div className="hint">{kiesWw ? 'Het actuele wachtwoord wordt pas bij verbinden uit IT Glue gehaald en niet getoond of bewaard. Werkt de naam niet, zet er dan het domein voor (DOMEIN\\naam) of de computernaam (.\\naam).' : 'Het wachtwoord typ je in het venster zelf; de app ziet en bewaart het niet.'}</div>
          <div className="rdp-vink"><Check checked={f.klembord} onChange={(x) => setF({ ...f, klembord: x })}>Klembord delen</Check><Check checked={f.vol} onChange={(x) => setF({ ...f, vol: x })}>Volledig scherm</Check>{!st.mac && !kiesWw && <Check checked={f.windows} onChange={(x) => setF({ ...f, windows: x })}>Met de gewone RDP-app van Windows</Check>}</div>
          <div className="btns"><Btn v="p lg" icon={MonitorPlay} disabled={!kan || bezig} onClick={start}>{kiesWw ? 'Verbinden en aanmelden' : 'Verbinden'}</Btn><Btn icon={RefreshCw} onClick={laad}>Opnieuw controleren</Btn></div>
          {st.mac && <div className="hint">Op de Mac opent Windows App (App Store).</div>}</>}
    </div>
      {st.open && createPortal(<div className="rdp-balk"><i className={st.verbonden ? 'aan' : ''} /><MonitorPlay size={16} /><b>RDP {computer}</b>{!st.mac && <button type="button" onClick={tonen}>Venster tonen</button>}<button type="button" onClick={sluit} title="Verbinding sluiten"><Square size={12} /></button></div>, document.body)}
    </div>);
}
