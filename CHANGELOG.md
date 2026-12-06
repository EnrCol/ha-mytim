# Changelog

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
