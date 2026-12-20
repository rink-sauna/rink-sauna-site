#!/usr/bin/env bash
# 公開する前に、サーバーへの送り方・転送・404・フォームの受付を、ApacheとPHPの上で本番と同じ形で試す（GitHub Actions用）。
# メールは外へ送らず、ファイルに受けて中身を確かめる。
set -euo pipefail
cd "$(dirname "$0")/../.."
T=$(mktemp -d)
trap 'echo "::error::試験の準備で止まりました（$BASH_COMMAND） $(tail -n 5 "$T/error.log" 2>/dev/null | tr "\n" " ")"' ERR

sudo apt-get update -qq
sudo apt-get install -y -qq apache2 libapache2-mod-php8.3 php8.3-curl php8.3-mbstring > "$T/apt.log"

# after = 切替後（公開フォルダが rink-site）、before = 切替前（WordPressの下に rink-site がある）
mkdir -p "$T"/{after,before,bin,mail}
python3 release/build.py --stage live --out "$T/live"
python3 release/build.py --stage preview --out "$T/preview"
wrong=$(find "$T/live" -name '*.js' -print0 | xargs -0 -n 1 node --check 2>&1) \
  || { echo "::error::JavaScriptに書き間違いがあります: $(grep -E '\.js:[0-9]+$|^[A-Za-z]*Error' <<< "$wrong" | sed 's#.*/live/##' | tr '\n' ' ')"; exit 1; }

# ロリポップの代わりに、手元のフォルダへ deploy.sh で送る（SSHの代わりに、その場で命令を実行する）。
# hidden に書いた回数だけ、つないだ直後に web が見えない形にする。cut があれば、送っている途中で1回切る
cat > "$T/bin/ssh" <<'EOF'
#!/bin/sh
for command; do :; done
cd "$SERVER" || exit
left=$(cat hidden 2> /dev/null || echo 0)
if [ "$left" -gt 0 ]; then
  echo $((left - 1)) > hidden
  mkdir -p empty && cd empty
elif [ -e cut ]; then
  rm cut
  head -c 100000 | sh -c "$command"
  exit
fi
exec sh -c "$command"
EOF
printf '#!/bin/sh\n' > "$T/bin/sleep"
chmod +x "$T/bin/ssh" "$T/bin/sleep"
ln -s . "$T/after/web"
ln -s . "$T/before/web"
send() { SERVER="$T/$1" PATH="$T/bin:$PATH" bash release/deploy.sh "$T/$2" test | sed 's/^::notice::/（試験。本物のロリポップには送っていません）/'; }
send before preview
send after preview
mkdir -p "$T/after/rink-site/wp-content/uploads"
touch "$T/after/rink-site/old-page.html" "$T/after/rink-site/wp-content/uploads/photo.jpg"
send after live
[ ! -e "$T/after/rink-site/old-page.html" ]                # 消したページは残さない
[ -e "$T/after/rink-site/wp-content/uploads/photo.jpg" ]   # 旧サイトの画像は残す
[ -z "$(find "$T/after/rink-site" -path '*/wp-content' -prune -o ! -name .rink-site \( -type d ! -perm 705 -o -type f ! -perm 604 \) -print)" ]
if send after preview > /dev/null; then echo "::error::本番用が出ているのに、確認用で上書きできてしまいます"; exit 1; fi
# 一時的な不調。前の回が入れ替えの途中で止まり、web が2回見えず、送っている途中で1回切れても、最後には正しく送る
mv "$T/after/rink-site" "$T/after/rink-site.old"
echo 2 > "$T/after/hidden"
touch "$T/after/cut"
[ "$(send after live | grep -c '^[1-3]回目: ')" = 3 ]
[ -e "$T/after/rink-site/index.html" ]
[ -e "$T/after/rink-site/wp-content/uploads/photo.jpg" ]
[ ! -e "$T/after/rink-site.old" ]
# 不調が続くときは、公開中のファイルを残したまま、失敗として終わる
echo 99 > "$T/after/hidden"
if send after live > /dev/null; then echo "::error::送れていないのに、送れたことになっています"; exit 1; fi
rm "$T/after/hidden"
[ -e "$T/after/rink-site/index.html" ]

