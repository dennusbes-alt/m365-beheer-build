// Verbinding met de lokale Python-backend.
import { fout, menselijk, vertaalFouten } from './fouten.js';
import { busy, toast, werk } from './overlays.jsx';

const q = new URLSearchParams(location.search);
let TOKEN = q.get('t') || '';
export const START_FOUT = q.get('fout') || '';   // scherm (tv): aanmelden lukte niet
// Hoofdvenster van de app (niet de extra vensters): alleen dat vraagt bij afsluiten naar de timers
if (q.get('hoofd') === '1') { try { sessionStorage.setItem('jd.hoofd', '1'); } catch { /* */ } }
export const HOOFD = (() => { try { return sessionStorage.getItem('jd.hoofd') === '1'; } catch { return false; } })();
try {
  if (TOKEN) sessionStorage.setItem('m365t', TOKEN);
  else TOKEN = sessionStorage.getItem('m365t') || '';
} catch { /* opslag niet beschikbaar */ }
// '#open=bedrijf:123' (tweede venster via middenklik): eenmalig uitlezen, daarna uit de adresbalk
const OPEN = (() => { const m = /[#&]open=([^&]+)/.exec(location.hash); return m ? decodeURIComponent(m[1]) : ''; })();
let openGebruikt = false;
export const startOpen = () => { if (openGebruikt) return ''; openGebruikt = true; return OPEN; };
export const kijkOpen = () => (openGebruikt ? '' : OPEN);
if (q.get('t') || OPEN) history.replaceState(null, '', location.pathname);

// Middenklik of Ctrl+klik op een link naar een detailpagina (data-naast="bedrijf:123" / "ticket:456"): in een tweede venster van
// dezelfde app (zelfde login). Lukt dat niet (browsermodus), dan een tabblad op hetzelfde adres.
export async function nieuwVenster(open) {
  const r = await fetch('/api/venster', { method: 'POST', headers: { 'X-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify({ open }) })
    .then((x) => x.json()).catch(() => null);
  if (r?.opened) { toast('Geopend in een nieuw venster.', 'g'); return; }
  window.open(`${location.origin}/?t=${encodeURIComponent(TOKEN)}#open=${encodeURIComponent(open)}`, '_blank');
}
if (typeof document !== 'undefined') {
  const doel = (e) => (e.target instanceof Element ? e.target.closest('[data-naast]') : null);
  document.addEventListener('mousedown', (e) => { if (e.button === 1 && doel(e)) e.preventDefault(); }, true);   // geen schuifcursor
  document.addEventListener('auxclick', (e) => {
    const el = e.button === 1 && doel(e);
    if (!el) return;
    e.preventDefault(); e.stopPropagation(); nieuwVenster(el.dataset.naast);
  }, true);
  document.addEventListener('click', (e) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    const el = doel(e);
    if (!el) {   // geen gemarkeerde link: opent deze klik een ticket, taak of klant, dan in een nieuw venster (Vensters.jsx)
      window.__jdNaast = true;
      setTimeout(() => { window.__jdNaast = false; }, 0);
      return;
    }
    e.preventDefault(); e.stopPropagation(); nieuwVenster(el.dataset.naast);
  }, true);
  window.__jdNieuwVenster = (open) => nieuwVenster(open);
}

let TENANT = '';
let WISSEL = 0;   // M4: volgnummer van klantwissels: wat liep tijdens een wissel komt nooit meer terug (stil), store.jsx haalt het dan opnieuw op
export const setTenant = (t) => { if ((t || '') !== TENANT) WISSEL += 1; TENANT = t || ''; };
export const getTenant = () => TENANT;
export const tenantWissel = () => WISSEL;

function toonLog(l) {
  if (!l || !l.length) return;
  if (l.length <= 6) { l.forEach((x) => toast(x, /^FOUT/.test(x) ? 'e' : '')); return; }
  l.filter((x) => /^FOUT/.test(x)).slice(0, 3).forEach((x) => toast(x, 'e'));
  toast(l[l.length - 1], /^FOUT/.test(l[l.length - 1]) ? 'e' : 'g');
}

// Gegevens ophalen blokkeert het scherm niet (de schermen tonen zelf een laadindicator);
// alleen acties die iets wijzigen tonen het wachtvenster.
const LEZEN = new Set(['po.stand', 'po.woorden', 'po.lijst', 'po.klant.opties', 'po.ms.klant', 'po.mensen', 'po.bestanden', 'po.logboek', 'po.beoordelingen', 'po.bijwerken', 'mg.kt.overzicht', 'mg.kt.klant', 'mg.kt.blokuren', 'bd.blok.opties', 'lt.opties', 'lt.stand', 'lt.tekst', 'lt.fouten', 'vr.formulier', 'vr.bestelcheck', 'afw.lijst', 'ctl.stand', 'ctl.zonderuren', 'ctl.periodiek', 'ctl.rechten', 'ctl.logboek', 'kwc.lijst', 'kwc.feiten', 'fa.maand', 'lijst.ticket', 'lijst.velden', 'lijst.handtekening', 'lijst.vraag', 'lijst.overzicht', 'rmm.info', 'rmm.info.updates', 'rmm.info.log', 'rmm.klanten', 'rmm.klant', 'rmm.variabelen', 'rmm.nieuw', 'rmm.pagina', 'rmm.pagina.stand', 'rmm.alerts', 'rmm.alerts.apparaat', 'rmm.alerts.ticket', 'rmm.software', 'rmm.patch.beleid', 'sd.ticket.historie', 'sd.ticket.extra', 'sd.ticket.apparaten', 'bd.waarschuwing', 'siem.soc.regels', 'siem.soc.agents', 'bk.bcdr.extra', 'mg.lic.concept',
  'user.signins', 'user.deleted', 'user.manager', 'mbx.rules', 'mbx.mobile', 'blok.afzenders', 'tabl.lijst', 'group.owners', 'ruimte.lijst', 'audit.zoek', 'bl.oz.lijst', 'bl.oz.bekijk', 'bl.catalogus', 'bl.overzicht', 'bl.klant', 'bl.rapportcheck', 'bl.vastleggen.lijst', 'bl.beleid', 'bl.nacht.status', 'bl.nacht.klanten', 'bl.historie', 'bl.backups', 'bl.backup', 'bl.backup.object', 'sa.vv.start', 'sa.vv.stand', 'std.stand', 'mstd.stand', 'kiosk.stand', 'tablet.stand', 'tablet.alles', 'tablet.qr', 'tablet.app', 'tablet.zoek', 'tablet.beeld', 'tablet.app.erbij', 'tablet.sync', 'kiosk.keuzes', 'kiosk.overnemen', 'kiosk.sites', 'kiosk.bibliotheken', 'ach.stand', 'ach.beeld', 'kiosk.lijst', 'kiosk.voorbeeld', 'std.teams.stand', 'std.teams.libs', 'std.vervangen', 'std.namen', 'ob.lijst', 'ob.status', 'ob.script', 'pf.script', 'dt.lijst', 'dt.status', 'dt.backups', 'dt.firmware.vooraf', 'wu.stand', 'wu.patch', 'wu.pc', 'wu.klant', 'wu.componenten', 'wu.overzicht', 'wu.voortgang', 'wu.vooraf', 'wu.beheer.vooraf', 'wu.beheer.vooraf.stand', 'wu.script', 'tel.proc.info', 'tel.proc.server.kijk', 'tel.proc.klaar', 'tel.proc.overzicht', 'tv.data', 'pf.overzicht', 'print.overzicht', 'print.jobs', 'print.share.access', 'pst.kies', 'pst.scan', 'pst.job', 'fk.status', 'fk.sources', 'fk.libraries', 'fk.job', 'pk.status', 'pk.sources', 'pk.count', 'pk.job', 'mig.app', 'drive.status', 'drive.job', 'drive.sources', 'drive.sites', 'drive.libraries', 'ct.status', 'ct.mailboxes', 'in.profile.detail', 'in.setting.search', 'apps.list', 'apps.reg.detail', 'apps.sp.detail', 'apps.apis', 'apps.deleted', 'apps.gallery', 'con.svc', 'con.svc.doe', 'bk.uitrol', 'ik.uitleg', 'user.rollen', 'con.schijven', 'con.ruimte', 'con.ruimte.stand', 'con.netten', 'con.netscan', 'con.netnaam', 'con.netping', 'con.netwek', 'con.netweb', 'con.netopen', 'con.netstand', 'con.sessies', 'con.taken', 'con.taak.eind', 'con.taak.prio', 'con.sessie.doe', 'con.opstart', 'con.opstart.zet', 'con.als.start', 'con.als.lees', 'con.als.stop', 'con.pfx.lees', 'con.pfx', 'con.certs', 'con.reg', 'con.reg.zoek', 'con.reg.zet', 'con.reg.nieuw', 'con.reg.weg', 'rmm.agent', 'rmm.agent.download', 'rmm.agent.tonen', 'con.best', 'con.best.stand', 'con.best.stuk', 'con.best.op', 'con.best.neer', 'con.best.stop', 'con.best.tonen', 'con.rdp.info', 'con.rdp.wachtwoorden', 'con.rdp.aanwijzen', 'sd.merge.kandidaten', 'sd.problem.lijst', 'sd.problem.incidenten', 'con.rdp.start', 'con.rdp.stand', 'con.rdp.stop', 'con.rdp.tonen', 'con.stroom', 'users', 'skus', 'shared.list', 'user.get', 'user.groups', 'user.mfa', 'user.sharedscan', 'groups.list',
  'group.members', 'cal.get', 'cal.mailboxes', 'cal.extra', 'inactive', 'dev.list', 'dev.get', 'dev.groups', 'dev.bitlocker', 'customers', 'info', 'activity',
  'prefs.get', 'update.status', 'auth.status', 'tenant.prefetch', 'gdap.status', 'job.status', 'user.template', 'user.onedrive',
  'auth.methods', 'auth.sspr', 'trace.search', 'trace.detail', 'rules.list', 'connectors.list', 'threat.list', 'threat.get', 'dkim.list',
  'dkim.get', 'sp.sites', 'dev.bitlocker.zoek', 'tenant.progress', 'ap.list', 'dom.list', 'dom.get', 'adm.status', 'mig.batches', 'mig.users', 'mig.endpoints', 'mig.domains', 'health.overview', 'health.issue', 'health.messages', 'brand.get', 'auto.blokken', 'auto.lijst', 'auto.status', 'ss.list', 'cd.devices', 'cu.users', 'ar.get', 'ar.overzicht', 'rd.copilot', 'rd.nen', 'ret.list', 'ret.mailbox', 'fwd.get', 'bk.keys.status', 'bk.overzicht', 'bk.controles', 'dm.overzicht', 'dm.afzenders', 'dm.status', 'app.rol', 'at.status', 'at.opties', 'at.bedrijven', 'at.tickets', 'at.taken', 'at.bk.status', 'spm.sites', 'spm.libs', 'spm.folders', 'spm.perms', 'spm.groupusers', 'ik.status', 'ik.teams', 'ik.overzicht', 'ik.gemeld', 'ik.berichten', 'ik.bericht', 'ik.soorten', 'ik.lijst', 'ik.dmarc', 'ik.beleid.stand', 'ik.beleid.start', 'ik.beleid.lees', 'ik.beleid.alle', 'ik.vips', 'ik.admins', 'ik.gebruik', 'ik.gebruikers', 'ik.klantbeeld', 'ik.ht.lijst', 'ik.ht.get', 'ik.ht.bedrijf', 'ik.ht.website', 'ik.ht.gebruikers', 'ik.ht.inky.stand', 'at.medewerkers', 'in.profiles', 'in.profile.status', 'in.apps', 'in.app.status', 'in.store.search', 'in.enroll', 'in.android.qr']);

// Alleen deze acties blokkeren het scherm (inloggen, klant openen); al het andere loopt direct op de achtergrond
const BLOKKEER = new Set(['auth.login', 'auth.logout', 'tenant.select', 'customers']);
const bezig = new Map();   // dezelfde wijziging twee keer snel achter elkaar: één keer uitvoeren

// opts: msg (tekst), nobusy, quiet (geen foutmelding tonen), tenant (afwijkende klant), blokkeer (wachtvenster)
// Antwoord voor een klant die niet meer open staat: nooit een melding of foutafhandeling in het (al verdwenen) scherm.
const stil = (p) => p.catch((e) => (e && e.stale ? new Promise(() => {}) : Promise.reject(e)));

export async function api(name, body, opts = {}) {
  if (!LEZEN.has(name)) {
    const k = `${opts.tenant ?? TENANT}|${name}|${JSON.stringify(body || {})}`;
    if (bezig.has(k)) return stil(bezig.get(k));
    const p = uitvoeren(name, body, opts);
    bezig.set(k, p);
    p.finally(() => bezig.delete(k)).catch(() => {});
    return stil(p);
  }
  return stil(uitvoeren(name, body, opts));
}

// Acties die een account kunnen aanmaken: InlogMelding toont of de inloggegevens op het ticket staan
const INLOG = /^(user\.create|users\.bulkcreate|omg\.servergebruiker|auto\.(start|uitvoeren|run))/;

async function uitvoeren(name, body, opts) {
  if (INLOG.test(name)) window.dispatchEvent(new Event('jd-inlog'));
  const tenant = opts.tenant ?? TENANT;
  if (LEZEN.has(name) && !opts.busy) opts = { ...opts, nobusy: true };
  const blok = !opts.nobusy && (opts.blokkeer || BLOKKEER.has(name));
  const klaar = !opts.nobusy && !blok ? werk(opts.msg) : null;
  if (blok) busy(true, opts.msg);
  try {
    let r;
    try {
      r = await fetch('/api/' + name, {
      method: 'POST',
      headers: { 'X-Token': TOKEN, 'X-Tenant': tenant, 'Content-Type': 'application/json', ...(opts.achter ? { 'X-Achter': '1' } : {}) },
      body: JSON.stringify(body || {}),
      });
    } catch (e) { throw fout(e?.message || 'Failed to fetch'); }   // v2.157: netwerkfout in gewone taal
    if (r.status === 403) throw new Error('Geen toegang tot de lokale server. Start het programma opnieuw.');
    let j;
    try { j = await r.json(); } catch (e) { throw fout(r.ok ? `Unexpected token: ${e?.message || ''}` : `HTTP ${r.status} ${r.statusText || ''}`); }
    // Antwoord van een andere klant dan de huidige (je bent tussendoor gewisseld): stil negeren. Het scherm van die
    // klant is al weg, dus de belofte blijft gewoon openstaan (geen melding "Klant gewisseld" meer).
    // Algemene verzoeken (startscherm, zonder klant) blijven altijd geldig.
    if (tenant && tenant !== TENANT && name !== 'tenant.select') {
      if (!LEZEN.has(name)) toonLog(j.log);   // een wijziging is wel uitgevoerd: in het activiteitenlog laten zien
      throw Object.assign(new Error('Klant gewisseld'), { stale: true });
    }
    toonLog(j.log);
    if (!j.ok && j.relogin) window.dispatchEvent(new Event('jd-aanmelden'));   // aanmelding verlopen: balk 'Opnieuw aanmelden'
    if (!j.ok) throw fout(j.error || 'Onbekende fout', { link: j.link || '', gdap: j.gdap || '', klantLogin: !!j.klantLogin, toch: !!j.toch, overdracht: j.overdracht || null });
    if (j.data && typeof j.data === 'object') vertaalFouten(j.data);   // v2.157.1: fouten in het antwoord zelf ook in gewone taal
    if (TICKET_WIJZIGING.has(name)) gewijzigd(name);
    if (name === 'sd.ticket' || name === 'ts.ticket' || name === 'rmm.ticket') setTimeout(() => gewijzigd(name, true), 8000);   // v2.126.5: Autotask zoekt een net aangemaakt ticket soms pas na een paar seconden
    if (j.stale && opts.onVers) {   // bekend antwoord direct getoond; het verse antwoord erachteraan (achtergrond)
      uitvoeren(name, { ...(body || {}), _vers: true }, { quiet: true, nobusy: true, achter: true, tenant }).then((d) => opts.onVers(d)).catch(() => {});
    }
    return j.data;
  } catch (e) {
    if ((!opts.quiet || name === 'open.url') && !e.stale) toast(menselijk(e.message || String(e)), 'e');
    throw e;
  } finally {
    if (blok) busy(false);
    if (klaar) klaar();
  }
}

// Live na een wijziging (v2.103.8): verandert er iets aan tickets (status, toewijzen, afronden, notitie, tijd, ...), dan verversen
// open overzichten (Mijn tickets, L1/L2, Mijn dag, klantdashboard, meldingen, to-do's, licenties) zich direct. De backend leegt
// tegelijk zijn kortlevende lijsten (vers.py), dus dit haalt de nieuwe stand op. Samengevoegd: meerdere acties = één keer verversen.
const TICKET_WIJZIGING = new Set(['sd.heropenen', 'sd.afsluiten', 'sd.contact.mail', 'sd.escaleren', 'sd.hervat', 'sd.langlopend', 'sd.merge', 'sd.notitie', 'sd.notitie.weg', 'sd.notitie.wijzig', 'sd.problem.afronden', 'sd.problem.koppel', 'sd.problem.los', 'sd.soort', 'sd.status', 'sd.terugnaarl1', 'sd.ticket', 'sd.ticket.wijzig', 'sd.tijd', 'sd.tijd.weg', 'sd.tijd.wijzig', 'sd.todo.klaar', 'sd.todo.nieuw', 'sd.triage', 'sd.tweede.add', 'sd.tweede.weg', 'sd.verberg', 'sd.wacht', 'sd.changes.stem', 'at.boek', 'lic.aanvragen', 'lic.afronden', 'lic.oppakken', 'lic.weg', 'lijst.vink', 'lijst.aanvraag', 'sc.nieuw', 'sc.verwijder', 'sc.wijzig', 'vr.ticket.product', 'vr.ticket.product.weg', 'vr.bestellen', 'vr.besteld', 'vr.binnen', 'vr.bestelling.weg', 'vr.bestelling.stop', 'vr.geleverd', 'vr.akkoord', 'vr.afwijking.klaar', 'ts.ticket', 'ts.nieuw', 'ts.wijzig', 'ts.verwijder', 'rmm.ticket', 'rmm.sessie.boek', 'edr.afhandelen', 'pr.afsluiten', 'pr.taak', 'pr.taak.nieuw', 'pr.taak.weg']);   // alleen echte wijzigingen (nooit leesacties die steeds draaien, zoals tl.klokken)
let wijzigTimer = null;
function gewijzigd(naam, laat = false) {
  if (laat) { window.dispatchEvent(new CustomEvent('jd-gewijzigd', { detail: { naam, laat } })); return; }
  clearTimeout(wijzigTimer);
  wijzigTimer = setTimeout(() => window.dispatchEvent(new CustomEvent('jd-gewijzigd', { detail: { naam } })), 350);
}
// In een scherm: useEffect(() => opWijziging(() => laad(true)), []);
export const opWijziging = (fn) => { const f = (e) => fn(e?.detail || {}); window.addEventListener('jd-gewijzigd', f); return () => window.removeEventListener('jd-gewijzigd', f); };

// Zelfde als api(), maar geeft null terug bij een fout (melding is al getoond).
export const act = async (name, body, opts) => { try { return await api(name, body, opts); } catch { return null; } };

// Lezen met direct beeld: zet(bekend antwoord) meteen en zet(vers antwoord) zodra dat er is. Voor lijsten en details.
export const lees = (name, body, zet, opts = {}) => api(name, body, { quiet: true, ...opts, onVers: (d) => zet(d, true) }).then((d) => zet(d, false));

// Verversen dat niemand ziet kost Autotask-aanvragen van alle collega's: app verborgen of even niet gebruikt = veel minder vaak
let laatstGebruikt = Date.now();
export const rust = (ms) => (document.hidden || Date.now() - laatstGebruikt > 5 * 60000 ? ms * 5 : ms);
// Ticket aanwijzen = alvast ophalen, zodat klikken direct is
let aangewezen = null;
if (typeof window !== 'undefined') window.addEventListener('pointerover', (e) => {
  const el = e.target?.closest?.('[data-naast^="ticket:"]');
  const id = el?.dataset.naast.split(':')[1];
  if (!id || aangewezen?.id === id) return;
  clearTimeout(aangewezen?.t);
  aangewezen = { id, t: setTimeout(() => api('sd.ticket.detail', { id: Number(id) }, { quiet: true, achter: true }).catch(() => {}), 140) };
  el.addEventListener('pointerleave', () => { clearTimeout(aangewezen?.t); aangewezen = null; }, { once: true });
}, { passive: true });

// Activiteit (muis, toets, klik, scroll) melden voor de timers: zonder activiteit gaan lopende timers na een tijd op pauze
let laatsteActiviteit = 0;
const meldActiviteit = () => {
  laatstGebruikt = Date.now();
  const nu = Date.now();
  if (nu - laatsteActiviteit < 30000) return;
  laatsteActiviteit = nu;
  fetch('/api/activiteit', { method: 'POST', headers: { 'X-Token': TOKEN } }).catch(() => {});
};
if (typeof window !== 'undefined') ['mousemove', 'mousedown', 'keydown', 'wheel', 'touchstart'].forEach((n) => window.addEventListener(n, meldActiviteit, { passive: true, capture: true }));

export const TOKEN_HDR = () => ({ 'X-Token': TOKEN });

export function ping() {
  fetch('/api/ping', { method: 'POST', headers: { 'X-Token': TOKEN } }).catch(() => {});
}
export function bye() {
  fetch('/api/bye', { method: 'POST', headers: { 'X-Token': TOKEN }, keepalive: true }).catch(() => {});
}
