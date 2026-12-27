from datetime import datetime

from .core import *  # noqa: F401,F403   (tests reach these through main; the route files import what they use)
from . import demo, oidc, routes_alerts, routes_auth, routes_bills, routes_budget, routes_data, routes_guide, routes_invites, routes_les, routes_money, routes_oidc
from .errors import DomainError
from .repos import households as households_repo
from .services import alerts as alerts_service

BACKUP_DIR = "" if demo.ON else os.environ.get("BACKUP_DIR", "data/backups")   # the demo keeps no backups
MAX_BODY = 6 * 1024 * 1024
VERSIONED = ("/static/app.js", "/static/app.css", "/static/look.js")   # the page links these with ?v=BUILD

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# Browser features the page never uses are switched off. Passkeys stay on for this site only.
PERMISSIONS = ("accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), "
               "midi=(), payment=(), usb=(), publickey-credentials-get=(self), publickey-credentials-create=(self)")


def _backup_loop():
    while True:
        try:
            if not (Path(BACKUP_DIR) / f"budget-{date.today().isoformat()}.db").exists():
                conn = db.connect()
                db.backup(conn, BACKUP_DIR)
                conn.close()
        except Exception as e:  # keep the app up; the README says to check the backup folder
            print(f"backup failed: {e}", flush=True)
            try:
                audit.backup_failed(e)   # in the security log, and an email to the server's admin
            except Exception as e2:   # the alert itself failed (no mail set up, say); say so in the server log
                print(f"backup alert failed: {type(e2).__name__}", flush=True)
        time.sleep(3600)


def _alert_loop():
    """Phone alerts, every five minutes. Never in the demo (it returns before this starts)."""
    while True:
        time.sleep(300)
        try:
            conn = db.connect()
            try:
                alerts_service.send_due(conn, datetime.now(), auth.SESSION_IDLE, routes_budget.over_limit)
            finally:
                conn.close()
        except Exception as e:   # keep the app up, and say so without anyone's data
            print(f"phone alerts failed: {type(e).__name__}", flush=True)


@asynccontextmanager
async def lifespan(app):
    auth.check_config()
    oidc.check_config(auth.MODE)
    db.check_writable(Path(db.DB_PATH).parent, "the database")
    if db.KEY_FILE:
        db.check_writable(Path(db.KEY_FILE).parent, "the encryption key")
    if BACKUP_DIR:
        db.check_writable(BACKUP_DIR, "the backups")
    db.load_key()
    if not db.encrypted():
        print("\n  Note: the database isn't encrypted (no BUDGET_KEY_FILE set).\n", flush=True)
    conn = db.init(backup_dir=BACKUP_DIR or None)
    if demo.ON:   # sample data only: refuses a database with real accounts, and needs no setup code
        demo.check_database(conn)
        conn.close()
        print("\n  Demo mode: every visitor gets their own sample budget, deleted after 24 hours.\n", flush=True)
        yield
        return
    mail.load(conn)
    if households_repo.user_count(conn) == 0:
        # Whoever reaches the page first must also see this log, so a stranger can't claim the app.
        auth.SETUP_CODE = auth.new_setup_code()
        print(f"\n  No users yet. Open the app and use this setup code: {auth.SETUP_CODE}\n", flush=True)
    conn.close()
    if BACKUP_DIR:
        threading.Thread(target=_backup_loop, daemon=True).start()
    threading.Thread(target=_alert_loop, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)   # the script and styles shrink to about a quarter


@app.middleware("http")
async def guard(request: Request, call_next):
    resp = None
    if demo.ON and demo.blocked(request.url.path):
        resp = JSONResponse({"detail": "That's turned off in the demo."}, status_code=403)
    elif (demo.ON and request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD")
          and not request.url.path.endswith("/subscription-charges")   # part of loading a month, not a change you made
          and demo.too_fast(auth.client_ip(request))):
        resp = JSONResponse({"detail": "That's a lot of changes at once. Wait a minute and try again."}, status_code=429)
    elif request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD"):
        # JSON-only writes force a CORS preflight, and the Origin check blocks other sites.
        if not request.headers.get("content-type", "").startswith("application/json"):
            resp = JSONResponse({"detail": "Send JSON."}, status_code=415)
        else:
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                resp = JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
    if resp is None:
        resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = PERMISSIONS
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"     # no other site's window keeps a handle on this one
    resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"   # other sites can't load these responses
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"   # a private app: keep it out of search results
    if auth.is_https(request):   # reached over HTTPS: tell the browser to stay on it (not on plain-http LAN)
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Build"] = BUILD
    elif (request.url.path in VERSIONED and request.query_params.get("v") == BUILD
          and resp.status_code == 200):
        # The script and styles at this build's address. BUILD is a hash of their contents, so a
        # new release gets a new address and this copy can be kept without asking again.
        # "private": only the phone keeps it, never Cloudflare or another shared cache.
        resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    elif request.url.path.startswith("/static/fonts/") and resp.status_code == 200:
        resp.headers["Cache-Control"] = "private, max-age=2592000"   # fonts never change; a month
    else:
        # The page and everything else: browsers may keep a copy but must check it's current
        # (a cheap 304), so an update shows up on the next load instead of whenever. The page
        # names the new script and styles, so they update with it.
        resp.headers["Cache-Control"] = "no-cache"
    return resp


