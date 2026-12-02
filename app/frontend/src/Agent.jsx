// Datto RMM-agent per klant (v2.88): hetzelfde als 'Add Device' in Datto. Downloaden (in Downloads), de link delen of de installatieopdracht kopiëren,
// voor Windows, macOS en Linux. Backend: h_apparaatbeheer (rmm.agent, rmm.agent.download).
import { useEffect, useState } from 'react';
import { Apple, Building2, Check, Copy, Download, FolderOpen, Link2, Monitor, Search, Server, Terminal, X } from 'lucide-react';
import { api } from './api.js';
import { openModal, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const O = { quiet: true, nobusy: true };
const OS = [['windows', 'Windows', Monitor], ['mac', 'macOS', Apple], ['linux', 'Linux', Terminal]];

export const openAgent = (siteUid, naam) => openModal((close) => <AgentVenster siteUid={siteUid} naam={naam} close={close} />, { xl: true });

function Kopie({ tekst, label, icon: I }) {
  const [ok, setOk] = useState(false);
  return (
    <div className="ag-kopie">
      <span className="ag-veld" title={tekst}><I size={14} /><code>{tekst}</code></span>
      <Btn s v="p" icon={ok ? Check : Copy} onClick={() => navigator.clipboard.writeText(tekst).then(() => { setOk(true); toast(`${label} gekopieerd.`, 'g'); setTimeout(() => setOk(false), 2000); })}>{ok ? 'Gekopieerd' : 'Kopiëren'}</Btn>
    </div>);
}

function Kiezer({ onKies }) {
  const [sites, setSites] = useState(null);
  const [q, setQ] = useState('');
  useEffect(() => { api('rmm.sites', {}, O).then((r) => setSites(r.sites)).catch((e) => { toast(e.message, 'e'); setSites([]); }); }, []);
  const l = (sites || []).filter((s) => !q || s.name.toLowerCase().includes(q.toLowerCase()));
  return <>
    <div className="vk-zoek ag-zoek"><Search size={15} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === 'Enter' && l.length === 1) onKies(l[0]); }} placeholder="Zoek de klant (Datto-site)..." /></div>
    <div className="list ag-sites">
      {!sites && <div className="loading"><span className="spin" />Klanten ophalen uit Datto RMM...</div>}
      {sites && !l.length && <div className="hint" style={{ padding: 12 }}>Geen klant gevonden.</div>}
      {l.slice(0, 300).map((s) => <div key={s.uid} className="li" onClick={() => onKies(s)}><Building2 size={16} /><span className="m"><b>{s.name}</b></span>{s.devices != null && <span className="hint" style={{ margin: 0 }}>{s.devices} apparaten</span>}</div>)}
    </div>
  </>;
}

function AgentVenster({ siteUid, naam, close }) {
  const [site, setSite] = useState(siteUid ? { uid: siteUid, name: naam } : null);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const [neer, setNeer] = useState({});   // os -> 'bezig' | {naam, x}
  useEffect(() => {
    if (!site) return;
    setD(null); setFout(''); setNeer({});
    api('rmm.agent', { siteUid: site.uid }, O).then(setD).catch((e) => setFout(e.message));
  }, [site]);
  const download = async (os) => {
    setNeer((n) => ({ ...n, [os]: 'bezig' }));
    try {
      const r = await api('rmm.agent.download', { siteUid: site.uid, os }, O);
      setNeer((n) => ({ ...n, [os]: r }));
      toast(`${r.naam} staat in Downloads.`, 'g');
    } catch (e) { setNeer((n) => ({ ...n, [os]: null })); toast(e.message, 'e'); }
  };
  return <>
    <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Server size={18} /> Datto-agent installeren{site ? <>: <span className="ag-klant">{d?.site || site.name}</span></> : ''}</h3>
    {!site ? <><div className="hint" style={{ marginTop: 0 }}>Kies de klant. De agent meldt het apparaat dan direct bij de juiste klant in Datto RMM aan.</div><Kiezer onKies={setSite} /></> : <>
      <div className="hint" style={{ marginTop: 0 }}>Download de agent, deel de link met de klant of plak de installatieopdracht op de computer. Het apparaat komt vanzelf bij <b>{d?.site || site.name}</b>.
        {!siteUid && <> <button type="button" className="linkknop" onClick={() => setSite(null)}>andere klant</button></>}</div>
      {fout && <div className="vk-fout"><X size={18} /><div>{fout}</div></div>}
      {!d && !fout && <div className="loading"><span className="spin" />Agent-gegevens ophalen...</div>}
      {d && <div className="ag-raster">{OS.map(([k, t, I]) => {
        const x = d.links[k]; const n = neer[k];
        const nietOp = k !== 'windows' && d.onDemand;
        return (
          <div key={k} className={`ag-kaart${nietOp ? ' uit' : ''}`}>
            <div className="ag-kop"><span className="ag-ic"><I size={22} /></span><b>{t}</b></div>
            {nietOp ? <div className="hint">macOS en Linux kunnen alleen op een Managed site. Deze klant is een On Demand-site.</div> : <>
              <div className="ag-stap"><span>1</span>Download de agent</div>
              {n && n !== 'bezig' ? <div className="ag-klaar"><Check size={15} /><span title={n.pad}>{n.naam}</span><Btn s icon={FolderOpen} onClick={() => api('rmm.agent.tonen', { x: n.x }, O).catch((e) => toast(e.message, 'e'))}>Tonen</Btn></div>
                : <Btn v="p" icon={Download} disabled={n === 'bezig'} onClick={() => download(k)}>{n === 'bezig' ? 'Downloaden...' : 'Downloaden'}</Btn>}
              <div className="ag-stap"><span>2</span>Of deel de link</div>
              <Kopie tekst={x.url} label="Link" icon={Link2} />
              <div className="ag-stap"><span>3</span>Of plak de opdracht</div>
              <Kopie tekst={x.cmd} label="Opdracht" icon={Terminal} />
              <div className="ag-sub">In: {x.cmdLabel}</div>
            </>}
          </div>);
      })}</div>}
      {d && <div className="hint">{d.onDemand ? 'On Demand-site: ' : ''}De Windows-agent installeert stil op de achtergrond (beheerdersrechten nodig). Op een Mac moet na installatie toegang worden gegeven onder Privacy en beveiliging (AEM Agent). Linux heeft mono-devel nodig.</div>}
    </>}
    <div className="foot"><button type="button" className="btn" onClick={() => close()}>Sluiten</button></div>
  </>;
}
