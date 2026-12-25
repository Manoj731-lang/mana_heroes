---
name: mana-heroes
description: >-
  Architecture, cricket scoring rules, API endpoints, authentication flows,
  testing, and Docker deployment runbook for the Mana Heroes repository.
  Use when modifying backend/scoring/, frontend/src/, auth/OTP flows, or
  deploying Mana Heroes.
---

# Mana Heroes Development & Deployment Skill

Full-stack cricket tournament and live scoring platform:
- **Backend**: Django + Django REST Framework (`backend/config/`, `backend/scoring/`)
- **Frontend**: React 18 + Vite (`frontend/src/App.jsx`, `frontend/src/api.js`, `frontend/src/styles.css`)
- **Database**: SQLite for local dev (`backend/db.sqlite3`); PostgreSQL in production via `DB_ENGINE` env vars.

## Key Domain Rules (Enforce Server-Side + UI)

1. **Tournaments & Ownership**
   - `Tournament` owns `Team` and `Match`. Team names are unique per tournament.
   - Public users can read all tournaments, matches (`UPCOMING`, `LIVE`, `DONE`), teams, leaderboards, and player profiles without logging in.
   - Writes require the tournament's organizer (`owner`) or a Django superuser (`is_superuser=True`). When `DJANGO_DEBUG=false`, unowned (`owner=None`) tournaments cannot be modified.

2. **Squads & Players**
   - `Player.email` is the **primary key** (normalized lowercase, immutable after creation).
   - `Player.phone` is **unique** (7–15 digits).
   - Match creation requires each team to have **11–15 players**, **1 Captain (`C`)**, **1 Vice-Captain (`VC`)**, and **1 Wicket-keeper (`WK`)**.
   - Player profile endpoint: `GET /api/players/<email>/profile/` (career batting/bowling stats, `motm_count`, match history).

3. **Live Scoring, Strike Rotation & Overs**
   - Out batters are **locked** for the remainder of that innings (`out_batter_emails`).
   - Bowlers change after **6 legal deliveries** (`WD`/`NB` do not count) and **cannot bowl consecutive overs** (`restricted_bowler_email`).
   - `innings_1_overs` and `innings_2_overs` are editable per innings (cannot be reduced below overs already started).
   - Automatic strike rotation: odd runs/byes/leg-byes swap during the ball; ends flip after every over; wides/no-balls continue the over; **Caught (MCC 2022)** places the new batter at the caught batter's end regardless of crossing; **Run out** handles all 4 crossed/dismissed combinations and does not credit a wicket to the bowler.
   - Auto-computed **strike rate** (batting) and **economy** (bowling) on match summary and leaderboard.
   - When the target is chased (`inn2 >= inn1 + 1`) or innings 2 completes (overs or 10 wickets), the match auto-completes (`status="DONE"`), computes `result` (wickets remaining or runs margin / tie), and automatically selects **Man of the Match** (`man_of_the_match`). `Undo` reopens the match if the winning/final ball is reverted.

4. **Unified Authentication & Email OTP**
   - Single login endpoint: `POST /api/auth/login/` (accepts email or superuser username).
   - Single UI login route: `/login` or header **Login** button (with **Player Register**, **Conduct Tournament**, and **Forgot Password** tabs).
   - OTP endpoints (`POST /api/auth/send-otp/` with `purpose`: `REGISTER`, `PLAYER_REGISTER`, or `RESET`) use `secrets.randbelow` and `hmac.compare_digest`, throttled at `5/min`.
   - Auth endpoints (`login`, `register`, `player-register`, `forgot-password`) are throttled at `15/min`.
   - Superuser API: `GET / POST /api/superuser/users/` registers `MAIN_USER`, `ORGANIZER` (+ tournament dashboard), `PLAYER` (existing player email), and `SUPERUSER`.

## Local Commands

```powershell
# Backend tests (must pass before finishing changes)
python backend/manage.py test scoring

# Migrations
python backend/manage.py makemigrations scoring
python backend/manage.py migrate

# Local servers
python backend/manage.py runserver 127.0.0.1:8000
cd frontend; npm.cmd run dev

# Production frontend build
cd frontend; npm.cmd run build
```

## Production & Docker

- Copy `backend/.env.example` to `backend/.env` and set `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, SMTP settings (Gmail port `465` uses `EMAIL_USE_SSL=true`, `EMAIL_USE_TLS=false`), and PostgreSQL vars if used.
- Build and run the container:
  ```bash
  docker build -t mana-heroes .
  docker run -p 8000:8000 --env-file backend/.env mana-heroes
  ```
- Verify production config:
  ```powershell
  $env:DJANGO_DEBUG="false"; $env:DJANGO_SECRET_KEY="replace-with-50-plus-char-key"; $env:DJANGO_ALLOWED_HOSTS="example.com"; python backend/manage.py check --deploy
  ```
- Health check: `GET /api/health/`
