# Settlement check

One set of books for a small shop, with a tab for each kind of customer.

- **Daily customers** pay at the counter, mostly by UPI or card, and a payment gateway pays the shop later in batches. Upload the gateway report and the bank statement, and the tool shows where money is short, late or missing, and writes the email to chase it.
- **Regular customers** take things on credit and pay together every few weeks (a khata or udhaar account). Each has an account of purchases and payments. Payments clear the oldest purchases first, and the tool shows who owes what and who to ask first.

![Daily customers](docs/preview.png)

![Regular customers](docs/preview-khata.png)

**Try it:** open `docs/index.html`. It opens with an example already filled in. The top of the page is a pipe diagram that shows where money leaks between the payment gateway and the bank.

Your settlement files are read in your browser and never uploaded anywhere. Regular customer accounts are saved in your browser by default, or on your own backend (see below).

## Daily customers: what it checks

- Matches each bank credit to all its orders and refunds through the settlement reference (UTR), many orders to one credit.
- Recomputes every fee and GST from your agreed rate and flags what was charged above it.
- Counts working days, so weekends don't look like delays, and shows which payment method pays out late.
- Ages payments that were collected but never paid out.
- Checks that every rupee is accounted for from what customers paid to what the bank received.
- Lets you open any problem and see the gateway record next to the bank record, mark it done, and download the list.
- Ignores repeated transaction IDs, so loading the same rows twice can't double count.

## Using your own data

1. Export your gateway report and your bank statement as CSV.
2. Add them on the page. Download the templates there if you want to see the layout.
3. Check the column matching. Amounts are in rupees, dates look like `2026-11-30` or `30/11/2026`.
4. Enter your contract fee rates and payout days, then click "Check settlements".

Gateway columns needed: transaction ID, amount, payment method, payment date and fee. Optional: GST, type (payment or refund), settled date and UTR. Bank columns needed: UTR and amount.

## Regular customers: how the khata works

- A **purchase** is added to the customer's account and never edited. A **payment** can be any amount.
- The balance is never typed in. It is always purchases minus payments, so it cannot drift.
- Payments clear the oldest purchases first. The split is worked out each time from the entries, so removing a wrong entry fixes everything after it.
- It shows how long the oldest unpaid purchase has waited, warns when a purchase takes someone over their credit limit, copies a WhatsApp-ready reminder, and prints a statement.
- Overpaying shows as an advance.

The rules live in `ledger.py` (Python) and the same logic in the page (JavaScript). A test runs 500 random accounts through both and checks they agree.

## Saving the data

By default the page saves in your browser, so the live demo needs no server. For a real deployment there is a backend in `server/`:

    pip install -r server/requirements.txt
    uvicorn server.app:app

Then open the page, go to Regular customers, choose "Save to your own backend instead", and paste the address. It stores customers, entries and past settlement checks in SQLite (`KHATA_DB` sets the file). Set `API_KEY` to require an `X-API-Key` header, and `CORS_ORIGINS` to limit which sites may call it. Run the tests with `python3 -m pytest server`.

It has no user accounts yet, so one backend holds one shop's books. Treat it as a single-shop tool until logins are added.

## About the sample data

It is made up (`seed.py` makes the example khata accounts). Contract rates are examples, and the problems in it are planted so the checks can be tested. `generate.py` creates it and `analyse.py` is a Python version of the same checks, which writes `docs/sample-report.html`.

## Rebuild

    python3 generate.py
    python3 build_app.py

## Limits

Refunds are assumed to settle in the same payout they are deducted from. Chargebacks, rolling reserves, COD and TDS are not handled yet. Gateway fee rates are matched per payment method, not per card type.
