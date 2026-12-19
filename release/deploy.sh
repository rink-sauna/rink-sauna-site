#!/usr/bin/env bash
# 組み立てたファイルを、ロリポップの新サイト用フォルダへ送る。
#   release/deploy.sh <組み立てたフォルダ> <SSHの接続先> <ポート>
# 書き換えるのは config.json の folder の中だけ。WordPressや他のサイトのファイルには触れない。
set -euo pipefail
from=$1 server=$2 port=$3
folder=$(python3 -c 'import json; print(json.load(open("release/config.json"))["folder"])')
stop() { echo "::error::$1"; exit 1; }

[[ $folder =~ ^rink-[a-z0-9]+$ && $folder != rink-private ]] || stop "送り先のフォルダ名が正しくありません: $folder"
[[ -f $from/index.html && -f $from/.htaccess && -f $from/api/inquiry.php ]] || stop "組み立てたファイルがそろっていません: $from"

connect="ssh -p $port -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=20"
# 初回は空のフォルダを作り、目印を置く。目印がなくて中身のあるフォルダは、別の物なので触らない
$connect "$server" "cd web && mkdir -p $folder rink-private && chmod 700 rink-private && { [ -f $folder/.rink-site ] || [ -z \"\$(ls -A $folder)\" ]; } && touch $folder/.rink-site" \
  || stop "送り先を用意できませんでした（接続できないか、$folder に別のファイルが入っています）"

# wp-content には旧サイトの画像の控えを置くので、消さずに残す
rsync --recursive --checksum --times --delay-updates --delete-delay --chmod=D705,F604 \
  --exclude=/.rink-site --exclude=/wp-content/ --stats -e "$connect" "$from/" "$server:web/$folder/"
