// Meldingen, wachtvenster en bevestigingsvensters (los van React-state, overal aan te roepen).
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react';
import { anderOnderwerp, isOnderwerpTekst, kenmerkVan } from './concept.js';

let st = { toasts: [], busyN: 0, busyMsg: '', modal: null, werk: [] };
const subs = new Set();
const set = (p) => { st = { ...st, ...p }; subs.forEach((f) => f()); };
const useStore = () => useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => st);

let tid = 0;
// v2.157: soorten gelijkgetrokken: 'r'/'err'/'error' = fout (rood), 'o'/'w'/'warn' = let op (oranje); die bestonden niet en werden grijs
const TOAST_SOORT = { r: 'e', err: 'e', error: 'e', o: 'o', w: 'o', warn: 'o', b: '', ok: 'g' };
export function toast(text, kind = '') {
  kind = TOAST_SOORT[kind] ?? kind;
  const id = ++tid;
  // Zelfde uitkomst net al getoond (activiteitregel van de server + melding van het scherm): een keer tonen, in de duidelijkste kleur
  const t = String(text);
  const al = st.toasts.find((x) => Date.now() - x.at < 1500 && (String(x.text).includes(t) || t.includes(String(x.text))));
  if (al && al.kind !== 'e' && kind !== 'e') {
    set({ toasts: st.toasts.map((x) => (x === al ? { ...x, kind: kind || x.kind } : x)) });
    return;
  }
  set({ toasts: [...st.toasts, { id, text, kind, at: Date.now() }].slice(-6) });
  setTimeout(() => set({ toasts: st.toasts.filter((t) => t.id !== id) }), kind === 'e' ? 9000 : kind === 'o' ? 7000 : 4500);
}
export function busy(on, msg) {
  const n = Math.max(0, st.busyN + (on ? 1 : -1));
  set({ busyN: n, busyMsg: on && msg ? msg : n ? st.busyMsg : '' });
}
// Tekst van het lopende wachtvenster bijwerken (bijv. voortgang per stap)
export function busyText(msg) { if (st.busyN) set({ busyMsg: msg }); }
// Actie op de achtergrond: niets blokkeert, alleen een dunne balk bovenin en een klein label onderin
let wid = 0;
export function werk(msg) {
  const id = ++wid;
  set({ werk: [...st.werk, { id, msg: msg || 'Bezig...' }] });
  return () => set({ werk: st.werk.filter((w) => w.id !== id) });
}
// v2.104.11 concepten: wat je in een venster invult blijft bewaard als je het sluit zonder op te slaan (Esc, Sluiten, Annuleren,
// per ongeluk weggeklikt) en komt terug als je hetzelfde venster (zelfde titel) opnieuw opent. Opslaan (sluiten met een uitkomst)
// gooit het concept weg. Een concept hoort bij één onderwerp (ticket, melding, gebruiker; zie concept.js), dus het komt nooit terug bij
// een ander onderwerp met dezelfde titel. Vast kenmerk meegeven kan: openModal(render, { concept: 'kenmerk' }). Nooit wachtwoordvelden. In het geheugen en, zolang de poort gelijk blijft, ook in localStorage.
const CONCEPT_KEY = 'jd.concepten';
const CONCEPT_DAGEN = 7;
const concepten = (() => { try { return JSON.parse(localStorage.getItem(CONCEPT_KEY) || '{}'); } catch { return {}; } })();
const conceptenBewaren = () => { try { localStorage.setItem(CONCEPT_KEY, JSON.stringify(concepten)); } catch { /* vol of geblokkeerd */ } };
const conceptVelden = (el) => [...el.querySelectorAll('input, textarea, select')].filter((f) => !f.readOnly && !f.disabled
  && !['password', 'file', 'hidden', 'radio', 'button', 'submit'].includes(f.type) && !f.closest('[data-geen-concept]') && !/wachtwoord|password|secret|geheim|token|sleutel/i.test(`${f.name} ${f.placeholder} ${f.autocomplete}`));
