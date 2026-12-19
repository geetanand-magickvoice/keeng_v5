# Keeng — run on both hosts

| URL | Role |
|---|---|
| http://103.30.72.18:8080/dashboard | App (HTTP / IP) |
| https://keeng.app/ | Same app (HTTPS / domain) |

Both must hit **this Docker stack** (nginx + API + Postgres).

## 1. Point keeng.app at the server

Right now `https://keeng.app` may still be Framer. For the salon app:

1. DNS `A` record: `keeng.app` → `103.30.72.18`
2. Put TLS in front (Caddy / Cloudflare / nginx) proxying to `127.0.0.1:8080`
3. Keep port **8080** open for the IP URL

## 2. Deploy

```bash
cd /path/to/keeng_pre_prod_final
cp .env.server .env
# set SMTP_*, PLATFORM_ADMIN_*, secrets

docker compose up -d --build
docker compose exec api python -m app.scripts.bootstrap_platform   # first time only
```

## 3. Dual-host settings (already in `.env.server`)

```env
CORS_ORIGINS=http://103.30.72.18:8080,https://keeng.app,https://www.keeng.app
FRONTEND_URL=https://keeng.app
PUBLIC_URL=https://keeng.app
REFRESH_COOKIE_SECURE=false
REFRESH_COOKIE_SAMESITE=lax
```

- **CORS** allows both browser origins.
- **Cookie Secure=false** so login works on HTTP IP *and* HTTPS domain.
- Invite / email links use `https://keeng.app`.

When you drop the IP URL and only use HTTPS:

```env
REFRESH_COOKIE_SECURE=true
CORS_ORIGINS=https://keeng.app,https://www.keeng.app
```

## 4. Smoke check

```bash
curl -s http://103.30.72.18:8080/health
curl -s http://103.30.72.18:8080/ready
curl -sI https://keeng.app/dashboard | head
```

Open:

- http://103.30.72.18:8080/login
- http://103.30.72.18:8080/dashboard
- https://keeng.app/login
- https://keeng.app/dashboard
