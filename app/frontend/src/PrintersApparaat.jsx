// Servicedesk > Apparaten > Printer toevoegen (rmm.printers*, v2.147): printers van hetzelfde bedrijf (uitgelezen via Datto) op deze computer zetten.
// Handig bij een nieuwe computer die net in Datto staat, of als iemand een printer mist.
import { useEffect, useRef, useState } from 'react';
import { Printer, RefreshCw } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

const SOORT = { ip: 'netwerkprinter', share: 'printserver' };
const wacht = (ms) => new Promise((r) => setTimeout(r, ms));

export function printerToevoegen(x) {
  return openModal((close) => <PrintersApparaat x={x} close={close} />);
}

function PrintersApparaat({ x, close }) {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState([]);
  const [bezig, setBezig] = useState('');
  const tm = useRef(null);
  const laad = () => api('rmm.printers', { uid: x.uid }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, []);
  useEffect(() => { clearTimeout(tm.current); if (d?.running) tm.current = setTimeout(laad, 4000); }, [d]);
  if (!d) return <Loading text="Printers van dit bedrijf ophalen..." />;
  const uitlezen = async () => { const r = await act('rmm.printers.uitlezen', { uid: x.uid }, { msg: 'Computers van dit bedrijf uitlezen...' }); if (r) { toast(`${r.started} computer(s) worden uitgelezen (alleen lezen).`, 'g'); laad(); } };
  const installeer = async () => {
    const r = await act('rmm.printers.installeer', { uid: x.uid, printers: kies }, { msg: 'Printers installeren via Datto...' });
    if (!r) return;
    setBezig(r.text);
    try {
      for (let i = 0; i < 80; i += 1) {
        await wacht(3000);
        const j = await api('prt.job', { job: r.job, device: r.device }, { quiet: true }).catch(() => null);
        if (j?.done) { toast(j.text || (j.ok ? 'Gelukt.' : 'Niet gelukt.'), j.ok ? 'g' : 'e'); if (j.ok) close(true); return; }
      }
      toast('Nog geen antwoord van de computer; de installatie loopt mogelijk nog.', 'o');
    } finally { setBezig(''); }
  };
  const vrij = (d.printers || []).filter((p) => !p.has);
  return (<>
    <h3><Printer size={16} /> Printer toevoegen op {x.name}</h3>
    {d.error ? <Msg kind="err">{d.error}</Msg> : <>
      <div className="hint" style={{ marginTop: 0 }}>Printers die op de andere computers van {d.site?.name} staan{d.at ? ` (uitgelezen ${d.at})` : ''}. De app zet ze met dezelfde driver op deze computer, voor iedereen die erop inlogt.</div>
      {!d.windows && <Msg kind="warn">Dit werkt alleen op Windows-computers.</Msg>}
      {!d.online && <Msg kind="warn">{x.name} staat offline; installeren kan pas als hij online is.</Msg>}
      {d.running > 0 && <Msg kind="info">Computers worden uitgelezen... ({d.total - d.running}/{d.total})</Msg>}
      {!d.printers.length && !d.running && <Msg kind="info">De app weet nog niet welke printers dit bedrijf heeft. Lees eerst de computers van {d.site?.name} uit (alleen lezen, duurt een paar minuten).</Msg>}
      {d.printers.length > 0 && <div className="prb-keuze">{d.printers.map((p) => <label key={p.key} className="chk">
        <input type="checkbox" disabled={p.has} checked={kies.includes(p.key)} onChange={(e) => setKies(e.target.checked ? [...kies, p.key] : kies.filter((k) => k !== p.key))} />
        <span>{p.name} <small>{SOORT[p.kind] || p.kind} · {p.ip || p.path} · op {p.count} computer(s){p.has ? ' · staat er al op' : ''}{p.noLink ? ' · zonder downloadlink (driver moet er al op staan)' : ''}</small></span></label>)}</div>}
      {d.printers.length > 0 && !vrij.length && <div className="hint">Alle printers van dit bedrijf staan al op deze computer.</div>}
      {bezig && <Msg kind="info">{bezig} Even geduld...</Msg>}
    </>}
    <div className="foot">
      {!d.error && <Btn icon={RefreshCw} disabled={!!d.running} onClick={uitlezen} title="Opnieuw kijken welke printers op de computers van dit bedrijf staan">Computers uitlezen</Btn>}
      <Btn onClick={() => close()}>Sluiten</Btn>
      {!d.error && <Btn v="p" icon={Printer} disabled={!kies.length || !d.online || !d.windows || !!bezig} onClick={installeer}>Installeren</Btn>}
    </div>
  </>);
}
