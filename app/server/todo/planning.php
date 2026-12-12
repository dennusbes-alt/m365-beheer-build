<?php
// Knop 'Planning bekijken en akkoord geven' uit de projectmail (Justdata beheer, v2.143): werkt zonder inloggen. De link is ondertekend
// (project, versie, verloopdatum) en 60 dagen geldig. Openen (GET) toont alleen de planning; pas de knop (POST) legt akkoord of een
// wijzigingsverzoek vast, zodat linkscanners in e-mail niets doen. De inhoud van de planning zet de app vooraf klaar (api.php: pzet).
// De server bewaart alleen de uitkomst; de app haalt die op (api.php: pklaar / pbevestigd).
declare(strict_types=1);
require __DIR__ . '/common.php';
todo_geen_cache();
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
header('Content-Type: text/html; charset=utf-8');

$p = $_SERVER['REQUEST_METHOD'] === 'POST' ? $_POST : $_GET;
$pid = (int)($p['p'] ?? 0);
$nr = (int)($p['n'] ?? 0);
$e = (int)($p['e'] ?? 0);
$s = (string)($p['s'] ?? '');
$h = fn($x) => htmlspecialchars((string)$x, ENT_QUOTES, 'UTF-8');
$maanden = ['januari', 'februari', 'maart', 'april', 'mei', 'juni', 'juli', 'augustus', 'september', 'oktober', 'november', 'december'];
$datum = function (string $d) use ($maanden): string {
    if (!preg_match('/^(\d{4})-(\d{2})-(\d{2})$/', $d, $m)) { return $d; }
    return (int)$m[3] . ' ' . $maanden[(int)$m[2] - 1] . ' ' . $m[1];
};

function pagina(string $titel, string $inhoud, string $kleur = '#1b7ea9'): void {
    echo '<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
       . '<meta name="robots" content="noindex"><title>' . htmlspecialchars($titel) . ' - Justdata</title><style>'
       . 'body{margin:0;background:#eef2f5;font-family:Lato,"Segoe UI",Arial,sans-serif;color:#323841}'
       . '.k{max-width:640px;margin:24px auto;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 2px 10px rgba(0,0,0,.06)}'
       . '.b{background:#1b7ea9;color:#fff;padding:18px 24px;font-size:20px;font-weight:bold;letter-spacing:.3px}'
       . '.i{padding:24px}h1{margin:0 0 10px;font-size:20px;color:' . $kleur . '}p{line-height:1.5;font-size:15px}'
       . 'table{width:100%;border-collapse:collapse;margin:8px 0 18px}td{padding:9px 6px;border-top:1px solid #e4eaf0;font-size:14px;vertical-align:top}'
       . 'td.d{white-space:nowrap;text-align:right;color:#003f6b;font-weight:bold}small{color:#6b7785;display:block;margin-top:2px}'
       . '.m{background:#f2f6f9;border-left:3px solid #1b7ea9;padding:10px 14px;margin:10px 0 16px;white-space:pre-wrap;font-size:14px}'
       . 'label{font-size:14px;color:#5b6672;display:block;margin-top:10px}input,textarea{width:100%;box-sizing:border-box;border:1px solid #cfd8e0;border-radius:6px;padding:10px;font:inherit;font-size:15px}'
       . 'textarea{min-height:90px}button{margin-top:12px;width:100%;background:#1b8a55;color:#fff;border:0;border-radius:8px;padding:14px;font-size:17px;font-weight:bold;cursor:pointer}'
       . 'button.w{background:#fff;color:#1b7ea9;border:2px solid #1b7ea9}.sep{margin:24px 0 6px;border-top:1px solid #e3e9ee}'
       . '.tl{margin:10px 0 6px;overflow-x:auto}.tl .r{display:flex;align-items:center;gap:10px;padding:7px 0;border-top:1px solid #eef2f5}.tl .n{flex:0 0 38%;font-size:14px}'
       . '.tl .n small{display:block}.tl .s{position:relative;flex:1;height:22px;background:repeating-linear-gradient(90deg,#f4f7fa 0,#f4f7fa calc(var(--w) - 1px),#e4eaf0 calc(var(--w) - 1px),#e4eaf0 var(--w))}'
       . '.tl .bar{position:absolute;top:3px;height:16px;border-radius:6px}.tl .kop{display:flex;gap:10px;font-size:11px;color:#6b7785}.tl .kop .n{flex:0 0 38%}'
       . '.tl .kop .s{background:none;height:auto;display:flex;justify-content:space-between}.tl .nu{position:absolute;top:-3px;bottom:-3px;width:2px;background:#d0457a}'
       . '@media(max-width:520px){.tl .n,.tl .kop .n{flex-basis:44%}}'
       . '.v{padding:14px 24px;background:#f7f9fb;color:#8a96a3;font-size:12px}</style></head><body><div class="k"><div class="b">Justdata</div>'
       . '<div class="i"><h1>' . htmlspecialchars($titel) . '</h1>' . $inhoud . '</div><div class="v">Justdata · projectplanning</div></div></body></html>';
    exit;
}

