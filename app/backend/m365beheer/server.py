"""Lokale webserver (alleen 127.0.0.1) die de React-interface en de API serveert."""
from __future__ import annotations

import json
import re
import logging
import mimetypes
import os
import secrets
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, quote, urlparse

from concurrent.futures import Future

from . import lokaal
from .clients import achtergrond
from .context import API, Ctx, Staat, VERS
from .rechten import (alleen_administratie, rol_onzeker, ROL_ONZEKER_MELDING, DIRECTIE_MELDING, FACTURATIE_MELDING, JUSTDATA_ACTIES, JUSTDATA_MELDING, SALES_MELDING, is_directie, is_facturatie, is_justdata,
                      is_sales, is_scherm, SCHERM_ACTIES, SCHERM_MELDING)

# Fouten in de code zelf (nooit een bewuste melding): de interface vertaalt ze naar gewone taal (frontend/src/fouten.js)
PROGRAMMAFOUT = (KeyError, TypeError, AttributeError, IndexError, NameError, ZeroDivisionError, UnboundLocalError, StopIteration, AssertionError, RecursionError, UnicodeError)

log = logging.getLogger('m365beheer')

# Acties die het venster naar voren moeten halen (na inloggen in de browser)
NAAR_VOREN = {'auth.login', 'auth.opnieuw'}   # alleen na inloggen in de browser; wisselen van klant laat het venster met rust

# Na deze wijzigingen wordt de cache van de betreffende klant geleegd (ook als de actie deels mislukte)
# Na deze acties leest de app de gebruiker zelf na: de lijst van Microsoft loopt achter (common.gebruiker_gewijzigd)
GEBRUIKER_WIJZIGT = {'user.update', 'user.block', 'user.license', 'user.create', 'user.delete', 'offboard', 'inactive.delete', 'users.bulklicense', 'users.bulkdelete'}
ONGELDIG = {
    'in.profile.assign': ('in.profielen',), 'in.profile.delete': ('in.profielen',), 'in.profile.new': ('in.profielen',),
    'mstd.zet': ('mstd.stand', 'in.profielen', 'in.apps', 'in.inschrijving'), 'mstd.serie': ('mstd.stand',),
    'prt.bw.gebruikers': ('bwp.stand', 'groepen'), 'prt.bw.formaat': ('bwp.stand',), 'prt.bw.weg': ('bwp.stand', 'in.apps', 'groepen'),
    'tablet.app.erbij': ('tablet.stand', 'in.apps'), 'tablet.zet': ('tablet.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'groepen'), 'tablet.herstel': ('tablet.stand', 'in.profielen', 'in.apps'), 'tablet.weg': ('tablet.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'groepen'),
    'ach.zet': ('ach.stand',), 'ach.weg': ('ach.stand',), 'ach.oud.uit': ('ach.stand', 'in.profielen'),
    'kiosk.zet': ('kiosk.stand', 'in.profielen', 'in.apps', 'groepen'), 'kiosk.weg': ('kiosk.stand', 'in.profielen'), 'kiosk.controle': ('kiosk.stand',), 'kiosk.aanmelden': ('kiosk.stand',), 'kiosk.mappen': ('kiosk.stand',), 'kiosk.achtergrond': ('kiosk.stand',),
    'std.teams.zet': ('std.stand', 'std.teams', 'in.profielen'), 'std.zet': ('std.stand', 'in.profielen', 'in.apps', 'in.inschrijving', 'autopilot'), 'std.sleutels': ('std.stand',), 'std.scherm': ('std.stand', 'in.inschrijving'), 'std.hernoem': ('std.stand',), 'std.terug': ('std.stand', 'in.profielen', 'in.apps', 'autopilot'),
    'in.app.assign': ('in.apps',), 'in.app.delete': ('in.apps',), 'in.app.add': ('in.apps',),
    'in.whfb.set': ('in.inschrijving',), 'in.esp.set': ('in.inschrijving',), 'in.restrict.set': ('in.inschrijving',), 'in.limit.set': ('in.inschrijving',),
    'in.mdm.set': ('in.inschrijving',), 'in.android.create': ('in.inschrijving', 'tablet.stand'), 'in.android.token': ('in.inschrijving', 'tablet.stand'), 'in.android.delete': ('in.inschrijving', 'tablet.stand'),
    'user.restore': ('users', 'skus'), 'user.guest': ('users',), 'dev.actie': ('apparaten',),
    'user.rollen.zet': ('users',), 'user.update': ('users',), 'user.block': ('users',), 'inactive.delete': ('users',),
    'user.license': ('users', 'skus'), 'user.create': ('users', 'skus'),
    'offboard': ('users', 'skus', 'gedeeld', 'gedeeldrechten'),
    'group.create': ('groepen', 'gedeeld'), 'group.rename': ('groepen', 'gedeeld'), 'group.delete': ('groepen', 'gedeeld', 'gedeeldrechten'),
    'dev.delete': ('apparaten', 'autopilot'), 'shared.member.set': ('gedeeldrechten',), 'ap.delete': ('apparaten', 'autopilot'), 'ap.tag': ('apparaten', 'autopilot'),
    'ap.sync': ('autopilot',), 'ap.import': ('autopilot',), 'dev.apreset': ('apparaten',),
}


# Leesacties waarvan het antwoord kort (VERS seconden) per klant wordt hergebruikt: een scherm dat je net met de
# muis aanwees (vooraf geladen) opent dan direct. Gelijktijdige gelijke verzoeken wachten op één antwoord.
SNEL = {'dom.list', 'health.overview', 'health.messages', 'mig.batches', 'mig.endpoints', 'mig.domains', 'brand.get', 'auth.methods',
        'auth.sspr', 'threat.list', 'dkim.list', 'rules.list', 'connectors.list', 'groups.list', 'shared.list', 'users', 'skus',
        'dev.list', 'ap.list', 'sp.sites', 'inactive', 'ss.list', 'cd.devices', 'cu.users', 'ar.overzicht', 'rd.copilot', 'rd.nen', 'cstd.stand', 'ret.list',
        'group.members', 'cal.get', 'cal.mailboxes', 'cal.extra', 'fwd.get', 'ar.get', 'ret.mailbox', 'user.get', 'user.groups', 'user.mfa', 'dev.get', 'dkim.get', 'dom.get',
        'std.stand', 'mstd.stand', 'kiosk.stand', 'kiosk.keuzes', 'tablet.stand', 'tablet.alles', 'std.teams.stand', 'std.teams.libs', 'in.profiles', 'in.apps', 'in.enroll', 'in.profile.status', 'in.app.status', 'spm.sites', 'spm.libs', 'spm.folders', 'spm.perms', 'spm.groupusers', 'ca.list', 'ca.apps'}
