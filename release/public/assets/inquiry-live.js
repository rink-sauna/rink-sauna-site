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

  // 送信できたときだけ、GA4に「contact」を記録する（今のサイトと同じ名前）
  document.addEventListener('rink:inquiry-sent', () => window.gtag?.('event', 'contact'));
})();
