// Wachtwoordmanager > 'Via Intune uitrollen' (v2.149, h_myglue_intune.py): MyGlue-extensie in Edge en Chrome (Windows-script met
// het browserbeleid) en de MyGlue-app op iPhone/iPad (App Store-app in Intune). Ook later bij een bestaande klant te gebruiken.
import { useEffect, useState } from 'react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

export function intuneUitrollen({ orgId, tid, naam }) {
  return openModal((close) => <Venster orgId={orgId} tid={tid} naam={naam} close={close} />, { wide: true });
}

function Venster({ orgId, tid, naam, close }) {
  const [d, setD] = useState(null);
  const [ext, setExt] = useState(true);
  const [ios, setIos] = useState(true);
  const [doel, setDoel] = useState('apparaten');
  const [iosDoel, setIosDoel] = useState('gebruikers');
  const [verplicht, setVerplicht] = useState(false);
  const [bezig, setBezig] = useState(false);
  useEffect(() => { api('wm.intune.stand', { orgId, tid }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, groups: [] })); }, [orgId, tid]);
  const doen = async () => {
    setBezig(true);
    const r = await act('wm.intune.uitrollen', { orgId, tid, extensie: ext, ios, doel, iosDoel, iosVerplicht: verplicht }, { msg: 'Uitrollen via Intune...' });
    setBezig(false);
    if (r) { toast(`Uitgerold: ${r.done.join(', ')}.`, 'g'); close(true); }
  };
  const Doel = ({ v, set, apparaten = true }) => (
    <select value={v} onChange={(e) => set(e.target.value)}>
      {apparaten && <option value="apparaten">Alle Windows-apparaten</option>}
      <option value="gebruikers">Alle gebruikers met een licentie</option>
      {(d?.groups || []).map((g) => <option key={g.id} value={g.id}>Groep: {g.name}</option>)}
    </select>);
  return (<>
    <h3>MyGlue uitrollen via Intune: {naam}</h3>
    {!d ? <Loading text="Intune van de klant bekijken..." /> : d.error ? <Msg kind="err">{d.error}</Msg> : <>
      <p className="hint">Bij de introductie van MyGlue, of later bij een klant die het al gebruikt. Opnieuw uitrollen werkt het bestaande bij en vervangt de toewijzing.</p>
      <div className="wm-intune">
        <label className="chk"><input type="checkbox" checked={ext} onChange={(e) => setExt(e.target.checked)} /> <b>Extensie in Microsoft Edge en Google Chrome</b> (Windows)</label>
        <div className="hint" style={{ margin: '2px 0 6px 24px' }}>Een script zet de MyGlue-extensie in het browserbeleid: hij installeert vanzelf en medewerkers kunnen hem niet verwijderen. Andere verplichte extensies blijven staan.
          {d.script ? <> Staat er al{d.script.ok != null ? `: gelukt op ${d.script.ok} apparaat/apparaten${d.script.fout ? `, ${d.script.fout} met een fout` : ''}` : ''}.</> : null}</div>
        {ext && <div style={{ marginLeft: 24 }}><Doel v={doel} set={setDoel} /></div>}
        <label className="chk" style={{ marginTop: 10 }}><input type="checkbox" checked={ios} onChange={(e) => setIos(e.target.checked)} /> <b>MyGlue-app op iPhone en iPad</b></label>
        <div className="hint" style={{ margin: '2px 0 6px 24px' }}>De app uit de App Store, in Intune toegevoegd.{d.app ? ' Staat er al.' : ''} Android: er is geen MyGlue-app; medewerkers gebruiken MyGlue in de browser.</div>
        {ios && <div style={{ marginLeft: 24, display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}><Doel v={iosDoel} set={setIosDoel} apparaten={false} />
          <label className="chk"><input type="checkbox" checked={verplicht} onChange={(e) => setVerplicht(e.target.checked)} /> verplicht installeren (anders beschikbaar in de Bedrijfsportal)</label></div>}
      </div>
      {ios && verplicht && <Msg kind="warn">Verplicht installeren gaat alleen stil op toestellen die het bedrijf beheert (supervised). Op eigen telefoons van medewerkers vraagt iOS eerst om toestemming.</Msg>}
      <Msg kind="info">Mac en Firefox gaan niet automatisch: medewerkers installeren de extensie daar zelf via de link in de uitleg.</Msg>
    </>}
    <div className="foot"><Btn onClick={() => close()}>Annuleren</Btn><Btn v="p" disabled={!d || !!d.error || bezig || (!ext && !ios)} onClick={doen}>Uitrollen</Btn></div>
  </>);
}