const conceptSleutel = (el, m) => {
  const h = el.querySelector('h3, h2');
  const titel = h ? h.textContent.trim().replace(/\s+/g, ' ').slice(0, 140) : '';
  return titel && m.kenmerk ? `${titel} | ${m.kenmerk}` : titel;
};
const veldId = (f, tel) => {
  const lab = (f.closest('div, label') || {}).querySelector?.('label');
  const b = `${lab ? lab.textContent.trim() : ''}|${f.placeholder || ''}|${f.type || f.tagName}`;
  tel[b] = (tel[b] || 0) + 1;
  return `${b}#${tel[b]}`;
};
function conceptMaken(el) {
  const tel = {};
  const v = {};
  conceptVelden(el).forEach((f) => { v[veldId(f, tel)] = f.type === 'checkbox' ? f.checked : f.value; });
  return v;
}
// Wat er bij het openen al ingevuld stond (alleen tekst): hoort bij het onderwerp van het venster
function beginTekst(el) {
  const tel = {};
  const v = {};
  conceptVelden(el).forEach((f) => {
    const id = veldId(f, tel);
    if ((f.tagName === 'TEXTAREA' || ['text', 'email', 'search', 'url', 'tel'].includes(f.type)) && isOnderwerpTekst(f.value)) v[id] = f.value;
  });
  return v;
}
function conceptZetten(el, waarden) {
  const tel = {};
  let n = 0;
  conceptVelden(el).forEach((f) => {
    const id = veldId(f, tel);
    if (!(id in waarden)) return;
    const w = waarden[id];
    if (f.type === 'checkbox') { if (f.checked !== w) { f.click(); n += 1; } return; }
    if (f.value === w) return;
    const proto = f.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : f.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(f, w);
    f.dispatchEvent(new Event(f.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
    n += 1;
  });
  return n;
}

export function openModal(render, opts = {}) {
  return new Promise((resolve) => {
    const m = { render, wide: opts.wide, xl: opts.xl, key: '', dirty: false, begin: {}, kenmerk: opts.concept != null ? String(opts.concept) : '' };
    m.close = (v) => {
      if (v !== undefined && v !== null && v !== false) {   // opgeslagen: concept weg
        m.opgeslagen = true;
        if (m.key) { delete concepten[m.key]; conceptenBewaren(); }
      }
      set({ modal: null }); resolve(v);
    };
    if (opts.concept == null) { try { m.kenmerk = kenmerkVan(render(m.close)); } catch { /* zonder kenmerk: alleen de titel */ } }
    set({ modal: m });
  });
}
export const closeModal = () => st.modal && st.modal.close(undefined);

export function ask(text, okText = 'Doorgaan', danger = false, title = 'Bevestigen') {
  return openModal((close) => (
    <>
      <h3>{title}</h3>
      <div className="pre">{text}</div>
      <div className="foot">
        <button className="btn" onClick={() => close(false)}>Annuleren</button>
        <button className={'btn ' + (danger ? 'd' : 'p')} data-bevestig="1" onClick={() => close(true)} autoFocus>{okText}</button>
      </div>
    </>
  )).then(Boolean);
}

function TypeConfirm({ text, word, close, okText = 'Verwijderen' }) {
  const [v, setV] = useState('');
  return (
    <>
      <h3>Bevestigen</h3>
      <div className="pre">{text}</div>
      <label className="f">Typ <b>{word}</b> om door te gaan</label>
      <input type="text" value={v} onChange={(e) => setV(e.target.value)} autoFocus autoComplete="off" />
      <div className="foot">
        <button className="btn" onClick={() => close(false)}>Annuleren</button>
        <button className="btn d" disabled={v.trim().toUpperCase() !== word} onClick={() => close(true)}>{okText}</button>
      </div>
    </>
  );
}
export const askType = (text, word, okText) => openModal((close) => <TypeConfirm text={text} word={word} close={close} okText={okText} />).then(Boolean);

// Een regel tekst vragen (i.p.v. het invoervenster van de browser). Annuleren = null.
function TekstVraag({ text, start, okText, title, plek, min, close }) {
  const [v, setV] = useState(start);
  const kort = v.trim().length < min;   // een verplichte reden: niet laten versturen wat de server toch weigert (dan is de tekst weg)
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (!kort) close(v); }}>
      <h3>{title}</h3>
      <div className="pre">{text}</div>
      <input value={v} onChange={(e) => setV(e.target.value)} placeholder={plek} autoFocus style={{ width: '100%', marginTop: 8 }} />
      <div className="foot"><button type="button" className="btn" onClick={() => close(null)}>Annuleren</button><button type="submit" className="btn p" disabled={kort}>{okText}</button>
        {min > 0 && kort && <span className="hint" style={{ margin: '0 8px 0 0' }}>Schrijf kort waarom (minstens {min} tekens).</span>}</div>
    </form>);
}
export const vraagTekst = (text, { start = '', okText = 'Opslaan', title = 'Invullen', plek = '', min = 0 } = {}) =>
  openModal((close) => <TekstVraag {...{ text, start, okText, title, plek, min, close }} />).then((r) => (typeof r === 'string' ? r : null));

