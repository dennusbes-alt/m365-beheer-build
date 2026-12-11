// Werkofferte naar de klant (v2.120): per e-mail of ter ondertekening via Signify, net als de contractdocumenten.
// Kies de contactpersoon van de klant, volg de stand per verzending, stuur herinneringen, verstuur opnieuw of trek in (h_offerteverzend.py).
import { useEffect, useState } from 'react';
import { BellRing, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, FileSignature, History, Mail, RefreshCw, Send, Undo2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, openModal, toast } from './overlays.jsx';
import { Btn, Check, Chip, Loading } from './ui.jsx';
import { BERICHT_MAX, berichtTekst, ContactKeuze, KlantBericht } from './Signify.jsx';

const KLEUR = { verstuurd: 'b', SHARED: 'b', DRAFT: 'o', FINISHED: 'g', REJECTED: 'r', CANCELED: 'mu', EXPIRED: 'mu', vervangen: 'mu', ingetrokken: 'mu' };
const ONTV_KLEUR = { FINISHED: 'g', REJECTED: 'r', PENDING_ON_USER: 'b', PENDING: 'mu' };
const VIA = { mail: 'per e-mail', signify: 'via Signify', handmatig: 'buiten de app' };
export const loopt = (x) => ['verstuurd', 'SHARED', 'DRAFT'].includes(x.status);
const tijdNl = (s) => {
  if (!s) return '';
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? String(s).slice(0, 16) : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
};

// ---------------------------------------------------------------- versturen (venster)
export function offerteVersturen(o, replaces) {
  return openModal((close) => <VerstuurVenster o={o} replaces={replaces} close={close} />, { wide: true });
}