class BodyLimit:
    """Caps every request body at MAX_BODY by counting the bytes as they arrive, so a body sent in
    chunks with no Content-Length can't get past it. A Content-Length that isn't a number gets a
    400 instead of crashing. Added last, so it runs first, before anything reads the body."""

    def __init__(self, app, limit):
        self.app, self._limit = app, limit

    @property
    def limit(self):
        return demo.MAX_BODY if demo.ON else self._limit   # the demo takes small requests only

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length")
        if length is not None:
            try:
                n = int(length)
                if n < 0:
                    raise ValueError
            except ValueError:
                return await JSONResponse({"detail": "Bad Content-Length."}, status_code=400)(scope, receive, send)
            if n > self.limit:
                return await JSONResponse({"detail": "Upload is too large."}, status_code=413)(scope, receive, send)
        seen, too_big, answered = 0, False, False

        async def counted():
            nonlocal seen, too_big
            if too_big:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:   # stop reading here; the rest is never taken in
                    too_big = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def reply(message):
            # Once the body was too big, whatever the app says becomes a plain 413.
            nonlocal answered
            if not too_big:
                return await send(message)
            if not answered:
                answered = True
                await JSONResponse({"detail": "Upload is too large."}, status_code=413)(scope, counted, send)

        await self.app(scope, counted, reply)


app.add_middleware(BodyLimit, limit=MAX_BODY)


async def _demo_full(request, exc):
    """A demo copy at its row cap (see demo.cap_rows) says so plainly. Anything else is a real error."""
    if demo.ON and "demo copy is full" in str(exc):
        return JSONResponse({"detail": demo.FULL}, status_code=403)
    raise exc


for _cls in db.IntegrityError:
    app.add_exception_handler(_cls, _demo_full)


@app.exception_handler(DomainError)
async def _domain_error(request, exc):
    """A business rule said no (app/errors.py). Same reply shape as HTTPException."""
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


# ---------- routes ----------
@app.get("/")
def index():
    return HTMLResponse(share_tags(INDEX_HTML, mail.app_url()))


def share_tags(page, base):
    """Link previews (Messages, Slack, Discord) need the image as a full address, which only the
    app's saved address can give. Without one the page stays exactly as built."""
    if not base.startswith(("https://", "http://")):
        return page
    from html import escape
    base = escape(base, quote=True)
    tags = (f'<meta property="og:url" content="{base}/">\n'
            f'<meta property="og:image" content="{base}/static/og.jpg">\n'
            f'<meta name="twitter:image" content="{base}/static/og.jpg">\n')
    return page.replace("</head>", tags + "</head>", 1)


# Phones and browsers also ask for icons at these fixed addresses, whatever the page says.
@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
def touch_icon():
    return FileResponse(STATIC / "icon-180.png", media_type="image/png")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "favicon.ico", media_type="image/x-icon")


@app.get("/sw.js")
def service_worker():
    """At the top, not under /static, because a browser only lets it cover its own folder."""
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


@app.api_route("/static/app.js", methods=["GET", "HEAD"])
def app_js():
    return Response(APP_JS, media_type="text/javascript; charset=utf-8")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def security_log(request: Request, call_next):
    """Log account and server changes that worked (see app/audit.py), and tell the server's admin
    when someone new becomes an admin. Only the action and the person are kept, never the body."""
    method, path = request.method, request.url.path
    hit = audit.match(method, path) if path.startswith("/api/") else None
    watch = path.startswith("/api/") and audit.may_make_admin(method, path)
    if not hit and not watch:
        return await call_next(request)
    conn = db.connect()
    try:
        target = audit.username(conn, hit[1]) if hit and hit[1] else None   # before: a removed person is gone after
        before = audit.admin_ids(conn) if watch else set()
    except Exception:
        target, before = None, set()   # no database yet (first setup)
    finally:
        conn.close()
    response = await call_next(request)
    if response.status_code < 400:
        user = getattr(request.state, "user", None)
        actor, ip = (user["username"] if user is not None else ""), auth.client_ip(request)
        conn = db.connect()
        try:
            if hit:
                audit.record(conn, actor, hit[0].format(target=target or "someone"), ip)
            if watch:
                audit.new_admins(conn, before, actor, ip)
        finally:
            conn.close()
    return response


@app.get("/api/admin/security-log")
def admin_security_log(c=Depends(server_ctx)):
    conn, _ = c
    return {"events": audit.recent(conn)}


@app.get("/api/admin/backups")
def admin_backups(c=Depends(server_ctx)):
    files = sorted(Path(BACKUP_DIR).glob("budget-*.db")) if BACKUP_DIR else []
    plain = db.plain_copies(BACKUP_DIR) if db.encrypted() else []
    return {"enabled": bool(BACKUP_DIR), "count": len(files),
            "latest": files[-1].name[7:17] if files else None,
            "encrypted": db.encrypted(), "plain_copies": len(plain)}


@app.delete("/api/admin/backups/plain")
def admin_remove_plain(c=Depends(server_ctx)):
    """Delete unencrypted copies from the backups folder, once the live database checks out."""
    try:
        return {"removed": db.remove_plain_copies(BACKUP_DIR)}
    except RuntimeError as e:
        raise HTTPException(409, str(e))



# Each part of the API lives in its own file. The generic routes in routes_money go last so specific ones win.
for _r in (routes_alerts, routes_auth, routes_oidc, routes_bills, routes_budget, routes_data, routes_guide, routes_invites, routes_les, routes_money):
    app.include_router(_r.router)
