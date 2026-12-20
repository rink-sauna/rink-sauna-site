// 公開サイトのお問い合わせフォームだけで使う部品（release/build.py が読み込みを足す）。
(() => {
  const key = document.currentScript.dataset.siteKey;
  const form = document.querySelector('[data-inquiry-form]');
  let loading;

  // reCAPTCHAは、フォームに触れた人にだけ読み込む
  function load() {
    return loading ??= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://www.google.com/recaptcha/api.js?render=' + key;
      script.onload = () => grecaptcha.ready(resolve);
      script.onerror = () => { loading = null; reject(new Error('reCAPTCHA')); };
      document.head.append(script);
    });
  }
  form.addEventListener('focusin', () => load().catch(() => {}), { once: true });

  // 送信の直前に support.js が呼ぶ。8秒待っても確認できないときは空のまま送り、サーバー側で判断する
  window.rinkInquiryToken = () => Promise.race([
    load().then(() => grecaptcha.execute(key, { action: 'inquiry' })),
    new Promise(resolve => setTimeout(resolve, 8000, '')),
  ]).catch(() => '');

  // ロリポップのWAF（攻撃を防ぐ機能）が、ふつうの文や広告のURLを攻撃と見間違えて止めたときに、support.js が呼ぶ。
  // 記号と空白を全角に整えた写しを返し、それを一度だけ送り直す。受付では元に戻さないので、WAFの守りは弱まらない。
  // URLはなるべくそのまま残し、半角の記号を表す %20 などと + だけを _ にする。
  // 見積もりの1行目「Rink SAUNA 導入の見積り相談」は、転記の道具（Rink Desk）が文字のまま照合するので変えない。
  const tidy = text => text.replace(/^Rink SAUNA |https?:\/\/\S+|[ -+/:-?[-^`{-~]/g, part => part[1]
    ? part.replace(/%[0-7][0-9a-f]|\+/gi, '_')
    : String.fromCharCode(part === ' ' ? 0x3000 : part.charCodeAt() + 0xFEE0));
  window.rinkInquiryTidy = data => Object.fromEntries(Object.entries(data).map(([name, value]) =>
    [name, typeof value !== 'string' || name === 'email' || name === 'token' ? value : tidy(value)]));

  // 受け付けたときだけ、GA4の「contact」と、広告の成果（GTMの「フォームの送信」がきっかけのタグ）を1回ずつ記録する。
  // ボタンを押しただけの合図はGTMへ渡さない。渡すと、失敗ややり直しも成果に数えられてしまう。
  form.addEventListener('submit', event => event.stopPropagation());
  document.addEventListener('rink:inquiry-sent', () => {
    window.gtag?.('event', 'contact');
    (window.dataLayer ||= []).push({ event: 'gtm.formSubmit', 'gtm.element': form, 'gtm.triggers': '' });
  });
})();
