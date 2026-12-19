# ロリポップで公開するための仕組み

ページの編集は、これまでどおり `site/` だけで行います。`release/build.py` が `site/` から公開用のファイル一式を作り、GitHub Actions がロリポップへ送ります。GitHub Pages の確認用サイトは `site/` をそのまま表示するので、検索に載らず、フォームも送信されず、計測もされません。

公開を始めたあとは、`main` に入れた物がそのまま本番に出て、検索にも載ります。**了解待ちのページや控えのファイルは `site/` に入れないでください。**

| ファイル | 役割 |
|---|---|
| `build.py` | 公開用の一式を作る。検索の設定、旧URLの転送、フォームの送信、計測タグはここで足す。リンク切れや、どこからもリンクされていないページがあると、理由を出して止まる |
| `config.json` | 確認用か本番用か（`stage`）、転送の種類、計測とreCAPTCHAの番号、検索に出る題名（`titles` に書いたページだけ） |
| `old-urls.csv` | 旧サイトのURLと行き先。直すと転送に反映される。`site` の列は `site/` の中での場所 |
| `public/` | 公開フォルダにそのまま入るもの（フォームの受付 `api/inquiry.php`、`robots.txt`、アイコン） |
| `server/` | ロリポップに手で置く設定の見本と、SSHの接続先を確かめる鍵 |
| `deploy.sh` | ロリポップの `rink-site` フォルダへ送る（GitHubからも、パソコンからも使う）。ほかのフォルダには触れない |
| `check_live.py` | 公開したサイトを外から開いて、旧URLの行き先や検索の設定を確かめる |
| `test/` | 公開前の試験（GitHub Actions の「公開前の試験」） |

宛先のアドレスや鍵は、このリポジトリに入れません（誰でも見られるため）。

## 初めて公開するまで

1〜4はGitHubの設定を待たずに進められる。命令は、パソコンの Git Bash で、このリポジトリのフォルダから実行する。「アカウント」は、1の画面に出るSSHのアカウント。main に取り込む前は、先に `git switch claude/lolipop-launch` を実行する。

