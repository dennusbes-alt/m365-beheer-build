<?php
// Knoppen 'Declaratie afgehandeld' en 'Afwijzen' uit de declaratiemail (administratie): werkt zonder inloggen. De link is
// ondertekend (id, verloopdatum, tekst, medewerker) en 60 dagen geldig. Openen (GET) toont alleen de declaratie; pas de knop
// (POST) handelt af, zodat linkscanners in e-mail niets doen. Afwijzen vraagt een reden (die krijgt de medewerker per e-mail).
// De server bewaart alleen de uitkomst; de app haalt die op (api.php: dklaar / dbevestigd) en zet hem in de declaratie.
declare(strict_types=1);
require __DIR__ . '/common.php';
todo_geen_cache();
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
header('Content-Type: text/html; charset=utf-8');

$p = $_SERVER['REQUEST_METHOD'] === 'POST' ? $_POST : $_GET;
$i = preg_match('/^[0-9a-f]{8,32}$/', (string)($p['i'] ?? '')) ? (string)$p['i'] : '';
$e = (int)($p['e'] ?? 0);
$t = mb_substr((string)($p['t'] ?? ''), 0, 120);
$v = mb_substr((string)($p['v'] ?? ''), 0, 120);
$s = (string)($p['s'] ?? '');
$a = ($p['a'] ?? '') === 'afwijzen' ? 'afwijzen' : 'klaar';
$h = fn($x) => htmlspecialchars((string)$x, ENT_QUOTES, 'UTF-8');

function pagina(string $titel, string $inhoud, string $kleur = '#1b7ea9'): void {
    echo '<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
       . '<meta name="robots" content="noindex"><title>' . htmlspecialchars($titel) . ' - Justdata</title><style>'
       . 'body{margin:0;background:#eef2f5;font-family:Lato,"Segoe UI",Arial,sans-serif;color:#323841}'
       . '.k{max-width:540px;margin:24px auto;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.06)}'
       . '.b{background:#1b7ea9;color:#fff;padding:18px 24px;font-size:20px;font-weight:bold;letter-spacing:.3px}'
       . '.i{padding:24px}h1{margin:0 0 10px;font-size:20px;color:' . $kleur . '}p{line-height:1.5;font-size:15px}'
       . '.d{background:#f2f6f9;border-left:3px solid #1b7ea9;padding:10px 14px;margin:10px 0 16px;white-space:pre-wrap}'
       . 'label{font-size:14px;color:#5b6672}textarea{width:100%;box-sizing:border-box;min-height:80px;border:1px solid #cfd8e0;border-radius:6px;padding:10px;font:inherit;font-size:15px}'
       . 'button{margin-top:12px;width:100%;background:#1b7ea9;color:#fff;border:0;border-radius:8px;padding:14px;font-size:17px;font-weight:bold;cursor:pointer}'
       . 'button.r{background:#fff;color:#b42318;border:2px solid #b42318}.sep{margin:22px 0 6px;border-top:1px solid #e3e9ee}'
       . '.v{padding:14px 24px;background:#f7f9fb;color:#8a96a3;font-size:12px}</style></head><body><div class="k"><div class="b">Justdata</div>'
       . '<div class="i"><h1>' . htmlspecialchars($titel) . '</h1>' . $inhoud . '</div><div class="v">Justdata beheer · declaraties</div></div></body></html>';
    exit;
}

$geldig = $i !== '' && $e >= time() && todo_geheim() !== '' && hash_equals(todo_teken("d|$i|$e|$t|$v"), $s);
if (!$geldig) {
    http_response_code(403);
    pagina('Link ongeldig of verlopen', '<p>Deze link werkt niet (meer). Handel de declaratie af in Justdata beheer &gt; Declaraties.</p>', '#b42318');
}

$stand = todo_stand(function ($d) use ($i) { $d += ['dkl' => [], 'dgesl' => []]; return [$d, $d['dkl'][$i] ?? (isset($d['dgesl'][$i]) ? ['status' => 'gesloten'] : null)]; });
if ($stand) {
    $wat = ($stand['status'] ?? '') === 'afgewezen' ? 'afgewezen' : 'afgehandeld';
    pagina('Al ' . $wat, '<p>De declaratie <b>' . $h($t) . '</b> is al ' . $wat . '. Je hoeft niets meer te doen.</p>', '#067647');
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $tekst = trim(mb_substr((string)($_POST['n'] ?? ''), 0, 1000));
    if ($a === 'afwijzen' && mb_strlen($tekst) < 3) {
        pagina('Reden ontbreekt', '<p>Geef een reden op voor het afwijzen; de medewerker krijgt die per e-mail.</p><p><a href="javascript:history.back()">Terug</a></p>', '#b42318');
    }
    todo_stand(function ($d) use ($i, $a, $tekst) {
        $d += ['dkl' => [], 'dgesl' => []];
        $d['dkl'][$i] = ['status' => $a === 'afwijzen' ? 'afgewezen' : 'afgehandeld', 'at' => time(), 'tekst' => $tekst];
        return [$d, null];
    });
    if ($a === 'afwijzen') {
        pagina('Afgewezen', '<p>De declaratie <b>' . $h($t) . '</b> is afgewezen. ' . $h($v) . ' krijgt binnen enkele minuten een e-mail met je reden.</p>', '#b42318');
    }
    pagina('Afgehandeld', '<p>De declaratie <b>' . $h($t) . '</b> is afgehandeld. Dit staat binnen enkele minuten ook in Justdata beheer.</p><p>Bedankt!</p>', '#067647');
}

$velden = '';
foreach (['i' => $i, 'e' => $e, 't' => $t, 'v' => $v, 's' => $s] as $k => $w) { $velden .= '<input type="hidden" name="' . $k . '" value="' . $h($w) . '">'; }
$kop = '<p>Van <b>' . $h($v) . '</b></p><div class="d">' . $h($t) . '</div>';
$klaar = '<form method="post" action="declaratie.php">' . $velden . '<input type="hidden" name="a" value="klaar">'
    . '<label for="n1">Notitie (optioneel)</label><textarea id="n1" name="n" maxlength="1000"></textarea>'
    . '<button type="submit">Declaratie afgehandeld</button></form>';
$af = '<form method="post" action="declaratie.php">' . $velden . '<input type="hidden" name="a" value="afwijzen">'
    . '<label for="n2">Reden van afwijzen (verplicht, de medewerker krijgt deze tekst per e-mail)</label><textarea id="n2" name="n" maxlength="1000" required minlength="3"></textarea>'
    . '<button type="submit" class="r">Afwijzen</button></form>';
if ($a === 'afwijzen') {
    pagina('Declaratie afwijzen', $kop . $af . '<div class="sep"></div>' . $klaar);
}
pagina('Declaratie afhandelen', $kop . $klaar . '<div class="sep"></div>' . $af);
