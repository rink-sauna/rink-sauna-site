<?php
declare(strict_types=1);

/*
 * お問い合わせフォームの受付。
 *
 * ・通知と自動返信の文面は、これまでのWordPress（Contact Form 7）と同じ。
 *   通知は Rink Desk が件名と項目名で読み取るので、変えるときは両方を合わせる。
 * ・宛先と鍵は、公開フォルダの隣の rink-private/config.php から読む。GitHubには入れない。
 * ・切替前に rink-sauna.com/rink-site/ から送ったときも、宛先は本番と同じ。設定に test_to を書いた間は、そこだけに届く。
 * ・入力された内容はサーバーに残さない。送れなかった理由だけが rink-private/error.log に残る。
 */

const FROM = 'contact@rink-sauna.com';
const KINDS = ['consult' => '導入相談・資料請求', 'estimate' => '見積依頼'];
// 画面の選択肢 => メールでの書き方（これまでのメールと同じ）
const TIMINGS = ['すぐに' => 'すぐに', '3か月以内' => '3ヶ月', '6か月以内' => '6ヶ月', '1年以内' => '1年以内', '未定' => '未定'];
const TRACKING = [
    'gclid' => 'Google Click ID', 'yclid' => 'Yahoo Click ID', 'fclid' => 'Facebook Click ID',
    'ga4_client_id' => 'GA4 Client ID', 'utm_source' => 'UTM Source', 'utm_medium' => 'UTM Medium',
    'utm_campaign' => 'UTM Campaign', 'referrer' => 'リファラー', 'landing_page' => '初回ランディングページ',
];
const MAX_BODY = 65536;
const HOURLY_PER_IP = 20;
const HOURLY_TOTAL = 60;
const RECORD_HEAD = "<?php http_response_code(404); exit; ?>\n";

/** 受け付けずに、その理由を画面へ返すとき */
final class Refused extends RuntimeException
{
    public function __construct(int $status, string $message, public readonly array $fields = [])
    {
        parent::__construct($message, $status);
    }
}

function respond(int $status, array $result): never
{
    http_response_code($status);
    header('Content-Type: application/json; charset=UTF-8');
    header('Cache-Control: no-store');
    echo json_encode($result, JSON_UNESCAPED_UNICODE);
    exit;
}

function settings(): array
{
    $folder = dirname(__DIR__);
    $dir = dirname($folder) . '/rink-private';
    ini_set('error_log', "$dir/error.log");
    $set = is_file("$dir/config.php") ? require "$dir/config.php" : [];
    $set += [
        'to' => [], 'bcc' => [], 'reply_to' => '', 'test_to' => '', 'recaptcha_secret' => '',
        'recaptcha_url' => 'https://www.google.com/recaptcha/api/siteverify', 'origin' => 'https://rink-sauna.com',
    ];
    if ($set['test_to'] && str_starts_with($_SERVER['REQUEST_URI'], '/' . basename($folder) . '/')) {
        $set['to'] = $set['test_to'];
        $set['bcc'] = [];
    }
    $set['to'] = array_filter((array) $set['to']);
    $set['bcc'] = array_filter((array) $set['bcc']);
    if (!$set['to']) {
        throw new RuntimeException('宛先が設定されていません');
    }
    return $set + ['dir' => $dir];
}

function read_request(string $origin): array
{
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
        header('Allow: POST');
        throw new Refused(405, 'フォームの送信ボタンからお送りください。');
    }
    if (($_SERVER['HTTP_ORIGIN'] ?? '') !== $origin) {
        throw new Refused(403, 'Rink SAUNAのサイト内から送信してください。');
    }
    if (!str_starts_with(strtolower($_SERVER['CONTENT_TYPE'] ?? ''), 'application/json')) {
        throw new Refused(415, '送信形式をご確認ください。');
    }
    $raw = (string) file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
    if (strlen($raw) > MAX_BODY) {
        throw new Refused(413, '入力内容が長すぎます。文章を短くしてください。');
    }
    $data = json_decode($raw, true, 4);
    if (!is_array($data)) {
        throw new Refused(400, '入力形式をご確認ください。');
    }
    return $data;
}

/** 文字の項目を1つ取り出す。画面に出ない制御文字は除き、改行は $lines が true のときだけ残す */
function text(array $data, string $name, bool $lines = false): string
{
    $value = is_string($data[$name] ?? null) ? $data[$name] : '';
    $value = str_replace(["\r\n", "\r"], "\n", $value);
    $value = preg_replace('/[\x{200B}\x{2028}-\x{202E}\x{2066}-\x{2069}\x{FEFF}]/u', '', $value);
    $value = preg_replace($lines ? '/[\x00-\x08\x0B-\x1F\x7F]/' : '/[\x00-\x1F\x7F]+/', $lines ? '' : ' ', $value);
    return preg_replace('/\A[\s\x{3000}]+|[\s\x{3000}]+\z/u', '', $value);
}

