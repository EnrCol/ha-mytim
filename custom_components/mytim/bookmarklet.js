// MyTIM → Home Assistant. Run on https://mytim.tim.it after signing in.
// After manual MyTIM login, request a fresh session and hand it to the selected Home Assistant.
// When used without a configured receiver the bookmark offers manual copy instead.
(async () => {
  if (location.origin !== 'https://mytim.tim.it') { alert('Apri https://mytim.tim.it dopo il login e riprova.'); return; }
  const CLIENT = '017da076-4447-4b82-89df-10cf1c15471a';
  const REDIRECT = 'https://mytim.tim.it/login-token.html';
  const abc = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';
  const rnd = n => [...crypto.getRandomValues(new Uint8Array(n))].map(b => abc[b % 62]).join('');
  const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf)))
    .replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_');
  const verifier = rnd(128);
  const challenge = b64u(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
  const query = new URLSearchParams({
    response_type: 'code', client_id: CLIENT, redirect_uri: REDIRECT, scope: 'openid oob',
    prompt: 'none SSO', nonce: rnd(12), state: 'none', code_challenge: challenge,
    code_challenge_method: 'S256',
  });
  // Sandboxed without scripts: login-token.html loads but does not spend the code itself.
  const frame = document.createElement('iframe');
  frame.sandbox = 'allow-same-origin';
  frame.style.display = 'none';
  const started = Date.now();
  const landed = new Promise(resolve => {
    const poll = () => {
      let href = null;
      try { href = frame.contentWindow.location.href; } catch (e) { /* still on api.tim.it */ }
      if (href && href.startsWith(REDIRECT)) return resolve(new URL(href));
      if (Date.now() - started > 20000) return resolve(null);
      setTimeout(poll, 200);
    };
    poll();
  });
  frame.src = 'https://api.tim.it/auth/oauth/v2/authorize?' + query;
  document.body.appendChild(frame);
  const url = await landed;
  frame.remove();
  const code = url && url.searchParams.get('code');
  if (!code) { alert('TIM non ha concesso la sessione: rifai il login su MyTIM e riprova.'); return; }
  const resp = await fetch('https://api.tim.it/auth/oauth/v2/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
    body: new URLSearchParams({
      grant_type: 'authorization_code', code, redirect_uri: REDIRECT, client_id: CLIENT,
      code_verifier: verifier,
    }),
  });
  const tokens = await resp.json().catch(() => ({}));
  if (!resp.ok || !tokens.refresh_token) { alert('Scambio del codice rifiutato da TIM (HTTP ' + resp.status + ').'); return; }
  const receiver = /*__MYTIM_RECEIVER__*/ null;
  if (receiver) {
    location.replace(receiver + '#' + encodeURIComponent(tokens.refresh_token));
    return;
  }
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;inset:20% 10% auto;z-index:2147483647;background:#fff;color:#000;' +
    'padding:20px;border:2px solid #0033a1;border-radius:8px;font:15px sans-serif;box-shadow:0 8px 30px #0006';
  box.innerHTML = '<b>Codice di sessione per Home Assistant</b><p>Incollalo subito nel config flow MyTIM: ' +
    'scade con il primo rinnovo.</p><input readonly style="width:100%;font:14px monospace;padding:6px">' +
    '<p><button>Copia</button> <button>Chiudi</button></p>';
  const field = box.querySelector('input');
  field.value = tokens.refresh_token;
  const [copy, close] = box.querySelectorAll('button');
  copy.onclick = async () => { await navigator.clipboard.writeText(field.value); copy.textContent = 'Copiato'; };
  close.onclick = () => box.remove();
  document.body.appendChild(box);
  field.select();
})().catch(() => alert('Collegamento MyTIM non riuscito. Riapri MyTIM e riprova.'));
