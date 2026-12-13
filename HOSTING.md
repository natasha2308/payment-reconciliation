# Putting the backend online

The page on GitHub Pages stores accounts in the visitor's own browser. To keep them on a server, with a login for each shop, run the backend from the `server` folder with a Postgres database.

## What you get

- Each shop signs in with an email and password and sees only its own customers.
- Data lives in Postgres, so it survives restarts and works from any phone or laptop.
- Mistakes are undone with a reversal entry. Nothing in a customer's history is deleted.

## Option 1: Render (free plan)

1. Push this repo to GitHub (it already is).
2. On render.com choose **New > Blueprint** and pick this repo. It reads `render.yaml`, creates the web service and a Postgres database, and sets `DATABASE_URL`, `SECRET_KEY` (random), `REQUIRE_LOGIN=1` and `CORS_ORIGINS`.
3. When it is live, open the Regular customers tab on the site, open "Save to your own backend", paste the service address (like `https://settlement-check-api.onrender.com`), press Connect, and create an account.

On the free plan the service sleeps after a quiet spell, so the first request can take about a minute. The free Postgres database also expires after a limited period, so move to a paid plan before keeping real customers' money records there.

## Option 2: Docker anywhere

    docker build -t settlement-check-api .
    docker run -p 8000:8000 \
      -e DATABASE_URL=postgresql://user:pass@host:5432/dbname \
      -e REQUIRE_LOGIN=1 -e SECRET_KEY=$(openssl rand -hex 32) \
      -e CORS_ORIGINS=https://natasha2308.github.io \
      settlement-check-api

## Settings

| Variable | What it does |
| --- | --- |
| `DATABASE_URL` | `postgres://...` uses Postgres. Without it the server uses a SQLite file (`KHATA_DB`). |
| `REQUIRE_LOGIN` | `1` turns on sign-in and keeps every shop's data separate. |
| `SECRET_KEY` | Signs login tokens. Set it, or everyone is signed out at every restart. |
| `ALLOW_SIGNUP` | `0` stops new accounts once your own shops have signed up. |
| `CORS_ORIGINS` | The sites allowed to call the API. Set it to your Pages address. |
| `API_KEY` | Only when `REQUIRE_LOGIN` is off: one shared key sent as `X-API-Key`. |

## Not done yet

- No password reset by email. A forgotten password means creating a new account.
- No limit on sign-up attempts or login guesses. Close sign-up with `ALLOW_SIGNUP=0` once your shops are in.
- Passwords are stored as salted scrypt hashes and logins last 30 days, but this has not had an outside security review. Do not treat it as production banking software.
- The Render files and the Dockerfile were written to the documented formats but I could not deploy them from here. The backend itself is tested against a real Postgres 16 (`DATABASE_URL=... python3 -m pytest server`).