# Acties die niets wijzigen: die maken de antwoordcache niet ongeldig
LEES = SNEL | {'po.stand', 'po.woorden', 'po.proef', 'po.lijst', 'po.klant.opties', 'po.mensen', 'po.handleiding', 'po.toestemming', 'po.ms.klant', 'po.bestanden', 'po.logboek', 'po.beoordelingen', 'po.bijwerken', 'po.inkijk', 'lt.opties', 'lt.stand', 'lt.tekst', 'lt.fouten', 'user.signins', 'user.deleted', 'user.manager', 'mbx.rules', 'mbx.mobile', 'blok.afzenders', 'tabl.lijst', 'group.owners', 'ruimte.lijst', 'audit.zoek', 'app.klembord', 'prt.bw.stand', 'prt.bw.kies', 'kiosk.overnemen', 'kiosk.sites', 'kiosk.bibliotheken', 'ach.stand', 'ach.beeld', 'ach.sync', 'kiosk.lijst', 'tablet.qr', 'tablet.app', 'tablet.zoek', 'tablet.beeld', 'tablet.sync', 'tablet.pdf', 'kiosk.voorbeeld', 'kiosk.proef', 'ak.producten', 'pr.planvoorstel', 'ak.handleiding', 'ak.voorbereiden', 'ak.voorbeeld', 'ak.lijst', 'wm.overzicht', 'wm.klant', 'wm.voorstel', 'wm.medewerker.opties', 'wm.intune.stand', 'mg.al.overzicht', 'mg.al.klant', 'sa.vv.start', 'sa.vv.stand', 'std.vervangen', 'std.namen', 'tel.proc.info', 'tel.proc.vpn', 'tel.proc.server.kijk', 'tel.proc.klaar', 'tel.proc.gegevens', 'tel.proc.overzicht', 'mw.rapport', 'mw.pdf', 'oa.lijst', 'oa.afname', 'oa.verzend.opties', 'oa.verzending', 'gdap.check', 'toegang.status', 'rmm.weg.open', 'rmm.weg.stand', 'info', 'activity', 'job.status', 'tenant.progress', 'gdap.status', 'update.status', 'auth.status', 'ping', 'prefs.get', 'prefs.ui', 'prefs.ui.set', 'prefs.fout',
               'customers', 'adm.status', 'tenant.prefetch', 'user.get', 'user.groups', 'user.mfa', 'user.sharedscan', 'group.members',
               'cal.get', 'dev.get', 'dev.groups', 'dev.bitlocker', 'trace.search', 'trace.detail', 'quar.list', 'quar.preview', 'un.site', 'un.klant', 'un.site.details', 'un.net.lees', 'tv.data', 'ob.lijst', 'ob.status', 'ob.script', 'pf.script', 'dt.lijst', 'dt.status', 'dt.backups', 'dt.firmware.vooraf', 'dt.web', 'pf.lijst', 'pf.overzicht', 'pf.ververs', 'pf.status', 'pf.job', 'pf.backups', 'pf.vpn.klant', 'threat.get', 'dkim.get', 'dom.get',
               # Kaseya-aanvullingen (01-2027): meldingen, software, patchbeleid, ticketgeschiedenis, SOC, BCDR en de conceptfactuur van Pax8: alleen lezen
               'rmm.info', 'rmm.info.updates', 'rmm.info.log', 'rmm.klanten', 'rmm.klant', 'rmm.variabelen', 'rmm.nieuw', 'rmm.pagina', 'rmm.pagina.stand', 'rmm.alerts', 'rmm.alerts.apparaat', 'rmm.alerts.ticket', 'rmm.software', 'rmm.patch.beleid', 'sd.ticket.historie', 'sd.ticket.extra', 'sd.ticket.apparaten', 'bd.waarschuwing', 'siem.soc.regels', 'siem.soc.agents', 'bk.bcdr.extra', 'mg.lic.concept',
               'afw.lijst', 'ctl.stand', 'ctl.zonderuren', 'ctl.periodiek', 'ctl.rechten', 'ctl.logboek', 'kwc.lijst', 'kwc.feiten', 'fa.maand',
               'lijst.velden', 'lijst.handtekening', 'lijst.vraag', 'lijst.overzicht', 'wu.stand', 'wu.patch', 'wu.pc', 'wu.klant', 'wu.componenten', 'wu.overzicht', 'wu.voortgang', 'wu.vooraf', 'wu.beheer.vooraf', 'wu.beheer.vooraf.stand', 'wu.script', 'mig.users', 'mig.check', 'health.issue', 'auto.status', 'auto.lijst', 'auto.blokken', 'user.template', 'user.onedrive', 'dev.bitlocker.zoek', 'mig.endpoint.test', 'ar.get', 'ret.mailbox', 'fwd.get', 'rd.nen.pdf', 'ir.stand', 'ir.nulmeting', 'ir.rapport', 'th.catalogus', 'th.stand', 'th.meten', 'bk.keys.status', 'bk.overzicht', 'bk.controles', 'dm.overzicht', 'dm.afzenders', 'dm.status', 'con.status', 'con.stroom', 'con.script', 'print.overzicht', 'print.jobs', 'print.share.access', 'pst.kies', 'pst.scan', 'pst.job', 'fk.status', 'fk.sources', 'fk.libraries', 'fk.job', 'pk.status', 'pk.sources', 'pk.count', 'pk.job', 'mig.app', 'drive.status', 'drive.job', 'drive.sources', 'drive.sites', 'drive.libraries', 'ct.status', 'ct.mailboxes', 'in.profile.detail', 'in.setting.search', 'apps.list', 'apps.reg.detail', 'apps.sp.detail', 'apps.apis', 'apps.deleted', 'apps.gallery', 'con.svc', 'con.svc.doe', 'con.evt', 'con.evt.logs', 'bk.uitrol', 'user.rollen', 'con.schijven', 'con.ruimte', 'con.ruimte.stand', 'con.netten', 'con.netscan', 'con.netnaam', 'con.netping', 'con.netwek', 'con.netweb', 'con.netopen', 'con.netstand', 'con.sessies', 'con.taken', 'con.taak.eind', 'con.taak.prio', 'con.sessie.doe', 'con.opstart', 'con.opstart.zet', 'con.als.start', 'con.als.lees', 'con.als.stop', 'con.pfx.lees', 'con.pfx', 'con.certs', 'con.reg', 'con.reg.zoek', 'con.reg.zet', 'con.reg.nieuw', 'con.reg.weg', 'rmm.agent', 'rmm.agent.download', 'rmm.agent.tonen', 'con.best', 'con.best.stand', 'con.best.stuk', 'con.best.op', 'con.best.neer', 'con.best.stop', 'con.best.stopactie', 'con.best.tonen', 'con.rdp.info', 'con.rdp.wachtwoorden', 'con.rdp.aanwijzen', 'con.rdp.start', 'con.rdp.stand', 'con.rdp.stop', 'con.rdp.tonen', 'at.inlog.stand', 'omg.m365', 'lic.klant', 'lic.regelen.voorstel', 'lab.stand', 'lab.plan', 'prt.status', 'prt.servers', 'prt.kandidaten', 'prt.job', 'prt.inventaris', 'prt.sites', 'rmm.printers', 'prt.pg.lijst', 'prt.pg.kandidaten', 'ai.stand', 'bd.contract.kopie.info', 'pr.template.lijst', 'app.rol', 'at.status', 'at.opties', 'at.bedrijven', 'at.tickets', 'at.taken', 'at.contacten', 'mg.overzicht', 'mg.cijfers', 'mg.instellingen', 'sd.opties', 'sd.bedrijven', 'sd.mijn', 'sd.zoek', 'bk.saas.seats', 'bk.saasbeleid.overzicht', 'bk.saasbeleid.klant', 'bk.saasbeleid.log', 'sd.queue', 'sd.melding', 'sd.changes', 'sd.kpi', 'sd.inrichting', 'fa.overzicht', 'fa.pdf', 'ts.periode', 'ts.bronnen', 'ts.projecten', 'sa.opties', 'sa.overzicht', 'sa.docs.lees', 'sa.sign.lijst', 'sa.sign.status', 'sa.docs.overzicht', 'lic.mw.lijst', 'lic.ticket', 'sa.notities', 'sa.contract.opties', 'sa.prijzen', 'vr.overzicht', 'vr.ticket', 'vr.project', 'vr.formulier', 'vr.bestelcheck', 'vr.leveranciers', 'vr.pb.doc', 'vr.at.inventaris', 'sc.opties', 'sc.lijst', 'sc.agenda', 'kennis.log', 'adv.kennis', 'doc.overzicht', 'doc.lees', 'doc.project.stand', 'lijst.ticket', 'mail.instellingen', 'rmm.apparaten', 'rmm.apparaat', 'rmm.sessies', 'at.klantnamen', 'omg.adusers', 'sd.merge.kandidaten', 'sd.problem.lijst', 'sd.problem.incidenten', 'rmm.status', 'pr.overzicht', 'pr.project', 'pr.templates', 'pr.template.inhoud', 'pr.werk', 'pr.kompas', 'pr.audit', 'pr.planning', 'pr.labels', 'pr.uitleg', 'pr.afspraken', 'pr.info.voorstel', 'pr.klant.opties', 'app.actie', 'doc.dossier', 'doc.klant', 'doc.verloopt', 'doc.auto.status', 'doc.oporde', 'sd.zoek', 'zk.zoek', 'zk.recent', 'sd.eerstelijn', 'sd.resources', 'ig.status', 'ig.zoek', 'adv.status', 'adv.ticket', 'adv.schrijfhulp', 'sd.statussen', 'sd.contact', 'ts.uren', 'sd.todo.opties', 'sd.todo.lijst', 'sd.collega.opties', 'lic.lijst', 'lic.opties', 'tel.keuze', 'tel.catalogus', 'tg.mijn', 'tg.lijst', 'tg.week', 'tg.instellingen', 'mg.lic.vergelijk', 'meld.lijst', 'mg.apparaten.status', 'omg.lijst', 'tl.open', 'tl.stand', 'tl.actief', 'kd.lijst', 'kd.data', 'bd.contact.zoek', 'bd.contact.lees', 'bd.inactief.controle', 'dash.mijn', 'cap.overzicht', 'cap.zoek', 'rmm.sites', 'rmm.componenten.lijst', 'edr.status', 'dw.status', 'dw.lijst', 'dw.detail', 'dw.mailvoorbeeld', 'dw.test', 'dw.import.voorbeeld', 'dw.import.lijst', 'bp.status', 'bp.overzicht', 'bp.klant', 'bp.test', 'bp.plan.lijst', 'siem.status', 'siem.klanten', 'siem.meldingen', 'siem.melding', 'siem.soc', 'siem.soc.detail', 'siem.onderdruk.lijst', 'siem.fortify.klant', 'siem.fortify.overzicht', 'edr.alerts', 'edr.alert', 'edr.taak', 'edr.acties', 'edr.apparaat', 'edr.apparaten', 'edr.beleid.lijst', 'edr.beleid', 'edr.beleid.voor', 'px.status', 'lic.vrij', 'px.inkoop.ongebruikt', 'px.inkoop.gepland', 'px.inkoop.toekomst', 'px.inkoop.advies', 'px.inkoop.start', 'px.inkoop.catalogus', 'px.inkoop.product', 'px.inkoop.abonnementen', 'px.inkoop.bestellingen', 'px.inkoop.historie', 'px.inkoop.bedrijf.voorstel', 'px.inkoop.klanten', 'sa.offerte.pax8', 'px.inkoop.bedrijf.stand', 'px.licenties', 'px.producten', 'px.klant', 'gdap.ontbrekend', 'ks.lijst', 'sla.status', 'abo.lijst', 'abo.stand', 'ks.telling', 'ks.factuur.lees', 'mg.kc.status', 'px.opruimen', 'px.keuze', 'meld.gezien', 'sa.diensten', 'bd.lijst', 'bd.detail', 'bd.contract', 'bd.contract.opties', 'app.mail.status', 'app.rechten.status', 'sd.ticket.detail', 'omg.instellingen', 'omg.job', 'rmm.componenten', 'rmm.siteapparaten', 'spm.klantstatus', 'spm.app.status', 'spm.toegangskaart', 'mg.kwartalen', 'mg.klant', 'mg.rp.opties', 'mg.rp.data', 'mg.kt.overzicht', 'mg.kt.klant', 'mg.kt.blokuren', 'bd.blok.opties', 'mg.rp.mailvoorbeeld', 'mark.status', 'mark.vraag', 'mark.voorkeur', 'at.bk.status', 'spm.sites', 'spm.libs', 'spm.folders', 'spm.perms', 'spm.groupusers', 'at.medewerkers', 'in.profiles', 'in.profile.status', 'in.apps', 'in.app.status', 'in.store.search', 'in.enroll', 'in.android.qr', 'ca.list', 'ca.apps',
               # D2: INKY lezen (geen wijziging, geen registratie)
               'ik.status', 'ik.teams', 'ik.overzicht', 'ik.gemeld', 'ik.gemeld.voorstellen', 'ik.berichten', 'ik.bericht',
               'ik.soorten', 'ik.lijst', 'ik.dmarc', 'ik.rapport', 'ik.controle', 'ik.uitleg', 'ik.beleid.stand', 'ik.beleid.start', 'ik.beleid.lees', 'ik.beleid.alle', 'ik.vips', 'ik.admins', 'ik.gebruik', 'ik.gebruikers', 'ik.klantbeeld', 'ik.ht.lijst', 'ik.ht.get', 'ik.ht.bedrijf', 'ik.ht.website', 'ik.ht.gebruikers', 'ik.ht.logo', 'ik.ht.inky.stand', 'ik.ht.klantlijst', 'ik.ht.klantlijst.lees', 'ik.ht.pdf', 'edr.bulk.opties', 'edr.duiding', 'edr.controle.stand',
               # v2.162 Baselines: lezen, meten en het voorbeeld veranderen niets bij de klant
               'bl.oz.lijst', 'bl.oz.voorbeeld', 'bl.oz.bekijk', 'bl.catalogus', 'bl.overzicht', 'bl.klant', 'bl.meten', 'bl.voorbeeld', 'bl.rapportcheck', 'bl.vastleggen.lijst', 'bl.beleid', 'bl.nacht.status', 'bl.nacht.klanten', 'bl.historie', 'bl.backups', 'bl.backup', 'bl.backup.object', 'bl.sp.overzicht'}