$sleutel = $pid . '-' . $nr;
$geldig = $pid > 0 && $nr > 0 && $e >= time() && todo_geheim() !== '' && hash_equals(todo_teken("p|$pid|$nr|$e"), $s);
if (!$geldig) {
    http_response_code(403);
    pagina('Link ongeldig of verlopen', '<p>Deze link werkt niet (meer). Neem contact op met uw projectleider bij Justdata.</p>', '#b42318');
}
[$inhoud, $uitkomst, $nieuwer] = todo_stand(function ($d) use ($sleutel, $pid, $nr) {
    $d += ['plan' => [], 'pkl' => [], 'pgesl' => []];
    $nieuwer = false;
    foreach (array_keys($d['plan']) as $k) {
        [$kp, $kn] = array_map('intval', explode('-', (string)$k, 2) + [1 => 0]);
        if ($kp === $pid && $kn > $nr) { $nieuwer = true; }
    }
    $uit = $d['pkl'][$sleutel] ?? (isset($d['pgesl'][$sleutel]) ? ['status' => 'verwerkt'] : null);
    return [$d, [$d['plan'][$sleutel] ?? null, $uit, $nieuwer]];
});
if (!$inhoud) {
    pagina('Planning niet gevonden', '<p>Deze planning is niet meer beschikbaar. Neem contact op met uw projectleider bij Justdata.</p>', '#b42318');
}
if ($nieuwer) {
    pagina('Er is een nieuwere planning', '<p>Voor <b>' . $h($inhoud['project'] ?? '') . '</b> is inmiddels een nieuwere planning verstuurd. Gebruik de knop in de meest recente e-mail.</p>');
}
if ($uitkomst) {
    $ak = ($uitkomst['status'] ?? '') === 'akkoord';
    pagina($ak ? 'Al akkoord gegeven' : 'Al gereageerd', '<p>Op deze planning is al ' . ($ak ? 'akkoord gegeven' : 'gereageerd') . '. U hoeft niets meer te doen.</p>', '#067647');
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $a = ($_POST['a'] ?? '') === 'wijziging' ? 'wijziging' : 'akkoord';
    $naam = trim(mb_substr((string)($_POST['naam'] ?? ''), 0, 120));
    $tekst = trim(mb_substr((string)($_POST['t'] ?? ''), 0, 2000));
    if (mb_strlen($naam) < 2) {
        pagina('Naam ontbreekt', '<p>Vul uw naam in, zodat wij weten wie heeft gereageerd.</p><p>Ga terug in uw browser en vul het aan.</p>', '#b42318');
    }
    if ($a === 'wijziging' && mb_strlen($tekst) < 3) {
        pagina('Toelichting ontbreekt', '<p>Schrijf wat er anders moet in de planning.</p><p>Ga terug in uw browser en vul het aan.</p>', '#b42318');
    }
    todo_stand(function ($d) use ($sleutel, $a, $naam, $tekst) {
        $d += ['plan' => [], 'pkl' => [], 'pgesl' => []];
        $d['pkl'][$sleutel] = ['status' => $a, 'naam' => $naam, 'tekst' => $tekst, 'at' => time()];
        return [$d, null];
    });
    if ($a === 'wijziging') {
        pagina('Bedankt voor uw reactie', '<p>Uw wijzigingsverzoek is doorgegeven aan ' . $h($inhoud['van'] ?? 'uw projectleider') . '. U ontvangt een aangepaste planning.</p>', '#067647');
    }
    pagina('Bedankt voor uw akkoord', '<p>De planning van <b>' . $h($inhoud['project'] ?? '') . '</b> is akkoord. Wij gaan aan de slag volgens deze planning.</p>', '#067647');
}