function VerstuurVenster({ o, replaces, close }) {
  const [d, setD] = useState(null);
  const [via, setVia] = useState(replaces?.via === 'mail' ? 'mail' : null);
  const [aan, setAan] = useState({ contactId: null, name: '', email: '', mobile: '' });
  const [jd, setJd] = useState(false);
  const [bericht, setBericht] = useState({ eigen: '', heel: null });
  const [klaar, setKlaar] = useState(null);
  useEffect(() => {
    api('oa.verzend.opties', { id: o.id }).then((r) => {
      setD(r);
      const cs = r.contacts || [];
      const vorige = replaces?.to;
      const c = (vorige?.contactId && cs.find((x) => x.id === vorige.contactId)) || cs.find((x) => x.id && x.id === r.contactId) || cs.find((x) => x.primary && x.email) || cs.find((x) => x.email);
      setAan(vorige?.email ? { contactId: vorige.contactId || null, name: vorige.name, email: vorige.email, mobile: vorige.mobile || '' }
        : c ? { contactId: c.id, name: c.naam, email: c.email || '', mobile: '' } : { contactId: null, name: r.contactName || '', email: '', mobile: '' });
      setJd(!!r.signify?.justdataSigns);
      setVia((v) => v || (r.signify?.configured ? 'signify' : 'mail'));
    }).catch((e) => setD({ error: e.message, contacts: [], signify: {} }));
  }, [o.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <><h3>Offerte {o.nr} naar de klant</h3><Loading /></>;
  const voornaam = (aan.name || '').trim().split(' ')[0] || '...';
  const standaard = String((via === 'signify' ? d.signText : d.mailText) || '').replaceAll('{naam}', voornaam);
  const mailOk = /^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$/i.test((aan.email || '').trim());
  const sg = d.signify || {};
  const jdMist = via === 'signify' && jd && (!sg.justdataName || !sg.justdataMail);
  const teLang = via === 'signify' && berichtTekst(standaard, bericht).length > BERICHT_MAX;
  const stuur = async () => {
    const r = await act('oa.versturen', { id: o.id, via, to: { ...aan, saveContact: aan.saveContact !== false }, message: berichtTekst(standaard, bericht).trim() || null, own: bericht.heel == null ? bericht.eigen.trim() : '', justdataSigns: jd, replaces: replaces?.id || null },
      { msg: via === 'signify' ? 'PDF maken en naar Signify sturen...' : 'PDF maken en mailen...' });
    if (r) { setKlaar(r); toast(via === 'signify' ? 'Verstuurd via Signify.' : 'Offerte gemaild.', 'g'); }
  };
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Offerte {o.nr} verstuurd</h3>
        <Msg kind="ok">{via === 'signify'
          ? <>{aan.name} krijgt een e-mail van Signify om de offerte digitaal te ondertekenen{jd ? `; ${sg.justdataName} tekent ook` : ''}. Is hij getekend, dan krijg je bericht en staat de getekende versie met het bewijs in Autotask.</>
          : <>De offerte (PDF) is gemaild aan {aan.name} ({aan.email}) vanaf {d.from}. Antwoorden komen in je eigen mailbox; leg het akkoord daarna vast bij de offerte.</>}</Msg>
        {(klaar.notes || []).map((n) => <Msg key={n} kind="warn">{n}</Msg>)}
        <div className="hint">De PDF staat ook als bijlage bij de kans in Autotask. De stand volg je bij de offerte onder Verzendingen.</div>
        <div className="foot"><button className="btn p" onClick={() => close(klaar)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Send size={18} />{replaces ? 'Opnieuw versturen' : 'Naar de klant sturen'}: offerte {o.nr}</h3>
      <div className="hint" style={{ marginTop: 0 }}>{o.company} · {o.title}. De app maakt de PDF van de offerte en stuurt hem naar de gekozen persoon.
        {replaces ? ' De vorige verzending wordt ingetrokken (Signify) of vervalt (e-mail).' : ''}</div>
      {d.error && <Msg kind="err">{d.error}</Msg>}
      <div className="oa-via">
        <button type="button" className={`oa-keuze${via === 'signify' ? ' on' : ''}`} onClick={() => setVia('signify')}>
          <FileSignature size={18} /><span><b>Ter ondertekening via Signify</b><small>De klant tekent digitaal (paraaf per pagina, handtekening op de laatste). De app volgt de stand en zet het getekende exemplaar in Autotask.</small>
            {!sg.configured && <small style={{ color: 'var(--or)' }}>Signify is niet gekoppeld (Instellingen &gt; Signify).</small>}</span></button>
        <button type="button" className={`oa-keuze${via === 'mail' ? ' on' : ''}`} onClick={() => setVia('mail')}>
          <Mail size={18} /><span><b>Per e-mail</b><small>PDF als bijlage vanaf {d.from || 'je eigen adres'}. De klant antwoordt per mail; jij legt het akkoord vast.</small></span></button>
      </div>
      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>{via === 'signify' ? 'Ondertekenaar van de klant' : 'Naar wie'}</b>
        <div className="hint" style={{ margin: '2px 0 4px' }}>Contactpersonen van {o.company} in Autotask{d.contactName ? `; de aanvraag hoort bij ${d.contactName}` : ''}. Iemand anders kan ook (wordt dan bewaard in Autotask).</div>
        <ContactKeuze data={{ beschikbareContacten: d.contacts || [], ondertekenaar: d.contactName || '' }} value={aan} onChange={setAan} />
        {via === 'signify' && <div style={{ marginTop: 6 }}><label className="f">Mobiel (optioneel, voor sms-code)</label>
          <input value={aan.mobile || ''} onChange={(e) => setAan({ ...aan, mobile: e.target.value })} style={{ width: 150 }} placeholder="+316..." /></div>}
      </div>
      <KlantBericht voornaam={voornaam === '...' ? '' : voornaam} standaard={standaard} v={bericht} zet={setBericht} max={via === 'signify' ? BERICHT_MAX : 0} />
      {via === 'signify' && <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <Check checked={jd} onChange={setJd}>Justdata tekent ook digitaal{sg.justdataName ? ` (${sg.justdataName}${sg.justdataMail ? `, ${sg.justdataMail}` : ''})` : ''}</Check>
        {jd && sg.order && <div className="hint" style={{ marginTop: 4 }}>{sg.order}. Wijzigen: Instellingen &gt; Signify.</div>}
        {jdMist && <Msg kind="warn">{!sg.justdataName ? 'De naam van de ondertekenaar van Justdata ontbreekt (Contractdocumenten > Gegevens van Justdata).' : 'Het e-mailadres van de ondertekenaar van Justdata ontbreekt (Instellingen > Signify).'}</Msg>}
      </div>}
      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <Btn v="p" icon={via === 'signify' ? FileSignature : Send} disabled={!via || !aan.name.trim() || !mailOk || jdMist || teLang || (via === 'signify' && !sg.configured)} onClick={stuur}>
          {via === 'signify' ? 'Versturen via Signify' : 'E-mail versturen'}</Btn>
      </div>
    </>);
}

// ---------------------------------------------------------------- stand van alle verzendingen (bij de offerte)
export function Verzendingen({ o, canSales, onWijzig }) {
  const [d, setD] = useState(null);
  const [hist, setHist] = useState({});
  const [intrek, setIntrek] = useState(null);   // {x, tekst}: inline, een tweede venster sluit het detail niet
  const laad = (fresh) => api('oa.verzending', { id: o.id, fresh: !!fresh }, { quiet: true }).then((r) => { setD(r); if (fresh && onWijzig && r.request?.status !== o.status) onWijzig(); })
    .catch((e) => setD({ error: e.message, sends: o.sends || [] }));
  const signifyLoopt = (o.sends || []).some((x) => x.documentId && loopt(x));
  useEffect(() => { laad(signifyLoopt); }, [o.id, o.statusAt, (o.sends || []).length]); // eslint-disable-line react-hooks/exhaustive-deps
  const sends = d?.sends || [];
  if (!sends.length) return null;
  const herinner = async (x) => {
    const r = await act('oa.verzend.herinneren', { id: o.id, sendId: x.id }, { msg: 'Herinnering sturen...' });
    if (r) { toast(`Herinnering ${r.how} naar ${r.to}.`, 'g'); setD((v) => ({ ...v, sends: r.sends })); onWijzig(); }
  };
  const opnieuw = async (x) => { if (await offerteVersturen(o, x)) { laad(false); onWijzig(); } };
  const intrekken = async () => {
    const r = await act('oa.verzend.intrekken', { id: o.id, sendId: intrek.x.id, message: intrek.tekst.trim() }, { msg: 'Intrekken...' });
    if (r) { toast('Ingetrokken.', 'g'); setIntrek(null); setD((v) => ({ ...v, sends: r.sends })); onWijzig(); }
  };
  const portal = () => act('open.url', { url: d.portal || 'https://portal.signifyapp.com' }, { quiet: true, nobusy: true });
  const mag = canSales && o.status === 'verstuurd' && !o.execution && !o.signed;
  return (
    <div className="card oa-verzend">
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Send size={15} color="var(--navy)" /><b style={{ color: 'var(--navy)' }}>Verzendingen naar de klant</b>
        <Btn s icon={RefreshCw} style={{ marginLeft: 'auto' }} onClick={() => { setD(null); laad(true); }} title="Stand ophalen (ook bij Signify)">Vernieuwen</Btn>
        {sends.some((x) => x.documentId) && <Btn s icon={ExternalLink} onClick={portal}>Signify</Btn>}
      </div>
      {!d ? <Loading text="Stand ophalen..." /> : <>
        {d.error && <Msg kind="warn">{d.error}</Msg>}
        {sends.map((x) => (
          <div key={x.id} className={`oa-send${loopt(x) ? ' loopt' : ''}`}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              {x.via === 'signify' ? <FileSignature size={14} /> : <Mail size={14} />}
              <b>{x.to?.name || 'klant'}</b>{x.to?.email ? <span className="hint" style={{ margin: 0 }}>{x.to.email}</span> : null}
              <Chip k={KLEUR[x.status] || ''}>{x.status === 'FINISHED' ? 'Getekend' : x.statusText || x.status}</Chip>
              <span className="hint" style={{ margin: 0 }}>{VIA[x.via] || ''} · {tijdNl(x.at)}{x.by ? ` door ${x.by}` : ''}{x.reminders?.length ? ` · ${x.reminders.length} herinnering(en), laatste ${tijdNl(x.reminders[x.reminders.length - 1].at)}` : ''}</span>
            </div>
            {(x.recipients || []).filter((r) => r.role !== 'RECEIVE_SIGNED_COPY').length > 0 && <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
              {x.recipients.filter((r) => r.role !== 'RECEIVE_SIGNED_COPY').map((r) => (
                <Chip key={r.id || r.email} k={ONTV_KLEUR[r.status] || ''} title={r.email}>{r.name}: {r.statusText || 'verstuurd'}{r.at && r.status === 'FINISHED' ? ` ${tijdNl(r.at)}` : ''}</Chip>))}</div>}
            {x.status === 'REJECTED' && <Msg kind="warn">{x.rejectedBy || 'De klant'} weigerde te tekenen: {x.rejectReason || 'geen reden opgegeven'}</Msg>}
            {x.error && x.status === 'DRAFT' && <Msg kind="warn">{x.error}</Msg>}
            {x.message && <div className="hint">Meegestuurd bericht: {x.message}</div>}
            {x.canceled && <div className="hint">Ingetrokken door {x.canceled.by}: {x.canceled.reason}</div>}
            {(x.notes || []).map((n) => <div key={n} className="hint">{n}</div>)}
            {x.archived && <div className="hint">{x.archived.errors?.length ? `Niet alles in Autotask: ${x.archived.errors.join('; ')}` : 'Getekende versie en bewijs van ondertekening staan als bijlage in Autotask.'}</div>}
            {(x.events || []).length > 0 && <div style={{ marginTop: 2 }}>
              <button type="button" className="linkknop" onClick={() => setHist((h) => ({ ...h, [x.id]: !h[x.id] }))}>
                {hist[x.id] ? <ChevronDown size={12} /> : <ChevronRight size={12} />}<History size={12} /> Historie ({x.events.length})</button>
              {hist[x.id] && <div className="sg-tijdlijn">{x.events.map((e, i) => <div key={i}><span className="hint" style={{ margin: 0, minWidth: 120, display: 'inline-block' }}>{tijdNl(e.at)}</span> {e.text}</div>)}</div>}
            </div>}
            {mag && <div className="btns" style={{ marginTop: 4 }}>
              {loopt(x) && (x.documentId || x.to?.email) && <Btn s icon={BellRing} onClick={() => herinner(x)} title={x.documentId ? 'Herinnering via Signify' : 'Nogmaals mailen met de offerte'}>Herinnering</Btn>}
              <Btn s icon={Send} onClick={() => opnieuw(x)} title={loopt(x) ? 'Nieuwe verzending; deze wordt ingetrokken' : 'Opnieuw versturen'}>Opnieuw versturen</Btn>
              {loopt(x) && <Btn s icon={Undo2} onClick={() => setIntrek({ x, tekst: '' })}>Intrekken</Btn>}
            </div>}
            {intrek?.x.id === x.id && <div className="or-vraag" style={{ flexDirection: 'column', alignItems: 'stretch' }}>
              <span>{x.documentId ? 'Reden (gaat via Signify naar de ondertekenaar; die kan daarna niet meer tekenen)' : 'Reden (alleen in de historie; de klant krijgt geen bericht)'}</span>
              <textarea rows={2} autoFocus value={intrek.tekst} onChange={(e) => setIntrek({ ...intrek, tekst: e.target.value })} placeholder="bijv. Er komt een aangepaste offerte" />
              <div className="btns"><Btn s onClick={() => setIntrek(null)}>Annuleren</Btn><Btn s v="d" onClick={intrekken}>Intrekken</Btn></div>
            </div>}
          </div>))}
      </>}
    </div>);
}