const icon = { e: XCircle, g: CheckCircle2, '': Info };

export function Overlays() {
  const s = useStore();
  const ref = useRef(null);
  // v2.159: de verborgen 'Sluiten' uit de voettekst (zie hieronder). Het kruisje en Esc klikken die knop, zodat het venster
  // precies zo sluit als die knop deed (bijv. close(true) = de lijst erachter wordt bijgewerkt).
  const voetSluit = useRef(null);
  const sluitNu = () => {
    const b = voetSluit.current;
    if (b && b.isConnected && !b.disabled) b.click(); else if (s.modal) s.modal.close(undefined);
  };
  useEffect(() => {
    if (!s.modal) return undefined;
    const k = (e) => { if (e.key === 'Escape') sluitNu(); };
    addEventListener('keydown', k);
    return () => removeEventListener('keydown', k);
  }, [s.modal]);
  // Concept: bij openen herstellen (zelfde venstertitel en zelfde onderwerp), bij elke invoer bijwerken
  useEffect(() => {
    const m = s.modal;
    const el = ref.current;
    if (!m || !el) return undefined;
    let t = null;
    const herstel = setTimeout(() => {
      m.key = conceptSleutel(el, m);
      m.begin = beginTekst(el);
      const c = m.key && concepten[m.key];
      if (c && Date.now() - c.t < CONCEPT_DAGEN * 86400000 && !anderOnderwerp(c.b, m.begin)) {
        if (conceptZetten(el, c.v)) { m.dirty = true; toast('Je eerder ingevulde gegevens (concept) zijn teruggezet.'); }
      }
    }, 80);
    const invoer = () => {
      m.dirty = true;
      clearTimeout(t);
      t = setTimeout(() => {
        if (!m.key) m.key = conceptSleutel(el, m);
        if (m.key && st.modal === m) { concepten[m.key] = { t: Date.now(), v: conceptMaken(el), b: m.begin }; conceptenBewaren(); }
      }, 250);
    };
    el.addEventListener('input', invoer);
    el.addEventListener('change', invoer);
    return () => {
      clearTimeout(herstel);
      if (t) {   // nog niet bewaarde laatste invoer meteen vastleggen (venster sluit)
        clearTimeout(t);
        if (m.key && m.dirty && !m.opgeslagen) { concepten[m.key] = { t: Date.now(), v: conceptMaken(el), b: m.begin }; conceptenBewaren(); }
      }
      el.removeEventListener('input', invoer); el.removeEventListener('change', invoer);
    };
  }, [s.modal]);
  // Eén sluitknop per venster (v2.104.6): heeft het venster bovenin al een eigen 'Sluiten', dan geen automatische knop;
  // anders blijft de automatische knop rechtsboven en verdwijnt een losse 'Sluiten' in de voettekst (die doet hetzelfde).
  const [eigenX, setEigenX] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!s.modal || !el) { setEigenX(false); return undefined; }
    const kijk = () => {
      const knoppen = [...el.querySelectorAll('button, a.btn')].filter((b) => !b.classList.contains('modal-x')
        && (b.textContent.trim() === 'Sluiten' || /^Sluiten( \(Esc\))?$/.test(b.getAttribute('title') || '') && !b.textContent.trim()));
      const boven = knoppen.some((b) => !b.closest('.foot'));
      setEigenX(boven);
      // v2.159: ook een blauwe (primaire) 'Sluiten' onderin verdwijnt; het kruisje rechtsboven voert die knop uit (sluitNu).
      // Nooit verborgen: een bevestigknop (data-bevestig) of een rode knop. Een voettekst die daardoor leeg is, verdwijnt ook.
      let verborgen = null;
      knoppen.forEach((b) => {
        const dubbel = !boven && b.closest('.foot') && b.textContent.trim() === 'Sluiten' && !b.dataset.bevestig && !b.classList.contains('d'); /* v2.123.4: een bevestigknop 'Sluiten' nooit verbergen */
        b.style.display = dubbel ? 'none' : '';
        if (dubbel && !verborgen) verborgen = b;
      });
      voetSluit.current = verborgen;
      el.querySelectorAll('.foot').forEach((f) => {
        const leeg = f.children.length > 0 && [...f.children].every((c) => c.style.display === 'none') && !f.textContent.replace(/Sluiten/g, '').trim();
        f.style.display = leeg ? 'none' : '';
      });
    };
    kijk();
    const mo = new MutationObserver(kijk);
    mo.observe(el, { childList: true, subtree: true });
    return () => mo.disconnect();
  }, [s.modal]);
  return (
    <>
      <div className="toasts">
        {s.toasts.map((t) => {
          const I = icon[t.kind] || Info;
          return (
            <div key={t.id} className={'toast ' + t.kind}>
              <I size={17} style={{ flex: 'none', marginTop: 1 }} />
              <span>{t.text}</span>
              <button onClick={() => set({ toasts: st.toasts.filter((x) => x.id !== t.id) })} aria-label="Sluiten"><X size={15} /></button>
            </div>
          );
        })}
      </div>
      {s.modal && (
        <div className={'modal' + (s.modal.xl ? ' xl' : s.modal.wide ? ' wide' : '')}>{/* v2.104.11: klikken naast het venster sluit het niet meer (je raakte je invoer kwijt); sluiten = knop of Esc */}
          <div ref={ref} role="dialog" aria-modal="true">
            {!eigenX && <button type="button" className="modal-x" onClick={sluitNu} title="Sluiten (Esc)" aria-label="Sluiten"><X size={18} /></button>}
            {s.modal.render(s.modal.close)}</div>
        </div>
      )}
      {s.werk.length > 0 && (
        <>
          <div className="werkbalk"><i /></div>
          <div className="werklabel"><span className="spin" />{s.werk[s.werk.length - 1].msg}{s.werk.length > 1 ? ` (+${s.werk.length - 1})` : ''}</div>
        </>
      )}
      {s.busyN > 0 && (
        <div className="busy"><div><span className="spin" /><span>{s.busyMsg || 'Bezig...'}</span></div></div>
      )}
    </>
  );
}

export const Msg = ({ kind = 'info', children }) => {
  const I = { warn: AlertTriangle, err: XCircle, ok: CheckCircle2, info: Info }[kind];
  return <div className={'msg ' + kind}><I size={17} /><div>{children}</div></div>;
};
