import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import test from "node:test";

const classes = new Map();
const clicked = [];
const sandbox = {
  HTMLElement: class { attachShadow() { this.shadowRoot = {appendChild() {}, append() {}}; } },
  customElements: {define: (tag, cls) => classes.set(tag, cls), get: tag => classes.get(tag)},
  URL: class extends URL {
    static createObjectURL() { return "blob:test-pdf"; }
    static revokeObjectURL() {}
  },
  AbortController, TextDecoder,
  setTimeout: (callback, delay) => {
    const timer = setTimeout(callback, delay);
    if (delay === 120000) timer.unref();
    return timer;
  },
  clearTimeout,
  window: {CustomElementRegistryPolyfill:true, location: {origin: "https://ha.example.test"}},
  navigator: {language:"it-IT"},
  console: {info(){}},
  document: {documentElement: {lang:"it"},createElement: () => ({style: {}, setAttribute(k,v) {this[k]=v;}, click() {clicked.push(this);}, remove() {}})}
};
vm.runInNewContext(fs.readFileSync(new URL("../../custom_components/mytim/www/mytim-invoice-card.js", import.meta.url), "utf8"), sandbox);
const Card = classes.get("mytim-invoice-card");
const path = "/api/mytim/invoice/INV_1";
const name = "test.pdf";
function instance() {
  const c = new Card();
  if (!c.shadowRoot) c.attachShadow({mode:"open"});
  c._message = {textContent: "", classList: {add() {}, remove() {}}};
  return c;
}
test("native signed download uses short-lived same-origin attachment URL", async () => {
  const c = instance();
  let command;
  c._hass = {callWS: async arg => {command = arg; return {path: path + "?download=1&authSig=fake"};}};
  clicked.length = 0;
  await c._downloadSigned(path, name);
  assert.equal(command.type, "auth/sign_path");
  assert.equal(command.path, path + "?download=1");
  assert.equal(command.expires, 120);
  assert.equal(clicked.length, 1);
  assert.equal(clicked[0].href, path + "?download=1&authSig=fake");
  assert.equal(clicked[0].download, name);
  assert.equal(clicked[0].referrerPolicy, "no-referrer");
});
test("rejects foreign, wrong, unsigned or altered attachment URL", async () => {
  for (const bad of [
    "//other.example.test" + path + "?download=1&authSig=fake",
    "/api/other?download=1&authSig=fake",
    path + "?download=1",
    path + "?download=0&authSig=fake",
    "https://ha.example.test" + path + "?download=1&authSig=fake"
  ]) {
    const c = instance();
    c._hass = {callWS: async () => ({path: bad})};
    clicked.length = 0;
    await assert.rejects(c._downloadSigned(path, name), /URL firmato non valido/);
    assert.equal(clicked.length, 0);
  }
});

test("signed download preferred; failed signing uses authenticated fetch", async () => {
  for (const fail of [false,true]) {
    const c=instance();
    let signs=0, fetches=0;
    c._hass={
      callWS: async () => {signs++; if(fail) throw new Error("no signing"); return {path:path+"?download=1&authSig=fake"};},
      fetchWithAuth: async () => {fetches++; return {ok:true,headers:{get:()=>"application/pdf"},blob:async()=>new Blob(["%PDF-1.4 test"],{type:"application/pdf"})};}
    };
    clicked.length=0;
    c._notify=()=>{}; await c._openPdf("INV_1",{textContent:"Scarica PDF"},true);
    assert.equal(signs,1);
    assert.equal(fetches,fail?1:0);
    assert.equal(clicked.length,1);
    assert.equal(clicked[0].href,fail?"blob:test-pdf":path+"?download=1&authSig=fake");
  }
});