1. **ロリポップのSSH:** 「サーバーの管理・設定」→「SSH」→「SSHを有効にする」。公開鍵を登録する欄は画面にないので、表示されたアカウントとパスワードを使い、次を1回だけ実行する。

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/rink-deploy -N ""
   ssh-copy-id -i ~/.ssh/rink-deploy.pub -p 2222 -o UserKnownHostsFile=release/server/known_hosts アカウント@ssh.lolipop.jp
   ```

2. **確認用を出す:** https://rink-sauna.com/rink-site/ で見られる（検索には載らない。今のサイトはそのまま）。

   ```bash
   rm -rf _public && PYTHONUTF8=1 python release/build.py && bash release/deploy.sh _public アカウント
   ```

3. **フォームの設定:** ロリポップ！FTP で `rink-private` フォルダに `config.php` を置く（見本は `server/config.sample.php`）。確認用のフォームから、実際の問い合わせに近い長めの文章で送り、`test_to` に届くことを確かめる。
4. **確かめる:** `PYTHONUTF8=1 python release/check_live.py --folder`
5. **GitHubから自動で送る:** main に取り込み、次の3つを登録する。`RINK_DEPLOY` を登録するまで、GitHubからは何も送られない。登録したあとは、main に入れるたびに送られる（手で送り直すときは「Actions」→「ロリポップへの公開」→「Run workflow」）。

   | 種類 | 名前 | 値 |
   |---|---|---|
   | Secrets | `LOLIPOP_SSH_USER` | SSHのアカウント |
   | Secrets | `LOLIPOP_SSH_KEY` | 1で作った `~/.ssh/rink-deploy` の中身 |
   | Variables | `RINK_DEPLOY` | `on` |

   リポジトリの所有者は、「Settings」→「Secrets and variables」→「Actions」で登録する。「Settings」が出ない共同作業者は、GitHubの公式の道具（GitHub CLI、https://cli.github.com/ ）で登録する。入れたら Git Bash を開き直し、先に `winpty gh auth login` でログインする。

   ```bash
   gh secret set LOLIPOP_SSH_USER --body アカウント
   gh secret set LOLIPOP_SSH_KEY < ~/.ssh/rink-deploy
   gh variable set RINK_DEPLOY --body on
   ```

フォームで「受付結果を確認できませんでした」と出て届かないときは、ロリポップのWAF（攻撃を防ぐ機能）が止めていることがある。「セキュリティ」→「WAF設定」で rink-sauna.com を一時的に無効にし、10分後に同じ内容で届けば、それが原因。**確かめたら必ず有効に戻し**、日時・URL・内容を添えてロリポップのサポートに相談する。

## 切り替える日

問い合わせの少ない夜に行う（切り替えをまたいで今のサイトを開いていた人のフォームは届かないため）。始める前に、次の2つを済ませる。

- ロリポップのユーザー専用ページにログインし、https://lolipop.jp/info/ にメンテナンスや障害がないことを見る。この画面が止まっている間は、切り替えることも、元に戻すこともできない。
- Search Console の「検索パフォーマンス」で、日別とページ別の数字を書き出して残す（あとで影響を比べるため）。

1. ロリポップの「バックアップ」→「バックアップ管理画面」で、「Webサイト」と「データベース」の両方のバックアップを取る（それぞれ24時間に1回しか取れない）。
2. WordPress側で増えた記事や変わった価格がないかを見て、あれば `site/` に反映する。
3. `config.json` の `stage` を `live` にして main に入れ、Actions が終わるのを待つ。GitHubから送る設定がまだなら、「初めて公開するまで」の2の命令で送る。**「本番用を送りました」と出たことを確かめてから**次へ進む（GitHubから送ったときは、Actions のその回の画面に出る）。確認用のまま5へ進むと、全部のページが検索から消える。
4. 旧サイトの画像のURLを残す。あわせて、同じつなぎ方の `ls -A web` で、`web` の直下にWordPress以外のファイル（ほかのサービスの確認用など）がないかを見る。5のあとは開けなくなるので、要る物は `release/public/` に入れて送り直す。

   ```bash
   ssh -i ~/.ssh/rink-deploy -p 2222 -o UserKnownHostsFile=release/server/known_hosts アカウント@ssh.lolipop.jp \
     'mkdir -p web/rink-site/wp-content && cp -alfT web/wp-content/uploads web/rink-site/wp-content/uploads'
   ```

5. ロリポップの「独自ドメイン設定」→ rink-sauna.com の「設定変更」で、公開（アップロード）フォルダを空欄から `rink-site` に変える。反映まで1時間ほどかかることがある。www.rink-sauna.com は、公式の説明では自動でそろう（6で確かめられる）。
6. `PYTHONUTF8=1 python release/check_live.py` で確かめる。`https://rink-sauna.com/contact/?gclid=test&utm_source=google` を開いてフォームから1件送り、通知と自動返信が届くことも確かめる。
7. Search Console の「サイトマップ」で `sitemap_index.xml` を送り、トップ・商品一覧・コラムの何本かを「URL検査」で確かめる。広告のリンク先やSNSのプロフィールが旧URLなら、新しいURLに直す。
8. **7日以内に**、問題がなく、WordPressに戻さないと決めてから、`config.json` の `redirect_status` を `301` にする。302のままでは、検索の評価が新しいURLへ移りにくい。301にしたあとで戻すと、転送を覚えた人のブラウザーで、開けないページが出るおそれがある。送ったら、6の `check_live.py` をもう一度動かす。
9. ロリポップのサポートが開いている日に（年末年始は1月5日から）、「サーバーの管理・設定」→「PHP設定」で rink-sauna.com を 8.3 に変え、フォームをもう一度試す（今のWordPressにも影響するので、切り替える前には変えない）。
10. 1か月ほどたったら、もう一度バックアップを取り、4と同じつなぎ方で `mkdir old-wordpress && mv web/index.php web/xmlrpc.php web/wp-* old-wordpress/` を実行して、古いWordPressを公開されない場所へ移す。切り替えたあとも、契約したときのロリポップのドメインで動き続け、自動更新は止まるため。

切り替えたあとの数週間は、検索の順位が上下することがある。Search Console の「ページ」にある「見つかりませんでした（404）」と、クリック数を見ておく。4週間ほどは、題名・大見出し・URLを大きく変えない（間違いや価格の直し、新しいお知らせはよい）。`old-urls.csv` の転送は、最低1年、できればずっと残す。GA4 の `contact_click`（「お問い合わせ」と書いたボタンなどを押した数）は、ボタンの言葉が変わったので減る。切り替えの前後で比べるのは、フォームの送信（`contact`）にする。

## 戻すとき・止めるとき

- **WordPressに戻す:** 5で変えた公開フォルダを空欄に戻す。トップが開かない、フォームが届かないといった不具合が30分たっても直らないときが目安。**「ドメイン解除」は押さない**（メールアドレスが消える）。戻したあとで確認用を出し直すときは、先にロリポップ！FTP で `rink-site` の `index.html` を消す（本番用を確認用で上書きしないように、`deploy.sh` が止めるため）。
- **GitHubからの公開を止める:** 「Actions」→「ロリポップへの公開」→ 右上の「…」→「Disable workflow」。止めている間は、前の回のやり直しもできない。
- **ロリポップで触らない物:** 戻す可能性がある間は、WordPressのファイルとデータベースを消さず、バックアップの「更新しない」も押さない（今は入り直せない）。「エラーページ変更」（転送の設定が書き換わる）と、ライト・エコノミーへのプラン変更（SSHが使えず、公開できなくなる）もしない。

## 導入事例（microCMS）を取り込んだあと

`cms/build.py` が作る `_site/site` を、公開用の元にする。`release.yml` と `test/run.sh` の組み立ての前に `cms/build.py` を動かし、`release/build.py` に `--source _site/site` を付ける。
