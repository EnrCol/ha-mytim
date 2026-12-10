// MyTIM invoice card: SIM credit, fixed-line invoices, open / download / archive.
// PDFs are fetched with the Home Assistant session (fetchWithAuth) and rendered with the bundled pdf.js:
// no CDN, no public file URL.
class MyTimInvoiceCard extends HTMLElement {
  setConfig(config) {
    for (const key of ["entity", "credit_entity"]) {
      if (config[key] !== undefined && (typeof config[key] !== "string" || !config[key].startsWith("sensor."))) {
        throw new Error("MyTIM: " + key + " deve essere un sensore");
      }
    }
    this._config = config;
    this._lastSignature = undefined;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }

  static getStubConfig() {
    return {};
  }

  _find(hass, metric, explicit) {
    if (explicit) return hass.states[explicit] ? [explicit] : [];
    return Object.keys(hass.states || {}).filter(
      (id) => id.startsWith("sensor.") && hass.states[id]?.attributes?.mytim_metric === metric
    ).sort();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const invoiceIds = this._find(hass, "invoices", this._config.entity);
    const creditIds = this._config.show_summary === false || this._config.show_credit === false ? [] : this._find(hass, "credit", this._config.credit_entity);
    const signature = JSON.stringify([
      invoiceIds.map((id) => [id, hass.states[id]?.state, hass.states[id]?.attributes?.storico]),
      creditIds.map((id) => [id, hass.states[id]?.state, hass.states[id]?.attributes?.bonus,
        hass.states[id]?.attributes?.aggiornato_tim]),
    ]);
    if (signature === this._lastSignature) return;
    this._lastSignature = signature;
    this._render(invoiceIds, creditIds);
  }

