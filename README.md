# MyTIM per Home Assistant

Integrazione sperimentale. Sul branch `feat/token-session` la sessione MyTIM resta attiva grazie al refresh token OAuth del portale: niente browser remoto, niente Chromium.

## Come funziona (verificato il 2 dicembre 2026)
- Il login su `api.tim.it` ha un reCAPTCHA v2, quindi resta **manuale**: lo fai tu nel tuo browser.
- Dopo il login, il bookmarklet chiede all'SSO del portale (`prompt=none SSO`, PKCE) una coppia di token nuova e mostra il refresh token.
- Home Assistant usa subito quel token e poi lo ruota ogni 6 ore. L'access token dura 8 ore e ogni refresh genera un nuovo refresh token.
- Se TIM rifiuta il refresh, parte il reauth: rifai il login e avvia di nuovo il bookmarklet.
- I token stanno solo nello Store privato `.storage/mytim.session`, mai nei log.

## Collegamento
1. Crea un segnalibro e come URL incolla il contenuto di `tools/bookmarklet.url.txt` (il sorgente leggibile è in `tools/bookmarklet.js`).
2. Accedi a https://mytim.tim.it. Non premere "Esci".
3. Nella home di MyTIM apri il segnalibro e copia il codice.
4. In Home Assistant: Impostazioni → Dispositivi e servizi → Aggiungi integrazione → MyTIM, poi incolla il codice.

## Sensori (prototipo)
- `sensor.mytim_sessione`: `attiva` / `api_rifiutata` / `errore`. Attributi: collegata il, durata della catena in ore, numero di rinnovi, scadenza del token, HTTP dell'API, ultimo errore.
- `sensor.mytim_ultimo_rinnovo`: timestamp dell'ultima rotazione.

Lo scopo del prototipo è misurare quanto dura la catena di refresh. Fatture e credito, già letti dal portale nella versione con browser, si possono riportare sulle API `api.tim.it` quando la sessione si dimostra stabile.

## Test
`python3 -m pytest tests` (servono `aiohttp` e `pytest`).

Gli script `session_probe.py`, `portal.py`, `probe_bridge.py` e `login_browser.sh` appartengono alla versione precedente con browser remoto.
