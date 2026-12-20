#!/usr/bin/env bash
# 組み立てたファイルを、ロリポップの新サイト用フォルダへ送る。GitHub Actions からも、パソコンの Git Bash からも使う。
#   bash release/deploy.sh <組み立てたフォルダ> <SSHのアカウント>
# 書き換えるのは config.json の folder だけ。WordPressや他のサイトのファイルには触れない。
set -euo pipefail
from=$1 account=$2
folder=$(sed -n 's/.*"folder": *"\([^"]*\)".*/\1/p' release/config.json)
stop() { echo "::error::$1"; exit 1; }

[[ $folder =~ ^rink-[a-z0-9]+$ && $folder != rink-private ]] || stop "送り先のフォルダ名が正しくありません: $folder"
[[ -f $from/index.html && -f $from/.htaccess && -f $from/api/inquiry.php ]] || stop "組み立てたファイルがそろっていません: $from"

# 切り替えたあとに確認用を送ると、全部のページが検索から消えてしまうので止める
kind=本番用 allowed=: preview='content="noindex,nofollow"'
if grep -q "$preview" "$from/index.html"; then
  kind=確認用 allowed="[ ! -f $folder/index.html ] || grep -q '$preview' $folder/index.html"
fi

# サーバーですること。つなぐたびに一時的な失敗に当たりうるので、1回の接続で全部済ませる。
# ・前の回が入れ替えの途中で切れていたら、先に元へ戻す
# ・初回は空のフォルダを作り、目印を置く。目印がなくて中身のあるフォルダは、別の物なので触らない
# ・隣のフォルダに全部そろえてから入れ替える。途中で切れても、公開中のファイルは元のまま残る
# ・wp-content は旧サイトの画像の控えなので引き継ぐ
job="[ -e $folder ] || [ ! -e $folder.old ] || mv $folder.old $folder || exit 6
mkdir -p $folder rink-private && chmod 700 rink-private || exit 5
[ -f $folder/.rink-site ] || [ -z \"\$(ls -A $folder)\" ] || exit 3
touch $folder/.rink-site || exit 5
$allowed || exit 4
rm -rf $folder.new $folder.old && mkdir $folder.new && tar -C $folder.new -xzpf - || exit 5
touch $folder.new/.rink-site && { [ ! -d $folder/wp-content ] || cp -al $folder/wp-content $folder.new/; } || exit 6
mv $folder $folder.old && { mv $folder.new $folder || { mv $folder.old $folder; exit 6; }; } || exit 6
rm -rf $folder.old || :"

# 権限はロリポップの指定（フォルダ705、ファイル604）
pack=$(mktemp)
trap 'rm -f "$pack"' EXIT
tar -C "$from" --mode=u=rwX,g=,o=rX -czf "$pack" .

for try in 1 2 3 4 5; do
  code=0
  bash release/server/ssh.sh "$account" "$job" < "$pack" || code=$?
  case $code in
    0) echo "::notice::ロリポップの $folder へ、${kind}を送りました"; exit ;;
    3) stop "$folder に別のファイルが入っているので、送っていません" ;;
    4) stop "本番用が出ているので、確認用は送りません（config.json の stage を live にしてください）" ;;
    5) why="送っている途中で失敗しました" ;;
    6) why="新しいファイルへの入れ替えに失敗しました" ;;
    75) why="ロリポップの中のフォルダが見えませんでした" ;;
    *) why="ロリポップにつながらないか、途中で切れました" ;;
  esac
  echo "${try}回目: $why"
  [[ $try == 5 ]] || sleep 20
done
stop "$why。公開中のファイルは元のままです。しばらくしてから、もう一度送ってください"
