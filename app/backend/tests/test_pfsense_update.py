"""Het updatescript voor pfSense (pfsense_update.php) tegen een nagebootste pfSense. Draait bij elke Linux-bouw (daar staat PHP); alle
pfSense-opdrachten zijn vervangen door nep-functies, er wordt niets bijgewerkt."""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

APP = pathlib.Path(__file__).resolve().parents[2]
src = (APP / 'backend' / 'm365beheer' / 'pfsense_update.php').read_text(encoding='utf-8')

NEP = r'''
error_reporting(E_ALL & ~E_WARNING);
define('W', __DIR__ . '/wereld.json');
function w() { return json_decode(file_get_contents(W), true); }
function ww($f) { $w = w(); $f($w); file_put_contents(W, json_encode($w)); }
function tijd() { return w()['klok']; }
function slaap($s) {
	ww(function (&$w) use ($s) { $w['klok'] += $s; });
	$w = w();   /* annuleren zoals de app het doet: met de opdracht 'weg' terwijl het script wacht */
	if (isset($w['weg_op']) && $w['klok'] >= $w['weg_op']) { ww(function (&$w) { unset($w['weg_op']); }); exec(PHP_BINARY . ' ' . escapeshellarg(__FILE__) . ' weg'); }
	$w = w();
	if (!empty($w['reboot'])) { ww(function (&$w) { $w['reboot'] = false; $w['herstarts']++; if (!empty($w['straks'])) { $w['versie'] = $w['straks']; $w['api'] = false; $w['straks'] = ''; } $w['opnieuw'] = true; }); exit; }
}
function g_get($k) { return ['product_name' => 'pfSense', 'pkg_repos_path' => '/r'][$k]; }
function config_get_path($p, $d = null) { return w()['cfg'][$p] ?? $d; }
function config_set_path($p, $v) { ww(function (&$w) use ($p, $v) { $w['cfg'][$p] = $v; }); }
function config_del_path($p) { ww(function (&$w) use ($p) { unset($w['cfg'][$p]); }); }
function write_config($t) { ww(function (&$w) use ($t) { $w['log'][] = "config: $t"; }); }
function pkg_list_repos() { return w()['repos']; }
function pkg_get_repo_name($p) { foreach (w()['repos'] as $r) { if (in_array($p, [$r['path'], $r['name']], true)) { return $r['name']; } } return w()['repos'][0]['name']; }
function update_repos() { return ['error' => 0]; }
if (getenv('OUD')) { function pkg_switch_repo($a, $b) { ww(function (&$w) use ($b) { $w['log'][] = "wissel $b"; }); } } else { function pkg_switch_repo() { ww(function (&$w) { $w['log'][] = 'wissel ' . $w['cfg']['system/pkg_repo_conf_path']; }); } }
function draai($c, &$rc = null) {
	$rc = 0;
	$w = w();
	if (strpos($c, PHPBIN) === 0) { $o = []; exec(PHP_BINARY . substr($c, strlen(PHPBIN)), $o, $rc); return implode("\n", $o); }
	ww(function (&$w) use ($c) { $w['log'][] = substr($c, 0, 90); });
	$aanbod = $w['aanbod'][pkg_get_repo_name($w['cfg']['system/pkg_repo_conf_path'] ?? '')] ?? '';
	if (substr($c, -11) === '-upgrade -c') { if ($aanbod && $aanbod !== $w['versie']) { $rc = 2; return ">>> Updating repositories metadata...\n$aanbod version of pfSense is available"; } return 'Your system is up to date'; }
	if (substr($c, -11) === '-upgrade -y') { if (!empty($w['mislukt'])) { $rc = 1; return "Downloading\nERROR: It was not possible to determine pfSense remote version\n"; }
		ww(function (&$w) use ($aanbod) { $w['straks'] = $w['terugval'] ?? false ? '' : "$aanbod-RELEASE"; $w['reboot'] = empty($w['uitstel']); }); return empty($w['uitstel']) ? 'Rebooting in 10 seconds' : '>>> Deferring automatic reboot...done'; }
	if ($c === '/etc/rc.reboot') { ww(function (&$w) { $w['reboot'] = true; }); return ''; }
	if (strpos($c, 'next_stage') !== false) { $rc = ($w['stappen'] ?? 0) > 0 ? 0 : 1; if ($rc === 0) { ww(function (&$w) { $w['stappen']--; }); } return ''; }
	if (strpos($c, 'pgrep') !== false) { $rc = 1; return ''; }
	if (strpos($c, 'fetch') !== false) { if (empty($w['geenfetch'])) { file_put_contents(PKG, 'pakket ' . preg_replace('/.*\/(\S+)\.pkg\D*$/', '$1', $c)); } return ''; }
	if (strpos($c, 'add -f') !== false) { if (($w['addfout'] ?? 0) > 0) { ww(function (&$w) { $w['addfout']--; }); } else { ww(function (&$w) { $w['api'] = true; $w['apibestand'] = file_get_contents(PKG); }); } return ''; }
	if (strpos($c, 'info -e') !== false) { $rc = $w['api'] ? 0 : 1; return ''; }
	if (strpos($c, 'query %v') !== false) { return '2.4_3'; }
	return '';
}
'''
t = src
t = re.sub(r"require_once\('[^']+'\);\n", '', t)
t = t.replace("error_reporting(0);\n", '/*NEP*/').replace("'/conf/jd", "__DIR__ . '/conf/jd").replace("'/tmp/jd", "__DIR__ . '/jd")
t = re.sub(r'function draai\(.*\n', '', t)
t = t.replace("copy('/conf/config.xml'", "touch(").replace("touch(, MAP . '/config-voor-update.xml')", "touch(MAP . '/config-voor-update.xml')")
t = t.replace("@file_get_contents('/etc/version')", "w()['versie']").replace("@file_get_contents('/etc/version.patch')", "'0'")
t = re.sub(r'\btime\(\)', 'tijd()', t)
t = re.sub(r'\bsleep\(', 'slaap(', t)
for c in ('MAP', 'PLAN', 'STAND', 'PKG'):
    t = re.sub(rf"const {c} = (.*);", rf"define('{c}', \1);", t)
