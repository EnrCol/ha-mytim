import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";
class Node {
  constructor(tag = "root") { this.tag = tag; this.children = []; this.attributes = {}; this.dataset = {}; this.open = false; this.textContent = ""; }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, val) { this.attributes[name] = val; if (name === "data-year") this.dataset.year = val; }
  addEventListener() {}
  attachShadow() { return this.shadowRoot = new Node(); }
  find(pred) { return this.children.flatMap(n => [ ...(pred(n) ? [n] : []), ...n.find(pred)]); }
  querySelectorAll(selector) { assert.equal(selector, "details[data-year]"); return this.find(n => n.tag === "details" && n.dataset.year !== undefined); }
}
const registry = new Map();
const sandbox = { HTMLElement: Node, document: { createElement: tag => new Node(tag), documentElement: {lang:"it"} }, window: { CustomElementRegistryPolyfill:true }, customElements: { get: key => registry.get(key), define: (key, cls) => registry.set(key, cls) }, navigator:{language:"it-IT"}, console:{info(){}}, Intl, Date, Math };
vm.createContext(sandbox);
vm.runInContext(readFileSync(new URL("../../custom_components/mytim/www/mytim-invoice-card.js", import.meta.url), "utf8"), sandbox);
test("history-only rendering preserves annual totals and PDF actions", () => {
  const card = new (registry.get("mytim-invoice-card"))();
  card.setConfig({entity:"sensor.tim",show_summary:false,show_archive:false});
  const items = [{anno:2026, emissione:"2026-11-16", scadenza:"2026-12-09", numero:"A1", importo:24.89, stato:"domiciliata", pdf_disponibile:true, archiviata:true}, {anno:2025, emissione:"2025-11-01", importo:21.9, pdf_disponibile:false}];
  const hass={states:{"sensor.tim":{state:"24.89",attributes:{storico:items}}}};
  card.hass=hass;
  const tree=card.shadowRoot;
  assert.equal(tree.find(n=>n.className==="summary").length,0);
  assert.equal(tree.find(n=>n.className==="toolbar").length,0);
  const groups=tree.querySelectorAll("details[data-year]");
  assert.equal(groups.length,2); assert.equal(groups[0].open,true); assert.equal(groups[1].open,false);
  assert.match(groups[0].children[0].textContent,/2026.*24,89/);
  assert.deepEqual(tree.find(n=>n.tag==="button").map(n=>n.textContent),["Apri PDF","Scarica PDF"]);
  groups[0].open=false;
  items[0].archiviata=false; card.hass=hass;
  assert.equal(tree.querySelectorAll("details[data-year]")[0].open,false);
  assert.ok(tree.find(n=>n.tag==="button").some(n=>n.textContent==="Archivia"));
});
