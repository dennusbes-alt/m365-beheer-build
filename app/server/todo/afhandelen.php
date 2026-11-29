<?php
// Knop 'Afgehandeld' uit de to-do-mail: werkt zonder inloggen. De link is ondertekend (id, verloopdatum, titel, ontvanger) en
// 30 dagen geldig. Openen (GET) toont alleen een bevestiging; pas de knop (POST) handelt af, zodat linkscanners niets afsluiten.
declare(strict_types=1);
require __DIR__ . '/common.php';
todo_geen_cache();
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
header('Content-Type: text/html; charset=utf-8');

$p = $_SERVER['REQUEST_METHOD'] === 'POST' ? $_POST : $_GET;
$i = (int)($p['i'] ?? 0);
$e = (int)($p['e'] ?? 0);
$t = mb_substr((string)($p['t'] ?? ''), 0, 120);
$v = mb_substr((string)($p['v'] ?? ''), 0, 120);
$s = (string)($p['s'] ?? '');
$h = fn($x) => htmlspecialchars((string)$x, ENT_QUOTES, 'UTF-8');

function pagina(string $titel, string $inhoud, string $kleur = '#1b7ea9'): void {
    echo '<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
       . '<meta name="robots" content="noindex"><title>' . htmlspecialchars($titel) . ' - Justdata</title><style>'
       . 'body{margin:0;background:#eef2f5;font-family:Lato,"Segoe UI",Arial,sans-serif;color:#323841}'
       . '.k{max-width:520px;margin:24px auto;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.06)}'
       . '.b{background:#1b7ea9;color:#fff;padding:18px 24px;font-size:20px;font-weight:bold;letter-spacing:.3px}'
       . '.i{padding:24px}h1{margin:0 0 10px;font-size:20px;color:' . $kleur . '}p{line-height:1.5;font-size:15px}'
       . 'textarea{width:100%;box-sizing:border-box;min-height:80px;border:1px solid #cfd8e0;border-radius:6px;padding:10px;font:inherit;font-size:15px}'
       . 'button{margin-top:14px;width:100%;background:#1b7ea9;color:#fff;border:0;border-radius:8px;padding:14px;font-size:17px;font-weight:bold;cursor:pointer}'
       . '.v{padding:14px 24px;background:#f7f9fb;color:#8a96a3;font-size:12px}</style></head><body><div class="k"><div class="b">Justdata</div>'
       . '<div class="i"><h1>' . htmlspecialchars($titel) . '</h1>' . $inhoud . '</div><div class="v">Justdata beheer · to-do\'s</div></div></body></html>';
    exit;
}

$geldig = $i > 0 && $e >= time() && todo_geheim() !== '' && hash_equals(todo_teken("$i|$e|$t|$v"), $s);
if (!$geldig) {
    http_response_code(403);
    pagina('Link ongeldig of verlopen', '<p>Deze link werkt niet (meer). Sluit de to-do af in Justdata beheer &gt; Servicedesk &gt; To-do\'s, of in Autotask.</p>', '#b42318');
}

$al = todo_stand(fn($d) => [$d, isset($d['klaar'][(string)$i]) || isset($d['gesloten'][(string)$i])]);
if ($al) {
    pagina('Al afgehandeld', '<p><b>' . $h($t) . '</b> is al afgehandeld. Je hoeft niets meer te doen.</p>', '#067647');
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $notitie = trim(mb_substr((string)($_POST['n'] ?? ''), 0, TODO_MAX_NOTITIE));
    todo_stand(function ($d) use ($i, $notitie) { $d['klaar'][(string)$i] = ['at' => time(), 'notitie' => $notitie]; return [$d, null]; });
    pagina('Afgehandeld', '<p><b>' . $h($t) . '</b> is afgehandeld. De to-do wordt binnen enkele minuten ook in Autotask afgesloten'
        . ($notitie !== '' ? ', met je notitie erbij' : '') . '.</p><p>Bedankt!</p>', '#067647');
}

$velden = '';
foreach (['i' => $i, 'e' => $e, 't' => $t, 'v' => $v, 's' => $s] as $k => $w) { $velden .= '<input type="hidden" name="' . $k . '" value="' . $h($w) . '">'; }
pagina('To-do afhandelen', '<p><b>' . $h($t) . '</b>' . ($v !== '' ? '<br>voor ' . $h($v) : '') . '</p>'
    . '<form method="post" action="afhandelen.php">' . $velden
    . '<label for="n">Notitie (optioneel), bijv. wat er besproken is</label><textarea id="n" name="n" maxlength="500"></textarea>'
    . '<button type="submit">Afgehandeld</button></form>');
