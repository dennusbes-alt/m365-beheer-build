// Servicedesk > Apparaten > Printer toevoegen (rmm.printers*, v2.147; v2.161 centrale printerlijst): de printerlijst van het bedrijf staat er
// direct (uitgelezen + zelf toegevoegd, standaardprinter bovenaan, met driver en downloadlink). Installeren gaat stil via Datto (SYSTEM):
// driver, TCP/IP-poort, printer, afdrukvoorkeuren en eventueel als standaardprinter. Wat de printergroepen van dit apparaat voorstellen, staat al aangevinkt.
import { useEffect, useRef, useState } from 'react';
import { Printer, RefreshCw } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Chip, Loading } from './ui.jsx';

const SOORT = { ip: 'netwerkprinter', wsd: 'netwerkprinter (WSD)', ipp: 'netwerkprinter (IPP)', share: 'printserver', up: 'Universal Print' };
const wacht = (ms) => new Promise((r) => setTimeout(r, ms));

export function printerToevoegen(x) {
  return openModal((close) => <PrintersApparaat x={x} close={close} />, { wide: true });
}

function PrintersApparaat({ x, close }) {
  const [d, setD] = useState(null);
  const [kies, setKies] = useState(null);
  const [std, setStd] = useState('');
  const [bezig, setBezig] = useState('');
  const tm = useRef(null);
  const laad = () => api('rmm.printers', { uid: x.uid }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(tm.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { clearTimeout(tm.current); if (d?.running) tm.current = setTimeout(laad, 4000); }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {   // eerste keer: voorstel van de printergroepen van dit apparaat aanvinken
    if (!d?.printers || kies !== null) return;
    const kan = new Set(d.printers.filter((p) => p.installable && !p.has).map((p) => p.key));
    const voor = (d.suggest?.keys || []).filter((k) => kan.has(k));
    setKies(voor);
    const s = d.suggest?.default || d.orgDefault || '';
    setStd(voor.includes(s) ? s : '');
  }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Printers van dit bedrijf ophalen..." />;
  const gekozen = kies || [];
  const voorstelKan = (d.suggest?.keys || []).some((k) => (d.printers || []).some((p) => p.key === k && p.installable && !p.has));
  const zet = (k, aan) => {
    const n = aan ? [...gekozen, k] : gekozen.filter((y) => y !== k);
    setKies(n);
    if (!aan && std === k) setStd('');
  };
  const uitlezen = async () => { const r = await act('rmm.printers.uitlezen', { uid: x.uid }, { msg: 'Computers van dit bedrijf uitlezen...' }); if (r) { toast(`${r.started} computer(s) worden uitgelezen (alleen lezen).`, 'g'); laad(); } };
  const installeer = async () => {
    if (!gekozen.length) { toast('Kies minstens een printer.', 'o'); return; }
    const r = await act('rmm.printers.installeer', { uid: x.uid, printers: gekozen, default: std || undefined }, { msg: 'Printers installeren via Datto...' });
    if (!r) return;
    setBezig(r.text);
    try {
      for (let i = 0; i < 80; i += 1) {
        await wacht(3000);
        const j = await api('prt.job', { job: r.job, device: r.device }, { quiet: true }).catch(() => null);
        if (j?.done) { toast(j.text || (j.ok ? 'Gelukt.' : 'Niet gelukt.'), j.ok ? 'g' : 'e'); if (j.ok) close(true); else laad(); return; }
      }
      toast('Nog geen antwoord van de computer; de installatie loopt mogelijk nog.', 'o');
    } finally { setBezig(''); }
  };
  const lijst = d.printers || [];
  const vrij = lijst.filter((p) => !p.has && p.installable);
  const leeg = !lijst.length;
  const namen = Object.fromEntries(lijst.map((p) => [p.key, p.name]));
  return (<>
    <h3><Printer size={16} /> Printer toevoegen op {x.name}</h3>
    {d.error ? <Msg kind="err">{d.error}</Msg> : <>
      <div className="hint" style={{ marginTop: 0 }}>De printerlijst van {d.site?.name || 'dit bedrijf'}{d.at ? ` (computers uitgelezen ${d.at})` : ''}. De app installeert stil via Datto RMM:
        driver, poort en printer, voor iedereen die op deze computer inlogt.</div>
      {d.suggest?.groups?.length > 0 && <div className="hint">{voorstelKan ? 'Aangevinkt volgens de printergroep' : 'Printergroep'}{d.suggest.groups.length > 1 ? 'en' : ''} van deze computer: {d.suggest.groups.join(', ')}{voorstelKan ? '.' : '; die printers staan er al op.'}</div>}
      {!d.windows && <Msg kind="warn">Dit werkt alleen op Windows-computers.</Msg>}
      {!d.online && <Msg kind="warn">{x.name} staat offline; installeren kan pas als hij online is.</Msg>}
      {d.running > 0 && <Msg kind="info">Computers worden uitgelezen... ({d.total - d.running}/{d.total})</Msg>}
      {leeg && !d.running && <Msg kind="info">Er staan nog geen printers in de lijst van {d.site?.name || 'dit bedrijf'}. Lees de computers van dit bedrijf uit (alleen lezen, duurt een paar minuten),
        of voeg een printer toe bij Microsoft 365 &gt; Apparaten &gt; Printers &gt; Bij de computers &gt; Nieuwe printer.</Msg>}
      {!leeg && <div className="prb-keuze prb-centraal">{lijst.map((p) => <label key={p.key} className={`chk ${!p.installable ? 'uit' : ''}`} title={p.reason || ''}>
        <input type="checkbox" disabled={p.has || !p.installable} checked={gekozen.includes(p.key)} onChange={(e) => zet(p.key, e.target.checked)} />
        <span><b>{p.name}</b>{p.isDefault && <> <Chip k="g">standaard</Chip></>}{p.has && <> <Chip k="mu">staat er al op</Chip></>}{p.prefs && <> <Chip k="b" title="Dubbelzijdig, kleur of papier worden ingesteld">voorkeuren</Chip></>}
          <small>{[SOORT[p.kind] || p.kind, p.ip ? `${p.ip}${p.port && p.port !== `IP_${p.ip}` ? ` (poort ${p.port})` : ''}` : p.path, [p.brand, p.model].filter(Boolean).join(' '),
            p.count ? `op ${p.count} computer(s)` : 'zelf toegevoegd'].filter(Boolean).join(' · ')}</small>
          {p.installable && p.kind !== 'share' && <small>Driver: {p.driver || 'uit het pakket'}{p.driverUrl ? <> · <span title={p.driverUrl}>downloadlink</span></> : p.stored ? ' · bewaard in SharePoint' : p.noLink ? ' · zonder downloadlink (de driver moet er al op staan)' : ''}</small>}
          {!p.installable && <small>Niet te installeren: {p.reason}</small>}</span></label>)}</div>}
      {!leeg && !vrij.length && <div className="hint">Alle printers die te installeren zijn, staan al op deze computer.</div>}
      {gekozen.length > 0 && <div className="prb-op" style={{ marginTop: 8 }}>
        <label className="f" htmlFor="prb-std">Als standaardprinter instellen</label>
        <select id="prb-std" value={std} onChange={(e) => setStd(e.target.value)}>
          <option value="">Nee, standaardprinter niet wijzigen</option>
          {gekozen.map((k) => <option key={k} value={k}>{namen[k]}{k === d.orgDefault ? ' (standaard van het bedrijf)' : ''}</option>)}</select>
        <div className="hint" style={{ margin: 0 }}>Geldt voor elke gebruiker van deze computer (bij de volgende aanmelding; de aangemelde gebruiker meteen).</div>
      </div>}
      {bezig && <Msg kind="info">{bezig} Even geduld...</Msg>}
    </>}
    <div className="foot">
      {!d.error && leeg && <Btn icon={RefreshCw} disabled={!!d.running} onClick={uitlezen} title="Kijken welke printers op de computers van dit bedrijf staan (alleen lezen)">Computers uitlezen</Btn>}
      {!d.error && !leeg && <button type="button" className="lnk prb-lnk" disabled={!!d.running} onClick={uitlezen} title="Opnieuw kijken welke printers op de computers van dit bedrijf staan">computers opnieuw uitlezen</button>}
      <Btn onClick={() => close()}>Sluiten</Btn>
      {!d.error && <Btn v="p" icon={Printer} disabled={!gekozen.length || !d.online || !d.windows || !!bezig} onClick={installeer}>{gekozen.length > 1 ? `${gekozen.length} printers installeren` : 'Installeren'}</Btn>}
    </div>
  </>);
}
