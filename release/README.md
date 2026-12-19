# ロリポップで公開するための仕組み

ページの編集は、これまでどおり `site/` だけで行います。`release/build.py` が `site/` から公開用のファイル一式を作り、GitHub Actions がロリポップへ送ります。GitHub Pages の確認用サイトは `site/` をそのまま表示するので、検索に載らず、フォームも送信されず、計測もされません。

公開を始めたあとは、`main` に入れた物がそのまま本番に出て、検索にも載ります。**了解待ちのページや控えのファイルは `site/` に入れないでください。**

| ファイル | 役割 |
|---|---|
| `build.py` | 公開用の一式を作る。検索の設定、旧URLの転送、フォームの送信、計測タグはここで足す。リンク切れや、どこからもリンクされていないページがあると、理由を出して止まる |
| `config.json` | 確認用か本番用か（`stage`）、転送の種類、計測とreCAPTCHAの番号、トップの題名 |
| `old-urls.csv` | 旧サイトのURLと行き先。直すと転送に反映される。`site` の列は `site/` の中での場所 |
| `public/` | 公開フォルダにそのまま入るもの（フォームの受付 `api/inquiry.php`、`robots.txt`、アイコン） |
| `server/` | ロリポップに手で置く設定の見本と、SSHの接続先を確かめる鍵 |
| `deploy.sh` | ロリポップの `rink-site` フォルダへ送る。ほかのフォルダには触れない |
| `check_live.py` | 公開したサイトを外から開いて、旧URLの行き先や検索の設定を確かめる |
| `test/` | 公開前の試験（GitHub Actions の「公開前の試験」） |

宛先のアドレスや鍵は、このリポジトリに入れません（誰でも見られるため）。

## 初めて公開するまで

1. **main に取り込む。** `RINK_DEPLOY` を設定するまで、本番には何も起きない。
2. **ロリポップのSSH:** 「サーバーの管理・設定」→「SSH」→「SSHを有効にする」。公開鍵を登録する欄は画面にないので、表示されたアカウントとパスワードを使い、パソコンの Git Bash から、このリポジトリのフォルダで次を1回だけ実行する。

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/rink-deploy -N ""
   ssh-copy-id -i ~/.ssh/rink-deploy.pub -p 2222 -o UserKnownHostsFile=release/server/known_hosts アカウント@ssh.lolipop.jp
   ```

3. **GitHub（リポジトリの所有者だけができる）:** 「Settings」→「Secrets and variables」→「Actions」で、Secrets に `LOLIPOP_SSH_USER`（SSHのアカウント）と `LOLIPOP_SSH_KEY`（2で作った `rink-deploy` の中身）、Variables に `RINK_DEPLOY`（値は `on`）を登録する。
4. **確認用を出す:** 「Actions」→「ロリポップへの公開」→「Run workflow」。https://rink-sauna.com/rink-site/ で見られる（検索には載らない。今のサイトはそのまま）。
5. **フォームの設定:** ロリポップ！FTP で `rink-private` フォルダに `config.php` を置く（見本は `server/config.sample.php`）。確認用のフォームから、実際の問い合わせに近い長めの文章で送り、`test_to` に届くことを確かめる。
6. **確かめる:** `python3 release/check_live.py --folder`

フォームで「受付結果を確認できませんでした」と出て届かないときは、ロリポップのWAF（攻撃を防ぐ機能）が止めていることがある。「セキュリティ」→「WAF設定」で rink-sauna.com を一時的に無効にし、10分後に同じ内容で届けば、それが原因。**確かめたら必ず有効に戻し**、日時・URL・内容を添えてロリポップのサポートに相談する。

## 切り替える日

問い合わせの少ない夜に行う（切り替えをまたいで今のサイトを開いていた人のフォームは届かないため）。

1. ロリポップの「バックアップ」→「バックアップ管理画面」で、「Webサイト」と「データベース」の両方のバックアップを取る（それぞれ24時間に1回しか取れない）。
2. WordPress側で増えた記事や変わった価格がないかを見て、あれば `site/` に反映する。
3. `config.json` の `stage` を `live` にして main に入れ、Actions が終わるのを待つ。
4. 旧サイトの画像のURLを残すため、SSHで `mkdir -p web/rink-site/wp-content && cp -alfT web/wp-content/uploads web/rink-site/wp-content/uploads` を実行する。
5. ロリポップの「独自ドメイン設定」→ rink-sauna.com の「設定変更」で、公開（アップロード）フォルダを空欄から `rink-site` に変える。反映まで1時間ほどかかることがある。www.rink-sauna.com は、公式の説明では自動でそろう（6で確かめられる）。
6. `python3 release/check_live.py` で確かめる。`https://rink-sauna.com/contact/?gclid=test&utm_source=google` を開いてフォームから1件送り、通知と自動返信が届くことも確かめる。
7. 数日して問題がなければ、`config.json` の `redirect_status` を `301` にする。同じころ、「サーバーの管理・設定」→「PHP設定」で rink-sauna.com を 8.3 に変え、フォームをもう一度試す（今のWordPressにも影響するので、切り替える前には変えない）。
8. WordPressに戻さないと決めたら（1か月ほどあと）、もう一度バックアップを取り、SSHで `mkdir old-wordpress && mv web/index.php web/xmlrpc.php web/wp-* old-wordpress/` を実行して、古いWordPressを公開されない場所へ移す。切り替えたあとも、契約したときのロリポップのドメインで動き続け、自動更新は止まるため。

## 戻すとき・止めるとき

- **WordPressに戻す:** 5で変えた公開フォルダを空欄に戻す。**「ドメイン解除」は押さない**（メールアドレスが消える）。
- **GitHubからの公開を止める:** 「Actions」→「ロリポップへの公開」→ 右上の「…」→「Disable workflow」。止めている間は、前の回のやり直しもできない。
- **ロリポップで触らない物:** 戻す可能性がある間は、WordPressのファイルとデータベースを消さず、バックアップの「更新しない」も押さない（今は入り直せない）。「エラーページ変更」（転送の設定が書き換わる）と、ライト・エコノミーへのプラン変更（SSHが使えず、公開できなくなる）もしない。

## 導入事例（microCMS）を取り込んだあと

`cms/build.py` が作る `_site/site` を、公開用の元にする。`release.yml` と `test/run.sh` の組み立ての前に `cms/build.py` を動かし、`release/build.py` に `--source _site/site` を付ける。
