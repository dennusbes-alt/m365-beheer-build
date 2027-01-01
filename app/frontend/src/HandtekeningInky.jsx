// De handtekening vanzelf in INKY zetten: venster openen, de medewerker logt zelf in, de app vult in en leest na (h_inkyvenster.py).
import { useEffect, useRef, useState } from 'react';
import { RotateCcw, Users, Wand2, X } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

const FASE = {
  inloggen: 'Log in bij INKY in het venster dat is geopend. De app gaat daarna vanzelf verder.', lezen: 'Kijken wat er nu in INKY staat...', vraag: 'Wachten op je keuze...',
  afbeeldingen: 'Logo en banner naar INKY sturen...', opslaan: 'Instellingen opslaan en nalezen...',
};
const bezigMet = (s) => !!s?.fase && !['klaar', 'fout'].includes(s.fase);

export function InkyZetten({ id, naam, d, setD, gewijzigd, klaar }) {
  const [s, setS] = useState(null);
  const gevraagd = useRef(false); const liep = useRef(false);
  const bezig = bezigMet(s);
  const stand = (x = {}) => api('ik.ht.inky.stand', { teamId: id, ...x }).then(setS).catch(() => {});
  useEffect(() => { liep.current = false; gevraagd.current = false; stand(); }, [id]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!bezig) return undefined;
    const t = setInterval(stand, 1000);
    return () => clearInterval(t);
  }, [bezig, id]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!s) return;
    if (s.fase === 'vraag' && !gevraagd.current) {
      gevraagd.current = true;
      ask(`In INKY staat bij ${naam} al een handtekening aan${s.bestaand ? ` (${s.bestaand})` : ''}. INKY heeft er één per klant, dus deze wordt vervangen. ${s.wat === 'proef'
        ? 'Op proef krijgt niemand nog vanzelf een handtekening, tot je hem voor iedereen aanzet. ' : ''}De oude wordt op deze computer bewaard, zodat je hem kunt terugzetten.`, 'Vervangen')
        .then((ja) => stand(ja ? { door: true } : { stop: true }));
    }
    if (liep.current && !bezig) {
      liep.current = false;
      if (s.fase === 'klaar') api('ik.ht.get', { teamId: id }).then((n) => {
        setD((o) => ({ ...o, klaar: n.klaar, inky: n.inky, stand: n.stand }));
        if (s.wat === 'iedereen' && n.stand === 'ingesteld') klaar();
        toast(s.wat === 'vorige' ? 'De oude handtekening staat weer in INKY.' : s.wat === 'iedereen' ? `De handtekening staat aan voor iedereen bij ${naam}.` : 'De handtekening staat op proef in INKY.', 'g');
      }).catch(() => {});
    }
    if (bezig) liep.current = true;
  }, [s]);   // eslint-disable-line react-hooks/exhaustive-deps
  const start = async (wat) => {
    if (wat === 'iedereen' && !await ask(`De handtekening aanzetten voor alle medewerkers van ${naam}? Hij komt dan vanzelf onder elke e-mail naar buiten.`, 'Voor iedereen aanzetten')) return;
    if (wat === 'vorige' && !await ask(`De handtekening terugzetten die bij ${naam} in INKY stond voordat de app er iets in zette?`, 'Terugzetten')) return;
    gevraagd.current = false;
    const r = await act('ik.ht.inky.start', { teamId: id, wat }, { nobusy: true });
    if (r) { liep.current = true; setS(r); }
  };
  if (!s) return null;
  if (!s.kan) return <Msg kind="info">Automatisch invullen werkt in de app zelf, niet in een browser. Hieronder staat wat je in INKY invult.</Msg>;
  const aan = d.stand === 'ingesteld'; const proef = d.inky?.wat === 'proef' && !aan;
  return (<div style={{ display: 'grid', gap: 10, marginBottom: 12 }}>
    {bezig ? <Msg kind="info"><span style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}><span className="spin" aria-hidden="true" /><span role="status" style={{ flex: 1 }}>{FASE[s.fase] || 'Bezig...'}</span>
      {['inloggen', 'vraag'].includes(s.fase) && <Btn s icon={X} onClick={() => stand({ stop: true })}>Stoppen</Btn>}</span></Msg>
      : <div className="btns" style={{ alignItems: 'center' }}>
        {aan ? gewijzigd && <Btn v="p" icon={Wand2} onClick={() => start('iedereen')}>Wijziging in INKY zetten</Btn>
          : proef ? <><Btn v="p" icon={Users} onClick={() => start('iedereen')}>Voor iedereen aanzetten</Btn><Btn icon={Wand2} onClick={() => start('proef')}>Opnieuw op proef zetten</Btn></>
            : <Btn v="p" icon={Wand2} onClick={() => start('proef')}>Op proef in INKY zetten</Btn>}
        {s.vorige && <Btn icon={RotateCcw} onClick={() => start('vorige')}>Oude handtekening terugzetten</Btn>}
      </div>}
    {!bezig && s.fase === 'fout' && <Msg kind="err">{s.fout}</Msg>}
    {!bezig && proef && <Msg kind="info">De handtekening staat op proef. Zet hem in INKY bij één medewerker aan, stuur een proefmail naar een adres buiten het bedrijf en kijk of de telefoonnummers kloppen. Is het goed, zet hem dan voor iedereen aan.</Msg>}
    {!bezig && s.niet.length > 0 && <Msg kind="warn">Dit kan INKY niet overnemen:<ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{s.niet.map((x) => <li key={x}>{x}</li>)}</ul></Msg>}
    {!bezig && s.anders.length > 0 && <Msg kind="warn">INKY heeft {s.anders.length} instelling{s.anders.length === 1 ? '' : 'en'} anders opgeslagen dan bedoeld. Kijk het voorbeeld in INKY na: {s.anders.map((x) => x.replace(/^signature/, '')).join(', ')}.</Msg>}
  </div>);
}
