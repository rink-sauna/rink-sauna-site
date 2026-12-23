# ロリポップで公開するための仕組み

ページの編集は、これまでどおり `site/` だけで行います。`main` に入れると確認用サイトに出ます。了解をもらってから「Run workflow」を押すと、GitHub Actions が `release/build.py` で公開用のファイル一式を作り、試験に通ったらロリポップへ送ります。GitHub Pages の確認用サイトは `site/` をそのまま表示するので、検索に載らず、フォームも送信されず、計測もされません。

**2026年12月22日から、`main` に入れただけでは本番に出ません。** 本番に出す手順は次のとおりです。

1. `site/` を直して `main` に入れる。数分で、確認用サイト https://rink-sauna.github.io/rink-sauna-site/site/ に出る。
2. 代表に確認用サイトのURLを送り、見てもらう。確認用サイトは、URLを知っている人ならだれでも見られる。
3. 了解をもらったら、「Actions」→ 左の「ロリポップへの公開」→ 右の「Run workflow」→ 緑の「Run workflow」を押す。

**「Run workflow」を押すと、そのとき `main` にある物が全部、本番に出て、検索にも載ります。** 了解をもらっていない直しが `main` に混ざっていないかを、押す前に確かめてください。見せたくないページや控えのファイルは `main` に入れないでください（リポジトリもだれでも見られます）。

**2026年12月20日に、本番を切り替えました（「切り替える日」の残りは、6のフォームの試しと、7〜10）。**

出たかどうかは、GitHubの「Actions」→ 左の「ロリポップへの公開」で見られます。いちばん上（いちばん新しい）の回が緑なら出ています（黄色い三角の注意が付いていたら、その文も読みます）。赤なら出ておらず、サイトは前のままです。その回を開くと理由が出ているので、直して `main` に入れ、もう一度「Run workflow」を押します。ロリポップにつながらなかっただけなら、右の「Run workflow」→ 緑の「Run workflow」で送り直します。

| ファイル | 役割 |
|---|---|
| `build.py` | 公開用の一式を作る。検索の設定、旧URLの転送、フォームの送信、計測タグはここで足す。リンク切れ、どこからもリンクされていないページ、ページによる値段の食い違いがあると、理由を出して止まる |
| `config.json` | 確認用か本番用か（`stage`）、転送の種類、計測とreCAPTCHAの番号、検索に出る題名（`titles` に書いたページだけ） |
| `old-urls.csv` | 旧サイトのURLと行き先。直すと転送に反映される。`site` の列は `site/` の中での場所 |
| `public/` | 公開フォルダにそのまま入るもの（フォームの受付 `api/inquiry.php`、`robots.txt`、アイコン） |
| `setup.sh` | 初めて送る前の準備（SSHの鍵の登録と、フォームの設定）。パソコンから1回だけ使う |
| `server/` | `setup.sh` と `deploy.sh` が使う、ロリポップにつなぐ命令と、フォームの設定を写す道具。設定の見本もここにある。つなぐ命令で「cd: web: No such file or directory」と出たら、まだ何も実行されていないので、もう一度実行する |
| `deploy.sh` | ロリポップの `rink-site` フォルダへ送る（GitHubからも、パソコンからも使う）。ほかのフォルダには触れない。うまく送れないときは、5回まで自動でやり直す |
| `check_live.py` | 公開したサイトを外から開いて、旧URLの行き先や検索の設定を確かめる |
| `test/` | 公開前の試験（GitHub Actions の「公開前の試験」） |

宛先のアドレスや鍵は、このリポジトリに入れません（誰でも見られるため）。

## 見積もりの計測

見積もりの使われ方を、GA4（`config.json` の `gtag` の1つ目）に次の名前で記録する。部品は `public/assets/estimate-live.js` で、本番用だけに入る。選んだ条件・金額・フォームの内容は送らない。Google広告などの成果には数えない。

| 名前 | 数えるとき |
|---|---|
| `estimate_start` | 見積もりの条件を初めて変えた、または台数を足し引きした（何も変えずに下の2つをしたときも数える） |
| `estimate_save` | 「見積もり内容をコピー」か「この内容を印刷」を押した |
| `estimate_consult` | 「この見積もりを添えて相談する」を押した |
| `estimate_inquiry` | 見積もりを付けた問い合わせを受け付けた |

上の3つは、ページを1回開くごとに1回まで。`estimate_save` か `estimate_consult` のある人を「見積もりを取った人」と数える。ボタンの目印（`data-estimator`、`data-estimate-contact`、`data-copy-summary`、`data-print-estimate`、`data-inquiry-estimate-card`）の名前を変えるときは、部品も一緒に直す。

## 初めて公開するまで

