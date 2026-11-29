<?php
// Gedeeld door afhandelen.php en api.php. Gegevens staan buiten de webroot (htdocs/todo-data, naast de map van de site).
// Er staan hier geen Autotask-sleutels: de server onthoudt alleen welke to-do's via de e-mailknop zijn afgehandeld.
declare(strict_types=1);

const TODO_MAX_NOTITIE = 500;
const TODO_GESLOTEN_DAGEN = 45;

function todo_map(): string {
    $m = dirname(__DIR__, 2) . '/todo-data';   // htdocs/todo-data: naast de webroot, niet via het web bereikbaar
    if (!is_dir($m)) { @mkdir($m, 0770, true); }
    return $m;
}

function todo_geheim(): string {
    $f = todo_map() . '/geheim.txt';
    return is_file($f) ? trim((string)file_get_contents($f)) : '';
}

function todo_teken(string $tekst): string {
    return hash_hmac('sha256', $tekst, todo_geheim());
}

// Lezen en schrijven van de stand onder een vergrendeling
function todo_stand(callable $fn) {
    $f = todo_map() . '/stand.json';
    $h = fopen($f, 'c+');
    if (!$h) { http_response_code(500); exit('Opslag niet beschikbaar'); }
    flock($h, LOCK_EX);
    $inhoud = stream_get_contents($h);
    $d = json_decode($inhoud ?: '{}', true) ?: [];
    $d += ['klaar' => [], 'gesloten' => []];
    $grens = time() - TODO_GESLOTEN_DAGEN * 86400;
    foreach ($d['gesloten'] as $i => $t) { if ($t < $grens) { unset($d['gesloten'][$i]); } }
    [$d, $uit] = $fn($d);
    ftruncate($h, 0); rewind($h);
    fwrite($h, json_encode($d));
    fflush($h); flock($h, LOCK_UN); fclose($h);
    @chmod($f, 0660);
    return $uit;
}

function todo_geen_cache(): void {
    header('Cache-Control: no-store, no-cache, must-revalidate, private');
    header('Pragma: no-cache');
    header('X-Robots-Tag: noindex, nofollow');
    header('Referrer-Policy: no-referrer');
    header('X-Content-Type-Options: nosniff');
}
