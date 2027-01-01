// Facturatie > Maand afsluiten (v2.170, adviesrapport 5.5.10): de stappen van de maandafsluiting. Wat de app zelf kan nakijken telt hij;
// de rest vink je af. Daarna sluit je de maand af; staat er nog iets open, dan met een reden. Regels: h_controle.fa_maand.
import React, { useEffect, useState } from 'react';
import { CheckCircle2, CircleDashed, Lock, LockOpen } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, toast, vraagTekst } from './overlays.jsx';
import { Btn, Check, Chip, Loading, Vernieuw } from './ui.jsx';
import Mislukt from './Mislukt.jsx';

export default function MaandAfsluiten() {
  const [maand, setMaand] = useState('');
  const [d, setD] = useState(null);
  const laad = (fresh) => api('fa.maand', { maand, ...(fresh ? { fresh: true } : {}) }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message }));
  useEffect(() => { setD(null); laad(false); }, [maand]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <Loading text="Nakijken wat er nog openstaat..." />;
  if (d.error) return <Mislukt wat="De maandafsluiting" tekst={d.error} opnieuw={() => laad(true)} />;
  const klaar = d.stappen.filter((s) => s.klaar).length;
  const sluit = async () => {
    const rest = d.stappen.filter((s) => !s.klaar);
    const body = { maand: d.maand };
    if (rest.length) {
      const r = await vraagTekst(`Nog te doen: ${rest.map((s) => s.rest).join('; ')}. Waarom sluit je de maand toch af?`, { min: 5, okText: 'Toch afsluiten', title: `${d.label} afsluiten` });
      if (!r) return;
      body.reden = r;
    } else if (!await ask(`${d.label} afsluiten?`, 'Afsluiten', false, 'Maand afsluiten')) return;
    if (await act('fa.maand.afsluiten', body, { msg: 'Afsluiten...' })) { toast(`${d.label} is afgesloten.`, 'g'); laad(true); }
  };
  const heropen = async () => { const r = await vraagTekst('Waarom moet deze maand weer open? Dat komt in het logboek.', { min: 5, okText: 'Heropenen', title: `${d.label} heropenen` }); if (r && await act('fa.maand.open', { maand: d.maand, reden: r }, { msg: 'Heropenen...' })) laad(true); };
  return (
    <div className="mg-kaart">
      <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8 }}>
        <select aria-label="Maand" value={d.maand} onChange={(e) => setMaand(e.target.value)} style={{ width: 'auto' }}>{d.maanden.map((m) => <option key={m.code} value={m.code}>{m.label}{m.dicht ? ' (afgesloten)' : ''}</option>)}</select>
        {d.dicht ? <Chip k="g">Afgesloten op {d.dicht.at.slice(8, 10)}-{d.dicht.at.slice(5, 7)}-{d.dicht.at.slice(0, 4)} door {d.dicht.wie}</Chip> : <Chip k={klaar === d.stappen.length ? 'g' : 'o'}>{klaar} van {d.stappen.length} klaar</Chip>}
        <span style={{ flex: 1 }} /><Vernieuw onClick={() => laad(true)} />
        {d.dicht ? <Btn icon={LockOpen} onClick={heropen}>Heropenen</Btn> : <Btn v={klaar === d.stappen.length ? 'p' : ''} icon={Lock} onClick={sluit}>Maand afsluiten</Btn>}
      </div>
      {d.dicht?.reden && <Msg kind="info">Afgesloten terwijl nog openstond: {(d.dicht.open || []).join('; ')}. Reden: {d.dicht.reden}</Msg>}
      {d.stappen.map((s) => (
        <div key={s.key} style={{ display: 'flex', gap: 10, alignItems: 'center', padding: '9px 0', borderBottom: '1px solid var(--line, #e6ebf0)' }}>
          {s.klaar ? <CheckCircle2 size={18} color="#2e8b57" /> : <CircleDashed size={18} color="#c77700" />}
          <div style={{ flex: 1 }}><b>{s.tekst}</b><div className="hint" style={{ margin: 0 }}>{s.uitleg}{s.vink ? ` Afgevinkt door ${s.vink.wie}.` : ''}</div></div>
          {d.dicht ? null : s.hand ? <Check checked={!!s.vink} onChange={async (aan) => { if (await act('fa.maand.vink', { maand: d.maand, key: s.key, aan }, { nobusy: true })) laad(false); }}>Gedaan</Check>
            : s.open === null ? <Chip k="mu">niet op te halen</Chip> : s.open ? <Chip k="o">{s.open} open</Chip> : <Chip k="g">klaar</Chip>}
        </div>))}
    </div>);
}
