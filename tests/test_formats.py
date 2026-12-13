"""Loads real-shaped exports into the page and checks it reaches the same answers as the sample.
Run: python3 tests/make_fixtures.py && python3 tests/test_formats.py"""
import json, os, re, sys
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__)); FX = os.path.join(HERE, "fixtures"); PAGE = "file://" + os.path.join(os.path.dirname(HERE), "docs", "index.html")
norm = lambda m: {"creditcard": "card", "netbanking": "netbanking"}.get(re.sub(r"[^a-z]", "", m.lower()), re.sub(r"[^a-z]", "", m.lower()))


def snapshot(pg):
    # read the final figures from data-n so the test never catches a number mid-roll
    cards = pg.eval_on_selector_all("#cards .big", "els=>els.map(e=>e.dataset.n||e.textContent.trim())")
    head = pg.evaluate("(document.querySelector('#head [data-n]')||{dataset:{n:document.getElementById('head').textContent}}).dataset.n")
    payouts = pg.eval_on_selector_all("#payouts tr", "els=>els.map(e=>e.innerText.replace(/\\s+/g,' ').trim())")
    methods = pg.eval_on_selector_all("#methods tr", "els=>els.map(e=>[...e.children].slice(1).map(c=>c.innerText.trim()).join('|'))")
    return {"head": head, "cards": cards, "payouts": payouts, "methods": methods, "tie": pg.evaluate("document.getElementById('tie').textContent")[:200]}


def run(b, tx, bk):
    pg = b.new_page(viewport={"width": 1280, "height": 900}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(PAGE); pg.wait_for_timeout(5500)
    terms = pg.evaluate("SAMPLE.terms")
    if not tx:
        return pg, snapshot(pg), errs, None
    pg.set_input_files("#ftx", os.path.join(FX, tx)); pg.wait_for_timeout(300); pg.set_input_files("#fbk", os.path.join(FX, bk)); pg.wait_for_timeout(500)
    unset = pg.eval_on_selector_all("#mtx select, #mbk select", "els=>els.filter(e=>e.value==='-1' && !e.querySelector('option[value=\"-1\"]').textContent.startsWith('None')).map(e=>e.id)")
    unit = pg.input_value("#unit")
    lookup = {norm(k): v for k, v in terms.items()}
    for tr in pg.locator("#tt tr[data-m]").all():
        t = lookup[norm(tr.get_attribute("data-m"))]; ins = tr.locator("input")
        ins.nth(0).fill(str(t[0])); ins.nth(1).fill(str(t[1]))
    pg.click("#run"); pg.wait_for_timeout(5000)
    return pg, snapshot(pg), errs, {"unmapped": unset, "unit": unit}


with sync_playwright() as p:
    b = p.chromium.launch()
    _, base, e0, _ = run(b, None, None)
    print("baseline:", base["head"])
    bad = 0
    for name, tx, bk in (("Razorpay export + bank statement", "razorpay_recon.csv", "bank_statement.csv"), ("Cashfree export + bank statement", "cashfree_recon.csv", "bank_statement.csv")):
        pg, got, errs, info = run(b, tx, bk)
        same_head = got["head"] == base["head"] and got["cards"] == base["cards"]
        same_methods = got["methods"][1:] == base["methods"][1:] or [m.split("|",0)[0] for m in got["methods"]] == [m for m in base["methods"]]
        same_pay = got["payouts"] == base["payouts"]
        norm_m = lambda ms: [m for m in ms]
        same_methods = [re.sub(r"^\S+\s", "", x) for x in got["methods"]] == [re.sub(r"^\S+\s", "", x) for x in base["methods"]] or got["methods"] == base["methods"]
        ok = same_head and same_pay and got["methods"] == base["methods"] and not info["unmapped"] and not errs
        print(f"{'PASS' if ok else 'FAIL'}  {name}: unit={info['unit']} unmapped={info['unmapped']} head='{got['head']}' payouts_same={same_pay} errors={errs}")
        print("      ", got["tie"].replace("\n", " "))
        if not ok:
            bad += 1; print("   cards base/got:", base["cards"], got["cards"]); print("   methods base/got:", base["methods"], got["methods"])
    b.close(); sys.exit(1 if bad else 0)
