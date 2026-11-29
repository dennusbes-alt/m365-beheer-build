// Contactgegevens bij een ticket: contactpersoon, klant en locatie (bellen, mailen, langsgaan), elk met een kopieerknop.
import { useEffect, useState } from 'react';
import { Contact as ContactIcoon, Copy } from 'lucide-react';
import { api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Loading } from './ui.jsx';

export const contactInfo = (t) => openModal((close) => <ContactInfo t={t} close={close} />);

function Regel({ l, w }) {
  if (!w) return null;
  const kopie = async () => { try { await navigator.clipboard.writeText(w); toast('Gekopieerd.', 'g'); } catch { toast('Kopiëren lukt niet; selecteer de tekst.', 'e'); } };
  return <div className="mk-rij" style={{ alignItems: 'center' }}><span>{l}</span><span style={{ display: 'flex', gap: 8, alignItems: 'center' }}><b style={{ userSelect: 'text', color: 'var(--sl)' }}>{w}</b><Btn s icon={Copy} onClick={kopie} title="Kopiëren" /></span></div>;
}

function ContactInfo({ t, close }) {
  const [d, setD] = useState(null);
  useEffect(() => { api('sd.contact', { id: t.id }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message })); }, [t.id]);
  const c = d?.contact; const b = d?.company; const l = d?.location;
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><ContactIcoon size={18} />Contactgegevens</h3>
      <div className="hint" style={{ marginTop: 0 }}>{t.number || t.ref} · {t.title}</div>
      {!d ? <Loading text="Contactgegevens ophalen uit Autotask..." /> : d.error ? <Msg kind="warn">{d.error}</Msg> : <>
        {c ? <><label className="f">Contactpersoon</label><Regel l="Naam" w={c.name} /><Regel l="Functie" w={c.title} /><Regel l="Mobiel" w={c.mobile} /><Regel l="Telefoon" w={c.phone} /><Regel l="Telefoon 2" w={c.phone2} />
          <Regel l="E-mail" w={c.email} /><Regel l="E-mail 2" w={c.email2} /><Regel l="Adres" w={c.address} /><Regel l="Kamer" w={c.room} /></>
          : <Msg kind="info">Dit ticket heeft geen contactpersoon in Autotask.</Msg>}
        {l && <><label className="f">Locatie</label><Regel l="Naam" w={l.name} /><Regel l="Adres" w={l.address} /><Regel l="Kamer" w={l.room} /><Regel l="Telefoon" w={l.phone} /></>}
        <label className="f">Klant</label><Regel l="Naam" w={b.name} /><Regel l="Telefoon" w={b.phone} /><Regel l="Adres" w={b.address} /><Regel l="Website" w={b.web} />
      </>}
      <div className="foot"><button className="btn p" onClick={() => close()}>Sluiten</button></div>
    </>);
}
