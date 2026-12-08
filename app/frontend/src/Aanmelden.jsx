// Microsoft-aanmelding verlopen door het aanmeldbeleid van Justdata (voorwaardelijke toegang: aanmeldfrequentie, MFA opnieuw).
// Stil een token halen lukt dan niet meer; de server stuurt `relogin` mee en api.js geeft het event 'jd-aanmelden'.
// Deze balk biedt dan één knop: opnieuw aanmelden in de browser met hetzelfde account, daarna werkt alles weer.
import { useEffect, useState } from 'react';
import { LogIn, X } from 'lucide-react';
import { api } from './api.js';
import { toast } from './overlays.jsx';
import { Btn } from './ui.jsx';

let lopend = null;
export function aanmelden() {   // één browserlogin tegelijk, ook als meerdere schermen tegelijk vragen
  if (!lopend) {
    lopend = api('auth.opnieuw', {}, { tenant: '', blokkeer: true, msg: 'Opnieuw aanmelden in de browser...' })
      .then(() => { window.dispatchEvent(new Event('jd-aangemeld')); toast('Opnieuw aangemeld. Je kunt verder.', 'g'); })
      .finally(() => { lopend = null; });
  }
  return lopend;
}

export function AanmeldBalk() {
  const [toon, setToon] = useState(false);
  useEffect(() => {
    const aan = () => setToon(true);
    const uit = () => setToon(false);
    window.addEventListener('jd-aanmelden', aan);
    window.addEventListener('jd-aangemeld', uit);
    return () => { window.removeEventListener('jd-aanmelden', aan); window.removeEventListener('jd-aangemeld', uit); };
  }, []);
  if (!toon) return null;
  return (
    <div style={{ position: 'fixed', top: 64, left: '50%', transform: 'translateX(-50%)', zIndex: 900, background: '#fff8e1', border: '1px solid #f0c36d', borderRadius: 8,
      boxShadow: '0 6px 24px rgba(0,0,0,.15)', padding: '10px 14px', display: 'flex', gap: 12, alignItems: 'center', maxWidth: 640 }}>
      <span style={{ fontSize: 13 }}><b>Je Microsoft-aanmelding is verlopen.</b> Het aanmeldbeleid vraagt om opnieuw aan te melden; tot die tijd lukt lezen en wijzigen bij klanten niet.</span>
      <Btn s v="p" icon={LogIn} onClick={() => aanmelden().catch(() => {})}>Opnieuw aanmelden</Btn>
      <Btn s icon={X} title="Verbergen" onClick={() => setToon(false)} />
    </div>);
}
