# Changelog

## 0.6.0b1

- Card uguale nelle quattro integrazioni utenze: titolo "Bollette · <fornitore>", date GG/MM/AAAA, numero fattura visibile, pulsante "Archivia PDF mancanti", "1 fattura" al singolare, card presente in "Aggiungi card". La versione della card si aggiorna da sola.
- Azione `download_invoices` uniforme: account e numero fattura facoltativi; la risposta indica PDF salvati, già presenti e non scaricati.
- README: sezione "Ambito e manutenzione".
- Lo storico fatture (`storico`) non viene più salvato nel database del recorder.
- Aggiunti LICENSE, CI e diagnostica.

## 0.5.3

- Download PDF con URL HA firmato, fallback blob interno e timeout.

## 0.5.2
- Abbinamento browser: conserva i cookie del reverse proxy nelle richieste sullo stesso origin e non segue redirect, anche dietro Cloudflare Access; registra gli endpoint all’avvio, senza attendere un nuovo config flow.
- Storico fatture allineato ad ATS/Contarina; `show_summary: false` e `show_archive: false` evitano i riepiloghi e i comandi duplicati nelle dashboard. Mantiene i pulsanti PDF e archiviazione per singola fattura.

## 0.5.1
- Corretta la scadenza della sessione: archiviare una fattura (azione `mytim.download_invoices` o pulsante della card) riprogrammava il rinnovo del token di 6 ore. Con l'automazione delle 07:30 il token di accesso (8 ore) scadeva prima del rinnovo e TIM rifiutava poi il token di rinnovo (HTTP 401).
- L'archiviazione aggiorna le entità senza toccare la pianificazione del rinnovo.
- Controllo indipendente ogni 10 minuti: se il token di accesso scade entro 2 ore la sessione viene rinnovata subito, qualunque cosa sia successa alla pianificazione.
- Nome e descrizione dell'azione `mytim.download_invoices` in italiano e inglese.

## 0.5.0
- Card `custom:mytim-invoice-card` inclusa e registrata automaticamente: credito delle SIM, ultima fattura e storico per anno con **Apri** (visualizzatore pdf.js incluso, nessun CDN), **Scarica** e **Archivia**.
- Azione `mytim.download_invoices` (numero facoltativo): archivia i PDF mancanti senza mai sovrascrivere.
- Archivio NAS come per le altre utenze: voce `mytim` in `archivio_bollette.json` con radice sotto `/share` e marcatore `.ha-invoice-archive`; senza configurazione i PDF vanno in `<media>/mytim/ANNO/`.
- Aprire una fattura dalla card la archivia.
- Nomi dei file come nell'archivio esistente: `ANNO/AAAA-MM-GG-bolletta-tim-<numero>.pdf`.
- Lo storico espone `anno`, `pdf_disponibile` e `archiviata`; il PDF dell'ultima fattura non viene più scaricato automaticamente a ogni aggiornamento.
- Icona dell'integrazione (disegno originale, non il marchio TIM).

## 0.4.2
- Collegamento dal browser anche dietro un proxy HTTPS non configurato in Home Assistant (per esempio un tunnel Cloudflare verso `http://host:8123`): l'origine della pagina viene confrontata con l'host della richiesta e con gli URL configurati in Home Assistant, senza richiedere lo stesso schema. Prima la consegna della sessione veniva rifiutata (HTTP 403).

## 0.4.1
- Primo accesso guidato con il preferito MyTIM → HA già pronto da trascinare, login manuale su TIM e ritorno automatico a Home Assistant.
- Abbinamento monouso di 8 caratteri per usare un altro dispositivo.
- Notifica per la sessione scaduta e riconnessione con lo stesso preferito. Rimane disponibile l'inserimento manuale.

## 0.4.0 — 2026-12-05
Prima versione pubblicata. Riscrittura completa rispetto al prototipo con browser remoto.

### Sessione
- Login manuale su MyTIM (il reCAPTCHA resta manuale), poi un bookmarklet ottiene dall'SSO del portale (`prompt=none SSO`, PKCE) un refresh token da incollare nel config flow.
- Home Assistant ruota il refresh token ogni 6 ore (l'access token dura 8 ore) e lo salva solo nello Store privato `.storage/mytim.session`, mai nei log.
- Se TIM rifiuta il refresh parte il reauth con lo stesso bookmarklet.
- Collaudata su HA di test: oltre 72 ore e 13 rinnovi consecutivi senza nuovi login.

### Dati
- Linee (`/api/v6/consistenze`), fatture delle linee fisse (`/api/fatture/v2/{linea}/LST`), PDF dell'ultima fattura (`/api/downloadFatturaPDF/{linea}`), credito delle SIM (`/api/credito/{linea}`).
- Sensori: sessione, ultimo rinnovo, ultima fattura per ogni linea fissa (con storico delle ultime 12), credito per ogni SIM.
- Il PDF dell'ultima fattura viene archiviato una sola volta in `<media>/mytim/linea_XXXX/` e si apre dal Media browser.
- Nei nomi delle entità compaiono solo le ultime 3 cifre della linea; gli unique_id usano un hash del numero.

### Rimosso
- Browser remoto (Chromium, noVNC, Xvfb), bridge su socket Unix e script `session_probe.py`, `portal.py`, `probe_bridge.py`, `login_browser.sh`.
