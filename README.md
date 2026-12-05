# MyTIM per Home Assistant

Integrazione non ufficiale (non affiliata a TIM) per Home Assistant: fatture, PDF e credito SIM dell'area clienti MyTIM. La sessione resta attiva grazie al refresh token OAuth del portale: niente browser remoto, niente Chromium.

## Installazione
- HACS: aggiungi `https://github.com/EnrCol/ha-mytim` come repository personalizzato (tipo Integrazione), installa MyTIM e riavvia Home Assistant.
- Manuale: copia `custom_components/mytim` nella cartella `custom_components` di Home Assistant e riavvia.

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

## Sensori
- `sensor.mytim_sessione`: `attiva` / `api_rifiutata` / `errore`. Attributi: collegata il, durata della catena in ore, numero di rinnovi, scadenza del token, HTTP dell'API, ultimo errore.
- `sensor.mytim_ultimo_rinnovo`: timestamp dell'ultima rotazione.
- `MyTIM Ultima fattura …XYZ` (una per linea fissa): importo dell'ultima fattura. Attributi: numero, emissione, scadenza, periodo, stato e metodo di pagamento, fatture da pagare, storico delle ultime 12 e PDF.
- `MyTIM Credito …XYZ` (una per SIM): credito residuo, bonus, data di aggiornamento TIM.

Nei nomi delle entità compaiono solo le ultime 3 cifre della linea; gli unique_id usano un hash del numero.

## PDF delle fatture
Il PDF dell'ultima fattura viene archiviato una sola volta in `<media>/mytim/linea_XXXX/TIM_<numero>.pdf` e si apre da Media → Local media → mytim. Il file non viene mai sovrascritto.

## API usate (verificate il 5 dicembre 2026)
| Dato | Chiamata |
|---|---|
| Linee | `GET /api/v6/consistenze` |
| Fatture | `GET /api/fatture/v2/{linea}/LST` |
| PDF | `POST /api/downloadFatturaPDF/{linea}` con `{anno, mese, numeroFattura}` |
| Credito | `GET /api/credito/{linea}` |

## Test
`python3 -m pytest tests` (servono `aiohttp` e `pytest`).
