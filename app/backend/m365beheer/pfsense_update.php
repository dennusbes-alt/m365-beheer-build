<?php
/* Justdata beheer: pfSense controleren en bijwerken. Wordt door de app op de firewall gezet (h_pfupdate.py) en ruimt zichzelf na afloop op.
 * kijk         welke versies zijn er (wijzigt niets)        -> /tmp/jd-kijk.json
 * plan         wachten tot het tijdstip en dan bijwerken     -> /conf/jd/stand.json
 * boot         na elke herstart: verder waar hij was, REST API terugzetten
 * weg          geplande update annuleren
 * haak/wissel  kleine configuratiewijzigingen, steeds in een eigen proces zodat de configuratie vers is gelezen */
error_reporting(0);
set_time_limit(0);
const MAP = '/conf/jd';
const PLAN = '/conf/jd/plan.json';
const STAND = '/conf/jd/stand.json';
const PKG = '/conf/jd/api.pkg';
const API = 'pfSense-pkg-RESTAPI';
const PHPBIN = '/usr/local/bin/php';
require_once('config.inc');
require_once('util.inc');
require_once('pkg-utils.inc');

function schrijf($f, $d) { file_put_contents("$f.tmp", json_encode($d, JSON_INVALID_UTF8_SUBSTITUTE)); rename("$f.tmp", $f); }
function lees($f) { return json_decode((string)@file_get_contents($f), true) ?: []; }
function versie() { return trim((string)@file_get_contents('/etc/version')); }
function basis($v) { return preg_match('/\d+\.\d+(\.\d+)?/', $v, $m) ? $m[0] : ''; }
function draai($c, &$rc = null) { $o = []; exec("$c 2>&1", $o, $rc); return implode("\n", $o); }
function zelf($arg) { return draai(PHPBIN . ' ' . escapeshellarg(__FILE__) . ' ' . $arg); }
function upgrade() { return '/usr/local/sbin/' . g_get('product_name') . '-upgrade'; }
function repo() { return pkg_get_repo_name(config_get_path('system/pkg_repo_conf_path')); }
function bezig() { draai('/bin/pgrep -f "[-]upgrade "', $rc); return $rc === 0; }
function stand($s, $t) { $p = lees(PLAN); schrijf(STAND, ['id' => $p['id'] ?? '', 'ts' => time(), 'state' => $s, 'tekst' => $t, 'nu' => versie()]); }
function staart($u) {
	$r = array_values(array_filter(array_map('trim', explode("\n", $u))));
	$f = array_values(array_filter($r, fn($x) => stripos($x, 'error') !== false));
	return substr(implode(' ', array_slice($f ?: $r, -3)), -400);
}
function verversen() {   /* lijst met versies ophalen; een bekende storing met certificaten op 2.7.x wordt hersteld zoals Netgate voorschrijft */
	$r = update_repos();
	if (is_array($r) && !empty($r['error'])) { draai('/usr/sbin/certctl rehash'); update_repos(); }
}
function controle(&$rc) {
	for ($i = 0; $i < 6; $i++) {
		$u = draai(upgrade() . ' -c', $rc);
		if ($rc === 0 || $rc === 2) { break; }
		sleep($rc === 75 ? 20 : 8);
	}
	return $u;
}
function nieuwe($u) { return preg_match('/(\S+) version of \S.* is available/', $u, $m) ? $m[1] : ''; }
function opruimen() { zelf('haak 0'); @unlink(PLAN); @unlink(PKG); }
function fout($t) { stand('fout', $t); opruimen(); exit; }

