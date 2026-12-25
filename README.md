# Mana Heroes – Cricket Scoring & Tournament Platform
Django REST Framework (backend) + React/Vite (frontend).

## Local Development
```bash
cd backend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```
```bash
cd frontend
npm install
npm run dev   # http://localhost:5173 (proxies /api to :8000)
```

## Production Deployment
1. Build the frontend bundle:
   ```bash
   cd frontend && npm ci && npm run build
   ```
2. Configure environment variables (see [backend/.env.example](backend/.env.example)):
   - `DJANGO_DEBUG=false`
   - `DJANGO_SECRET_KEY=<random-50+-char-secret>`
   - `DJANGO_ALLOWED_HOSTS=yourdomain.com`
   - `CORS_ALLOWED_ORIGINS=https://yourdomain.com`
   - `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=true`
   - `DB_ENGINE=django.db.backends.postgresql` (plus `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`)
3. Collect static files, apply migrations, and run with Gunicorn behind HTTPS (Nginx/Caddy):
   ```bash
   cd backend
   python manage.py migrate
   python manage.py collectstatic --noinput
   gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
   ```
4. Health check endpoint: `GET /api/health/`
