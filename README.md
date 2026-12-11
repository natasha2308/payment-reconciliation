# Payment Reconciliation

A payment gateway says a customer paid. Did the money actually reach the bank? This project checks that for 1,000 payments and lists every one that needs a human to look at it.

![Dashboard](docs/preview.png)

**The data is made up.** `generate_data.py` creates it and plants errors on purpose, so I can check that the queries catch them.

## What it checks

| Check | What it means |
|---|---|
| Missing in bank | Payment succeeded but no money arrived |
| Wrong amount | Bank credit doesn't match the payment minus the 2% fee |
| Late settlement | Money took more than 3 calendar days |
| Duplicate credit | The same payment was credited twice |
| Unknown credit | Money arrived with no gateway record |
| Failed but received | Gateway says failed, bank says paid (none in this sample) |

## Results

| Issue | Cases | Amount (Rs) |
|---|---|---|
| Late settlement | 20 | 75,654.04 |
| Missing in bank | 12 | 44,601.76 |
| Duplicate credit | 8 | 21,800.10 |
| Unknown credit | 5 | 7,927.00 |
| Wrong amount | 15 | 1,300.00 |

## What I'd do first

1. Chase the 12 missing payments with the gateway. This money hasn't arrived at all.
2. Confirm the duplicate credits before anyone spends them, since the bank may reverse them.
3. Trace the 5 unknown credits.
4. Raise the late and short payments with the gateway as a pattern, not one by one.

Late money did arrive, so its total is a cash flow delay and not a loss.

## Run it

You only need Python 3.

    python3 generate_data.py
    python3 reconcile.py
    python3 build_dashboard.py

Then open `docs/index.html`. It's a work queue where you can filter problems, compare both records, add notes and mark items resolved. Notes stay in your browser only.
    python3 build_dashboard.py

Then open `index.html` to see the dashboard.

The full list of problem payments goes to `output/exceptions.csv`. The SQL is in `queries.sql`.

## Limits

Real bank statements often have no clean reference, and one credit can cover many payments. This version assumes one credit per payment. Next I'd add batch settlements and weekends.