function kijk() {
	verversen();
	$rc = -1;
	$u = controle($rc);
	$repos = [];
	foreach (pkg_list_repos() as $r) { $repos[] = ['name' => trim($r['name']), 'descr' => trim($r['descr']), 'default' => !empty($r['default'])]; }
	$carp = 0;
	foreach ((array)config_get_path('virtualip/vip', []) as $v) { $carp += (($v['mode'] ?? '') === 'carp') ? 1 : 0; }
	$pk = [];
	foreach ((array)config_get_path('installedpackages/package', []) as $p) { if (!empty($p['name'])) { $pk[] = $p['name']; } }
	$wg = count((array)config_get_path('installedpackages/wireguard/tunnels/item', []));
	schrijf('/tmp/jd-kijk.json', ['ts' => time(), 'versie' => versie(), 'patch' => trim((string)@file_get_contents('/etc/version.patch')), 'repo' => repo(), 'repos' => $repos, 'rc' => $rc,
		'nieuw' => $rc === 2 ? nieuwe($u) : '', 'uit' => staart($u), 'vrij' => (int)(disk_free_space('/') / 1048576), 'api' => trim(draai('/usr/local/sbin/pkg-static query %v ' . API)),
		'ha' => (bool)config_get_path('hasync/pfsyncenabled') || (bool)config_get_path('hasync/synchronizetoip'), 'carp' => $carp, 'pakketten' => $pk, 'wg' => $wg, 'bezig' => bezig()]);
}

function haak($aan) {
	$c = config_get_path('system/shellcmd', []);
	$c = array_values(array_filter(is_array($c) ? $c : [$c], fn($x) => trim((string)$x) !== '' && strpos((string)$x, MAP . '/') === false));
	if ($aan) { $c[] = '/usr/sbin/daemon -f ' . PHPBIN . ' ' . MAP . '/jd.php boot'; }
	if ($c) { config_set_path('system/shellcmd', $c); } else { config_del_path('system/shellcmd'); }
	write_config($aan ? 'Justdata beheer: update klaargezet' : 'Justdata beheer: update afgerond');
}

function wissel($naam) {
	foreach (pkg_list_repos() as $r) {
		if (trim($r['name']) !== $naam) { continue; }
		$oud = (new ReflectionFunction('pkg_switch_repo'))->getNumberOfParameters() > 0;
		config_set_path('system/pkg_repo_conf_path', $oud ? $r['path'] : $r['name']);
		write_config('Justdata beheer: versie ' . trim($r['descr']));
		if ($oud) { pkg_switch_repo(g_get('pkg_repos_path'), $r['name']); } else { pkg_switch_repo(); }
		echo 'ok';
		return;
	}
	echo 'nee';
}

/* REST API-pakket voor deze versie: eerst het vooraf opgehaalde bestand, anders opnieuw ophalen. Altijd met controle van de vingerafdruk. */
function apibestand($b, $p) {
	$x = $p['api'][$b] ?? null;
	if (!$x) { return false; }
	$goed = fn() => is_file(PKG) && ($x['sha'] ? hash_file('sha256', PKG) === $x['sha'] : filesize(PKG) > 10000);
	if ($goed()) { return true; }
	draai('/usr/bin/fetch -q -T 60 -o ' . PKG . ' ' . escapeshellarg($x['url']));
	return $goed();
}

function bijwerken($p) {
	$van = versie();
	$repo = repo();
	stand('bezig', 'Controleren of de nieuwe versie klaarstaat');
	copy('/conf/config.xml', MAP . '/config-voor-update.xml');
	verversen();
	$terug = function ($t) use ($p, $repo) { if ($p['repo'] !== $repo) { zelf('wissel ' . escapeshellarg($repo)); } fout($t); };
	if ($p['repo'] !== $repo && trim(zelf('wissel ' . escapeshellarg($p['repo']))) !== 'ok') { fout('De gekozen versie staat niet meer in de lijst van pfSense. Er is niets gewijzigd.'); }
	$rc = -1;
	$u = controle($rc);
	if ($rc !== 2) { $terug('pfSense biedt deze update nu niet aan. Er is niets gewijzigd. ' . staart($u)); }
	$n = basis(nieuwe($u));
	if ($n !== $p['versie']) { $terug("pfSense biedt nu versie $n aan in plaats van {$p['versie']}. Er is niets gewijzigd."); }
	if (!apibestand($n, $p)) { $terug('Het beheerpakket (REST API) voor de nieuwe versie is niet op te halen. Er is niets gewijzigd.'); }
	if (lees(PLAN)['id'] !== $p['id']) { $terug('De update is geannuleerd.'); }
	draai('/usr/local/bin/pfsense-restapi backup');
	stand('bezig', "Versie $n installeren");
	$u = draai(upgrade() . ' -y', $rc);
	if ($rc !== 0) { $terug('De update is niet gelukt. ' . staart($u)); }
	stand('herstart', 'De firewall start opnieuw op');
	sleep(240);   /* normaal is de firewall hier al opnieuw gestart */
	if (stripos($u, 'Deferring automatic reboot') !== false || basis(versie()) !== $n) { draai('/etc/rc.reboot'); sleep(600); }
	afronden($p);
}

