// 公開サイトで、見積もりの使われ方をGA4に記録する部品（release/build.py が、見積もりのあるページとフォームのあるページに読み込みを足す）。
// 送るのは操作の名前だけで、選んだ条件・金額・フォームに入れた内容は送らない。広告の成果に混ざらないよう、宛先はGA4だけにする。
(() => {
  const ga4 = document.currentScript.dataset.ga4;
  const record = name => window.gtag?.('event', name, { send_to: ga4 });

  const estimator = document.querySelector('[data-estimator]');
  if (estimator) {
    // 1回の表示で、同じ操作は1回だけ数える。条件を変えずにコピーや相談へ進んだときも、先に「始めた」を数える
    const done = new Set();
    const once = name => {
      if (done.has(name)) return;
      done.add(name);
      record(name);
    };
    const start = () => once('estimate_start');
    estimator.addEventListener('change', start);
    estimator.addEventListener('click', event => {
      const pressed = selector => event.target.closest(selector);
      if (pressed('[data-unit-add], [data-unit-duplicate], [data-unit-remove]')) start();
      if (pressed('[data-copy-summary], [data-print-estimate]')) { start(); once('estimate_save'); }
      if (pressed('[data-estimate-contact]')) { start(); once('estimate_consult'); }
    });
  }

  // 受け付けた時点で、フォームに見積もりが付いていたときだけ数える（support.js は、この合図のあとで見積もりの欄を閉じる）
  const attached = document.querySelector('[data-inquiry-estimate-card]');
  document.addEventListener('rink:inquiry-sent', () => {
    if (attached && !attached.hidden) record('estimate_inquiry');
  });
})();
