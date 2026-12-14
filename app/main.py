from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text

from app.api.admin.routes import router as admin_router
from app.api.v1.routes import router as v1_router
from app.api.webhooks.routes import router as webhooks_router
from app.core.config import settings
from app.core.db import engine
from app.core.errors import AppError
from app.core.logging import configure_logging, logger
from app.core.middleware import request_context_middleware
from app.core.redis import close_redis, ping_redis


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("app.start", env=settings.app_env)
    yield
    await close_redis()
    await engine.dispose()
    logger.info("app.stop")


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.middleware("http")(request_context_middleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "local" else [settings.app_base_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(v1_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/admin")
app.include_router(webhooks_router, prefix="/webhooks")


def _page(title: str, body: str) -> str:
    brand = settings.app_brand or "GateKey"
    return f"""<!doctype html>
<html lang='ru'>
<head>
  <meta charset='utf-8'/>
  <meta name='viewport' content='width=device-width, initial-scale=1'/>
  <title>{title}</title>
  <style>
    body{{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;margin:0;background:#0b1020;color:#eef2ff}}
    .wrap{{max-width:900px;margin:0 auto;padding:48px 20px}}
    .card{{background:#141b34;border:1px solid #263055;border-radius:20px;padding:28px;box-shadow:0 10px 30px rgba(0,0,0,.25)}}
    h1{{margin:0 0 12px;font-size:36px}} p{{line-height:1.6;color:#c7d2fe}} .muted{{color:#94a3b8}}
    .btn{{display:inline-block;margin-top:16px;margin-right:10px;padding:12px 18px;border-radius:12px;text-decoration:none;font-weight:600}}
    .btn-primary{{background:#6d5efc;color:white}} .btn-secondary{{background:#1f2a4d;color:#e2e8f0;border:1px solid #33406e}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;margin-top:24px}}
    .feat{{background:#10172d;border:1px solid #263055;border-radius:16px;padding:18px}}
    .badge{{display:inline-block;padding:6px 10px;border-radius:999px;background:#1f2a4d;color:#c7d2fe;font-size:12px;margin-bottom:14px}}
    code{{background:#0f172a;padding:2px 6px;border-radius:6px}}
  </style>
</head>
<body><div class='wrap'><div class='card'>
  <div class='badge'>{brand} • платформа платного доступа</div>
  {body}
  <p class='muted' style='margin-top:28px'>API: <code>/docs</code> • Health: <code>/healthz</code></p>
</div></div></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    brand = settings.app_brand or "GateKey"
    bot_link = f"https://t.me/{settings.telegram_bot_username}" if settings.telegram_bot_username else ""
    bot_btn = f"<a class='btn btn-primary' href='{bot_link}'>Открыть Telegram-бота</a>" if bot_link else "<span class='btn btn-primary' style='opacity:.75'>Укажите TELEGRAM_BOT_USERNAME в .env</span>"
    return _page(brand, f"""
      <h1>{brand}</h1>
      <p>Платформа для продажи платного доступа: Telegram-бот, каталог, оплата YooKassa, проверка платежей и выдача доступа.</p>
      {bot_btn}
      <a class='btn btn-secondary' href='/docs'>Открыть API Docs</a>
      <div class='grid'>
        <div class='feat'><h3>🛍 Каталог</h3><p>Подписки, цифровые продукты и услуги.</p></div>
        <div class='feat'><h3>💳 Оплата</h3><p>YooKassa + проверка статуса платежа.</p></div>
        <div class='feat'><h3>🔑 Доступ</h3><p>Автоматическая выдача после подтверждения.</p></div>
        <div class='feat'><h3>🛠 Админка</h3><p>Статистика и управление в Telegram.</p></div>
      </div>
    """)


@app.get("/payment/result", response_class=HTMLResponse)
async def payment_result() -> str:
    brand = settings.app_brand or "GateKey"
    bot_link = f"https://t.me/{settings.telegram_bot_username}" if settings.telegram_bot_username else ""
    bot_btn = f"<a class='btn btn-primary' href='{bot_link}'>Вернуться в бот</a>" if bot_link else ""
    return _page(f"Оплата — {brand}", f"""
      <h1>Оплата обрабатывается</h1>
      <p>Если платёж прошёл успешно, вернитесь в Telegram-бот и нажмите <b>«Проверить оплату»</b>. Доступ появится в разделе <b>«Мои покупки»</b>.</p>
      <p class='muted'>При локальном запуске без публичного webhook подтверждение может потребовать ручной проверки кнопкой в боте.</p>
      {bot_btn}
      <a class='btn btn-secondary' href='/'>На главную</a>
    """)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=400,
        content={
            "error": {
                "code": "validation_error",
                "message": "Invalid request",
                "details": {"errors": exc.errors()},
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception("http.error")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Internal server error",
                "details": {},
                "request_id": getattr(request.state, "request_id", None),
            }
        },
    )


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    checks: dict[str, str] = {}
    ok = True
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error:{type(e).__name__}"
        ok = False

    redis_ok = await ping_redis()
    checks["redis"] = "ok" if redis_ok else "error"
    if not redis_ok:
        ok = False

    checks["kafka"] = "skipped"
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "degraded", "checks": checks})