$rijen = '';
foreach ((array)($inhoud['fasen'] ?? []) as $f) {
    $rijen .= '<tr><td><b>' . $h($f['title'] ?? '') . '</b>' . (!empty($f['note']) ? '<small>' . $h($f['note']) . '</small>' : '') . '</td><td class="d">'
            . $h($datum((string)($f['start'] ?? ''))) . ' t/m ' . $h($datum((string)($f['end'] ?? ''))) . '</td></tr>';
}
// v2.154: visuele tijdlijn (balk per fase over de weken), met de datums eronder; de tabel blijft als terugval
$kleuren = ['#1b7ea9', '#00aeef', '#2e9e6b', '#e08a1e', '#7b5cc4', '#d0457a', '#4b6584', '#3fa7a0'];
$geldigeF = array_values(array_filter((array)($inhoud['fasen'] ?? []), fn($f) => preg_match('/^\d{4}-\d{2}-\d{2}$/', (string)($f['start'] ?? '')) && preg_match('/^\d{4}-\d{2}-\d{2}$/', (string)($f['end'] ?? ''))));
$tijdlijn = '';
if ($geldigeF) {
    $b0 = min(array_map(fn($f) => strtotime($f['start']), $geldigeF));
    $e0 = max(array_map(fn($f) => strtotime($f['end']), $geldigeF)) + 86400;
    $ma = $b0 - ((int)date('N', $b0) - 1) * 86400;
    $weken = max(1, (int)ceil(($e0 - $ma) / (7 * 86400)));
    $tot = $weken * 7 * 86400;
    $kmaand = ['jan', 'feb', 'mrt', 'apr', 'mei', 'jun', 'jul', 'aug', 'sep', 'okt', 'nov', 'dec'];
    $stap = $weken <= 8 ? 1 : ($weken <= 20 ? 2 : 4);
    $labels = '';
    for ($w = 0; $w < $weken; $w += $stap) { $t = $ma + $w * 7 * 86400; $labels .= '<span>' . (int)date('j', $t) . ' ' . $kmaand[(int)date('n', $t) - 1] . '</span>'; }
    $breed = round(100 / $weken, 4) . '%';
    $tijdlijn = '<div class="tl"><div class="kop"><span class="n"></span><span class="s">' . $labels . '</span></div>';
    $nu = time();
    foreach ($geldigeF as $i => $f) {
        $a = strtotime($f['start']); $b = strtotime($f['end']) + 86400;
        $l = round(($a - $ma) / $tot * 100, 3); $wd = max(1.5, round(($b - $a) / $tot * 100, 3));
        $nuLijn = ($nu >= $ma && $nu <= $ma + $tot) ? '<i class="nu" title="Vandaag" style="left:' . round(($nu - $ma) / $tot * 100, 3) . '%"></i>' : '';
        $tijdlijn .= '<div class="r"><div class="n"><b>' . $h($f['title'] ?? '') . '</b><small>' . $h($datum($f['start'])) . ' t/m ' . $h($datum($f['end'])) . '</small>'
            . (!empty($f['note']) ? '<small>' . $h($f['note']) . '</small>' : '') . '</div><div class="s" style="--w:' . $breed . '">'
            . '<div class="bar" style="left:' . $l . '%;width:' . $wd . '%;background:' . $kleuren[$i % count($kleuren)] . '"></div>' . $nuLijn . '</div></div>';
    }
    $tijdlijn .= '</div><p style="font-size:12px;color:#6b7785;margin:4px 0 16px">Totale doorlooptijd: ' . $h($datum(date('Y-m-d', $b0))) . ' t/m ' . $h($datum(date('Y-m-d', $e0 - 86400))) . '. De roze lijn is vandaag.</p>';
}
$velden = '';
foreach (['p' => $pid, 'n' => $nr, 'e' => $e, 's' => $s] as $k => $w) { $velden .= '<input type="hidden" name="' . $k . '" value="' . $h($w) . '">'; }
$kop = '<p><b>' . $h($inhoud['project'] ?? '') . '</b>' . (!empty($inhoud['klant']) ? ' · ' . $h($inhoud['klant']) : '') . '</p>'
     . (!empty($inhoud['bericht']) ? '<div class="m">' . $h($inhoud['bericht']) . '</div>' : '')
     . ($tijdlijn ?: '<table>' . $rijen . '</table>');
$akkoord = '<form method="post" action="planning.php">' . $velden . '<input type="hidden" name="a" value="akkoord">'
    . '<label for="n1">Uw naam</label><input id="n1" name="naam" maxlength="120" required minlength="2" autocomplete="name">'
    . '<button type="submit">Akkoord met deze planning</button></form>';
$wijz = '<form method="post" action="planning.php">' . $velden . '<input type="hidden" name="a" value="wijziging">'
    . '<label for="n2">Uw naam</label><input id="n2" name="naam" maxlength="120" required minlength="2" autocomplete="name">'
    . '<label for="t2">Wat moet er anders?</label><textarea id="t2" name="t" maxlength="2000" required minlength="3"></textarea>'
    . '<button type="submit" class="w">Wijziging vragen</button></form>';
pagina('Planning voor uw akkoord', $kop . $akkoord . '<div class="sep"></div><p style="font-size:14px;color:#5b6672">Klopt er iets niet?</p>' . $wijz);
