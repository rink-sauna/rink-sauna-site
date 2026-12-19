#!/usr/bin/env bash
# 組み立てたファイルを、ロリポップの新サイト用フォルダへ送る。GitHub Actions からも、パソコンの Git Bash からも使う。
#   bash release/deploy.sh <組み立てたフォルダ> <SSHのアカウント>
# 書き換えるのは config.json の folder だけ。WordPressや他のサイトのファイルには触れない。
set -euo pipefail
from=$1 account=$2
folder=$(sed -n 's/.*"folder": *"\([^"]*\)".*/\1/p' release/config.json)
stop() { echo "::error::$1"; exit 1; }
# ロリポップの web フォルダの中で命令を実行する
on_server() {
  ssh -i ~/.ssh/rink-deploy -p 2222 -o UserKnownHostsFile=release/server/known_hosts -o StrictHostKeyChecking=yes \
    -o BatchMode=yes -o ConnectTimeout=20 "$account@ssh.lolipop.jp" "cd web && { $1; }"
}

[[ $folder =~ ^rink-[a-z0-9]+$ && $folder != rink-private ]] || stop "送り先のフォルダ名が正しくありません: $folder"
[[ -f $from/index.html && -f $from/.htaccess && -f $from/api/inquiry.php ]] || stop "組み立てたファイルがそろっていません: $from"

# 初回は空のフォルダを作り、目印を置く。目印がなくて中身のあるフォルダは、別の物なので触らない
on_server "mkdir -p $folder rink-private && chmod 700 rink-private && { [ -f $folder/.rink-site ] || [ -z \"\$(ls -A $folder)\" ]; } && touch $folder/.rink-site" \
  || stop "送り先を用意できませんでした（接続できないか、$folder に別のファイルが入っています）"

# 切り替えたあとに確認用を送ると、全部のページが検索から消えてしまうので止める
kind=本番用 preview='content="noindex,nofollow"'
if grep -q "$preview" "$from/index.html"; then
  kind=確認用
  on_server "[ ! -f $folder/index.html ] || grep -q '$preview' $folder/index.html" || {
    [[ $? == 1 ]] || stop "接続が切れました。もう一度実行してください"
    stop "本番用が出ているので、確認用は送りません（config.json の stage を live にしてください）"
  }
fi

# 隣のフォルダに全部そろえてから入れ替える。途中で切れても、公開中のファイルは元のまま残る。
# 権限はロリポップの指定（フォルダ705、ファイル604）。wp-content は旧サイトの画像の控えなので引き継ぐ
tar -C "$from" --mode=u=rwX,g=,o=rX -czf - . | on_server "rm -rf $folder.new $folder.old && mkdir $folder.new && tar -C $folder.new -xzpf -" \
  || stop "送っている途中で失敗しました（公開中のファイルは元のままです）"
on_server "touch $folder.new/.rink-site && { [ ! -d $folder/wp-content ] || cp -al $folder/wp-content $folder.new/; } \
  && mv $folder $folder.old && mv $folder.new $folder && rm -rf $folder.old" || stop "新しいファイルへの入れ替えに失敗しました"
echo "::notice::ロリポップの $folder へ、${kind}を送りました"