function validate(array $data): array
{
    $v = [];
    $wrong = [];
    foreach (['kind' => 10, 'timing' => 20, 'company' => 160, 'name' => 100, 'email' => 254, 'phone' => 40, 'message' => 6000] as $name => $limit) {
        $v[$name] = text($data, $name, $name === 'message');
        if (mb_strlen($v[$name]) > $limit) {
            $wrong[] = $name;
        }
    }
    $v['phone'] = strtr(mb_convert_kana($v['phone'], 'as'), ['ー' => '-', '−' => '-', '‐' => '-', '–' => '-', '―' => '-']);
    $digits = strlen(preg_replace('/\D/', '', $v['phone']));
    $valid = [
        'kind' => isset(KINDS[$v['kind']]),
        'timing' => isset(TIMINGS[$v['timing']]),
        'name' => $v['name'] !== '',
        // ブラウザのメール欄と同じ基準。携帯電話の古いアドレス（点が続くものなど）も通す
        'email' => (bool) preg_match('/\A[A-Za-z0-9.!#$%&\'*+\/=?^_`{|}~-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\z/', $v['email']),
        'phone' => preg_match('/\A\+?[0-9() .\/-]+\z/', $v['phone']) && $digits >= 9 && $digits <= 15,
        'consent' => ($data['consent'] ?? null) === true,
    ];
    $wrong = array_values(array_unique([...$wrong, ...array_keys(array_filter($valid, fn($ok) => !$ok))]));
    if ($wrong) {
        throw new Refused(422, '入力内容をご確認ください。', $wrong);
    }
    $v['id'] = strtolower(text($data, 'requestId'));
    if (!preg_match('/\A[0-9a-f-]{36}\z/', $v['id'])) {
        throw new Refused(400, '入力形式をご確認ください。');
    }
    foreach (TRACKING as $name => $label) {
        $value = mb_substr(text($data, $name), 0, 4000);
        $v[$name] = in_array($value, ['', 'undefined'], true) ? 'null' : $value;      // 値がないときの書き方も今のメールと同じ
    }
    return $v;
}

/** 人が送ったと確認できたら true、機械の疑いがあれば false、確認できなかったら null */
function is_human(array $set, string $token): ?bool
{
    if ($set['recaptcha_secret'] === '') {
        return null;
    }
    if ($token === '') {
        return false;
    }
    $request = curl_init($set['recaptcha_url']);
    curl_setopt_array($request, [
        CURLOPT_POSTFIELDS => http_build_query(['secret' => $set['recaptcha_secret'], 'response' => $token]),
        CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 3, CURLOPT_TIMEOUT => 6,
    ]);
    $result = json_decode((string) curl_exec($request), true);
    if (!is_array($result) || array_intersect(['missing-input-secret', 'invalid-input-secret', 'bad-request'], $result['error-codes'] ?? [])) {
        error_log('inquiry.php: reCAPTCHAを確認できませんでした');
        return null;
    }
    // 0.5 は Contact Form 7 と同じ基準
    return ($result['success'] ?? false) === true && ($result['action'] ?? '') === 'inquiry' && ($result['score'] ?? 0) >= 0.5;
}

/** 受付の記録（番号と時刻だけ）を、1つずつ順番に読み書きする */
function with_records(string $dir, callable $change): mixed
{
    $file = fopen("$dir/records.php", 'c+');
    if (!$file || !flock($file, LOCK_EX)) {
        throw new RuntimeException('受付の記録を開けません');
    }
    try {
        $saved = json_decode(substr((string) stream_get_contents($file), strlen(RECORD_HEAD)), true);
        $records = is_array($saved) ? $saved : ['key' => bin2hex(random_bytes(16)), 'rows' => []];
        $records['rows'] = array_filter($records['rows'], fn($row) => $row['at'] > time() - 172800);
        $result = $change($records);
        ftruncate($file, 0);
        rewind($file);
        fwrite($file, RECORD_HEAD . json_encode($records));
        return $result;
    } finally {
        fclose($file);
    }
}

/** 受付番号を決める。同じ送信がもう届いていれば、その番号を返す */
function reserve(string $dir, string $id): array
{
    return with_records($dir, function (array &$records) use ($id): array {
        $rows = $records['rows'];
        $now = time();
        if (isset($rows[$id])) {
            if ($rows[$id]['sent']) {
                return ['reference' => $rows[$id]['reference'], 'sent' => true];
            }
            if ($rows[$id]['at'] > $now - 60) {
                throw new Refused(409, '送信処理を確認中です。少し時間をおいてお試しください。');
            }
        }
        $ip = hash_hmac('sha256', $_SERVER['REMOTE_ADDR'] ?? '', $records['key']);
        $recent = array_filter($rows, fn($row) => $row['at'] > $now - 3600);
        if (count($recent) >= HOURLY_TOTAL || count(array_filter($recent, fn($row) => $row['ip'] === $ip)) >= HOURLY_PER_IP) {
            throw new Refused(429, '短時間の送信が続いています。時間をおいてお試しください。');
        }
        $records['rows'][$id] = ['reference' => new_reference(), 'ip' => $ip, 'at' => $now, 'sent' => false];
        return $records['rows'][$id];
    });
}