1〜4はGitHubの設定を待たずに進められる。命令は、パソコンの Git Bash で、このリポジトリのフォルダから実行する。「アカウント」は、1の画面に出るSSHのアカウント。main に取り込む前は、先に `git switch claude/lolipop-launch` を実行する。取り込んだあとは、命令を使うたびに、先に `git switch main && git pull` を実行する（中身が古いと、古いページを送ったり、`check_live.py` が正しい転送を問題と言ったりする）。

1. **ロリポップの準備:** 先に「バックアップ」→「バックアップ管理画面」で、「Webサイト」と「データベース」の両方のバックアップを取る。次に「サーバーの管理・設定」→「SSH」→「SSHを有効にする」。続けて次を1回だけ実行し、聞かれたことに答える（アカウントとパスワードは、SSHの画面に出ている）。

   ```bash
   bash release/setup.sh
   ```

   このパソコンの鍵がロリポップに登録され、今のWordPressにあるフォームの宛先と鍵が、新しいフォームの設定（`rink-private/config.php`）に写る。WordPressは読むだけで、何も変えない。

2. **確認用を出す:** https://rink-sauna.com/rink-site/ で見られる（検索には載らない。今のサイトはそのまま）。

   ```bash
   rm -rf _public && PYTHONUTF8=1 python release/build.py && bash release/deploy.sh _public アカウント
   ```

3. **フォームを試す:** 確認用のフォームから、実際の問い合わせに近い長めの文章で送る。通知は、1で答えた「試し送り」の宛先だけに届く。自動返信は、フォームに入れたアドレスに届く。どちらも迷惑メールに入っていないかを見る（Gmailなら「メッセージのソースを表示」で、SPFが「PASS」かも見る）。続けて `test_to` を空（`''`）にする。空の間は、確認用から送っても、今のWordPressと同じ宛先に、お客様の問い合わせと同じ件名で届く。受付の人に伝えてから1件送り、届くことを確かめる。宛先や鍵を直すときは、ロリポップ！FTP で `rink-private` の `config.php` を開く（見本は `server/config.sample.php`）。
4. **確かめる:** `PYTHONUTF8=1 python release/check_live.py --folder`（転送や404のほか、広告の番号が付いた長い問い合わせが、ロリポップのWAFに止められないかも見る。メールは送られない）
5. **GitHubから自動で送られるようにする:** 次の2つを登録し、main に取り込んでから「Run workflow」を押す。「Actions」のその回の画面に「本番用を送りました」と出ることを確かめる。

   | 種類 | 名前 | 値 |
   |---|---|---|
   | Secrets | `LOLIPOP_SSH_USER` | SSHのアカウント |
   | Secrets | `LOLIPOP_SSH_KEY` | 1で作った `~/.ssh/rink-deploy` の中身 |

   リポジトリの「Settings」→「Secrets and variables」→「Actions」→「New repository secret」で、1つずつ登録する（共同作業者でもできる）。鍵の中身は、`clip < ~/.ssh/rink-deploy` でコピーできる。「Settings」が出ないときは、GitHubの公式の道具（GitHub CLI、https://cli.github.com/ ）で登録する。入れたら Git Bash を開き直し、先に `winpty gh auth login` でログインする。

   ```bash
   gh secret set LOLIPOP_SSH_USER --body アカウント
   gh secret set LOLIPOP_SSH_KEY < ~/.ssh/rink-deploy
   ```

ロリポップのWAF（攻撃を防ぐ機能）は、ふつうの文や広告のURLも、攻撃と見間違えて止めることがある（`R15 or R18 … W=3000`、英語の `select … from`、語句に `or` や `and` が入った広告のURLなど）。止められると、フォームは記号と空白を全角に整えて、自動でもう一度だけ送る（`assets/inquiry-live.js`）。通知の文の記号や空白が全角に変わっていたら、この形で届いた物。WAFを切る必要はない。

整えても止められたときは「受付結果を確認できませんでした」と出る。入力は画面に残り、メールでの相談を案内している。「送信を完了できませんでした」と出るときや、自動返信だけが届かないときは、`rink-private` の `error.log` に理由が残る（何も残っていなければ、迷惑メールに入ったか、アドレスの書き間違い）。

## 切り替える日

問い合わせの少ない夜に行う（切り替えをまたいで今のサイトを開いていた人のフォームは届かないため）。始める前に、次の2つを済ませる。

- ロリポップのユーザー専用ページにログインし、https://lolipop.jp/info/ にメンテナンスや障害がないことを見る。この画面が止まっている間は、切り替えることも、元に戻すこともできない。
- Search Console の「検索パフォーマンス」で、日別とページ別の数字を書き出して残す（あとで影響を比べるため）。