function afronden($p) {
	stand('herstart', 'Wachten tot de update helemaal klaar is');
	sleep(60);
	for ($i = 0, $stil = 0; $i < 240 && $stil < 3; $i++) {   /* tot een uur: pfSense kan zelf nog een of twee keer herstarten */
		draai("/usr/local/sbin/pkg-static query -a '%n %At %Av' | grep -q next_stage", $n);
		$stil = (bezig() || $n === 0) ? 0 : $stil + 1;
		sleep(15);
	}
	$b = basis(versie());
	stand('herstart', 'Beheerpakket terugzetten');
	for ($i = 0, $ok = false; $i < 30 && !$ok; $i++) {
		if (apibestand($b, $p)) {
			draai('/usr/local/sbin/pkg-static -C /dev/null add -f ' . PKG);
			draai('/usr/local/sbin/pkg-static info -e ' . API, $rc);
			$ok = $rc === 0;
		} elseif (empty($p['api'][$b])) { break; }
		if (!$ok) { sleep(30); }
	}
	if ($b !== $p['versie']) { fout('De firewall draait nog op versie ' . versie() . '. De update is door pfSense teruggedraaid of niet afgemaakt.'); }
	if (!$ok) { fout('pfSense is bijgewerkt naar ' . versie() . ', maar het beheerpakket (REST API) is niet teruggezet.'); }
	stand('klaar', 'Bijgewerkt naar ' . versie());
	opruimen();
}

function wachten($p) {
	while (time() < $p['at']) {
		$nu = lees(PLAN);
		if (($nu['id'] ?? '') !== $p['id']) { exit; }
		sleep(5);
	}
	if ((lees(PLAN)['id'] ?? '') !== $p['id']) { exit; }
	bijwerken($p);
}

$doe = $argv[1] ?? '';
if ($doe === 'kijk') { kijk(); exit; }
if ($doe === 'haak') { haak($argv[2] === '1'); exit; }
if ($doe === 'wissel') { wissel($argv[2]); exit; }
if ($doe === 'weg') {
	if ((lees(STAND)['state'] ?? '') === 'gepland') { @unlink(PLAN); stand('weg', 'Geannuleerd'); zelf('haak 0'); }
	echo json_encode(lees(STAND));
	exit;
}
$slot = fopen('/tmp/jd.lock', 'c');
$p = lees(PLAN);
for ($i = 0; $i < 12 && !($vrij = flock($slot, LOCK_EX | LOCK_NB)); $i++) { sleep(1); }
if (empty($p['id'])) { if ($doe === 'boot') { zelf('haak 0'); } exit; }
if (!$vrij) { exit; }
if ($doe === 'plan') {
	stand($p['at'] > time() ? 'gepland' : 'bezig', $p['at'] > time() ? 'Wacht op het geplande moment' : 'Gestart');
	zelf('haak 1');
	wachten($p);
} elseif ($doe === 'boot') {
	if ((lees(STAND)['state'] ?? '') !== 'gepland') { afronden($p); exit; }
	if (time() > $p['at'] + 1800) { stand('gemist', 'De firewall stond uit op het geplande moment. Er is niets gewijzigd.'); opruimen(); exit; }
	sleep(60);
	wachten($p);
}