t = t.replace('/*NEP*/', NEP)
assert "'/etc/version" not in t and '/usr/local/sbin' in t

LOOP = r'''<?php
$D = __DIR__;
$fouten = 0;
function sha($v) { return hash('sha256', "pakket $v"); }
function doe($naam, $wereld, $plan, $eis, $oud = false) {
	global $D, $fouten;
	@mkdir("$D/conf/jd", 0700, true);
	array_map('unlink', array_merge(glob("$D/conf/jd/*"), glob("$D/jd*.json*")));
	@unlink("$D/jd.lock");
	$w = $wereld + ['klok' => 1000, 'versie' => '2.7.2-RELEASE', 'api' => true, 'herstarts' => 0, 'straks' => '', 'reboot' => false, 'log' => [], 'cfg' => ['system/shellcmd' => ['iets anders']],
		'aanbod' => ['a' => '', 'b' => '2.8.1'], 'repos' => [['name' => 'a', 'path' => '/r/a.conf', 'descr' => 'Previous (2.7.2)'], ['name' => 'b', 'path' => '/r/b.conf', 'descr' => 'Latest Stable Version (2.8.1)']]];
	file_put_contents("$D/wereld.json", json_encode($w));
	$api = [];
	foreach (['2.8.1', '2.7.2'] as $v) { $api[$v] = ['url' => "https://x/$v.pkg", 'sha' => sha($v)]; }
	file_put_contents("$D/conf/jd/plan.json", json_encode($plan + ['id' => 'p1', 'versie' => '2.8.1', 'repo' => 'b', 'at' => 0, 'api' => $api]));
	$env = $oud ? 'OUD=1 ' : '';
	$uit = [];
	$start = $plan['begin'] ?? 'plan';
	if ($start === 'boot') {   /* zoals op de firewall: boot wordt gestart door de opstartregel die 'plan' heeft neergezet */
		$w['cfg']['system/shellcmd'][] = "/usr/sbin/daemon -f /usr/local/bin/php $D/conf/jd/jd.php boot";
		file_put_contents("$D/wereld.json", json_encode($w));
		file_put_contents("$D/conf/jd/stand.json", json_encode(['id' => 'p1', 'state' => 'gepland'])); }
	exec("{$env}timeout 60 " . PHP_BINARY . " $D/jd.php $start 2>&1", $uit, $rc);
	for ($i = 0; $i < 6; $i++) {
		$w = json_decode(file_get_contents("$D/wereld.json"), true);
		if (empty($w['opnieuw'])) { break; }
		unset($w['opnieuw']);
		file_put_contents("$D/wereld.json", json_encode($w));
		if (!array_filter($w['cfg']['system/shellcmd'] ?? [], fn($x) => strpos($x, 'jd.php boot'))) { break; }
		@unlink("$D/jd.lock");
		exec("{$env}timeout 60 " . PHP_BINARY . " $D/jd.php boot 2>&1", $uit, $rc);
	}
	$w = json_decode(file_get_contents("$D/wereld.json"), true);
	$s = json_decode(@file_get_contents("$D/conf/jd/stand.json"), true) ?: [];
	$schoon = ($w['cfg']['system/shellcmd'] ?? []) === ['iets anders'] && !file_exists("$D/conf/jd/plan.json");
	$ok = $eis($s, $w) && $schoon;
	$fouten += $ok ? 0 : 1;
	echo ($ok ? 'ok   ' : 'FOUT ') . "$naam: " . ($s['state'] ?? '-') . ' | ' . ($s['tekst'] ?? '') . ($ok ? '' : "\n" . json_encode([$s, $w, $schoon, $uit], JSON_PRETTY_PRINT)) . "\n";
}
$repo = fn($w) => $w['cfg']['system/pkg_repo_conf_path'] ?? '';
$goed = fn($s, $w) => $s['state'] === 'klaar' && $w['versie'] === '2.8.1-RELEASE' && $w['api'] && $w['apibestand'] === 'pakket 2.8.1' && $w['herstarts'] === 1;
doe('nieuwe uitgave, direct', [], [], fn($s, $w) => $goed($s, $w) && $repo($w) === 'b');
doe('nieuwe uitgave op een oudere pfSense', [], [], fn($s, $w) => $goed($s, $w) && $repo($w) === '/r/b.conf', true);
doe('gepland', [], ['at' => 5000], fn($s, $w) => $goed($s, $w) && $w['klok'] >= 5000);
doe('gepland, firewall herstart ervoor', [], ['at' => 5000, 'begin' => 'boot'], fn($s, $w) => $s['state'] === 'klaar');
doe('gepland moment gemist', ['klok' => 90000], ['at' => 5000, 'begin' => 'boot'], fn($s, $w) => $s['state'] === 'gemist' && $w['versie'] === '2.7.2-RELEASE');
doe('update binnen dezelfde uitgave', ['aanbod' => ['a' => '2.7.3']], ['versie' => '2.7.3', 'repo' => 'a', 'api' => ['2.7.3' => ['url' => 'https://x/2.7.3.pkg', 'sha' => '']]], fn($s, $w) => $s['state'] === 'fout' || $s['state'] === 'klaar');
doe('herstart uitgesteld in pfSense', ['uitstel' => true], [], $goed);
doe('pfSense doet nog stappen na de herstart', ['stappen' => 9], [], $goed);
doe('REST API lukt pas na een paar keer', ['addfout' => 4], [], $goed);
doe('niets aangeboden: terug naar de oude lijst', ['aanbod' => []], [], fn($s, $w) => $s['state'] === 'fout' && $repo($w) === 'a' && $w['herstarts'] === 0);
doe('andere versie dan gekozen', ['aanbod' => ['b' => '2.9.0']], [], fn($s, $w) => $s['state'] === 'fout' && strpos($s['tekst'], '2.9.0') && $repo($w) === 'a' && $w['herstarts'] === 0);
doe('pakket niet op te halen', ['geenfetch' => true], [], fn($s, $w) => $s['state'] === 'fout' && $repo($w) === 'a' && $w['herstarts'] === 0);
doe('pakket met verkeerde vingerafdruk', [], ['api' => ['2.8.1' => ['url' => 'https://x/2.8.1.pkg', 'sha' => str_repeat('0', 64)]]], fn($s, $w) => $s['state'] === 'fout' && $w['herstarts'] === 0);
doe('update mislukt', ['mislukt' => true], [], fn($s, $w) => $s['state'] === 'fout' && strpos($s['tekst'], 'ERROR') && $repo($w) === 'a' && $w['versie'] === '2.7.2-RELEASE');
doe('pfSense draait zelf terug', ['terugval' => true], [], fn($s, $w) => $s['state'] === 'fout' && strpos($s['tekst'], '2.7.2') && $w['api']);
doe('versie staat niet meer in de lijst', [], ['repo' => 'zz'], fn($s, $w) => $s['state'] === 'fout' && $w['herstarts'] === 0);
doe('geannuleerd tijdens het wachten', ['weg_op' => 3000], ['at' => 5000], fn($s, $w) => $s['state'] === 'weg' && $w['klok'] < 5000 && $w['herstarts'] === 0 && $w['versie'] === '2.7.2-RELEASE');
exec(PHP_BINARY . " $D/jd.php kijk 2>&1", $u);
$k = json_decode(@file_get_contents("$D/jd-kijk.json"), true);
echo ($k && $k['versie'] === '2.7.2-RELEASE' && count($k['repos']) === 2 ? 'ok   ' : 'FOUT ') . 'kijk ' . json_encode($k) . implode(' ', $u) . "\n";
echo $fouten ? "$fouten FOUT\n" : "alles goed\n";
'''
PHP = shutil.which('php')
if not PHP:
    print('Geen PHP op deze computer: het updatescript voor pfSense is hier niet getest.')
    sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    (pathlib.Path(d) / 'jd.php').write_text(t, encoding='utf-8', newline='\n')
    (pathlib.Path(d) / 'loop.php').write_text(LOOP, encoding='utf-8', newline='\n')
    lint = subprocess.run([PHP, '-l', str(APP / 'backend' / 'm365beheer' / 'pfsense_update.php')], capture_output=True, text=True)
    print(lint.stdout, lint.stderr)
    r = subprocess.run([PHP, str(pathlib.Path(d) / 'loop.php')], capture_output=True, text=True, encoding='utf-8', timeout=600)
print(r.stdout, r.stderr)
sys.exit(0 if lint.returncode == 0 and 'alles goed' in r.stdout and 'FOUT' not in r.stdout else 1)
