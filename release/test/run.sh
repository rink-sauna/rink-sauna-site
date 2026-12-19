#!/usr/bin/env bash
# 公開する前に、転送・404・フォームの受付を、ApacheとPHPの上で本番と同じ形で試す（GitHub Actions用）。
# メールは外へ送らず、ファイルに受けて中身を確かめる。
set -euo pipefail
cd "$(dirname "$0")/../.."
T=$(mktemp -d)
trap 'echo "::error::試験の準備で止まりました（$BASH_COMMAND） $(tail -n 5 "$T/error.log" 2>/dev/null | tr "\n" " ")"' ERR

sudo apt-get update -qq
sudo apt-get install -y -qq apache2 libapache2-mod-php8.3 php8.3-curl php8.3-mbstring > "$T/apt.log"

# after = 切替後（公開フォルダが rink-site）、before = 切替前（WordPressの下に rink-site がある）
mkdir -p "$T"/{after,before}/rink-private "$T/mail"
python3 release/build.py --stage live --out "$T/after/rink-site"
python3 release/build.py --stage preview --out "$T/before/rink-site"
cp release/test/wordpress.htaccess "$T/before/.htaccess"
echo '<?php http_response_code(404); ?>WordPress' > "$T/before/index.php"

cat > "$T/sendmail" <<'EOF'
#!/bin/sh
cd "$(dirname "$0")"
{ echo "$@"; cat; } > "mail/$(date +%s%N)"
[ ! -e mail-is-down ]
EOF
chmod +x "$T/sendmail"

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