# 準備の道具。WordPressの代わりに、写す道具が読む3か所だけを答える（after では設定が見つからないことにする）
cat > "$T/before/wp-load.php" <<'EOF'
<?php
$wpdb = new class {
    public $postmeta = 'wp_postmeta', $options = 'wp_options';
    public function get_var(string $sql): string
    {
        return serialize(SHORTINIT ? match ($sql) {
            "SELECT meta_value FROM wp_postmeta WHERE post_id = 9 AND meta_key = '_mail'" =>
                ['recipient' => 'Rink <to@example.com>, to2@example.com', 'additional_headers' => "Cc: cc@example.com\r\nBcc: copy@example.com"],
            "SELECT meta_value FROM wp_postmeta WHERE post_id = 9 AND meta_key = '_mail_2'" =>
                ['recipient' => '[email]', 'additional_headers' => 'Reply-To: reply@example.com'],
            "SELECT option_value FROM wp_options WHERE option_name = 'wpcf7'" => ['version' => '5.7.7', 'recaptcha' => [SITE_KEY => "secret'key"]],
        } : []);
    }
};
EOF
echo '<?php $wpdb = new class { public $postmeta, $options; function get_var() { return null; } };' > "$T/after/wp-load.php"
printf '#!/bin/sh\n[ -s "$HOME/.ssh/rink-deploy.pub" ]\n' > "$T/bin/ssh-copy-id"
chmod +x "$T/bin/ssh-copy-id"
mkdir -p "$T/home/.ssh"
setup() { printf 'test\ntest@example.com\n' | SERVER="$T/$1" HOME="$T/home" PATH="$T/bin:$PATH" bash release/setup.sh; }
said=$(setup before)
[[ $said == *"通知の宛先 2件、控え 1件"* && $said != *example.com* && $said != *secret* ]]      # 宛先と鍵は画面に出さない
[ "$(php -r 'echo json_encode(require $argv[1]);' "$T/before/rink-private/config.php")" = '{"to":["to@example.com","to2@example.com"],"bcc":["copy@example.com"],"reply_to":"reply@example.com","test_to":"test@example.com","recaptcha_secret":"secret'"'"'key"}' ]
[ "$(stat -c %a "$T/before/rink-private/config.php")" = 600 ]
[[ $(setup before) == *"そのままにしました"* ]]
echo 1 > "$T/before/hidden"
if setup before > /dev/null; then echo "::error::つながらなかったのに、フォームの設定を書き直しています"; exit 1; fi
if setup after > /dev/null; then echo "::error::WordPressの設定を読み取れないのに、写したことになっています"; exit 1; fi
[ ! -e "$T/after/rink-private/config.php" ]
cp release/test/wordpress.htaccess "$T/before/.htaccess"
echo '<?php http_response_code(404); ?>WordPress' > "$T/before/index.php"

cat > "$T/sendmail" <<'EOF'
#!/bin/sh
cd "$(dirname "$0")"
{ echo "$@"; cat; } > "mail/$(date +%s%N)"
[ ! -e mail-is-down ]
EOF
chmod +x "$T/sendmail"

# ロリポップのWAFの代わり。1つの欄の中で「or」のあとに「=」があると、受付の手前で止める
cat > "$T/waf.php" <<'EOF'
<?php
if (preg_match('/\bor\s[^"]*=/', file_get_contents('php://input'))) {
    http_response_code(403);
    exit('<html><title>403 Error</title></html>');
}
EOF

openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=rink-sauna.com -keyout "$T/key.pem" -out "$T/cert.pem" 2> /dev/null
site() { # <ポート> <公開フォルダ> <外から見えるURL> <SSLを使うか>
  cat <<EOF
Listen 127.0.0.1:$1
<VirtualHost *:$1>
  DocumentRoot $2
  ServerName $3
  SSLEngine $4
  SSLCertificateFile $T/cert.pem
  SSLCertificateKeyFile $T/key.pem
</VirtualHost>
EOF
}
{
  cat <<EOF
ServerRoot /usr/lib/apache2
ServerName rink-sauna.com
UseCanonicalName On
DefaultRuntimeDir $T
PidFile $T/apache.pid
Mutex file:$T default
ErrorLog $T/error.log
$(for m in mpm_prefork authz_core dir mime rewrite headers ssl; do echo "LoadModule ${m}_module modules/mod_$m.so"; done)
LoadModule php_module modules/libphp8.3.so
TypesConfig /etc/mime.types
<Directory $T>
  AllowOverride All
  Require all granted
</Directory>
<FilesMatch "\.php$">
  SetHandler application/x-httpd-php
</FilesMatch>
php_admin_value sendmail_path "$T/sendmail -t -i"
php_admin_value auto_prepend_file "$T/waf.php"
# 書き換えた設定が、すぐ次の送信から効くようにする
php_admin_value opcache.enable 0
EOF
  site 8443 "$T/after/rink-site" https://rink-sauna.com:443 on
  site 8080 "$T/after/rink-site" http://rink-sauna.com:80 off
  site 9443 "$T/before" https://rink-sauna.com:443 on
  site 9080 "$T/before" http://rink-sauna.com:80 off
} > "$T/apache.conf"
/usr/sbin/apache2 -f "$T/apache.conf"
trap - ERR

failed=0
python3 release/test/test_inquiry.py "$T" || failed=1
python3 release/check_live.py --local 8443,8080 || failed=1
python3 release/check_live.py --folder --local 9443,9080 || failed=1
kill "$(cat "$T/apache.pid")"
exit $failed