/** 送れたかどうかを記録する。送れなかったときは記録を消し、すぐにやり直せるようにする */
function finish(string $dir, string $id, bool $sent): void
{
    try {
        with_records($dir, function (array &$records) use ($id, $sent): void {
            if ($sent) {
                $records['rows'][$id]['sent'] = true;
            } else {
                unset($records['rows'][$id]);
            }
        });
    } catch (Throwable $e) {
        error_log('inquiry.php: ' . $e->getMessage());
    }
}

function new_reference(): string
{
    return 'RINK-' . (new DateTime('now', new DateTimeZone('Asia/Tokyo')))->format('Ymd') . '-' . strtoupper(bin2hex(random_bytes(3)));
}

function send_mail(array $to, string $subject, string $body, array $headers): bool
{
    // 件名は、文字の途中で切れないように分けて変換する
    $words = array_map(fn($part) => '=?UTF-8?B?' . base64_encode($part) . '?=', mb_str_split($subject, 11));
    return mail(implode(', ', $to), implode("\r\n ", $words), chunk_split(base64_encode(str_replace("\n", "\r\n", $body))), $headers + [
        'From' => 'Rink SAUNA <' . FROM . '>', 'MIME-Version' => '1.0',
        'Content-Type' => 'text/plain; charset=UTF-8', 'Content-Transfer-Encoding' => 'base64',
    ], '-f' . FROM);
}

function inquiry_lines(array $v): string
{
    return '種別：' . KINDS[$v['kind']] . "\n導入時期：" . TIMINGS[$v['timing']] . "\n\n会社名：" . $v['company']
        . "\nお名前：" . $v['name'] . "\nE-Mail：" . $v['email'] . "\nお電話：" . $v['phone'] . "\n\nコメント：" . $v['message'];
}

function notify(array $set, array $v, string $reference, bool $replies): bool
{
    $tracking = '▼サイト計測情報';
    foreach (TRACKING as $name => $label) {
        $tracking .= "\n$label: " . $v[$name];
    }
    // これまでのメールにない行は、今までの並びを変えないように最後へ足す
    $tracking .= "\n受付番号: $reference" . ($replies ? '' : "\n自動返信: 送っていません（人の送信と確認できないか、受付の記録が使えないため）");
    $body = "お問合せがありました。\n\n" . inquiry_lines($v) . "\n\n---\n$tracking\n---\n\n以上\n";
    $bcc = $set['bcc'] ? ['Bcc' => implode(', ', $set['bcc'])] : [];
    return send_mail($set['to'], 'Rink｜HPお問合せ 種別：' . KINDS[$v['kind']], $body, $bcc);
}

function auto_reply(array $set, array $v, string $reference): bool
{
    $body = $v['name'] . "様\n\nRink SAUNAです。\nこの度は、お問合せありがとうございます。\n下記内容で、受付いたしました。\n\n"
        . "受付番号：$reference\n" . inquiry_lines($v)
        . "\n\n\n\n内容を確認の上、\nスタッフよりご連絡いたします。\n\n\nこのメールは、自動返送です。\n返信はできませんので、ご注意ください。\n\n以上\n\n"
        . "—--------------------—--------------------—--------------------\nRink株式会社\nMail: " . FROM . "\n";
    return send_mail([$v['email']], '国産ヒノキ・バレルサウナ Rink SAUNA｜お問合せ', $body, ['Reply-To' => $set['reply_to'] ?: FROM]);
}

ini_set('display_errors', '0');
mb_internal_encoding('UTF-8');
try {
    $set = settings();
    $data = read_request($set['origin']);
    $v = validate($data);
    $human = is_human($set, text($data, 'token'));
    if ($human === false || ($human === null && text($data, 'website') !== '')) {
        error_log('inquiry.php: 機械の送信と判定して断りました');
        throw new Refused(403, '送信を確認できませんでした。メールでご相談ください。');
    }
    // 記録が使えなくても、お問い合わせ自体は必ず届ける
    $ticket = null;
    try {
        $ticket = reserve($set['dir'], $v['id']);
    } catch (Refused $e) {
        throw $e;
    } catch (Throwable $e) {
        error_log('inquiry.php: ' . $e->getMessage());
    }
    $reference = $ticket['reference'] ?? new_reference();
    if (!($ticket['sent'] ?? false)) {
        // 自動返信は迷惑メールの踏み台にされやすいので、人の送信と確認でき、回数も数えられるときだけ送る
        $replies = $human && $ticket;
        $sent = notify($set, $v, $reference, $replies);
        if ($ticket) {
            finish($set['dir'], $v['id'], $sent);
        }
        if (!$sent) {
            throw new RuntimeException('通知メールを送れませんでした');
        }
        if ($replies && !auto_reply($set, $v, $reference)) {
            error_log('inquiry.php: 自動返信を送れませんでした');
        }
    }
    respond(201, ['ok' => true, 'reference' => $reference]);
} catch (Refused $e) {
    respond($e->getCode(), ['ok' => false, 'error' => $e->getMessage(), 'fields' => $e->fields]);
} catch (Throwable $e) {
    error_log('inquiry.php: ' . $e->getMessage());
    respond(503, ['ok' => false, 'error' => '現在受付できません。しばらく時間をおいてお試しください。']);
}
