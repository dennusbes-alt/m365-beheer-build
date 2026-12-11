// Signify (digitaal ondertekenen, Enterprise-API): contractdocumenten (NDA, verwerkersovereenkomst, SLA) als één envelop ter
// ondertekening naar de klant, de voortgang volgen en de getekende versie (plus bewijsrapport) komt vanzelf in Autotask.
// Instellingen > Signify (koppeling en standaarden, directie), het venster Contractdocumenten (versturen) en het bedrijfsvenster
// en de kanspagina (stand per envelop).
import { useEffect, useState } from 'react';
import { BellRing, CheckCircle2, ChevronDown, ChevronRight, Download, ExternalLink, FileSignature, History, RefreshCw, Send, Trash2, Undo2 } from 'lucide-react';
import { act, api } from './api.js';
import { Msg, ask, openModal, toast } from './overlays.jsx';
import { Btn, Card, Check, Chip, Loading } from './ui.jsx';

const KLEUR = { DRAFT: 'o', SHARED: 'b', FINISHED: 'g', CANCELED: 'mu', REJECTED: 'r', IMPORTED: 'mu' };
const ONTV_KLEUR = { FINISHED: 'g', REJECTED: 'r', PENDING_ON_USER: 'b', PENDING: 'mu' };
const tijdNl = (s) => {
  if (!s) return '';
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? String(s).slice(0, 16) : d.toLocaleString('nl-NL', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
};

let _status = null;   // sa.sign.status één keer per minuut hergebruiken
export function signifyStatus(vers) {
  if (!vers && _status && Date.now() - _status.t < 60000) return _status.p;
  const p = api('sa.sign.status', {}, { quiet: true }).catch(() => ({ configured: false }));
  _status = { t: Date.now(), p };
  return p;
}

// ---------------------------------------------------------------- Instellingen > Signify
export function SignifyKoppeling() {
  const [s, setS] = useState(null);
  const [k, setK] = useState({ id: '', secret: '' });
  const [v, setV] = useState(null);
  const laad = () => signifyStatus(true).then((r) => { setS(r); setV(r.settings || null); });
  useEffect(() => { laad(); }, []);
  if (!s) return <Loading />;
  const koppel = async () => { if (await act('sa.sign.keys.set', k, { msg: 'Signify-koppeling controleren...' })) { toast('Signify gekoppeld.', 'g'); setK({ id: '', secret: '' }); laad(); } };
  const weg = async () => { if (await ask('Signify ontkoppelen? Lopende enveloppen worden dan niet meer gevolgd.', 'Ontkoppelen', true) && await act('sa.sign.keys.delete', {}, { msg: 'Ontkoppelen...' })) laad(); };
  const bewaar = async () => { const r = await act('sa.sign.instellingen', { settings: v }, { msg: 'Opslaan...' }); if (r) { toast('Signify-instellingen opgeslagen.', 'g'); setV(r.settings); _status = null; } };
  const z = (veld) => (w) => setV({ ...v, [veld]: w });
  return (
    <>
      <div className="card" style={{ padding: 18 }}>
        <h3 style={{ marginTop: 0, display: 'flex', gap: 8, alignItems: 'center' }}><FileSignature size={18} />Signify (digitaal ondertekenen)</h3>
        <div className="hint" style={{ marginTop: 0 }}>Contractdocumenten (NDA, verwerkersovereenkomst, SLA) gaan als één envelop via Signify naar de klant. De app volgt de voortgang;
          is alles getekend, dan komen de getekende documenten en het bewijs van ondertekening als bijlage bij de kans (of de klant) in Autotask en staan ze op 'getekend'.
          Vereist een Enterprise-abonnement. API-gegevens: Signify-portal &gt; API Credentials (client ID en client secret; druk daar eerst op SAVE).</div>
        {s.configured ? (
          <div className="btns" style={{ alignItems: 'center' }}><Chip k="g">gekoppeld</Chip>
            <a className="linkknop" href={s.portal} onClick={(e) => { e.preventDefault(); act('open.url', { url: s.portal }, { quiet: true, nobusy: true }); }}>Signify-portal openen</a>
            {s.canEdit && <Btn s onClick={weg}>Ontkoppelen</Btn>}</div>)
          : !s.canEdit ? <Msg kind="info">Alleen de directie kan Signify koppelen.</Msg> : (
            <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
              <div><label className="f">Client ID</label><input value={k.id} onChange={(e) => setK({ ...k, id: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
              <div><label className="f">Client secret</label><input type="password" value={k.secret} onChange={(e) => setK({ ...k, secret: e.target.value })} style={{ width: 300 }} autoComplete="off" /></div>
              <Btn v="p" icon={CheckCircle2} disabled={!k.id || !k.secret} onClick={koppel}>Koppelen</Btn>
            </div>)}
      </div>
      {s.configured && v && (
        <div style={{ marginTop: 14 }}><Card title="Standaarden bij versturen" icon={Send}>
          <div className="row" style={{ gap: 14, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <Check checked={!!v.justdataTekent} disabled={!s.canEdit} onChange={z('justdataTekent')}>Justdata tekent ook digitaal</Check>
            <span className="hint" style={{ margin: 0 }}>Elke pagina krijgt een paraaf, de laatste pagina de handtekening.</span>
            {v.justdataTekent && <div><label className="f">E-mailadres ondertekenaar Justdata{s.justdataName ? ` (${s.justdataName})` : ''}</label>
              <input value={v.justdataMail || ''} disabled={!s.canEdit} onChange={(e) => z('justdataMail')(e.target.value)} style={{ width: 260 }} placeholder="naam@justdata.nl" /></div>}
            {v.justdataTekent && <div><label className="f">Volgorde</label><select value={v.volgorde} disabled={!s.canEdit} onChange={(e) => z('volgorde')(e.target.value)}>
              {Object.entries(s.orders || {}).map(([a, l]) => <option key={a} value={a}>{l}</option>)}</select></div>}
          </div>
          {v.justdataTekent && !s.justdataName && <Msg kind="warn">De naam van de ondertekenaar van Justdata ontbreekt: vul die in bij Contractdocumenten &gt; Gegevens van Justdata.</Msg>}
          <div className="row" style={{ gap: 14, flexWrap: 'wrap', alignItems: 'flex-end', marginTop: 8 }}>
            <div><label className="f">Herinneringen</label><select value={v.herinnering} disabled={!s.canEdit} onChange={(e) => z('herinnering')(e.target.value)}>
              {Object.entries(s.reminders || {}).map(([a, l]) => <option key={a} value={a}>{l}</option>)}</select></div>
            {v.herinnering !== 'NEVER' && <div><label className="f">Maximaal</label><input type="number" value={v.herinneringMax} disabled={!s.canEdit} onChange={(e) => z('herinneringMax')(e.target.value)} style={{ width: 70 }} /></div>}
            <div><label className="f">Verloopt na (dagen, 0 = nooit)</label><input type="number" value={v.verloopDagen} disabled={!s.canEdit} onChange={(e) => z('verloopDagen')(e.target.value)} style={{ width: 90 }} /></div>
            <div><label className="f">Taal van Signify voor de klant</label><select value={v.taal} disabled={!s.canEdit} onChange={(e) => z('taal')(e.target.value)}>
              <option value="nl">Nederlands</option><option value="en">Engels</option></select></div>
          </div>
          <label className="f" style={{ marginTop: 8 }}>Getekende kopie ook naar (e-mailadressen, komma's; bijv. de administratie)</label>
          <input value={v.kopie || ''} disabled={!s.canEdit} onChange={(e) => z('kopie')(e.target.value)} style={{ width: '100%' }} />
          <label className="f" style={{ marginTop: 8 }}>Standaardbericht aan de ondertekenaar ({'{naam}'}, {'{documenten}'} en {'{klant}'} worden ingevuld)</label>
          <textarea rows={5} value={v.bericht || ''} disabled={!s.canEdit} onChange={(e) => z('bericht')(e.target.value)} style={{ width: '100%' }} />
          {s.canEdit && <div className="btns" style={{ marginTop: 8 }}><Btn v="p" onClick={bewaar}>Opslaan</Btn></div>}
        </Card></div>)}
    </>);
}

// ---------------------------------------------------------------- contactpersoon van de klant kiezen (Signify en per e-mail)
// Stelt vanzelf de ondertekenaar voor (anders de primaire contactpersoon); een nieuw adres of persoon kan in Autotask worden opgeslagen.
export function contactVoorstel(data) {
  const cs = data.beschikbareContacten || [];
  const naam = (data.ondertekenaar || '').trim().toLowerCase();
  return cs.find((c) => (c.naam || '').trim().toLowerCase() === naam) || cs.find((c) => c.primary && c.email) || cs.find((c) => c.email) || null;
}

// Bericht aan de klant (v2.140.2): eigen tekst in een apart veld, de app zet die onder de aanhef van de standaardtekst; eronder de hele
// e-mail zoals de klant hem krijgt. v = {eigen, heel}: heel != null = de hele tekst is met de hand aangepast.
export const berichtTekst = (standaard, v) => {
  if (v.heel != null) return v.heel;
  const eigen = (v.eigen || '').trim();
  if (!eigen) return standaard;
  const [aanhef, ...rest] = standaard.split('\n\n');
  return rest.length ? [aanhef, eigen, ...rest].join('\n\n') : `${eigen}\n\n${standaard}`;
};
export const BERICHT_MAX = 2000;   // Signify neemt niet meer tekens over

export function KlantBericht({ voornaam, standaard, v, zet, max }) {
  const tekst = berichtTekst(standaard, v);
  const teLang = max > 0 && tekst.length > max;
  return (
    <div className="card kb-kaart">
      <b style={{ color: 'var(--navy)' }}>Bericht aan {voornaam || 'de klant'} (optioneel)</b>
      {v.heel == null ? <>
        <div className="hint" style={{ margin: '2px 0 4px' }}>Wat je hier typt, staat bovenaan in de e-mail die de klant krijgt. Laat je het leeg, dan gaat alleen de standaardtekst mee.</div>
        <textarea rows={3} value={v.eigen} onChange={(e) => zet({ ...v, eigen: e.target.value })} style={{ width: '100%' }}
          placeholder="Bijv. Zoals net besproken hierbij de offerte. Ik heb de extra accu meteen meegenomen." />
        <div className="kb-kop">Zo ziet de e-mail eruit <button type="button" className="linkknop" onClick={() => zet({ ...v, heel: tekst })}>Hele tekst aanpassen</button></div>
        <div className="kb-mail">{tekst}</div>
      </> : <>
        <div className="kb-kop">Hele tekst van de e-mail <button type="button" className="linkknop" onClick={() => zet({ ...v, heel: null })}>Terug naar de standaardtekst</button></div>
        <textarea rows={10} value={v.heel} onChange={(e) => zet({ ...v, heel: e.target.value })} style={{ width: '100%' }} />
      </>}
      {teLang && <Msg kind="warn">De tekst is te lang voor Signify ({tekst.length} tekens, maximaal {max}). Maak hem wat korter.</Msg>}
    </div>);
}

export function ContactKeuze({ data, value, onChange }) {
  const cs = data.beschikbareContacten || [];
  const gekozen = cs.find((c) => c.id && c.id === value.contactId);
  const mailOk = /^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$/i.test((value.email || '').trim());
  const nieuw = !gekozen && value.name.trim();
  const opslaanNodig = mailOk && (nieuw || (gekozen && !gekozen.email));
  return (
    <>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        {cs.length > 0 && <div><label className="f">Contactpersoon in Autotask</label>
          <select value={value.contactId || ''} onChange={(e) => { const c = cs.find((x) => String(x.id) === e.target.value); onChange(c ? { ...value, contactId: c.id, name: c.naam, email: c.email || '' } : { ...value, contactId: null, name: '', email: '' }); }}>
            <option value="">Iemand anders (zelf invullen)</option>
            {cs.map((c) => <option key={c.id || c.naam} value={c.id || ''}>{c.naam}{c.rol ? ` (${c.rol})` : ''}{c.email ? '' : ' - geen e-mail'}{c.primary ? ' · primair' : ''}</option>)}
          </select></div>}
        <div><label className="f">Naam</label><input value={value.name} disabled={!!gekozen} onChange={(e) => onChange({ ...value, name: e.target.value })} style={{ width: 210 }} placeholder="Voornaam Achternaam" /></div>
        <div><label className="f" style={value.email && !mailOk ? { color: 'var(--or)' } : undefined}>E-mailadres *</label>
          <input value={value.email} onChange={(e) => onChange({ ...value, email: e.target.value })} style={{ width: 250 }} placeholder="naam@klant.nl" /></div>
      </div>
      {opslaanNodig && <label className="chk" style={{ marginTop: 6 }}><input type="checkbox" checked={value.saveContact !== false} onChange={(e) => onChange({ ...value, saveContact: e.target.checked })} />
        <span>{gekozen ? `E-mailadres opslaan bij ${gekozen.naam} in Autotask` : `${value.name.trim()} als nieuwe contactpersoon bij de klant aanmaken in Autotask`}</span></label>}
    </>);
}

// ---------------------------------------------------------------- versturen (vanuit het venster Contractdocumenten)
export function signifyVersturen(p) {
  return openModal((close) => <SignifyVersturen {...p} close={close} />, { wide: true });
}

export function SignifyVersturen({ companyId, company, opportunityId, data, docs, docNamen, close, replaces }) {
  const [s, setS] = useState(null);
  const c0 = contactVoorstel(data);
  const [o, setO] = useState({ contactId: c0?.id || null, name: c0?.naam || data.ondertekenaar || '', email: c0?.email || '', mobile: '' });
  const [jd, setJd] = useState(true);
  const [bericht, setBericht] = useState({ eigen: '', heel: null });
  const [klaar, setKlaar] = useState(null);
  useEffect(() => { signifyStatus().then((r) => { setS(r); setJd(!!r.settings?.justdataTekent); }); }, []);
  if (!s) return <><h3>Ter ondertekening via Signify</h3><Loading /></>;
  const namen = docs.map((d) => docNamen[d] || d);
  const standaard = String(s.settings?.bericht || '').replaceAll('{naam}', o.name || '...').replaceAll('{documenten}', namen.join(', ')).replaceAll('{klant}', data.naam || company);
  const mailOk = /^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$/i.test(o.email.trim());
  const jdMist = jd && (!s.justdataName || !s.settings?.justdataMail);
  const stuur = async () => {
    const r = await act('sa.sign.versturen', { companyId, company, opportunityId, docs, data, signer: { ...o, saveContact: o.saveContact !== false }, justdataSigns: jd, message: berichtTekst(standaard, bericht).trim() || null, replaces: replaces || null },
      { msg: 'Documenten maken en naar Signify sturen...' });
    if (r) { setKlaar(r); toast('Verstuurd via Signify.', 'g'); }
  };
  if (klaar) {
    return (
      <>
        <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><CheckCircle2 size={18} color="var(--gr)" />Verstuurd via Signify</h3>
        <Msg kind="ok"><b>{klaar.title}</b>: {klaar.statusText}. {o.name} krijgt een e-mail van Signify om te ondertekenen{jd ? `; ${s.justdataName} tekent ${s.settings?.volgorde === 'justdata' ? 'eerst' : s.settings?.volgorde === 'tegelijk' ? 'ook' : 'daarna'}` : ''}.</Msg>
        {(klaar.notes || []).map((n) => <Msg key={n} kind="warn">{n}</Msg>)}
        <div className="hint">De app volgt de voortgang (Sales &gt; Contractdocumenten, het bedrijfsvenster en de bel). Is alles getekend, dan staan de getekende documenten en het bewijs van ondertekening vanzelf als bijlage in Autotask.</div>
        <div className="foot"><button className="btn p" onClick={() => close(klaar)}>Klaar</button></div>
      </>);
  }
  return (
    <>
      <h3 style={{ display: 'flex', gap: 8, alignItems: 'center' }}><FileSignature size={18} />Ter ondertekening via Signify: {data.kort || company}</h3>
      <div className="hint" style={{ marginTop: 0 }}>De app maakt de PDF's ({namen.join(', ')}) en stuurt ze als één envelop via Signify. De handtekeningvelden staan al op de juiste plek.</div>
      {!s.configured && <Msg kind="warn">Signify is nog niet gekoppeld (Instellingen &gt; Signify).</Msg>}
      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <b style={{ color: 'var(--navy)' }}>Ondertekenaar van de klant</b>
        <div className="hint" style={{ margin: '2px 0 4px' }}>Signify stuurt deze persoon een e-mail met de link om te tekenen. Voorgesteld: de ondertekenaar uit de documenten (anders de primaire contactpersoon).</div>
        <ContactKeuze data={data} value={o} onChange={setO} />
        <div style={{ marginTop: 6 }}><label className="f">Mobiel (optioneel, voor sms-code)</label><input value={o.mobile} onChange={(e) => setO({ ...o, mobile: e.target.value })} style={{ width: 150 }} placeholder="+316..." /></div>
        {o.name.trim() && o.name.trim().toLowerCase() !== (data.ondertekenaar || '').trim().toLowerCase() &&
          <div className="hint" style={{ color: 'var(--or)' }}>In de documenten staat {data.ondertekenaar} als ondertekenaar. Tekent iemand anders, pas dan eerst de ondertekenaar in de gegevens aan.</div>}
      </div>
      <div className="card" style={{ padding: '8px 12px', marginTop: 8 }}>
        <Check checked={jd} onChange={setJd}>Justdata tekent ook digitaal{s.justdataName ? ` (${s.justdataName}${s.settings?.justdataMail ? `, ${s.settings.justdataMail}` : ''})` : ''}</Check>
        {jd && <div className="hint" style={{ marginTop: 4 }}>{s.orders?.[s.settings?.volgorde] || ''}. Wijzigen: Instellingen &gt; Signify.</div>}
        {jdMist && <Msg kind="warn">{!s.justdataName ? 'De naam van de ondertekenaar van Justdata ontbreekt (Gegevens van Justdata in dit venster).' : 'Het e-mailadres van de ondertekenaar van Justdata ontbreekt (Instellingen > Signify).'}</Msg>}
      </div>
      <KlantBericht voornaam={(o.name || '').trim().split(' ')[0]} standaard={standaard} v={bericht} zet={setBericht} max={BERICHT_MAX} />
      <div className="foot">
        <button className="btn" onClick={() => close(null)}>Annuleren</button>
        <Btn v="p" icon={Send} disabled={!s.configured || !o.name.trim() || !mailOk || jdMist || berichtTekst(standaard, bericht).length > BERICHT_MAX} onClick={stuur}>Versturen via Signify</Btn>
      </div>
    </>);
}

// ---------------------------------------------------------------- stand per klant (bedrijfsvenster, kanspagina, contractdocumenten)
export function SignifyLijst({ companyId, kaal, opnieuw, onWijzig }) {
  const [hist, setHist] = useState({});
  const [d, setD] = useState(null);
  const laad = (fresh) => api('sa.sign.lijst', { companyId, fresh: !!fresh }, { quiet: true }).then(setD).catch((e) => setD({ error: e.message, items: [] }));
  useEffect(() => { laad(false); }, [companyId, opnieuw]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return kaal ? null : <Loading text="Signify..." />;
  if (d.configured === false || (kaal && !d.items?.length)) return null;
  const intrekken = async (x) => {
    const reden = await openModal((close) => <Reden close={close} />);
    if (reden != null && await act('sa.sign.intrekken', { documentId: x.documentId, message: reden }, { msg: 'Intrekken...' })) { toast('Ingetrokken.', 'g'); laad(true); }
  };
  const weg = async (x) => {
    const tekst = x.status === 'FINISHED'
      ? `'${x.title}' is getekend. Toch weghalen uit de app en uit Signify? De getekende versie en het bewijs in Autotask blijven staan.`
      : x.status === 'SHARED'
        ? `'${x.title}' wacht nog op ondertekening. Weghalen trekt de envelop in bij Signify (de ondertekenaar krijgt bericht en kan niet meer tekenen) en verwijdert hem daar en in de app. Daarna kun je een nieuwe versie maken en versturen.`
        : `'${x.title}' weghalen uit de app en uit Signify?`;
    if (await ask(tekst, 'Weghalen', true) && await act('sa.sign.verwijderen', { documentId: x.documentId, force: x.status === 'FINISHED' }, { msg: 'Weghalen (ook in Signify)...' })) {
      toast('Weggehaald, ook in Signify.', 'g'); laad(false); if (onWijzig) onWijzig();
    }
  };
  const download = async (x) => { const r = await act('sa.sign.downloaden', { documentId: x.documentId }, { msg: 'Downloaden...' }); if (r) toast(`${r.files.length} bestand(en) in ${r.folder}`, 'g'); };
  const verwerk = async (x) => { const r = await act('sa.sign.verwerken', { documentId: x.documentId }, { msg: 'In Autotask zetten...' }); if (r) { toast(r.item?.archived?.errors?.length ? 'Niet alles is gelukt.' : 'Getekende documenten staan in Autotask.', r.item?.archived?.errors?.length ? 'e' : 'g'); laad(false); } };
  const portal = () => act('open.url', { url: d.portal }, { quiet: true, nobusy: true });
  const herinner = async (x) => {
    const r = await act('sa.sign.herinneren', { documentId: x.documentId }, { msg: 'Herinnering sturen...' });
    if (r) { toast(r.via === 'signify' ? `Herinnering via Signify naar ${r.to}.` : `Herinnering per e-mail naar ${r.to}.`, 'g'); laad(false); if (onWijzig) onWijzig(); }
  };
  const nogmaals = async (x) => {   // zelfde documenten opnieuw (actuele gegevens); de oude envelop wordt ingetrokken
    const s = await api('sa.docs.lees', { companyId: x.companyId, opportunityId: x.opportunityId }).catch((e) => { toast(e.message, 'e'); return null; });
    if (!s) return;
    const namen = Object.fromEntries((s.docs || []).map((q) => [q.key, q.name]));
    const r = await openModal((close) => <SignifyVersturen companyId={x.companyId} company={x.company} opportunityId={x.opportunityId} data={s.data}
      docs={x.docs || []} docNamen={namen} replaces={x.status === 'SHARED' ? x.documentId : null} close={close} />, { xl: true });
    if (r) { laad(true); if (onWijzig) onWijzig(); }
  };
  return (
    <div className={kaal ? '' : 'card'} style={kaal ? { marginTop: 8 } : { padding: '8px 12px', marginBottom: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <FileSignature size={16} color="var(--navy)" /><b style={{ color: 'var(--navy)' }}>Ondertekenen via Signify</b>
        <Btn s icon={RefreshCw} style={{ marginLeft: 'auto' }} onClick={() => { setD(null); laad(true); }} title="Stand ophalen bij Signify">Vernieuwen</Btn>
        <Btn s icon={ExternalLink} onClick={portal}>Signify</Btn>
      </div>
      {d.error && <Msg kind="warn">{d.error}</Msg>}
      {!d.items.length && <div className="hint">Nog niets via Signify verstuurd. Dat doe je in Contractdocumenten (knop Ter ondertekening via Signify).</div>}
      {d.items.map((x) => (
        <div key={x.documentId} style={{ borderTop: '1px solid var(--bd, #e3e8ee)', padding: '6px 0' }}>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <b>{x.title}</b>{x.status === 'FINISHED' ? <Chip k="g">Go: getekend</Chip> : <Chip k={KLEUR[x.status] || ''}>{x.statusText}</Chip>}
            <span className="hint" style={{ margin: 0 }}>verstuurd {tijdNl(x.sentAt)}{x.sentBy ? ` door ${x.sentBy}` : ''}</span>
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
            {(x.recipients || []).filter((r) => r.role !== 'RECEIVE_SIGNED_COPY').map((r) => (
              <Chip key={r.id || r.email} k={ONTV_KLEUR[r.status] || ''} title={r.email}>{r.name}: {r.statusText || 'verstuurd'}{r.at && r.status === 'FINISHED' ? ` ${tijdNl(r.at)}` : ''}</Chip>))}
          </div>
          {x.status === 'REJECTED' && <Msg kind="warn">{x.rejectedBy || 'De ondertekenaar'} weigerde: {x.rejectReason || 'geen reden opgegeven'}</Msg>}
          {x.error && x.status === 'DRAFT' && <Msg kind="warn">{x.error}</Msg>}
          {(x.notes || []).map((n) => <div key={n} className="hint">{n}</div>)}
          {(x.events || []).length > 0 && <div style={{ marginTop: 4 }}>
            <button type="button" className="linkknop" onClick={() => setHist((h) => ({ ...h, [x.documentId]: !h[x.documentId] }))}>
              {hist[x.documentId] ? <ChevronDown size={12} /> : <ChevronRight size={12} />}<History size={12} /> Historie ({x.events.length})</button>
            {hist[x.documentId] && <div className="sg-tijdlijn">{x.events.map((e, i) => <div key={i}><span className="hint" style={{ margin: 0, minWidth: 120, display: 'inline-block' }}>{tijdNl(e.at)}</span> {e.text}</div>)}</div>}
          </div>}
          {x.archived && <div className="hint">{x.archived.errors?.length ? `Niet alles in Autotask: ${x.archived.errors.join('; ')}` : `Getekend en als bijlage in Autotask (${(x.archived.files || []).length} bestand(en)).`}</div>}
          <div className="btns" style={{ marginTop: 4 }}>
            {x.status === 'SHARED' && <Btn s icon={BellRing} onClick={() => herinner(x)} title="Herinnering aan wie nog moet tekenen">Herinnering</Btn>}
            {['SHARED', 'REJECTED', 'CANCELED', 'EXPIRED'].includes(x.status) && (x.docs || []).length > 0 && <Btn s icon={Send} onClick={() => nogmaals(x)}
              title={x.status === 'SHARED' ? 'Nieuwe envelop met de actuele gegevens; deze wordt ingetrokken' : 'Opnieuw ter ondertekening'}>Opnieuw versturen</Btn>}
            {x.status === 'SHARED' && <Btn s icon={Undo2} onClick={() => intrekken(x)}>Intrekken</Btn>}
            {(x.status !== 'FINISHED' || d.canForce) && <Btn s icon={Trash2} onClick={() => weg(x)} title="Uit de app én uit Signify (verstuurd: eerst ingetrokken)">Weghalen</Btn>}
            <Btn s icon={Download} onClick={() => download(x)}>{x.status === 'FINISHED' ? 'Getekende versie downloaden' : 'Downloaden'}</Btn>
            {x.status === 'FINISHED' && (!x.archived || x.archived.errors?.length > 0) && <Btn s v="p" onClick={() => verwerk(x)}>Nu in Autotask zetten</Btn>}
          </div>
        </div>))}
    </div>);
}

function Reden({ close }) {
  const [t, setT] = useState('');
  return (
    <>
      <h3>Envelop intrekken</h3>
      <div className="hint" style={{ marginTop: 0 }}>De ondertekenaars krijgen bericht dat de documenten zijn ingetrokken. Je kunt daarna opnieuw versturen.</div>
      <label className="f">Reden (gaat naar de ondertekenaars)</label>
      <textarea rows={3} autoFocus value={t} onChange={(e) => setT(e.target.value)} style={{ width: '100%' }} placeholder="bijv. Er komt een aangepaste versie" />
      <div className="foot"><button className="btn" onClick={() => close(null)}>Annuleren</button><button className="btn p" onClick={() => close(t)}>Intrekken</button></div>
    </>);
}
