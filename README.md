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
3. Check the column matching. The page guesses rupees or paise from the numbers and tells you which it chose, and you can change it. Dates can be `2026-11-30`, `30/11/2026`, `30 Nov 2026` or unix timestamps.
4. Enter your contract fee rates and payout days, then click "Check settlements".

Real exports are messier than templates, so the reader also copes with these:

- Razorpay-style files (amounts in paise, unix timestamps, lower-case methods) and Cashfree-style reports (rupees, datetimes, `CREDIT_CARD` style modes).
- Bank statements with a few lines of header above the table, `(1,234.00)` amounts, `Cr` suffixes, and the UTR buried inside the narration text.
- Rows that are not payments or refunds (adjustments, transfers, settlement lines, disputes) are left out, and the page says how many.

Gateway columns needed: transaction ID, amount, payment method, payment date and fee. Optional: GST, type (payment or refund), settled date and UTR. Bank columns needed: UTR and amount.

## Regular customers: how the khata works

- A **purchase** is added to the customer's account and never edited. A **payment** can be any amount.
- The balance is never typed in. It is always purchases minus payments, so it cannot drift.
- Payments clear the oldest purchases first. The split is worked out each time from the entries, so removing a wrong entry fixes everything after it.
- It shows how long the oldest unpaid purchase has waited, warns when a purchase takes someone over their credit limit, copies a WhatsApp-ready reminder, and prints a statement.
- Overpaying shows as an advance.

The rules live in `ledger.py` (Python) and the same logic in the page (JavaScript). A test runs 500 random accounts through both and checks they agree.

## Undo, reminders and importing

- **Undo, not delete.** Press Undo next to a wrong purchase or payment. A reversal entry is added, the original stays in the history under Corrections, and the balance is worked out without the pair. A correction cannot be undone again, you add the entry again instead. Removing a whole customer still deletes everything about them.
- **WhatsApp reminder.** Opens WhatsApp with the reminder already typed, using the customer's phone number (10 digit Indian mobiles get +91 added).
- **CSV import.** Load a notebook or Excel list with `name`, `phone`, `credit limit`, `amount owed` and `owed since` columns. Money already owed becomes an "Opening balance" purchase. Customers already in the list, rows with no name and rows with a bad number or date are skipped, and the page says which.

## Online khata payments against the gateway report

A payment recorded as "UPI via gateway" or "Card via gateway" should also be in the gateway report. The Regular customers tab looks for a gateway payment with the same method (UPI or card), the same amount and a date within two days. Each gateway payment can be used once. A payment with no match is listed as not found, so you can ask the customer for the UTR. A payment dated outside the report's range cannot be judged, so it is shown as not checked. Cash, UPI direct to your bank and bank transfers are never checked, because they would not be in a gateway report.

The same rule lives in `ledger.py` and in the page, and a random test shows they agree.

## Tests

    python3 -m pytest server
    python3 tests/make_fixtures.py
    python3 tests/test_formats.py

The fixtures in `tests/fixtures` follow the documented Razorpay and Cashfree layouts and are built from the sample data. They are not real merchant files, so try one real export before you trust it with real money.

## Saving the data

By default the page saves in your browser, so the live demo needs no server. For a real deployment there is a backend in `server/`:

    pip install -r server/requirements.txt
    uvicorn server.app:app

Then open the page, go to Regular customers, choose "Save to your own backend instead", and paste the address. It stores customers, entries and past settlement checks in SQLite (`KHATA_DB` sets the file) or, if `DATABASE_URL` is set, in Postgres. Set `API_KEY` to require an `X-API-Key` header, and `CORS_ORIGINS` to limit which sites may call it. Run the tests with `python3 -m pytest server`.

Run like that, one backend holds one shop's books. To host it for several shops, with Postgres and a login for each, see [HOSTING.md](HOSTING.md). The backend is tested on both SQLite and Postgres:

    python3 -m pytest server
    DATABASE_URL=postgresql://user:pass@localhost/khata python3 -m pytest server

## About the sample data

It is made up (`seed.py` makes the example khata accounts). Contract rates are examples, and the problems in it are planted so the checks can be tested. `generate.py` creates it and `analyse.py` is a Python version of the same checks, which writes `docs/sample-report.html`.

## Rebuild

    python3 generate.py
    python3 build_app.py

## Limits

Refunds are assumed to settle in the same payout they are deducted from. Chargebacks, rolling reserves, COD and TDS are not handled yet. Gateway fee rates are matched per payment method, not per card type.