  _e(tag, cls, value) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (value !== undefined && value !== null) element.textContent = String(value);
    return element;
  }

  _money(value) {
    if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return "—";
    return new Intl.NumberFormat("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      .format(Number(value)) + " €";
  }

  _date(value) {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}/.test(value)) return "—";
    return value.slice(8, 10) + "/" + value.slice(5, 7) + "/" + value.slice(0, 4);
  }

  _count(n) {
    return n + (n === 1 ? " fattura" : " fatture");
  }

  _status(value) {
    const text = String(value || "").trim();
    return text ? text.charAt(0).toUpperCase() + text.slice(1) : "Non disponibile";
  }

  _render(invoiceIds, creditIds) {
    const openYears = new Set();
    const existingYears = this.shadowRoot.querySelectorAll("details[data-year]");
    const wasRendered = existingYears.length > 0;
    existingYears.forEach((el) => {
      if (el.open) openYears.add(el.dataset.year);
    });
    this.shadowRoot.replaceChildren();

    const style = this._e("style");
    style.textContent = [
      ".container{padding:0 16px 16px}",
      ".summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:8px}",
      ".box{border:1px solid var(--divider-color);border-radius:10px;padding:10px 12px}",
      ".label{font-size:.85em;color:var(--secondary-text-color)}",
      ".value{font-size:1.45em;font-weight:600;line-height:1.3}",
      ".secondary{font-size:.88em;color:var(--secondary-text-color);line-height:1.55}",
      "details{border-top:1px solid var(--divider-color);padding:10px 0}",
      "summary{font-weight:600;cursor:pointer;line-height:1.6}",
      ".invoice{display:flex;gap:12px;justify-content:space-between;align-items:center;",
      "border-top:1px solid var(--divider-color);padding:12px 0;flex-wrap:wrap}",
      ".details{min-width:180px;flex:1;line-height:1.55}",
      "button{cursor:pointer;padding:9px 12px;border-radius:8px;background:var(--primary-color);",
      "color:var(--text-primary-color,#fff);border:0;min-height:38px;font:inherit}",
      "button:disabled{opacity:.6;cursor:wait}",
      ".actions{display:flex;gap:8px;flex-wrap:wrap}",
      ".toolbar{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin:8px 0}",
      ".notice{font-size:.88em;color:var(--secondary-text-color);padding:6px 0}",
      ".error{color:var(--error-color)}"
    ].join("");
    this.shadowRoot.appendChild(style);

    const card = this._e("ha-card");
    card.setAttribute("header", this._config.title || "Bollette · TIM");
    const container = this._e("div", "container");

    const summary = this._e("div", "summary");
    creditIds.forEach((id) => {
      const state = this._hass.states[id];
      const attrs = state.attributes || {};
      const box = this._e("div", "box");
      box.appendChild(this._e("div", "label", attrs.friendly_name || "Credito SIM"));
      box.appendChild(this._e("div", "value", this._money(state.state)));
      const extra = [];
      if (Number(attrs.bonus) > 0) extra.push("Bonus " + this._money(attrs.bonus));
      if (attrs.aggiornato_tim) extra.push("Aggiornato " + this._date(attrs.aggiornato_tim));
      if (attrs.stato_linea) extra.push(this._status(attrs.stato_linea));
      box.appendChild(this._e("div", "secondary", extra.join(" · ") || " "));
      summary.appendChild(box);
    });

    const allInvoices = [];
    invoiceIds.forEach((id) => {
      const state = this._hass.states[id];
      const attrs = state.attributes || {};
      const box = this._e("div", "box");
      box.appendChild(this._e("div", "label", attrs.friendly_name || "Ultima fattura"));
      box.appendChild(this._e("div", "value", this._money(state.state)));
      box.appendChild(this._e("div", "secondary", "Scadenza " + this._date(attrs.scadenza) + " · " +
        this._status(attrs.stato_pagamento) +
        (Number(attrs.fatture_da_pagare) > 0 ? " · " + attrs.fatture_da_pagare + " da pagare" : "")));
      if (this._config.show_summary !== false) summary.appendChild(box);
      (Array.isArray(attrs.storico) ? attrs.storico : []).forEach((item) => allInvoices.push(item));
    });
    if (this._config.show_summary !== false) container.appendChild(summary);

    this._message = this._e("div", "notice");
    this._message.setAttribute("role", "status");

    if (!invoiceIds.length && !creditIds.length) {
      this._message.textContent = "Nessun sensore MyTIM trovato: configura l'integrazione MyTIM.";
      container.appendChild(this._message);
    } else {
      const missing = allInvoices.filter((item) => item.pdf_disponibile === true && item.archiviata !== true);
      const toolbar = this._e("div", "toolbar");
      toolbar.appendChild(this._e("div", "secondary", this._count(allInvoices.length) + " · " +
        allInvoices.filter((item) => item.archiviata === true).length + " archiviate"));
      if (missing.length && this._config.show_archive !== false) {
        const all = this._e("button", "", "Archivia mancanti (" + missing.length + ")");
        all.type = "button";
        all.addEventListener("click", () => this._archive(null, all));
        toolbar.appendChild(all);
      }
      if (allInvoices.length && (this._config.show_summary !== false || (missing.length && this._config.show_archive !== false))) container.appendChild(toolbar);
      container.appendChild(this._message);

      const years = [...new Set(allInvoices.map((item) =>
        String(item.anno || (item.emissione || "").slice(0, 4) || "—")))].sort((a, b) => b.localeCompare(a));
      years.forEach((year, index) => {
        const items = allInvoices.filter((item) =>
          String(item.anno || (item.emissione || "").slice(0, 4) || "—") === year)
          .sort((a, b) => String(b.emissione || "").localeCompare(String(a.emissione || "")));
        const amounts = items.filter(item => item.importo !== null && item.importo !== undefined && item.importo !== "" && Number.isFinite(Number(item.importo)));
        const total = amounts.length ? amounts.reduce((sum, item) => sum + Number(item.importo), 0) : null;
        const details = this._e("details");
        details.dataset.year = year;
        details.open = wasRendered ? openYears.has(year) : index === 0;
        details.appendChild(this._e("summary", "", year + " · " + this._count(items.length) + " · " + this._money(total)));
        items.forEach((item) => details.appendChild(this._row(item)));
        container.appendChild(details);
      });
    }
    card.appendChild(container);
    this.shadowRoot.appendChild(card);
  }

  _row(item) {
    const row = this._e("div", "invoice");
    const lines = this._e("div", "details");
    lines.appendChild(this._e("div", "", this._date(item.emissione) + " · " + this._money(item.importo) +
      (item.numero ? " · n. " + item.numero : "")));
    lines.appendChild(this._e("div", "secondary", "Scadenza: " + this._date(item.scadenza) + " · Stato: " +
      this._status(item.stato) + " · " + (item.archiviata ? "Archiviata" : item.pdf_disponibile ? "Da archiviare" : "PDF non disponibile")));
    if (item.periodo) lines.appendChild(this._e("div", "secondary", this._status(item.periodo)));
    row.appendChild(lines);

    const valid = typeof item.numero === "string" && /^[A-Za-z0-9_-]{1,40}$/.test(item.numero);
    if (valid && item.pdf_disponibile === true) {
      const actions = this._e("div", "actions");
      const open = this._e("button", "", "Apri PDF");
      open.type = "button";
      open.addEventListener("click", () => this._openPdf(item.numero, open, false));
      const download = this._e("button", "", "Scarica PDF");
      download.type = "button";
      download.addEventListener("click", () => this._openPdf(item.numero, download, true));
      actions.append(open, download);
      if (item.archiviata !== true) {
        const archive = this._e("button", "", "Archivia");
        archive.type = "button";
        archive.addEventListener("click", () => this._archive(item.numero, archive));
        actions.appendChild(archive);
      }
      row.appendChild(actions);
    }
    return row;
  }

  _notify(text, error) {
    if (!this._message) return;
    this._message.textContent = text;
    this._message.classList.toggle("error", Boolean(error));
  }

  async _archive(number, button) {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "Archiviazione…";
    this._notify("");
    try {
      await this._hass.callService("mytim", "download_invoices", number ? { invoice_number: number } : {});
      this._notify(number ? "Fattura archiviata." : "Fatture mancanti archiviate.");
    } catch (error) {
      this._notify("Archiviazione non riuscita: " + (error?.message || "errore sconosciuto"), true);
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  }

  async _openPdf(number, button, download) {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = download ? "Download…" : "Caricamento…";
    this._notify("");
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 60000);
    try {
      if (!this._hass || typeof this._hass.fetchWithAuth !== "function") throw new Error("fetchWithAuth");
      const path = "/api/mytim/invoice/" + encodeURIComponent(number);
      if (download) {
        try {
          await this._downloadSigned(path, "TIM_" + number + ".pdf");
          this._notify("Richiesta di download inviata.");
          return;
        } catch (_signError) {
          this._notify("Firma non disponibile. Provo il download di riserva.");
        }
      }
      const response = await this._hass.fetchWithAuth(
        path, { method: "GET", cache: "no-store", signal: controller.signal }
      );
      if (!response.ok) {
        let message = "HTTP " + response.status;
        try { message = (await response.json()).message || message; } catch (_e) { /* not JSON */ }
        throw new Error(message);
      }
      if ((response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase() !== "application/pdf") {
        throw new Error("risposta non PDF");
      }
      const pdf = await response.blob();
      if (pdf.size < 5 || new TextDecoder("ascii").decode(await pdf.slice(0, 5).arrayBuffer()) !== "%PDF-") {
        throw new Error("contenuto PDF non valido");
      }
      if (download) {
        const url = URL.createObjectURL(pdf);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "TIM_" + number + ".pdf";
        anchor.style.display = "none";
        this.shadowRoot.appendChild(anchor);
        anchor.click();
        anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url), 120000);
      } else {
        await this._viewPdfWithPdfJs(pdf, number);
      }
    } catch (error) {
      this._notify((download ? "Download non riuscito: " : "Apertura non riuscita: ") +
        (controller.signal.aborted ? "timeout" : (error?.message || "errore sconosciuto")), true);
    } finally {
      clearTimeout(timeout);
      button.disabled = false;
      button.textContent = label;
    }
  }

  async _downloadSigned(path, filename) {
    // HA signs this exact same-origin path using the current user's session.
    // Never log, persist or share the temporary signature.
    let timer;
    let result;
    try {
      result = await Promise.race([
        this._hass.callWS({type: "auth/sign_path", path: path + "?download=1", expires: 120}),
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error("Timeout firma URL")), 15000);
        })
      ]);
    } finally { clearTimeout(timer); }
    if (!result || typeof result.path !== "string" || !result.path.startsWith("/")) {
      throw new Error("URL firmato non valido");
    }
    const url = new URL(result.path, window.location.origin);
    if (url.origin !== window.location.origin || url.pathname !== path ||
        url.searchParams.get("download") !== "1" || !url.searchParams.get("authSig")) {
      throw new Error("URL firmato non valido");
    }
    const anchor = document.createElement("a");
    anchor.href = url.pathname + url.search;
    anchor.download = filename;
    anchor.rel = "noreferrer";
    anchor.referrerPolicy = "no-referrer";
    anchor.style.display = "none";
    this.shadowRoot.appendChild(anchor);
    try { anchor.click(); } finally { anchor.remove(); }
  }

  async _loadPdfJs() {
    if (!MyTimInvoiceCard._pdfJsPromise) {
      MyTimInvoiceCard._pdfJsPromise = import("/mytim_static/pdfjs/pdf.min.mjs?v=4.10.38").then((pdfjs) => {
        pdfjs.GlobalWorkerOptions.workerSrc = "/mytim_static/pdfjs/pdf.worker.min.mjs?v=4.10.38";
        return pdfjs;
      }).catch((error) => {
        MyTimInvoiceCard._pdfJsPromise = null;
        throw error;
      });
    }
    return MyTimInvoiceCard._pdfJsPromise;
  }

  async _viewPdfWithPdfJs(pdfBlob, invoiceNumber) {
    // Native dialog stays in the same Android WebView; no external browser,
    // no blob: navigation and no publicly accessible file URL.
    if (this._pdfViewerDialog && this._pdfViewerDialog.open) {
      this._pdfViewerDialog.close();
    }
    const host = document.createElement("div");
    const root = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = [
      "dialog{box-sizing:border-box;width:min(96vw,950px);height:min(94dvh,1050px);",
      "max-width:96vw;max-height:94vh;padding:0;border:1px solid var(--divider-color);",
      "border-radius:12px;background:var(--card-background-color,#fff);",
      "color:var(--primary-text-color,#222);box-shadow:0 12px 42px #0005}",
      "dialog::backdrop{background:#0009}",
      ".panel{height:100%;display:flex;flex-direction:column;min-height:0}",
      ".top{display:flex;align-items:center;justify-content:space-between;",
      "gap:12px;padding:11px 14px;border-bottom:1px solid var(--divider-color)}",
      ".heading{font-weight:600;font-size:1em;overflow-wrap:anywhere}",
      ".controls{display:flex;align-items:center;justify-content:center;gap:8px;",
      "padding:9px;border-bottom:1px solid var(--divider-color);flex-wrap:wrap}",
      "button{border:1px solid var(--divider-color);border-radius:8px;",
      "background:var(--secondary-background-color,#f5f5f5);",
      "color:var(--primary-text-color,#222);font:inherit;min-width:38px;",
      "min-height:40px;padding:6px 12px;cursor:pointer}",
      "button:disabled{opacity:.45;cursor:wait}",
      ".scroll{flex:1;min-height:0;overflow:auto;background:#7773;text-align:center;",
      "padding:10px;box-sizing:border-box}",
      "canvas{display:block;margin:0 auto;max-width:none;background:white;box-shadow:0 2px 8px #0003}",
      ".status{padding:7px 12px;font-size:.85em;color:var(--secondary-text-color)}",
      "@media(max-width:480px){.top{padding:7px 10px}.controls{gap:5px;padding:6px}",
      "button{padding:5px 9px;min-width:35px}.scroll{padding:4px}}"
    ].join("");
    const dialog = document.createElement("dialog");
    const panel = document.createElement("div");
    panel.className = "panel";
    const top = document.createElement("div");
    top.className = "top";
    const heading = document.createElement("div");
    heading.className = "heading";
    heading.textContent = "Fattura TIM " + invoiceNumber;
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Chiudi";
    close.addEventListener("click", () => dialog.close());
    top.append(heading, close);

    const controls = document.createElement("div");
    controls.className = "controls";
    const makeButton = (text, handler) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.addEventListener("click", handler);
      return button;
    };
    const prev = makeButton("‹", () => { if (pageNumber > 1 && !busy) { pageNumber--; void render(); } });
    const indicator = document.createElement("span");
    indicator.textContent = "—";
    const next = makeButton("›", () => {
      if (pdfDocument && pageNumber < pdfDocument.numPages && !busy) {
        pageNumber++;
        void render();
      }
    });
    const minus = makeButton("−", () => {
      if (!busy && zoom > 0.6) { zoom = Math.max(0.6, zoom - 0.2); void render(); }
    });
    const plus = makeButton("+", () => {
      if (!busy && zoom < 2.4) { zoom = Math.min(2.4, zoom + 0.2); void render(); }
    });
    controls.append(prev, indicator, next, minus, plus);

    const scroll = document.createElement("div");
    scroll.className = "scroll";
    const canvas = document.createElement("canvas");
    scroll.appendChild(canvas);
    const status = document.createElement("div");
    status.className = "status";
    status.setAttribute("role", "status");
    status.textContent = "Caricamento visualizzatore PDF…";
    panel.append(top, controls, scroll, status);
    dialog.appendChild(panel);
    root.append(style, dialog);
    document.body.appendChild(host);
    this._pdfViewerDialog = dialog;

    let pdfDocument = null;
    let loadingTask = null;
    let pageNumber = 1;
    let zoom = 1;
    let busy = false;
    let closed = false;
    let renderTask = null;

    const render = async () => {
      if (closed || busy || !pdfDocument) return;
      busy = true;
      prev.disabled = next.disabled = minus.disabled = plus.disabled = true;
      status.textContent = "Rendering pagina…";
      try {
        const page = await pdfDocument.getPage(pageNumber);
        if (closed) return;
        const base = page.getViewport({ scale: 1 });
        const fit = Math.min(1.8, Math.max(0.4, (scroll.clientWidth - 18) / base.width));
        const viewport = page.getViewport({ scale: fit * zoom });
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.ceil(viewport.width * ratio);
        canvas.height = Math.ceil(viewport.height * ratio);
        canvas.style.width = viewport.width + "px";
        canvas.style.height = viewport.height + "px";
        const context = canvas.getContext("2d", { alpha: false });
        if (!context) throw new Error("Canvas non disponibile");
        renderTask = page.render({
          canvasContext: context,
          viewport,
          transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0]
        });
        await renderTask.promise;
        if (!closed) {
          indicator.textContent = pageNumber + " / " + pdfDocument.numPages;
          status.textContent = "Zoom " + Math.round(zoom * 100) + "%";
          scroll.scrollTop = 0;
        }
      } catch (error) {
        if (!closed) status.textContent = "Errore di rendering. Usa Scarica.";
      } finally {
        busy = false;
        if (!closed) {
          prev.disabled = pageNumber <= 1;
          next.disabled = !pdfDocument || pageNumber >= pdfDocument.numPages;
          minus.disabled = zoom <= 0.6;
          plus.disabled = zoom >= 2.4;
        }
      }
    };

    dialog.addEventListener("close", () => {
      closed = true;
      if (renderTask) renderTask.cancel();
      if (loadingTask) void loadingTask.destroy();
      host.remove();
      if (this._pdfViewerDialog === dialog) this._pdfViewerDialog = null;
    }, { once: true });
    dialog.showModal();

    try {
      const pdfjs = await this._loadPdfJs();
      if (closed) return;
      status.textContent = "Caricamento fattura…";
      loadingTask = pdfjs.getDocument({ data: new Uint8Array(await pdfBlob.arrayBuffer()), isEvalSupported: false, enableXfa: false, disableAutoFetch: true });
      pdfDocument = await loadingTask.promise;
      if (closed) return;
      await render();
    } catch (_error) {
      if (!closed) {
        status.textContent =
          "PDF.js non disponibile o documento non leggibile. Chiudi e usa Scarica.";
        status.style.color = "var(--error-color,#c33)";
      }
    }
  }

  getCardSize() {
    return 8;
  }
}

// Same registration in every utility card. Up to HA 2026.10 the frontend swaps the element registry at
// start-up (scoped registry polyfill): define the card after the swap, or it is "not found" until a reload.
((type, cardClass, name, description) => {
  const define = () => {
    if (!customElements.get(type)) customElements.define(type, cardClass);
  };
  if (window.CustomElementRegistryPolyfill || customElements.get("home-assistant")) define();
  else customElements.whenDefined("home-assistant").then(define);
  window.customCards = window.customCards || [];
  if (!window.customCards.some((card) => card.type === type)) {
    window.customCards.push({ type, name, description, preview: false });
  }
})("mytim-invoice-card", MyTimInvoiceCard, "Bollette TIM",
  "Credito SIM e fatture TIM per anno, con apertura, download e archiviazione dei PDF.");
