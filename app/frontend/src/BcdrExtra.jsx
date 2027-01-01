// Back-up: meldingen van een Datto BCDR-toestel en virtuele machines die er nu op draaien (h_bcdrextra). Alleen lezen. Geeft de koppeling
// een onderdeel niet, dan staat dat er rustig bij; de rest van het back-upscherm werkt gewoon door.
import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, HardDrive } from 'lucide-react';
import { api } from './api.js';
import { Msg } from './overlays.jsx';
import { Chip, dt, Loading } from './ui.jsx';

export default function BcdrExtra({ serial, naam }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState(null);
  const [fout, setFout] = useState('');
  const laad = () => { setFout(''); api('bk.bcdr.extra', { serial }, { quiet: true, nobusy: true }).then(setD).catch((e) => setFout(e.message)); };
  useEffect(() => { if (open && !d) laad(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const leeg = (k, tekst) => <div className="hint" style={{ margin: '2px 0 6px' }}>{d.notes[k] ? `Niet te zien: ${d.notes[k]}.` : tekst}</div>;
  return (
    <div style={{ marginTop: 12 }}>
      <button type="button" className="linkknop" aria-expanded={open} onClick={() => setOpen(!open)} style={{ fontWeight: 700 }}>{open ? <ChevronDown size={15} /> : <ChevronRight size={15} />} <HardDrive size={14} style={{ verticalAlign: -2 }} /> {naam || 'Datto-toestel'}: meldingen en draaiende virtuele machines</button>
      {open && (fout ? <Msg kind="warn">{fout} <button type="button" className="linkknop" onClick={laad}>Opnieuw proberen</button></Msg> : !d ? <Loading text="Ophalen bij Datto..." /> : (
        <div style={{ marginTop: 6 }}>
          <b>Meldingen van het toestel</b>
          {!d.alerts.length ? leeg('alerts', 'Geen meldingen.') : <div className="wu-lijst">{d.alerts.map((a, i) => <div key={i}>{a.type}{a.limit && <span className="hint" style={{ margin: 0 }}> ({a.limit})</span>}<small>{[a.at ? `sinds ${dt(a.at)}` : 'begintijd onbekend', a.raw !== a.type && a.raw].filter(Boolean).join(' · ')}</small></div>)}</div>}
          <div style={{ marginTop: 8 }}><b>Virtuele machines die nu op het toestel draaien</b> {d.vms.length > 0 && <Chip k="o">{d.vms.length}</Chip>}</div>
          {!d.vms.length ? leeg('vms', 'Geen. Er staat geen herstel open.') : <>
            <div className="wu-lijst">{d.vms.map((v, i) => <div key={v.id ?? i}>{v.name}<small>{[v.cpu != null && `${v.cpu} processor(s)`, v.ram && `${v.ram} geheugen`, v.network && `netwerk ${v.network}`].filter(Boolean).join(' · ')}</small></div>)}</div>
            <div className="hint">Is het herstel klaar? Zet de virtuele machine dan uit in de Datto-portal; hij gebruikt opslag en geheugen van het toestel.</div></>}
        </div>))}
    </div>);
}
