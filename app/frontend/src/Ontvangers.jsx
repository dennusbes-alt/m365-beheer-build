// Ontvangers van een klantbericht (v2.143): per contactpersoon Aan of Cc, extra adressen voor Aan en Cc, en een nieuwe contactpersoon
// aanmaken. Gebruikt door Klant informeren, Planning voorleggen en Uitleg aan medewerkers.
import { useState } from 'react';
import { ContactSnel } from './Contact.jsx';
import { Msg } from './overlays.jsx';
import { Chip } from './ui.jsx';

const losse = (s) => String(s || '').split(/[;, \n]+/).map((x) => x.trim()).filter(Boolean);
const geldig = (x) => /^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(x);

export function beginOntvangers(contacts) {
  const c = (contacts || []).find((x) => x.primary) || (contacts || [])[0];
  return { aan: c ? [c.email] : [], cc: [], aanExtra: '', ccExtra: '' };
}

// Uitkomst voor de API: {to, cc, fout}. Wie zowel in Aan als Cc staat, staat alleen in Aan.
export function adressen(o) {
  const to = [...new Set([...o.aan, ...losse(o.aanExtra)].map((x) => x.toLowerCase()))];
  const cc = [...new Set([...o.cc, ...losse(o.ccExtra)].map((x) => x.toLowerCase()))].filter((x) => !to.includes(x));
  const fout = [...losse(o.aanExtra), ...losse(o.ccExtra)].filter((x) => !geldig(x));
  return { to, cc, fout };
}

export function Ontvangers({ value, onChange, contacts, bedrijf, ccHint = 'Bijv. een collega of de projectleider' }) {
  const [contacten, setContacten] = useState(contacts || []);
  const [erbij, setErbij] = useState(false);
  const o = value;
  const zet = (k, w) => onChange({ ...o, [k]: w });
  const rol = (mail) => (o.aan.includes(mail) ? 'aan' : o.cc.includes(mail) ? 'cc' : '');
  const kies = (mail, r) => onChange({ ...o, aan: r === 'aan' ? [...new Set([...o.aan, mail])] : o.aan.filter((x) => x !== mail), cc: r === 'cc' ? [...new Set([...o.cc, mail])] : o.cc.filter((x) => x !== mail) });
  const { to, cc, fout } = adressen(o);
  return (
    <div className="ont">
      <label className="f">Ontvangers</label>
      {contacten.length ? <div className="ont-lijst">{contacten.map((c) => {
        const r = rol(c.email);
        return (<div key={c.id ?? c.email} className={'ont-rij' + (r ? ' ' + r : '')}>
          <span><b>{c.name}</b>{c.primary && <Chip k="b">primair</Chip>}<br /><small>{c.email}{c.title ? ` · ${c.title}` : ''}</small></span>
          <div className="ont-keus" role="group" aria-label={`Ontvanger ${c.name}`}>
            {[['aan', 'Aan'], ['cc', 'Cc'], ['', '-']].map(([k, l]) => <button key={l} type="button" className={r === k ? 'aan' : ''} onClick={() => kies(c.email, k)} title={k ? `${l}: ${c.email}` : 'Niet versturen'}>{l}</button>)}
          </div>
        </div>);
      })}</div> : <div className="hint">Geen contactpersonen met een e-mailadres{bedrijf?.name ? ` bij ${bedrijf.name}` : ''}; vul hieronder een adres in.</div>}
      {erbij ? <ContactSnel mailNodig bedrijf={bedrijf} onAnnuleer={() => setErbij(false)}
        onKlaar={(c) => { setContacten((l) => [...l.filter((x) => x.id !== c.id), c]); onChange({ ...o, aan: [...new Set([...o.aan, c.email])] }); setErbij(false); }} />
        : bedrijf?.id != null && <button type="button" className="linkknop" onClick={() => setErbij(true)}>Nieuwe contactpersoon aanmaken</button>}
      <div className="ont-extra">
        <label>Ook aan<input value={o.aanExtra} onChange={(e) => zet('aanExtra', e.target.value)} placeholder="Ander e-mailadres (meerdere met ; of ,)" /></label>
        <label>Cc<input value={o.ccExtra} onChange={(e) => zet('ccExtra', e.target.value)} placeholder={ccHint} /></label>
      </div>
      {fout.length > 0 && <Msg kind="warn">Geen geldig e-mailadres: {fout.join(', ')}</Msg>}
      <div className="ont-samen">{to.length ? <>Aan: <b>{to.join(', ')}</b></> : <span style={{ color: 'var(--rd)' }}>Nog geen ontvanger gekozen.</span>}{cc.length > 0 && <> · Cc: {cc.join(', ')}</>}</div>
    </div>);
}