1. ロリポップの「バックアップ」→「バックアップ管理画面」で、「Webサイト」と「データベース」の両方のバックアップを取る（それぞれ24時間に1回しか取れない）。
2. WordPress側で増えた記事や変わった価格がないかを見て、あれば `site/` に反映する。**バレルサウナの本体価格は写さない**（WordPress側はキャンペーン特価のままで、`site/` の値段が正しい）。記事の番号は、WordPressのURL（`/news/番号/`）と同じにする。コラムのようにURLが番号でない記事は、`old-urls.csv` にも1行足す（今あるコラムの行にならう）。下書きや非公開の記事は5のあとで開けなくなるので、「ツール」→「エクスポート」→「すべてのコンテンツ」で保存しておく。
3. `config.json` の `stage` を `live` にして main に入れ、「Run workflow」を押して送られるのを待つ。GitHubから送る設定がまだなら、「初めて公開するまで」の2の命令で送る。**「本番用を送りました」と出たことを確かめてから**次へ進む（GitHubから送ったときは、Actions のその回の画面に出る）。確認用のまま5へ進むと、全部のページが検索から消える。
4. 旧サイトの画像のURLを残す。あわせて、`web` の直下にWordPress以外のファイル（ほかのサービスの確認用など）がないかを見る。5のあとは開けなくなるので、要る物は `release/public/` に入れて送り直す。

   ```bash
   bash release/server/ssh.sh アカウント 'mkdir -p rink-site/wp-content && cp -alfT wp-content/uploads rink-site/wp-content/uploads'
   bash release/server/ssh.sh アカウント 'ls -A'
   ```

5. ロリポップの「独自ドメイン設定」→ rink-sauna.com の「設定変更」で、公開（アップロード）フォルダを空欄から `rink-site` に変える。反映まで1時間ほどかかることがある。www.rink-sauna.com は、公式の説明では自動でそろう（6で確かめられる）。
6. `PYTHONUTF8=1 python release/check_live.py` で確かめる。`https://rink-sauna.com/contact/?gclid=test&utm_source=google` を開いてフォームから1件送り、通知と自動返信が届くことも確かめる。
7. Search Console の「サイトマップ」で `sitemap_index.xml` を送り、トップ・商品一覧・コラムの何本かを「URL検査」で確かめる。広告のリンク先やSNSのプロフィールが旧URLなら、新しいURLに直す。
8. **7日以内に**、問題がなく、WordPressに戻さないと決めてから、`config.json` の `redirect_status` を `301` にする。302のままでは、検索の評価が新しいURLへ移りにくい。301にしたあとで戻すと、転送を覚えた人のブラウザーで、開けないページが出るおそれがある。送ったら、6の `check_live.py` をもう一度動かす。
9. ロリポップのサポートが開いている日に（年末年始は1月5日から）、「サーバーの管理・設定」→「PHP設定」で rink-sauna.com を 8.3 に変え、フォームをもう一度試す（今のWordPressにも影響するので、切り替える前には変えない）。
10. 1か月ほどたったら、もう一度バックアップを取り、次の命令で古いWordPressを公開されない場所へ移す。切り替えたあとも、契約したときのロリポップのドメインで動き続け、自動更新は止まるため。

    ```bash
    bash release/server/ssh.sh アカウント 'mkdir ../old-wordpress && mv index.php xmlrpc.php wp-* ../old-wordpress/'
    ```

切り替えたあとの数週間は、検索の順位が上下することがある。Search Console の「ページ」にある「見つかりませんでした（404）」と、クリック数を見ておく。4週間ほどは、題名・大見出し・URLを大きく変えない（間違いや価格の直し、新しいお知らせはよい）。`old-urls.csv` の転送は、最低1年、できればずっと残す。GA4 の `contact_click`（「お問い合わせ」と書いたボタンなどを押した数）は、ボタンの言葉が変わったので減る。切り替えの前後で比べるのは、フォームの送信（`contact`）にする。

## 切り替えたあとの直し方

WordPressに書いても、サイトには出ない。`site/` を直して main に入れると確認用サイトに出て、「Run workflow」を押すと数分で本番に出る。間違えて出したときは、`git revert --no-edit コミットの番号 && git push` で取り消し、「Run workflow」を押すと、数分で前の形に戻る（2回に分けて入れた直しは、新しい方から順に番号を並べる）。

