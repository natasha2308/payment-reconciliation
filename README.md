# Settlement check

Upload a payment gateway report and a bank statement. The tool shows where money is short, late or missing, and writes the email to chase it.

![Dashboard](docs/preview.png)

**Try it:** open `docs/index.html`. It opens with an example already filled in. The top of the page is a pipe diagram that shows where money leaks between the payment gateway and the bank.

Your files are read in your browser and never uploaded anywhere.

## What it checks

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

## About the sample data

It is made up. Contract rates are examples, and the problems in it are planted so the checks can be tested. `generate.py` creates it and `analyse.py` is a Python version of the same checks, which writes `docs/sample-report.html`.

## Rebuild

    python3 generate.py
    python3 build_app.py

## Limits

Refunds are assumed to settle in the same payout they are deducted from. Chargebacks, rolling reserves, COD and TDS are not handled yet. Gateway fee rates are matched per payment method, not per card type.
