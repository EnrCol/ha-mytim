# MyTIM per Home Assistant

Integrazione non ufficiale (non affiliata a TIM) per Home Assistant: fatture, PDF e credito SIM dell'area clienti MyTIM. La sessione resta attiva grazie al refresh token OAuth del portale: niente browser remoto, niente Chromium.

## Installazione
- HACS: aggiungi `https://github.com/EnrCol/ha-mytim` come repository personalizzato (tipo Integrazione), installa MyTIM e riavvia Home Assistant.
- Manuale: copia `custom_components/mytim` nella cartella `custom_components` di Home Assistant e riavvia.

## Come funziona (verificato il 2 dicembre 2026)
- Il login su `api.tim.it` ha un reCAPTCHA v2, quindi resta **manuale**: lo fai tu nel tuo browser.
- Dopo il login, il preferito chiede all'SSO del portale (`prompt=none SSO`, PKCE) una sessione nuova e la consegna alla tua istanza Home Assistant.
- Home Assistant usa subito quel token e poi lo ruota ogni 6 ore. L'access token dura 8 ore e ogni refresh genera un nuovo refresh token.
- Se TIM rifiuta il refresh, Home Assistant segnala la riautenticazione. Apri MyTIM dalla notifica e scegli **Ricollega dal browser**.
- I token stanno solo nello Store privato `.storage/mytim.session`, mai nei log.

## Collegamento
1. In Home Assistant apri **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → MyTIM → Accedi a MyTIM**.
2. Nella pagina guidata trascina **MyTIM → HA** nella barra dei preferiti. Si fa una sola volta per indirizzo Home Assistant. Su smartphone la pagina offre il pulsante per copiare il codice da usare come URL di un preferito.
3. Premi **Apri MyTIM e accedi**. Nella home autenticata di MyTIM, apri il preferito. Il browser torna a Home Assistant e completa il collegamento.
4. Se usi un altro dispositivo, apri il link **la pagina del preferito** sul secondo dispositivo, crea lo stesso preferito e usalo dopo il login. Quando richiesto, digita il codice di abbinamento di 8 caratteri visibile nella pagina guidata. Il codice dura 10 minuti e si usa una sola volta.

Il token passa nel fragment del browser, che Home Assistant rimuove subito dall'indirizzo prima di inviarlo alla propria API. Se il collegamento guidato non è disponibile, scegli **Inserisci il codice manualmente**. Crea un preferito usando come URL il contenuto di `tools/bookmarklet.url.txt`, eseguilo dopo il login su MyTIM e incolla il codice visualizzato nel campo di Home Assistant. Il [sorgente del preferito](custom_components/mytim/bookmarklet.js) è lo stesso per entrambi i percorsi.

## Sensori
- `sensor.mytim_sessione`: `attiva` / `api_rifiutata` / `errore`. Attributi: collegata il, durata della catena in ore, numero di rinnovi, scadenza del token, HTTP dell'API, ultimo errore.
- `sensor.mytim_ultimo_rinnovo`: timestamp dell'ultima rotazione.
- `MyTIM Ultima fattura …XYZ` (una per linea fissa): importo dell'ultima fattura. Attributi: numero, emissione, scadenza, periodo, stato e metodo di pagamento, fatture da pagare, storico delle ultime 12 e PDF.
- `MyTIM Credito …XYZ` (una per SIM): credito residuo, bonus, data di aggiornamento TIM.

Nei nomi delle entità compaiono solo le ultime 3 cifre della linea; gli unique_id usano un hash del numero.

## PDF delle fatture
La card `custom:mytim-invoice-card` viene registrata automaticamente. Mostra lo storico per anno, con apertura dei PDF nel visualizzatore integrato, download e archiviazione senza sovrascrivere i file esistenti. Se configurato, l'archivio usa il NAS; altrimenti usa la cartella media di Home Assistant.

Per una dashboard con riepilogo e comando di archiviazione separati:

```yaml
type: custom:mytim-invoice-card
entity: sensor.mytim_ultima_fattura_xyz
title: Storico fatture TIM
show_summary: false
show_archive: false
```

Sostituisci l'entità di esempio con quella della tua linea. Le opzioni sono facoltative: la card completa conserva il credito SIM e le azioni per singola fattura.

Dietro un reverse proxy con autenticazione (es. Cloudflare Access), apri Home Assistant e MyTIM nello stesso browser: l'abbinamento conserva la sessione del proxy e non segue redirect delle richieste contenenti il codice di sessione.

## API usate (verificate il 5 dicembre 2026)
| Dato | Chiamata |
|---|---|
| Linee | `GET /api/v6/consistenze` |
| Fatture | `GET /api/fatture/v2/{linea}/LST` |
| PDF | `POST /api/downloadFatturaPDF/{linea}` con `{anno, mese, numeroFattura}` |
| Credito | `GET /api/credito/{linea}` |

## Test
`python3 -m pytest tests` (servono `aiohttp` e `pytest`).

### Download PDF da smartphone

Dalla versione 0.5.3, l'integrazione usa un URL HA firmato temporaneo per Scarica PDF; il viewer resta locale e il metodo blob è mantenuto come fallback interno. [Note e collaudo](docs/mobile-pdf-beta.md).

## Ambito e manutenzione

Questa integrazione è considerata **completa**. Gli interventi futuri riguardano solo:

- bug e regressioni;
- modifiche del portale del fornitore;
- compatibilità con le nuove versioni di Home Assistant;
- funzionalità realmente utili a un numero significativo di utenti.

Non vengono accettate personalizzazioni per singoli casi o nuove opzioni di configurazione
che aumentano la complessità senza un beneficio generale. L'obiettivo è un'integrazione
affidabile e semplice da mantenere.