- **値段:** 同じ値段が、見積もりの値段表（トップ・費用見積・お問い合わせ）と選択欄、トップの「135万円」の形のカード、商品一覧、その商品のページ、ほかの商品のページのカードにある。今の値段（税別と税込）で `site/` を検索し、1つずつ直す（別の商品が同じ値段のこともあるので、まとめて置き換えない）。食い違いが残っていると `build.py` が場所を示して止まるが、文章の中に書いた値段までは見ない。キャンペーンで値引きするときは、値段表と「本体価格」は元の値段のままにし、割引後の値段を「キャンペーン価格（税別）」のような別の名前の枠で、本体価格のあとに足す。見積もりの画面は割引前の金額を出すので、そのことも画面に1行書く。
- **記事を足す:** 近い記事にならって番号のフォルダを足し、一覧にも足す（どこからもリンクされていないと `build.py` が止まる）。一覧の場所は記事の種類で違う。
  - お知らせ: `news/index.html` の一番上の「お知らせ」の欄
  - 導入事例: `stories/index.html` のデータ（`stories-data`）、最初に見えるカード、`<noscript>` の中
  - 施設紹介とコラム: `news/index.html` のデータ（`journal-data`）、最初に見えるカード、件数
- **急いで消す:** ロリポップ！FTP で、`rink-site` の中のそのページの `index.html` と、写真（`assets` と `wp-content/uploads` の両方）を消す。続けて `site/` からも消して送る（しないと、次に送ったときに戻る）。その記事へのリンクと、`old-urls.csv` のその記事の行も消す（残っていると `build.py` が止まる）。GitHubの過去の版には残る。
- **フォーム:** `assets/support.js`・`inquiry.php`・ページのフォームの部分を変えて送ったあとと、`rink-private` の `config.php` を直したあとは、すぐに1件試す（`config.php` は、記号を1つ書き落としただけでフォームが全部止まる）。

## 戻すとき・止めるとき

- **WordPressに戻す:** 5で変えた公開フォルダを空欄に戻す（9のあとなら、PHPも8.2に戻す。10のあとなら、先に `bash release/server/ssh.sh アカウント 'mv ../old-wordpress/* . && rmdir ../old-wordpress'` を実行する）。トップが開かない、フォームが届かないといった不具合が30分たっても直らないときが目安。**「ドメイン解除」は押さない**（メールアドレスが消える）。WordPressのファイルやデータベースを壊したときは、「バックアップ」→「バックアップ管理画面」の「復元」で、日時とフォルダを選んで戻す。戻したあとで確認用を出し直すときは、先にロリポップ！FTP で `rink-site` の `index.html` を消し、それから `config.json` の `stage` を `preview` にして main に入れる（先に消さないと、本番用を確認用で上書きしないように `deploy.sh` が止める）。
- **切り替える前に、準備をなかったことにする:** **切り替えたあとは行わない**（1行目で、公開中のサイトが消える）。WordPressに戻して取りやめるときは、WordPressのサイトが出ているのを確かめてから行う。上から順に行う。WordPressとメールには影響しない。GitHubの設定まで済んでいたら、先に次の項目で止める。

  ```bash
  bash release/server/ssh.sh アカウント 'rm -rf rink-site rink-site.new rink-site.old rink-private && ls -A'
  bash release/server/ssh.sh アカウント 'sed -i "/ rink-deploy$/d" ../.ssh/authorized_keys'
  rm ~/.ssh/rink-deploy ~/.ssh/rink-deploy.pub
  ```

  1行目で確認用とフォームの設定が消え、2行目と3行目でこのパソコンの鍵が外れる。最後に「サーバーの管理・設定」→「SSH」で、SSHを止めるか、パスワードを変える。
- **GitHubからの公開を止める:** 「Actions」→「ロリポップへの公開」→ 右上の「…」→「Disable workflow」。止めている間は「Run workflow」も押せず、前の回のやり直しもできない。もう動いている回は止まらないので、その回を開いて「Cancel workflow」を押す。再開するときは、「Enable workflow」のあとに「Run workflow」を押す（止めていた間に入れた物は、押すまで出ない）。
- **ロリポップで触らない物:** 戻す可能性がある間は、WordPressのファイルとデータベースを消さず、バックアップの「更新しない」も押さない（今は入り直せない）。「エラーページ変更」と「アクセス制限」（転送の設定が書き換わるおそれがある）、ライト・エコノミーへのプラン変更（SSHが使えず、公開できなくなる）はしない。

## 導入事例（microCMS）を取り込んだあと

`cms/build.py` が作る `_site/site` を、公開用の元にする。`release.yml` と `test/run.sh` の組み立ての前に `cms/build.py` を動かし、`release/build.py` に `--source _site/site` を付ける。`cms/build.py` には、変数 `MICROCMS_SERVICE_ID` と秘密の鍵 `MICROCMS_READ_KEY` が要る。microCMSで公開しただけではロリポップに送られないので、`stories.yml` の毎日の自動実行の設定も `release.yml` に移す（移すと、`main` にある了解前の直しも毎日本番に出るので、先に出し方を決める）。すぐに出したいときは「Run workflow」を押す。毎日の自動実行があると、GitHubに60日動きがないときに自動で止められ、「Run workflow」も押せなくなる。そのときは「Actions」→「ロリポップへの公開」の「Enable workflow」と「Run workflow」を押す。
