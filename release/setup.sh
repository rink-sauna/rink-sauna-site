#!/usr/bin/env bash
# 初めてロリポップへ送る前の準備。パソコンの Git Bash で、このリポジトリのフォルダから1回だけ実行する。
#   bash release/setup.sh
# 1. このパソコンの鍵を作って、ロリポップに登録する（次からはパスワードがいらない）
# 2. 今のWordPressにあるフォームの宛先と鍵を、新しいフォームの設定（rink-private/config.php）に写す
# WordPressは読むだけで、何も変えない。途中で止まったら、もう一度実行してよい。
set -euo pipefail
key=~/.ssh/rink-deploy
on_server() { bash release/server/ssh.sh "$account" "$1"; }

echo "貼り付けは、Git Bash の画面では右クリックして「Paste」、ほかの画面では Ctrl+V です。"
account=${1:-}
[[ -n $account ]] || read -rp "SSHのアカウント: " account
[[ -f $key ]] || ssh-keygen -q -t ed25519 -N "" -C rink-deploy -f "$key"
if [[ -x /mingw64/bin/git-askpass.exe ]]; then
  export SSH_ASKPASS=$PWD/release/server/password.sh SSH_ASKPASS_REQUIRE=force
  read -rp "ロリポップの「SSH」の画面でパスワードをコピーしてから、ここで Enter を押してください。小窓が出たら、貼り付けて「OK」を押します。" _
else
  echo "SSHのパスワードを聞かれたら、同じように貼り付けて Enter を押してください（画面には何も出ませんが、入っています）。"
fi
ssh-copy-id -i "$key.pub" -p 2222 -o UserKnownHostsFile=release/server/known_hosts -o StrictHostKeyChecking=yes "$account@ssh.lolipop.jp"

code=0
on_server "[ -f rink-private/config.php ]" < /dev/null || code=$?
if [[ $code == 0 ]]; then
  echo "フォームの設定はもうあるので、そのままにしました。"
  exit
fi
# 1 は「まだない」。ほかは見に行けなかっただけなので、今ある設定を書き直さないように止まる
[[ $code == 1 ]] || { echo "ロリポップにつながりませんでした。少し待って、もう一度実行してください。"; exit 1; }
echo "試し送りの通知は、本物と同じ件名で届きます。お客様の問い合わせと混ざらないように、自分のアドレスを入れてください。"
read -rp "試し送りを受け取るメールアドレス: " test_to
[[ $test_to =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$ ]] || { echo "メールアドレスの書き方を確かめて、もう一度実行してください。"; exit 1; }
site_key=$(sed -n 's/.*"recaptcha_site_key": *"\([^"]*\)".*/\1/p' release/config.json)
{
  echo "<?php const SITE_KEY = '$site_key', TEST_TO = '$test_to'; ?>"
  cat release/server/copy-settings.php
} | on_server 'mkdir -p rink-private && chmod 700 rink-private && php=$(ls /usr/local/php/8.2/bin/php /usr/local/bin/php8.2 2> /dev/null | head -n 1) && "${php:-php}"'
