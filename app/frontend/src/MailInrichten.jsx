// E-mail en agenda: echte controle (rechten in het app-token) en inrichten vanuit de app (directie, Global Administrator logt in).
import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, Loader2, ShieldCheck, XCircle } from 'lucide-react';
import { act, api } from './api.js';
import { Msg } from './overlays.jsx';
import { Btn } from './ui.jsx';

export default function MailInrichten({ onKlaar }) {
  const [d, setD] = useState(null);
  const t = useRef(null);
  const laad = () => api('app.mail.status', {}, { quiet: true }).then((r) => {
    setD(r);
    clearTimeout(t.current);
    if (r.job?.busy) t.current = setTimeout(laad, 2000);
    else if (r.job?.done && r.mail && onKlaar) onKlaar();
  }).catch((e) => setD({ error: e.message }));
  useEffect(() => { laad(); return () => clearTimeout(t.current); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="hint"><Loader2 size={13} className="draai" /> E-mail en agenda controleren...</div>;
  const ok = d.mail && d.calendar && d.mailRead;   // Mail.Read: BullPhish-rapporten uit de Justdata-mailbox (v2.98)
  const start = async () => { if (await act('app.mail.inrichten', {}, { msg: 'Inrichten starten...' })) setTimeout(laad, 1500); };
  const Regel = ({ aan, tekst }) => <span style={{ display: 'inline-flex', gap: 5, alignItems: 'center', marginRight: 14 }}>{aan ? <CheckCircle2 size={15} color="#1b8a55" /> : <XCircle size={15} color="#c0392b" />}{tekst}</span>;
  return (
    <div style={{ marginBottom: 10 }}>
      <div><Regel aan={d.mail} tekst="E-mail versturen (Mail.Send)" /><Regel aan={d.calendar} tekst="Outlook-agenda (Calendars.ReadWrite)" /><Regel aan={d.mailRead} tekst="BullPhish-rapporten lezen (Mail.Read)" /></div>
      {!ok && !d.job?.busy && <Msg kind="warn">{d.canSetup
        ? <>{d.mail && d.calendar ? 'Er is een recht bijgekomen (Mail.Read, om de BullPhish ID-rapporten uit de Justdata-mailbox te lezen).' : 'Nog niet ingericht.'} Klik op <b>Nu inrichten</b>: de browser opent, log in als <b>Global Administrator</b> van Justdata en geef toestemming. De app zet dan de rechten en bewaart het geheim veilig (nooit zichtbaar of op schijf).</>
        : 'Nog niet ingericht. Vraag iemand van de directie dit in te richten (Instellingen > E-mail).'}
        {d.error && <div className="hint" style={{ margin: '4px 0 0' }}>{d.error}</div>}</Msg>}
      {d.job?.steps?.length > 0 && (
        <div className="card" style={{ padding: 10, margin: '6px 0', background: 'var(--bg)' }}>
          {d.job.steps.map((s, i) => <div key={i} style={{ fontSize: 13 }}>{i === d.job.steps.length - 1 && d.job.busy ? <Loader2 size={12} className="draai" /> : <CheckCircle2 size={12} color="#1b8a55" />} {s}</div>)}
          {d.job.error && <Msg kind="warn">{d.job.error}</Msg>}
        </div>)}
      {!ok && d.canSetup && <Btn s v="p" icon={ShieldCheck} disabled={d.job?.busy} onClick={start}>{d.job?.busy ? 'Bezig (log in in de browser)...' : 'Nu inrichten'}</Btn>}
      {!ok && d.job?.done && <Btn s onClick={laad} style={{ marginLeft: 6 }}>Opnieuw controleren</Btn>}
    </div>);
}
