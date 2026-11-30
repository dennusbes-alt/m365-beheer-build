<?php
// Aanspreekpunt voor de app (Justdata beheer). Elke aanvraag (behalve init) is ondertekend met het gedeelde geheim (HMAC-SHA256
// over de body, header X-Handtekening) en bevat een tijdstempel (max. 5 minuten oud).
//   init      {geheim}   alleen als de server nog geen geheim heeft
//   klaar                 -> {klaar: {id: {at, notitie}}}  afhandelingen via de e-mailknop
//   bevestigd {ids}       de app heeft ze in Autotask afgesloten
//   gesloten  {ids}       in de app afgesloten: de e-maillink toont dan 'al afgehandeld'
declare(strict_types=1);
require __DIR__ . '/common.php';
todo_geen_cache();
header('Content-Type: application/json; charset=utf-8');

function antwoord(array $d, int $code = 200): void { http_response_code($code); echo json_encode($d); exit; }

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') { antwoord(['ok' => false], 405); }
$ruw = (string)file_get_contents('php://input', false, null, 0, 65536);
$b = json_decode($ruw, true);
if (!is_array($b) || abs(time() - (int)($b['ts'] ?? 0)) > 300) { antwoord(['ok' => false, 'fout' => 'tijd'], 400); }
$actie = (string)($b['actie'] ?? '');

if ($actie === 'init') {
    $g = (string)($b['geheim'] ?? '');
    if (todo_geheim() !== '') { antwoord(['ok' => false, 'fout' => 'al ingesteld'], 409); }
    if (!preg_match('/^[0-9a-f]{64}$/', $g)) { antwoord(['ok' => false], 400); }
    $f = todo_map() . '/geheim.txt';
    file_put_contents($f, $g, LOCK_EX);
    @chmod($f, 0640);
    antwoord(['ok' => true]);
}

$geheim = todo_geheim();
$sig = (string)($_SERVER['HTTP_X_HANDTEKENING'] ?? '');
if ($geheim === '' || !hash_equals(hash_hmac('sha256', $ruw, $geheim), $sig)) { antwoord(['ok' => false, 'fout' => 'handtekening'], 403); }
$ids = array_values(array_filter(array_map('intval', (array)($b['ids'] ?? [])), fn($i) => $i > 0));

if ($actie === 'klaar') {
    antwoord(['ok' => true, 'klaar' => todo_stand(fn($d) => [$d, (object)$d['klaar']])]);
}
// Declaraties (declaratie.php): id's zijn hex-teksten
$dids = array_values(array_filter(array_map('strval', (array)($b['dids'] ?? [])), fn($x) => (bool)preg_match('/^[0-9a-f]{8,32}$/', $x)));
if ($actie === 'dklaar') {
    antwoord(['ok' => true, 'dklaar' => todo_stand(function ($d) { $d += ['dkl' => [], 'dgesl' => []]; return [$d, (object)$d['dkl']]; })]);
}
if ($actie === 'dbevestigd' || $actie === 'dgesloten') {
    todo_stand(function ($d) use ($dids) {
        $d += ['dkl' => [], 'dgesl' => []];
        foreach ($dids as $x) { unset($d['dkl'][$x]); $d['dgesl'][$x] = time(); }
        $grens = time() - 120 * 86400;
        foreach ($d['dgesl'] as $x => $tijd) { if ($tijd < $grens) { unset($d['dgesl'][$x]); } }
        return [$d, null];
    });
    antwoord(['ok' => true]);
}
if ($actie === 'bevestigd' || $actie === 'gesloten') {
    todo_stand(function ($d) use ($ids) {
        foreach ($ids as $i) { unset($d['klaar'][(string)$i]); $d['gesloten'][(string)$i] = time(); }
        return [$d, null];
    });
    antwoord(['ok' => true]);
}
antwoord(['ok' => false, 'fout' => 'onbekende actie'], 400);