# Direct tonen, daarna verversen: van deze leesacties onthoudt de server het laatste antwoord (alleen in het geheugen). Tot VERS_S oud telt
# het als actueel; tot een half uur oud gaat het meteen terug met stale=True en wordt het op de achtergrond ververst (de interface haalt dat
# zelf op met _vers). Na een wijziging in hetzelfde onderdeel wordt altijd vers opgehaald: je ziet nooit je eigen wijziging niet.
VERS_S, OUD_S = 12, 1800
DIRECT = {'sd.opties', 'sd.queue', 'sd.mijn', 'sd.ticket.detail', 'sd.ticket.open', 'sd.tweede', 'sd.statussen', 'sd.snel', 'sd.todo.lijst', 'sd.changes', 'pr.overzicht', 'pr.project', 'pr.templates',
          'pr.template.lijst', 'ts.bronnen', 'ts.periode', 'sa.overzicht', 'bd.detail', 'bd.contract', 'bd.lijst', 'omg.lijst', 'rmm.siteapparaten', 'rmm.apparaten', 'sc.opties', 'lic.lijst',
          'kd.lijst', 'vr.overzicht', 'sd.todo.opties', 'sa.contract.opties', 'px.keuze'}
# wijziging met dit voorvoegsel -> onderdelen waarvan het onthouden antwoord niet meer geldt
# v2.124.5: vaste prijs-ticket (producten, installatie, licenties) mag iedere medewerker; de rest van Sales niet
SA_IEDEREEN = {'sa.vasteprijs', 'sa.vp.opties', 'sa.contract.opties'}
RAAKT = {'sd.': ('sd.', 'bd.detail'), 'at.': ('sd.', 'bd.detail'), 'lic.': ('sd.', 'lic.', 'bd.'), 'vr.': ('vr.', 'sd.', 'sa.contract', 'oa.', 'dash.'), 'sc.': ('sd.', 'sc.'), 'lijst.': ('sd.',), 'pr.': ('pr.', 'sa.', 'ts.'),
         'ts.': ('ts.', 'pr.', 'sd.'), 'bd.': ('bd.', 'sa.', 'sd.'), 'sa.': ('sa.', 'bd.', 'pr.'), 'ks.': ('bd.', 'sa.'), 'sla.': ('sla.', 'bd.', 'sd.'), 'px.': ('bd.', 'sa.', 'px.'), 'rmm.verplaatsen': ('rmm.', 'sd.', 'omg.'), 'rmm.opruimen': ('rmm.', 'sd.', 'omg.'), 'rmm.ticket': ('sd.',), 'rmm.sessie.boek': ('sd.',), 'omg.': ('omg.', 'sd.', 'rmm.'),
         'kd.': ('kd.',), 'ig.': ('sd.mijn',), 'mail.': ('sd.',), 'fa.': ('sd.', 'ts.'), 'bk.': ('sd.',), 'tg.': ('tg.', 'ts.', 'sd.', 'fa.'), 'tel.': ('tel.', 'lic.', 'sd.'), 'mg.lic.': ('bd.', 'lic.', 'px.'), 'oa.': ('oa.', 'sd.', 'vr.', 'lic.', 'sa.', 'pr.', 'dash.')}
