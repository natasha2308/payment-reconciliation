# Settlement analysis

Most reconciliation demos match payments one by one. This one works the way real gateway reports do: one bank payout covers many orders, and the question is why money is short, late or missing.

![Dashboard](docs/preview.png)

All data is made up. Contract rates are examples, and the errors are planted so the checks can be tested.

## What it does

- Matches each bank credit to its orders and refunds through the settlement reference (UTR), many orders to one credit.
- Recomputes every fee and GST from the agreed rate and flags where the gateway charged more.
- Counts working days, so weekends don't look like delays, and shows which payment method pays out late.
- Ages payments that were collected but never paid out.
- Checks that every rupee is accounted for. If the totals don't tie out, the build stops.
- Importing the same file twice can't double count, because transaction IDs are unique.
- Writes a ready-to-send email to the gateway.

## Run it

    python3 generate.py
    python3 analyse.py

Then open `docs/index.html`.

## Limits

Refunds are assumed to settle in the same payout they are deducted from. Chargebacks, rolling reserves, COD and TDS are not handled yet.
