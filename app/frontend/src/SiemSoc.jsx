// Kaseya SIEM: wat er bij de SOC zelf staat. De onderdrukkingsregels (tabblad Onderdrukt) en de computers met een agent (SOC-meldingen).
// Alleen lezen (h_siemsoc); wijzigen kan alleen in het portaal.
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Headset, Laptop, RefreshCw } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn, Card, Chip, csv, Kies, Loading, MAX_RIJEN, Meer, norm, SearchBox } from './ui.jsx';

function useSoc(actie, body, aan) {
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const sleutel = JSON.stringify(body);
  const laad = (fresh) => { let geldig = true; setD(null); setFout(''); api(actie, { ...body, fresh: !!fresh }, { quiet: true }).then((r) => geldig && setD(r)).catch((e) => geldig && setFout(e.message)); return () => { geldig = false; }; };
  useEffect(() => (aan ? laad(false) : undefined), [sleutel, aan]); // eslint-disable-line react-hooks/exhaustive-deps
  return [d, fout, laad];
}

export function SocRegels() {
  const [status, setStatus] = useState('active');
  const [q, setQ] = useState('');
  const [d, fout, laad] = useSoc('siem.soc.regels', { status }, true);
  if (d && !d.configured) return null;   // geen SOC gekoppeld: dit blok heeft dan geen zin
  const lijst = (d?.rules || []).filter((r) => norm(`${r.name} ${r.customer} ${r.reason} ${r.by}`).includes(norm(q).trim()));
  return (
    <Card title={`Onderdrukkingen bij de SOC${d && !d.errors.length ? ` (${d.rules.length})` : ''}`} icon={Headset} right={<div className="btns" style={{ margin: 0 }}>
      <Kies on={status === 'active'} onClick={() => setStatus('active')}>Actief</Kies><Kies on={status === 'expired'} onClick={() => setStatus('expired')}>Verlopen</Kies><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>}>
      <div className="hint" style={{ marginTop: 0 }}>Dit staat nu echt in het portaal van Kaseya SIEM. Wijzigen kan alleen daar (Events &gt; Suppression Rules).</div>
      {fout ? <Msg kind="err">{fout}</Msg> : !d ? <Loading text="Onderdrukkingen ophalen bij de SOC..." /> : <>
        {d.errors.map((e) => <Msg key={e} kind="warn">{e}</Msg>)}
        {d.rules.length > 8 && <SearchBox value={q} onChange={setQ} placeholder="Zoek op regel, klant of reden..." />}
        {!d.rules.length ? !d.errors.length && <div className="hint">{status === 'active' ? 'De SOC onderdrukt nu niets.' : 'Geen verlopen regels.'}</div>
          : <div className="wu-lijst" style={{ maxHeight: 380 }}>{lijst.slice(0, MAX_RIJEN).map((r, i) => (
            <div key={r.id || i}><b>{r.name}</b>{r.app && <> <Chip k="mu">{r.app}</Chip></>} {r.expired ? <Chip k="mu">verlopen</Chip> : <Chip k={r.until ? 'b' : 'o'}>{r.until ? `t/m ${r.until}` : 'geen einddatum bekend'}</Chip>}
              {r.reason && <div style={{ padding: 0, border: 0 }}>{r.reason}</div>}
              <small>{[r.customer || 'klant niet vermeld', r.by && `door ${r.by}`, r.changed && `gewijzigd ${r.changed}`, ...r.extra].filter(Boolean).join(' · ')}</small></div>))}
            {!lijst.length && <div>Niets gevonden.</div>}<Meer totaal={lijst.length} /></div>}
      </>}
    </Card>);
}

const STAND = { online: ['verbonden', 'g'], offline: ['niet verbonden', 'mu'], isolated: ['geïsoleerd', 'r'], '': ['onbekend', 'mu'] };
export function SocAgents() {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState('');
  const [q, setQ] = useState('');
  const [d, fout, laad] = useSoc('siem.soc.agents', {}, open);
  const lijst = (d?.agents || []).filter((a) => (!f || a.state === f) && norm(`${a.name} ${a.customer} ${a.ip} ${a.os}`).includes(norm(q).trim()));
  return (
    <Card title="Computers die de SOC bewaakt" icon={Laptop} right={<button type="button" className="linkknop" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? <>Inklappen <ChevronDown size={13} /></> : <>Tonen <ChevronRight size={13} /></>}</button>}>
      {!open ? <div className="hint" style={{ margin: 0 }}>Computers met een agent van de SOC, en of die nu verbinding heeft.</div>
        : fout ? <Msg kind="err">{fout} <button type="button" className="linkknop" onClick={() => laad(true)}>Opnieuw proberen</button></Msg> : !d ? <Loading text="Computers ophalen bij de SOC..." /> : <>
          {d.errors.map((e) => <Msg key={e} kind="warn">{e}</Msg>)}
          {!d.agents.length ? !d.errors.length && <div className="hint">De SOC kent nog geen computers.</div> : <>
            <div className="btns"><Kies on={!f} onClick={() => setF('')}>Alle ({d.agents.length})</Kies>{['online', 'offline', 'isolated'].map((s) => <Kies key={s} on={f === s} onClick={() => setF(s)}>{STAND[s][0]} ({d.counts[s]})</Kies>)}
              <Btn s onClick={() => csv('soc-computers.csv', [['Klant', 'Computer', 'Verbinding', 'Laatst verbonden', 'Systeem', 'Agent', 'IP-adres'], ...lijst.map((a) => [a.customer, a.name, STAND[a.state][0], a.last, a.os, a.version, a.ip])])}>CSV</Btn><Btn s icon={RefreshCw} onClick={() => laad(true)}>Vernieuwen</Btn></div>
            <SearchBox value={q} onChange={setQ} placeholder="Zoek op computer, klant of IP-adres..." />
            <div className="wu-lijst" style={{ maxHeight: 380 }}>{lijst.slice(0, MAX_RIJEN).map((a, i) => (
              <div key={a.id || i}><b>{a.name}</b> <Chip k={STAND[a.state][1]}>{STAND[a.state][0]}</Chip><small>{[a.customer, a.os, a.ip, a.last && `laatst verbonden ${a.last}`, a.version && `agent ${a.version}`].filter(Boolean).join(' · ')}</small></div>))}
              {!lijst.length && <div>Niets gevonden.</div>}<Meer totaal={lijst.length} /></div></>}
        </>}
    </Card>);
}
