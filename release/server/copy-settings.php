<?php
/*
 * 今のWordPress（Contact Form 7）にあるフォームの宛先と鍵を、新しいフォームの設定 rink-private/config.php に写す。
 * setup.sh が、ロリポップの web フォルダの中で動かす（SITE_KEY と TEST_TO は setup.sh が前に付ける）。
 * WordPressは読むだけで、何も変えない。宛先と鍵そのものは画面に出さない。
 */
const FORM = 9;             // 今のお問い合わせフォームの番号
const SHORTINIT = true;     // データベースを読む部品だけを使い、プラグインやテーマは動かさない
require getcwd() . '/wp-load.php';

function saved(string $sql): array
{
    global $wpdb;
    return unserialize((string) $wpdb->get_var($sql), ['allowed_classes' => false]) ?: [];
}

function addresses(string $text): array
{
    preg_match_all('/[^\s<>",:;]+@[^\s<>",:;]+/', $text, $found);
    return array_values(array_filter($found[0], fn($address) => filter_var($address, FILTER_VALIDATE_EMAIL)));
}

/** メールの設定の「追加ヘッダー」から、1つの項目のアドレスを取り出す */
function extra(array $mail, string $name): array
{
    return preg_match("/^$name:(.*)/mi", $mail['additional_headers'] ?? '', $found) ? addresses($found[1]) : [];
}

$notice = saved("SELECT meta_value FROM $wpdb->postmeta WHERE post_id = " . FORM . " AND meta_key = '_mail'");
$reply = saved("SELECT meta_value FROM $wpdb->postmeta WHERE post_id = " . FORM . " AND meta_key = '_mail_2'");
$plugin = saved("SELECT option_value FROM $wpdb->options WHERE option_name = 'wpcf7'");
$set = [
    'to' => addresses($notice['recipient'] ?? ''),
    'bcc' => extra($notice, 'Bcc'),
    'reply_to' => extra($reply, 'Reply-To')[0] ?? '',
    'test_to' => TEST_TO,
    'recaptcha_secret' => $plugin['recaptcha'][SITE_KEY] ?? '',
];
if (!$set['to'] || !$set['bcc'] || $set['reply_to'] === '' || $set['recaptcha_secret'] === '') {
    echo 'WordPressの設定を読み取れませんでした（通知の宛先 ', count($set['to']), '件、控え ', count($set['bcc']), '件、返信先', $set['reply_to'] === '' ? 'なし' : 'あり',
        '、reCAPTCHAの鍵', $set['recaptcha_secret'] === '' ? 'なし' : 'あり', "）。何も書き込んでいません。\n";
    exit(1);
}
umask(0077);
if (!file_put_contents('rink-private/config.php', "<?php\n// setup.sh が、WordPressの設定から写した\nreturn " . var_export($set, true) . ";\n")) {
    echo "設定ファイルを書き込めませんでした。\n";
    exit(1);
}
echo 'フォームの設定を写しました（通知の宛先 ', count($set['to']), '件、控え ', count($set['bcc']), "件、返信先、reCAPTCHAの鍵、試し送りの宛先）。\n";
