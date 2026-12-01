// Extern bureaublad (RDP) vanuit het consolevenster (v2.82). Het beeld staat in een eigen Justdata-venster; hier start en volg je het.
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AppWindow, MonitorPlay, RefreshCw, Square, UserRound } from 'lucide-react';
import { api } from './api.js';
import { Msg, toast } from './overlays.jsx';
import { Btn, Check } from './ui.jsx';
import { maat } from './Verkenner.jsx';

const Q = { quiet: true, nobusy: true, tenant: '' };
export default function Rdp({ id, aan, computer }) {
  const [info, setInfo] = useState(null);
  const [fout, setFout] = useState('');
  const [st, setSt] = useState({ open: false });
  const [f, setF] = useState({ user: '', klembord: true, vol: false, windows: false });
  const [bezig, setBezig] = useState(false);
  const laad = () => { setInfo(null); setFout(''); api('con.rdp.info', { id }, Q).then(setInfo).catch((e) => setFout(e.message)); };
  const peil = () => api('con.rdp.stand', { id }, Q).then(setSt).catch(() => {});
  useEffect(() => { if (aan && !info) { laad(); peil(); } }, [aan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!st.open) return undefined; const t = setInterval(peil, 1500); return () => clearInterval(t); }, [st.open]); // eslint-disable-line react-hooks/exhaustive-deps
  const start = async () => { setBezig(true); try { await api('con.rdp.start', { id, user: f.user.trim(), klembord: f.klembord, vol: f.vol, app: f.windows ? 'windows' : 'justdata' }, Q); await peil(); } catch (e) { toast(e.message, 'e'); } finally { setBezig(false); } };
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
          <label className="f">Gebruikersnaam (optioneel)</label><input value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && kan) start(); }} placeholder="DOMEIN\beheerder of beheerder@domein.nl" style={{ width: '100%' }} />
          <div className="hint">Het wachtwoord typ je in het venster zelf; de app ziet en bewaart het niet.</div>
          <div className="rdp-vink"><Check checked={f.klembord} onChange={(x) => setF({ ...f, klembord: x })}>Klembord delen</Check><Check checked={f.vol} onChange={(x) => setF({ ...f, vol: x })}>Volledig scherm</Check>{!st.mac && <Check checked={f.windows} onChange={(x) => setF({ ...f, windows: x })}>Met de gewone RDP-app van Windows</Check>}</div>
          <div className="btns"><Btn v="p lg" icon={MonitorPlay} disabled={!kan || bezig} onClick={start}>Verbinden</Btn><Btn icon={RefreshCw} onClick={laad}>Opnieuw controleren</Btn></div>
          {st.mac && <div className="hint">Op de Mac opent Windows App (App Store).</div>}</>}
    </div>
      {st.open && createPortal(<div className="rdp-balk"><i className={st.verbonden ? 'aan' : ''} /><MonitorPlay size={16} /><b>RDP {computer}</b>{!st.mac && <button type="button" onClick={tonen}>Venster tonen</button>}<button type="button" onClick={sluit} title="Verbinding sluiten"><Square size={12} /></button></div>, document.body)}
    </div>);
}
