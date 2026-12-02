"""Read the visible MyTIM portal with an authenticated Chromium session."""
import os
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

PDF_STORE = Path("/opt/ha-test/config/.mytim-probe/pdfs")
FATTURE_URL = "https://mytim.tim.it/it/fatture.html"
HOME_URL = "https://mytim.tim.it/"
ON_PORTAL = "location.protocol === 'https:' && location.hostname === 'mytim.tim.it'"
PAGE_HELPERS = r"""
const clean = value => value.replace(/\s+/g, ' ').trim();
const visible = el => el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility !== 'hidden';
const matching = (root, expression) => [...root.querySelectorAll('*')]
    .filter(el => el.children.length === 0 && visible(el) &&
        expression.test(clean(el.textContent)));
const labelValue = (label, valid) => {
    let branch = label;
    for (let depth = 0; depth < 3 && branch; depth++, branch = branch.parentElement) {
        const sibling = branch.nextElementSibling;
        if (sibling) {
            const value = clean(sibling.innerText || '');
            if (visible(sibling) && valid.test(value)) return value;
        }
    }
    return '';
};
"""
INVOICE_SCAN = r"""
const pdf = /^Scarica PDF$/i;
const number = /^N[°º.]?\s*Fattura$/i;
const dates = /^\d{2}\/\d{2}\/(?:\d{4}|\d{2})$/;
const euros = /^[\d.]+,\d{2}\s*€$/;
const invoiceId = /^[A-Z0-9][A-Z0-9/-]{3,30}$/i;
return matching(document, number).map(label => {
    let card = label.parentElement;
    while (card && !matching(card, pdf).length) card = card.parentElement;
    if (!card || matching(card, number).length !== 1) return null;
    const find = expression => matching(card, expression)[0];
    const value = (name, pattern) => {
        const field = find(name);
        return field ? labelValue(field, pattern) : '';
    };
    return {
        number: labelValue(label, invoiceId),
        due: value(/^Scadenza$/i, dates),
        amount: find(euros)?.innerText,
        period: find(/^(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)\s+\d{4}$/i)?.innerText,
        payment_state: value(/^Stato$/i, /^.{2,55}$/),
        payment_method: value(/^Metodo di pagamento$/i, /^.{2,55}$/),
    };
}).filter(record => record && record.number && record.due && record.amount);
"""
CREDIT_SCAN = r"""
const fields = matching(document, /^Credito (?:residuo|disponibile)$/i);
const values = fields.map(field => labelValue(field, /^[\d.]+,\d{2}\s*€$/)).filter(Boolean);
return values.length === 1 ? values[0] : null;
"""
OPEN_LINE_SELECTOR = r"""
const selector = document.querySelector('a[title="linea"]');
if (!selector || !visible(selector)) return false;
selector.click();
return true;
"""
SELECT_LINE = r"""
const choices = [...document.querySelectorAll('a, button, [role="option"], [role="button"]')]
    .filter(el => visible(el) && el.getAttribute('title') !== 'linea' &&
        pattern.test(clean(el.innerText)));
const leaves = choices.filter(el => !choices.some(other => other !== el && el.contains(other)));
if (leaves.length !== 1) return false;
leaves[0].click();
return true;
"""


def evaluate(devtools, session, action, *, gesture=False):
    script = f"(() => {{ if (!({ON_PORTAL})) return null; {PAGE_HELPERS}\n{action} }})()"
    response = devtools.send(
        "Runtime.evaluate",
        {"expression": script, "returnByValue": True, "userGesture": gesture},
        session,
    )
    return response.get("result", {}).get("value")


def open_page(devtools, url):
    target = devtools.send("Target.createTarget", {"url": url})["targetId"]
    return devtools.send(
        "Target.attachToTarget", {"targetId": target, "flatten": True}
    )["sessionId"]


def wait_for_value(devtools, session, action, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = evaluate(devtools, session, action)
        if value:
            return value
        time.sleep(0.5)
    return None


def amount(text):
    return float(text.replace("€", "").replace(".", "").replace(",", ".").strip())


def normalize_invoice(record):
    due = record["due"]
    date_format = "%d/%m/%Y" if len(due.rsplit("/", 1)[-1]) == 4 else "%d/%m/%y"
    return {**record, "due": datetime.strptime(due, date_format).date().isoformat(),
            "amount": amount(record["amount"])}


def download_invoice(devtools, session, number):
    safe_number = re.sub(r"[^A-Za-z0-9_-]", "_", number)
    name = f"TIM_{safe_number}.pdf"
    destination = PDF_STORE / name
    if destination.is_file():
        return name
    PDF_STORE.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PDF_STORE) as temporary:
        devtools.send("Browser.setDownloadBehavior", {
            "behavior": "allow", "downloadPath": temporary,
        })
        action = r"""
const number = """ + repr(number) + r""";
const label = matching(document, /^N[°º.]?\s*Fattura$/i)
    .find(el => labelValue(el, /^[A-Z0-9][A-Z0-9/-]{3,30}$/i) === number);
let card = label?.parentElement;
while (card && !matching(card, /^Scarica PDF$/i).length) card = card.parentElement;
const controls = card ? matching(card, /^Scarica PDF$/i) : [];
if (controls.length !== 1) return false;
(controls[0].closest('a, button') || controls[0]).click();
return true;
"""
        if not evaluate(devtools, session, action, gesture=True):
            return None
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            for candidate in Path(temporary).glob("*.pdf"):
                if not candidate.is_file():
                    continue
                with candidate.open("rb") as source:
                    if source.read(5) != b"%PDF-":
                        continue
                os.replace(candidate, destination)
                return name
            time.sleep(0.5)
    return None


def select_line(devtools, session, line):
    if not evaluate(devtools, session, OPEN_LINE_SELECTOR, gesture=True):
        return False
    patterns = {
        "fixed": r"/^(?:(?:linea\s+)?fiss[ao]\s*)?(?:\+39\s*)?0(?:[\s.-]*\d){5,11}$/i",
        "mobile": r"/^(?:(?:linea\s+)?mobile\s*)?(?:\+39\s*)?3(?:[\s.-]*\d){8,10}$/i",
    }
    script = f"const pattern = {patterns[line]};\n{SELECT_LINE}"
    return bool(wait_for_value(devtools, session, script, 3))


def read_account(devtools, home_session):
    initial_credit = evaluate(devtools, home_session, CREDIT_SCAN)
    if initial_credit:
        select_line(devtools, home_session, "fixed")
    data = {"invoices": [], "invoices_status": "not_found",
            "pdf_status": "not_found", "credit_status": "not_found"}
    session = open_page(devtools, FATTURE_URL)
    records = wait_for_value(devtools, session, INVOICE_SCAN, 10)
    if records:
        try:
            invoices = sorted(
                (normalize_invoice(record) for record in records),
                key=lambda record: record["due"], reverse=True,
            )
        except (ValueError, KeyError, TypeError):
            data["invoices_status"] = "unrecognized"
        else:
            data.update(invoices=invoices[:24], invoices_status="ok")
            try:
                pdf = download_invoice(devtools, session, invoices[0]["number"])
            except (OSError, RuntimeError):
                pdf = None
            if pdf:
                data.update(pdf=pdf, pdf_status="ok")
            else:
                data["pdf_status"] = "unavailable"

    credit = initial_credit
    if not credit and select_line(devtools, home_session, "mobile"):
        credit = wait_for_value(devtools, home_session, CREDIT_SCAN, 7)
    if credit:
        data.update(credit=amount(credit), credit_status="ok")
    return data
