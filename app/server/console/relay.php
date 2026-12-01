<?php
// Justdata console: doorgeefluik tussen de app en een computer (Datto-component "Justdata console"). De inhoud van berichten is
// versleuteld van app tot computer; deze pagina kan niets lezen, wijzigen of zelf opdrachten geven. Gegevens staan buiten de webroot
// (htdocs/console-data) en worden na afloop verwijderd.
//   create {s, ha, hd}  alleen ondertekend door de app (HMAC met het gedeelde geheim van de to-do-pagina's); ha/hd = SHA-256 van de tokens
//   send   {s, t, r, q, m}   bericht q van rol r ('a' = app, 'd' = computer)
//   recv   {s, t, r, n, w}   berichten van de ANDERE kant vanaf nummer n; wacht hooguit w seconden (max 8)
//   end    {s, t, r}         sessie en alle berichten weg
// Bestanden (v2.82), versleutelde stukken als binaire inhoud; gegevens in headers (X-Console: actie.s.token.rol.overdracht.stuk):
//   wis    alle stukken van deze overdracht weg
//   put    stuk bewaren (429 = eerst ophalen)      get   stuk van de ANDERE kant (204 = er nog niet); X-Weg: stukken die binnen zijn
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store, private');
header('X-Content-Type-Options: nosniff');
header('X-Robots-Tag: noindex, nofollow');

const MAX_BODY = 262144;      // tekens per aanvraag
const MAX_BERICHTEN = 200;    // nog niet opgehaald, per richting
const MAX_SESSIES = 60;
const MAX_STUK = 1200000;     // bytes per stuk van een bestand
const MAX_STUKKEN = 28;       // nog niet opgehaald, per richting
const DUUR = 7500;            // seconden: daarna altijd weg

