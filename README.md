# MyTIM per Home Assistant

Integrazione sperimentale per la sessione MyTIM, le fatture del fisso, il PDF dell'ultima fattura e il credito residuo della SIM.

- `custom_components/mytim/` contiene il componente Home Assistant.
- `session_probe.py`, `portal.py` e `probe_bridge.py` gestiscono la lettura del portale da un profilo Chromium dedicato.
- `login_browser.sh` avvia il browser per l'accesso manuale.

Su HA Test il componente comunica con il bridge tramite socket Unix. I percorsi di avvio e archiviazione sono quelli dell'ambiente CT190.

Fatture, PDF e credito sono stati verificati con pagine di prova. Il login e il riuso della sessione con un account reale sono ancora in collaudo.