# deze blijven geldig na wijzigingen (rol, koppelingen en klantenlijst veranderen niet door een ticketactie)
BLIJFT = {'sd.opties'}
_LEESACHTIG = re.compile(r'(\.|^)(lijst|overzicht|status|statussen|opties|detail|zoek|melding|stand|info|keuze|catalogus|contacten|tickets|taken|bedrijven|niveau|sessie|job|klant|diensten|prijzen|contact|notities|'
                         r'open|snel|queue|mijn|kpi|tweede|medewerkers|apparaat|apparaten|siteapparaten|telling|adusers|m365|tenant|bronnen|periode|projecten|project|templates|advies|tarieven|componenten\.lijst)$')


class App:
    def __init__(self, web_dir: Path, token: str | None = None):
        self.web_dir = web_dir
        self.token = token or secrets.token_urlsafe(24)
        self.staat = Staat()
        self._snel: dict = {}
        self._snel_lock = threading.Lock()
        self._direct: dict = {}          # sleutel -> {t, res, fut}
        self._gewijzigd: dict = {}       # onderdeel -> tijdstip laatste wijziging
        self.laatste_ping = time.time()
        self.bye_op: float | None = None
        self.stop = threading.Event()
        self.tv = False                  # Linux-scherm (tv_linux): aanmelden in hetzelfde browservenster, zonder dat venster ooit te verlaten
        self.tv_flow: dict | None = None
        self.naar_voren: Callable[[], None] | None = None
        # Tweede venster in DEZELFDE app (zelfde Python-proces, dus dezelfde login): gezet door main.py (pywebview).
        # Zonder eigen venster (browser/dev) opent de interface zelf een tabblad op hetzelfde adres.
        self.nieuw_venster: Callable[[str], bool] | None = None
        self.instantie_sleutel = secrets.token_urlsafe(32)   # alleen voor 'tweede start = venster in de lopende app' (main.py)
        self.httpd: ThreadingHTTPServer | None = None
        self.port = 0

    def start(self, port: int = 0) -> str:
        app = self

        class H(Handler):
            pass
        H.app = app
        ThreadingHTTPServer.request_queue_size = 128   # v2.161.14: standaard 5; bij drukte weigerde Windows het laden van een scherm
        self.httpd = ThreadingHTTPServer(('127.0.0.1', port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name='http').start()
        return f'http://127.0.0.1:{self.port}/?t={self.token}'

    def afsluiten(self) -> None:
        try:
            from .h_ticketlog import pauzeer_alles
            pauzeer_alles()         # timers niet laten doortellen terwijl de app dicht is
        except Exception:  # noqa: BLE001
            pass
        try:
            from .h_console import sluit_alles
            sluit_alles()           # consoles op computers van klanten nooit open laten staan
        except Exception:  # noqa: BLE001
            pass
        try:
            self.staat.reset()      # tokens wissen = afgemeld
        finally:
            if self.httpd:
                threading.Thread(target=self.httpd.shutdown, daemon=True).start()
            self.stop.set()

    def uitvoeren(self, naam: str, body: dict, tid: str) -> dict:
        if naam in SNEL:
            return self._snel_uitvoeren(naam, body, tid)
        if naam in DIRECT:
            return self._direct_uitvoeren(naam, body, tid)
        if naam not in LEES:   # wijziging: antwoorden van deze klant niet meer hergebruiken
            with self._snel_lock:
                for k in [k for k in self._snel if k[0] == tid]:
                    self._snel.pop(k, None)
        if naam.startswith('auth.'):
            self.direct_wissen()   # inloggen/afmelden: niets van een vorige login
        res = self._uitvoeren(naam, body, tid)
        self._raak(naam)
        return res

    def _raak(self, naam: str) -> None:
        """Na een wijziging: onthouden antwoorden van de geraakte onderdelen gelden niet meer."""
        if naam not in ('sd.status', 'pr.status', 'sa.status') and (naam in LEES or naam in DIRECT or _LEESACHTIG.search(naam)):
            return
        nu = time.time()
        from .vers import TICKET_WIJZIGINGEN, tickets_gewijzigd
        if naam in TICKET_WIJZIGINGEN:   # ticketlijsten in de modules ook direct actueel (v2.103.8)
            tickets_gewijzigd()
            with self._snel_lock:
                for d in ('sd.', 'dash.', 'kd.', 'meld.'):
                    self._gewijzigd[d] = nu
        for voor, doel in RAAKT.items():
            if naam.startswith(voor):
                with self._snel_lock:
                    for d in doel:
                        self._gewijzigd[d] = nu
                return

    def _direct_uitvoeren(self, naam: str, body: dict, tid: str) -> dict:
        body = dict(body or {})
        wacht, vers = bool(body.pop('_vers', False)), bool(body.get('fresh'))
        schoon = {k: w for k, w in body.items() if k != 'fresh'}
        k = (tid, naam, json.dumps(schoon, sort_keys=True))
        nu = time.time()
        with self._snel_lock:
            item = self._direct.get(k)
            geldig = item and item.get('res') and (naam in BLIJFT or item['t'] > max([t for d, t in self._gewijzigd.items() if naam.startswith(d)], default=0))
            fut = item.get('fut') if item else None
            if geldig and not vers and not wacht and nu - item['t'] < VERS_S:
                return item['res']
            if geldig and not vers and not wacht and nu - item['t'] < OUD_S:
                return {**item['res'], 'stale': True}
            if geldig and wacht and nu - item['t'] < VERS_S:
                return item['res']
            eigen = fut is None or (vers and not wacht) or item.get('start', 0) < max([t for d, t in self._gewijzigd.items() if naam.startswith(d)], default=0)
            if eigen:
                fut = Future()
                self._direct[k] = {**(item or {}), 'fut': fut, 'start': nu}
                if len(self._direct) > 400:   # oudste weg
                    for o in sorted(self._direct, key=lambda x: self._direct[x].get('t', nu))[:100]:
                        if o != k:
                            self._direct.pop(o, None)
        if not eigen:
            return fut.result()
        try:
            # verversen van wat al bekend is: binnenlaag ook vers; eerste keer gewoon (dan mag de binnenlaag zijn eigen geheugen gebruiken)
            res = self._uitvoeren(naam, {**schoon, **({'fresh': True} if vers or (item and item.get('res')) else {})}, tid)
        except BaseException as e:  # noqa: BLE001
            res = {'ok': False, 'error': str(e), 'log': []}
        with self._snel_lock:
            cur = self._direct.get(k)
            if res.get('ok'):
                if cur is None or cur.get('fut') is fut:
                    self._direct[k] = {'t': nu, 'res': {**res, 'log': []}, 'fut': None}
            elif cur and cur.get('fut') is fut:
                cur['fut'] = None
        fut.set_result(res)
        return res

    def direct_wissen(self) -> None:
        with self._snel_lock:
            self._direct.clear()

    def _snel_uitvoeren(self, naam: str, body: dict, tid: str) -> dict:
        vers = bool(body.get('fresh'))
        sleutel = (tid, naam, json.dumps({k: v for k, v in body.items() if k != 'fresh'}, sort_keys=True))
        with self._snel_lock:
            item = self._snel.get(sleutel)
            eigen = vers or not item or time.time() - item[0] > VERS
            if eigen:
                fut: Future = Future()
                self._snel[sleutel] = (time.time(), fut)
            else:
                fut = item[1]
        if not eigen:
            return fut.result()
        try:
            res = self._uitvoeren(naam, body, tid)
        except BaseException as e:  # noqa: BLE001
            res = {'ok': False, 'error': str(e), 'log': []}
        if not res.get('ok'):
            with self._snel_lock:
                if self._snel.get(sleutel, (0, None))[1] is fut:
                    self._snel.pop(sleutel, None)
        fut.set_result(res)
        return res

    def _uitvoeren(self, naam: str, body: dict, tid: str) -> dict:
        c = Ctx(self.staat, naam, tid)
        if naam.startswith(JUSTDATA_ACTIES) and not is_justdata(self.staat):
            # Alleen-Justdata-koppelingen: zonder Justdata-login niets doen (geen sleutels lezen, geen verkeer)
            if naam.endswith('.status'):
                return {'ok': True, 'data': {'configured': False, 'justdata': False, 'session': None, 'admin': False}, 'log': []}
            return {'ok': False, 'error': JUSTDATA_MELDING, 'log': []}
        if is_scherm(self.staat) and not naam.startswith(SCHERM_ACTIES) and naam != 'app.rol':   # tv-account: alleen het dashboard
            return {'ok': False, 'error': SCHERM_MELDING, 'log': []}
        if naam.startswith('mg.') and not is_directie(self.staat):
            return {'ok': False, 'error': DIRECTIE_MELDING, 'log': []}
        if naam.startswith('fa.') and not is_facturatie(self.staat):
            return {'ok': False, 'error': ROL_ONZEKER_MELDING if rol_onzeker(self.staat) else FACTURATIE_MELDING, 'log': []}
        if naam.startswith('sa.') and naam not in SA_IEDEREEN and not is_sales(self.staat):
            return {'ok': False, 'error': SALES_MELDING, 'log': []}
        begin = time.perf_counter()
        try:
            fn = API.get(naam)
            if not fn:
                raise ValueError(f'Onbekende actie: {naam}')
            data = fn(c, body) or {}
            res = {'ok': True, 'data': data, 'log': c.log}
            ms = (time.perf_counter() - begin) * 1000
            if ms > 800 and naam not in ('auth.login', 'update.status') and not naam.startswith(('con.stroom', 'con.best', 'con.rdp', 'con.als.lees')):
                log.info('Actie %s duurde %.0f ms', naam, ms)
        except Exception as e:  # noqa: BLE001 - alles netjes terug naar de interface
            if naam.startswith('con.best'):
                log.info('Verkenner (%s): niet gelukt (%s)', naam, e.__class__.__name__)   # bestandsnamen van klanten nooit in het logboek
            else:
                log.error('FOUT (%s): %s\n%s', naam, e, traceback.format_exc())
            try:   # fouten van collega's zichtbaar voor de app-beheerder (Instellingen > Werkt alles?): alleen klaarzetten, wegschrijven gaat op de achtergrond
                from . import h_appfouten
                h_appfouten.meld(self.staat, naam, e)
            except Exception as e2:  # noqa: BLE001 - mag een actie nooit raken
                log.info('Foutenlijst: %s', type(e2).__name__)
            tekst = str(e) or e.__class__.__name__
            if isinstance(e, PROGRAMMAFOUT):   # v2.157: soort meesturen, zodat de interface er een begrijpelijke melding van maakt
                tekst = f'{e.__class__.__name__}: {tekst}'
            res = {'ok': False, 'error': tekst, 'log': c.log}
            from .auth import AANMELD_TEKST
            if AANMELD_TEKST in res['error'] or 'AADSTS70043' in res['error'] or 'interaction_required' in res['error']:
                res.update(error=AANMELD_TEKST, relogin=True)   # aanmelding verlopen door het aanmeldbeleid: balk 'Opnieuw aanmelden'
            if getattr(e, 'toch', False):   # er staat nog iets open: de interface vraagt of het toch mag (h_afsluiten)
                res['toch'] = True
            if getattr(e, 'overdracht', None):   # mijn ticket naar een ander: eerst de overdracht invullen (h_controle)
                res['overdracht'] = e.overdracht
            if getattr(e, 'klant_login', False):   # SharePoint: inloggen met een klantaccount aanbieden
                res['klantLogin'] = True
            if getattr(e, 'gdap_status', ''):   # GDAP-uitleg: link (bijv. goedkeuringslink voor de klant) meesturen
                res.update(link=getattr(e, 'link', ''), gdap=e.gdap_status)
        if is_scherm(self.staat):
            return res   # geen ticketregistratie, recent geopend of andere nabewerking
        geen_tijd = alleen_administratie(self.staat)   # v2.125.1: administratie zonder Autotask-account boekt geen tijd
        # M8: het antwoord is alleen een bevestigingsvraag (bijv. postvak > 50 GB bij uit dienst): er is nog niets gedaan, dus niet registreren
        vraag = bool(isinstance(res.get('data'), dict) and res['data'].get('confirm'))
        if res.get('ok') and is_justdata(self.staat) and not geen_tijd and not vraag:   # elke actie op/voor een ticket: tekst + tijd in dat ticket (per kwartier)
            try:
                from .h_autotask import NIET
                from .h_ticketlog import ACTIES, koppel_actie, na_actie
                # D1: een eerder gekozen Microsoft 365-klant gaat mee in alle verzoeken. Acties die geen Microsoft 365-klantwerk zijn (RMM, EDR,
                # netwerk, ...) slaat de klantregistratie over (NIET), dus die horen ook dan bij het ticket bovenin.
                bovenin = not tid or bool(NIET.match(naam))
                if naam in ACTIES:
                    if not na_actie(naam, body, res.get('data') or {}, c.log) and naam not in LEES and bovenin:
                        koppel_actie(naam, body, c.log, res.get('data') or {})   # bijv. Pax8 zonder ticket: gekozen ticket/taak bovenin
                elif naam not in LEES and bovenin:   # 'Koppel aan ticket' bovenin: acties zonder eigen ticket in het gekozen ticket
                    koppel_actie(naam, body, c.log)
            except Exception as e:  # noqa: BLE001
                log.info('Ticketregistratie (%s): %s', naam, e)
        if res.get('ok') and is_justdata(self.staat):
            from . import h_logboek as _LB
            if naam in _LB.ACTIES:   # besluiten (goedkeuren, tarief, contract, rechten) in het gedeelde logboek
                _LB.na_actie(self.staat, naam, body, c.log)
            _LB.zonder_ticket(self.staat, naam, body)
            from .h_zoeken import VOLG
            if naam in VOLG:   # v2.125: recent geopend (zoekbalk)
                from .h_zoeken import na_actie as _recent
                _recent(self.staat, naam, body, res.get('data') or {})
        if res.get('ok') and naam == 'sd.ticket.detail' and is_justdata(self.staat) and body.get('id'):
            def _herstel(tid=body.get('id')):   # v2.126.3: producten/bestellingen van dit ticket rechtzetten bij openen
                try:
                    from . import h_autotask as _A, h_voorraad as _V
                    if any(str(o.get('ticketId')) == str(tid) for o in _V._stand()['orders']):
                        _V.herstel_ticket(_A._at(), int(tid))
                except Exception as e:  # noqa: BLE001
                    log.info('Herstel bij openen ticket %s: %s', tid, e)
            threading.Thread(target=_herstel, daemon=True, name='ticket-herstel').start()
        if res.get('ok') and naam not in LEES and naam.startswith(('vr.', 'oa.', 'lic.')) and is_justdata(self.staat):
            try:   # v2.121.5: ticketstatus volgt bestellingen, offertes en licentieaanvragen (op de achtergrond)
                from .h_wachten import plan
                plan()
            except Exception as e:  # noqa: BLE001
                log.info('Automatische wachtstatus plannen: %s', e)
        if res.get('ok') and naam not in LEES and tid and is_justdata(self.staat) and not geen_tijd and not vraag:
            try:
                from .h_autotask import registreer
                registreer(self.staat, tid, naam, c.log)
            except Exception:  # noqa: BLE001 - werkregistratie mag een actie nooit hinderen
                pass
            if naam in ('user.create', 'offboard'):   # afvinklijst nieuwe medewerker / uit dienst (Autotask + IT Glue)
                try:
                    from .h_afvinklijst import na_actie
                    na_actie(self.staat, tid, naam, body, res.get('data') or {}, c)
                except Exception as e:  # noqa: BLE001
                    log.info('Afvinklijst: %s', e)
            elif naam in ('user.mfareset', 'user.password', 'spm.onboard', 'spm.zoals', 'spm.grant'):   # M16: latere stappen vinken de afvinklijst af
                try:
                    from .h_afvinklijst import na_vervolg
                    na_vervolg(self.staat, tid, naam, body, res.get('data') or {}, c)
                except Exception as e:  # noqa: BLE001
                    log.info('Afvinklijst (vervolg): %s', e)
        if res.get('ok') and tid and naam in GEBRUIKER_WIJZIGT:
            from .common import gebruiker_gewijzigd
            gebruiker_gewijzigd(tid, body.get('id'), *(body.get('ids') or []), (res.get('data') or {}).get('id'))
        t = self.staat.tenants.get(tid) if naam in ONGELDIG else None
        if t is not None and hasattr(t, 'weg'):
            t.weg(*ONGELDIG[naam])
        for regel in c.log:
            log.info('[%s] %s', naam, regel)
        if naam in NAAR_VOREN and self.naar_voren:
            try:
                self.naar_voren()
            except Exception:
                pass
        return res


class Handler(BaseHTTPRequestHandler):
    app: App
    server_version = 'M365Beheer'
    sys_version = ''

    def log_message(self, fmt, *args):  # geen verzoeken in de log
        pass

    def _host_ok(self) -> bool:
        h = self.headers.get('Host', '')
        return h in (f'127.0.0.1:{self.app.port}', f'localhost:{self.app.port}')

    def _stuur(self, status: int, type_: str, data: bytes, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header('Content-Type', type_)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _weiger(self) -> None:
        self._stuur(403, 'text/plain; charset=utf-8', 'Niet toegestaan'.encode())

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._weiger()
        u = urlparse(self.path)
        pad = u.path
        cookie_zetten = False
        if self.app.tv and pad in ('/', '/aanmelden') and self._aanmelden(pad, parse_qs(u.query)):
            return None
        if pad in ('/', '/index.html'):
            via_url = parse_qs(u.query).get('t', [''])[0] == self.app.token
            via_cookie = f'm365t={self.app.token}' in [c.strip() for c in self.headers.get('Cookie', '').split(';')]
            if not (via_url or via_cookie):
                return self._weiger()
            cookie_zetten = via_url
            self.app.laatste_ping = time.time()
            self.app.bye_op = None
            pad = '/index.html'
        bestand = (self.app.web_dir / pad.lstrip('/')).resolve()
        if not str(bestand).startswith(str(self.app.web_dir.resolve())) or not bestand.is_file():
            return self._stuur(404, 'text/plain; charset=utf-8', b'Niet gevonden')
        type_ = mimetypes.guess_type(bestand.name)[0] or 'application/octet-stream'
        if type_.startswith('text/') or type_ in ('application/javascript', 'image/svg+xml'):
            type_ += '; charset=utf-8'
        extra = {'Content-Security-Policy': "default-src 'self'; img-src 'self' data: https://aadcdn.msftauthimages.net https://aadcdn.msauthimages.net https://secure.aadcdn.microsoftonline-p.com; style-src 'self' 'unsafe-inline'; "
                                            "font-src 'self' data:; connect-src 'self'; frame-src 'self' blob:; object-src 'self' blob:; frame-ancestors 'none'"} if pad == '/index.html' else None
        if cookie_zetten:  # zodat verversen (F5) blijft werken; alleen geldig voor deze lokale sessie
            extra['Set-Cookie'] = f'm365t={self.app.token}; HttpOnly; SameSite=Strict; Path=/'
        self._stuur(200, type_, bestand.read_bytes(), extra)

    def _door(self, adres: str) -> bool:
        self._stuur(303, 'text/plain; charset=utf-8', b'', {'Location': adres})
        return True

    def _aanmelden(self, pad: str, q: dict) -> bool:
        """Scherm (tv): aanmelden bij Microsoft in hetzelfde venster. /aanmelden stuurt door naar Microsoft; die komt terug op
        http://localhost:<poort>/ (form_post; dezelfde openbare-client-aanmelding met PKCE als het gewone inloggen)."""
        from .h_sessie import tv_klaar
        start = f'http://127.0.0.1:{self.app.port}/?t={self.app.token}'
        een = {k: v[0] for k, v in q.items()}
        if pad == '/aanmelden':
            if f'm365t={self.app.token}' not in [c.strip() for c in self.headers.get('Cookie', '').split(';')]:
                return False
            try:
                self.app.tv_flow = self.app.staat.auth.login_begin(self.app.port, str((lokaal.lees('scherm.json', {}) or {}).get('account') or ''), een.get('ander') == '1')
                return self._door(self.app.tv_flow['auth_uri'])
            except Exception as e:  # noqa: BLE001 - bijv. nog geen netwerk na het opstarten
                log.info('Scherm aanmelden: %s', e)
                return self._door(start + '&fout=' + quote(str(e)[:200]))
        flow = self.app.tv_flow
        if not flow or not een.get('state') or not ('code' in een or 'error' in een):
            return False
        self.app.tv_flow = None
        try:
            self.app.direct_wissen()
            tv_klaar(self.app.staat, flow, een)
            return self._door(start)
        except Exception as e:  # noqa: BLE001
            log.info('Scherm aanmelden: %s', e)
            return self._door(start + '&fout=' + quote(str(e)[:200]))

    def do_POST(self) -> None:  # noqa: N802
        pad = urlparse(self.path).path
        if self.app.tv and pad == '/' and self._host_ok():   # Microsoft stuurt de aanmelding van het scherm terug (form_post)
            lengte = min(int(self.headers.get('Content-Length') or 0), 100_000)
            if self._aanmelden(pad, parse_qs(self.rfile.read(lengte).decode('utf-8', 'replace'))):
                return None
            return self._weiger()
        if pad == '/api/_instantie':   # de app werd nog een keer gestart (bijv. Shift+klik op de taakbalk): venster in deze sessie
            sleutel = self.headers.get('X-Instantie') or ''
            if not self._host_ok() or not secrets.compare_digest(sleutel, self.app.instantie_sleutel) or not self.app.nieuw_venster:
                return self._weiger()
            lengte = int(self.headers.get('Content-Length') or 0)
            try:
                actie = str((json.loads(self.rfile.read(lengte) or b'{}') if lengte else {}).get('actie') or '')
            except (ValueError, AttributeError):
                actie = ''
            try:
                from . import taakbalk
                if actie == 'ticket' and taakbalk.voeg_toe('ticket'):   # taakbalk > Nieuw ticket: lopende app naar voren, de interface opent het venster
                    if self.app.naar_voren:
                        self.app.naar_voren()
                else:
                    self.app.nieuw_venster('')
            except Exception as e:  # noqa: BLE001
                log.info('Nieuw venster / actie (tweede start): %s', e)
            return self._json({'ok': True})
        if pad in ('/api/_zelftest', '/api/_zelftest_stand'):   # verborgen zelftest (h_zelftest): alleen met de lokale instantiesleutel
            sleutel = self.headers.get('X-Instantie') or ''
            if not self._host_ok() or not secrets.compare_digest(sleutel, self.app.instantie_sleutel):
                return self._weiger()
            from . import h_zelftest
            if pad == '/api/_zelftest_stand':
                return self._json({'ok': True, 'data': h_zelftest.stand()})
            h_zelftest.start(self.app.staat, schrijf=self.headers.get('X-Schrijf') == '1', herstel=(self.headers.get('X-Herstel') or None) if self.headers.get('X-Herstel') in ('plan', 'ja') else None,
                              keuze=[x.strip() for x in (self.headers.get('X-L2-Keuze') or '').split(',') if x.strip()][:10],
                              l2=[x.strip() for x in (self.headers.get('X-L2-Groep') or '').split(',') if x.strip()][:10])
            return self._json({'ok': True, 'started': True})
        if not self._host_ok() or self.headers.get('X-Token') != self.app.token:
            return self._weiger()
        if not pad.startswith('/api/'):
            return self._weiger()
        naam = pad[5:]
        self.app.laatste_ping = time.time()
        if naam == 'ping':
            self.app.bye_op = None
            return self._json({'ok': True})
        if naam == 'activiteit':   # muis of toetsenbord in een venster van de app (voor de timers: geen activiteit = pauze)
            from . import h_ticketlog
            h_ticketlog.ACTIVITEIT['t'] = time.time()
            return self._json({'ok': True})
        if naam == 'afsluitvraag':   # hoofdvenster vraagt elke seconde of de gebruiker de app wil sluiten (en er timers lopen)
            from . import h_ticketlog
            a = h_ticketlog.AFSLUITEN
            a['poll'] = time.time()
            vraag, a['vraag'] = a['vraag'], 0.0
            return self._json({'ok': True, 'vraag': bool(vraag), 'gepauzeerd': a['gepauzeerd'] if vraag else []})
        if naam == 'afsluitenok':   # alles geboekt of weggegooid: nu echt sluiten
            from . import h_ticketlog
            h_ticketlog.AFSLUITEN['ok'] = True
            self._json({'ok': True})
            sluit = getattr(self.app, 'sluit_venster', None)
            if sluit:
                threading.Timer(0.3, sluit).start()
            return
        if naam == 'bye':
            self.app.bye_op = time.time()
            return self._json({'ok': True})
        if naam == 'venster':   # middenklik / Ctrl+klik: klantkaart, ticket e.d. in een tweede venster van dezelfde app
            lengte = int(self.headers.get('Content-Length') or 0)
            try:
                body = json.loads(self.rfile.read(lengte) or b'{}') if lengte else {}
            except ValueError:
                body = {}
            doel = str((body or {}).get('open') or '')
            if not re.fullmatch(r'[a-z0-9]+(:[A-Za-z0-9_.-]+){0,4}', doel):
                doel = ''
            if self.app.nieuw_venster:
                try:
                    self.app.nieuw_venster(f'open={doel}' if doel else '')
                    return self._json({'ok': True, 'opened': True})
                except Exception as e:  # noqa: BLE001
                    log.info('Nieuw venster: %s', e)
            return self._json({'ok': True, 'opened': False})
        if naam == 'quit':
            self._json({'ok': True})
            self.app.afsluiten()
            return
        self.app.bye_op = None
        lengte = int(self.headers.get('Content-Length') or 0)
        try:
            body = json.loads(self.rfile.read(lengte) or b'{}') if lengte else {}
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if self.headers.get('X-Achter') == '1':   # live verversen van een scherm: achtergrondverbindingen en -pool, nooit ten koste van een klik
            with achtergrond():
                return self._json(self.app.uitvoeren(naam, body, self.headers.get('X-Tenant', '')))
        self._json(self.app.uitvoeren(naam, body, self.headers.get('X-Tenant', '')))

    def _json(self, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False, default=_json_extra, separators=(',', ':')).encode('utf-8')
        self._stuur(200, 'application/json; charset=utf-8', data)


def _json_extra(o):
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    return str(o)


def bewaak_browser(app: App) -> None:
    """Alleen in browsermodus: stoppen als het tabblad dicht is of lang niets doet."""
    while not app.stop.wait(1):
        if app.bye_op and time.time() - app.bye_op > 8:
            break
        if time.time() - app.laatste_ping > 20 * 60:
            break
    app.afsluiten()


def omgeving_pad() -> Path:
    return Path(os.path.expanduser('~'))