function uit(array $d, int $code = 200): void { http_response_code($code); echo json_encode($d); exit; }
function basis(): string {
    $m = dirname(__DIR__, 2) . '/console-data';   // htdocs/console-data: niet via het web bereikbaar
    if (!is_dir($m)) { @mkdir($m, 0770, true); }
    return $m;
}
function weg(string $map): void {
    foreach (glob($map . '/*') ?: [] as $f) { @unlink($f); }
    @rmdir($map);
}
function nummers(string $map, string $r): array {
    $uit = [];
    foreach (glob($map . '/' . $r . '-*.b') ?: [] as $f) { $uit[] = (int)substr(basename($f, '.b'), 2); }
    sort($uit);
    return $uit;
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') { uit(['ok' => false], 405); }
$kop = (string)($_SERVER['HTTP_X_CONSOLE'] ?? '');
if ($kop !== '') {
    if (!preg_match('/^(put|get|wis)\.([0-9a-f]{32})\.([0-9a-f]{64})\.([ad])\.([0-9a-f]{16})\.(\d{1,7})$/', $kop, $k)) { uit(['ok' => false], 400); }
    [, $a, $s, $tok, $r, $x, $i] = $k;
    $map = basis() . '/' . $s;
    $meta = is_file($map . '/meta.json') ? json_decode((string)file_get_contents($map . '/meta.json'), true) : null;
    if (!is_array($meta) || !hash_equals((string)$meta[$r], hash('sha256', $tok))) { uit(['ok' => false, 'weg' => true], 404); }
    if (time() - (int)$meta['t'] > DUUR) { weg($map); uit(['ok' => false, 'weg' => true], 404); }
    $naam = fn(string $rol, int $n): string => sprintf('%s/%s-%s-%07d.s', $map, $rol, $x, $n);
    if ($a === 'wis') {   // overdracht klaar of gestopt: alle stukken weg
        foreach (glob($map . '/?-' . $x . '-*.s') ?: [] as $f) { @unlink($f); }
        uit(['ok' => true]);
    }
    if ($a === 'put') {
        $doel = $naam($r, (int)$i);
        if (is_file($doel)) { uit(['ok' => true]); }
        if (count(glob($map . '/' . $r . '-*.s') ?: []) >= MAX_STUKKEN || @disk_free_space($map) < 2000000000) { uit(['ok' => false, 'vol' => true], 429); }
        $m = (string)file_get_contents('php://input', false, null, 0, MAX_STUK + 1);
        if ($m === '' || strlen($m) > MAX_STUK) { uit(['ok' => false], 413); }
        $tmp = $map . '/tmp' . bin2hex(random_bytes(6));
        if (@file_put_contents($tmp, $m) !== strlen($m) || !@rename($tmp, $doel)) { @unlink($tmp); uit(['ok' => false], 500); }
        uit(['ok' => true]);
    }
    $ander = $r === 'a' ? 'd' : 'a';
    if (preg_match('/^\d{1,7}(,\d{1,7}){0,63}$/', (string)($_SERVER['HTTP_X_WEG'] ?? ''))) {
        foreach (explode(',', (string)$_SERVER['HTTP_X_WEG']) as $w) { @unlink($naam($ander, (int)$w)); }
    }
    $f = $naam($ander, (int)$i);
    $tot = microtime(true) + 6;
    $slaap = ($_SERVER['HTTP_X_SNEL'] ?? '') === '1' ? 8000 : 40000;   // extern bureaublad: snel reageren
    while (true) {
        clearstatcache();
        if (is_file($f)) { break; }
        if (!is_dir($map)) { uit(['ok' => false, 'weg' => true], 404); }
        if (microtime(true) >= $tot || connection_aborted()) { http_response_code(204); exit; }
        usleep($slaap);
    }
    $m = (string)@file_get_contents($f);
    if ($m === '') { http_response_code(204); exit; }
    header('Content-Type: application/octet-stream');
    header('Content-Length: ' . strlen($m));
    echo $m;
    exit;
}
$ruw = (string)file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
if (strlen($ruw) > MAX_BODY) { uit(['ok' => false], 413); }
$b = json_decode($ruw, true);
if (!is_array($b)) { uit(['ok' => false], 400); }
$a = (string)($b['a'] ?? '');
$s = (string)($b['s'] ?? '');
if (!preg_match('/^[0-9a-f]{32}$/', $s)) { uit(['ok' => false], 400); }
$map = basis() . '/' . $s;

if ($a === 'create') {
    $gf = dirname(__DIR__, 2) . '/todo-data/geheim.txt';
    $geheim = is_file($gf) ? trim((string)file_get_contents($gf)) : '';
    $sig = (string)($_SERVER['HTTP_X_HANDTEKENING'] ?? '');
    if ($geheim === '' || abs(time() - (int)($b['ts'] ?? 0)) > 300 || !hash_equals(hash_hmac('sha256', $ruw, $geheim), $sig)) { uit(['ok' => false], 403); }
    $ha = (string)($b['ha'] ?? ''); $hd = (string)($b['hd'] ?? '');
    if (!preg_match('/^[0-9a-f]{64}$/', $ha) || !preg_match('/^[0-9a-f]{64}$/', $hd) || $ha === $hd) { uit(['ok' => false], 400); }
    $alle = glob(basis() . '/*', GLOB_ONLYDIR) ?: [];
    foreach ($alle as $m) { if (time() - (int)@filemtime($m . '/meta.json') > DUUR) { weg($m); } }
    $alle = glob(basis() . '/*', GLOB_ONLYDIR) ?: [];
    if (count($alle) >= MAX_SESSIES) { uit(['ok' => false, 'fout' => 'vol'], 429); }
    if (!@mkdir($map, 0770)) { uit(['ok' => false, 'fout' => 'bestaat'], 409); }   // een sessienummer is maar een keer te gebruiken
    file_put_contents($map . '/meta.json', json_encode(['a' => $ha, 'd' => $hd, 't' => time()]), LOCK_EX);
    uit(['ok' => true]);
}

$r = (string)($b['r'] ?? '');
$meta = ($r === 'a' || $r === 'd') && is_file($map . '/meta.json') ? json_decode((string)file_get_contents($map . '/meta.json'), true) : null;
if (!is_array($meta) || !hash_equals((string)$meta[$r], hash('sha256', (string)($b['t'] ?? '')))) { uit(['ok' => false, 'weg' => true], 404); }
if (time() - (int)$meta['t'] > DUUR) { weg($map); uit(['ok' => false, 'weg' => true], 404); }

if ($a === 'send') {
    $q = $b['q'] ?? null; $m = (string)($b['m'] ?? '');
    if (!is_int($q) || $q < 0 || $q > 10000000 || !preg_match('#^[A-Za-z0-9+/]+={0,2}$#', $m)) { uit(['ok' => false], 400); }
    if (count(nummers($map, $r)) >= MAX_BERICHTEN) { uit(['ok' => false, 'vol' => true], 429); }
    $doel = sprintf('%s/%s-%08d.b', $map, $r, $q);
    if (!is_file($doel)) {   // schrijven naast het doel en dan hernoemen: de andere kant leest nooit een half bericht; nooit overschrijven
        $tmp = $map . '/tmp' . bin2hex(random_bytes(6));
        if (@file_put_contents($tmp, $m) === false || !@rename($tmp, $doel)) { @unlink($tmp); uit(['ok' => false], 500); }
    }
    uit(['ok' => true]);
}
if ($a === 'recv') {
    $n = max(0, (int)($b['n'] ?? 0));
    $tot = microtime(true) + min(8, max(0, (int)($b['w'] ?? 0)));
    $ander = $r === 'a' ? 'd' : 'a';
    do {
        clearstatcache();
        if (!is_file($map . '/meta.json')) { uit(['ok' => false, 'weg' => true], 404); }
        $lijst = []; $lengte = 0;
        foreach (nummers($map, $ander) as $q) {
            $f = sprintf('%s/%s-%08d.b', $map, $ander, $q);
            if ($q < $n) { @unlink($f); continue; }      // al ontvangen
            $m = (string)@file_get_contents($f);
            if ($lijst && $lengte + strlen($m) > 400000) { break; }
            $lijst[] = ['q' => $q, 'm' => $m]; $lengte += strlen($m);
        }
        if ($lijst || connection_aborted()) { break; }
        usleep(60000);
    } while (microtime(true) < $tot);
    uit(['ok' => true, 'm' => $lijst]);
}
if ($a === 'end') { weg($map); uit(['ok' => true]); }
uit(['ok' => false], 400);
