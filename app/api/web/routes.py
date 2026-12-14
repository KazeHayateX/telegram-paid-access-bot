from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter()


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
    h1{{margin:0 0 12px;font-size:36px}} h2{{margin-top:0}}
    p{{line-height:1.6;color:#c7d2fe}}
    .muted{{color:#94a3b8}}
    .btn{{display:inline-block;margin-top:16px;margin-right:10px;padding:12px 18px;border-radius:12px;text-decoration:none;font-weight:600}}
    .btn-primary{{background:#6d5efc;color:white}}
    .btn-secondary{{background:#1f2a4d;color:#e2e8f0;border:1px solid #33406e}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;margin-top:24px}}
    .feat{{background:#10172d;border:1px solid #263055;border-radius:16px;padding:18px}}
    .badge{{display:inline-block;padding:6px 10px;border-radius:999px;background:#1f2a4d;color:#c7d2fe;font-size:12px;margin-bottom:14px}}
    code{{background:#0f172a;padding:2px 6px;border-radius:6px}}
  </style>
</head>
<body>
  <div class='wrap'>
    <div class='card'>
      <div class='badge'>{brand} • платформа платного доступа</div>
      {body}
      <p class='muted' style='margin-top:28px'>API: <code>/docs</code> • Health: <code>/healthz</code></p>
    </div>
  </div>
</body>
</html>"""


@router.get("/", response_class=HTMLResponse)
async def index() -> str:
    brand = settings.app_brand or "GateKey"
    bot_link = f"https://t.me/{settings.telegram_bot_username}" if settings.telegram_bot_username else "#"
    bot_btn = (
        f"<a class='btn btn-primary' href='{bot_link}'>Открыть Telegram-бота</a>"
        if settings.telegram_bot_username
        else "<span class='btn btn-primary' style='opacity:.7;cursor:default'>Укажите TELEGRAM_BOT_USERNAME в .env</span>"
    )
    return _page(
        brand,
        f"""
      <h1>{brand}</h1>
      <p>Готовая платформа для продажи платного доступа: Telegram-бот, каталог, оплата YooKassa, автоматическая проверка платежей и выдача доступа.</p>
      {bot_btn}
      <a class='btn btn-secondary' href='/docs'>Открыть API Docs</a>
      <div class='grid'>
        <div class='feat'><h3>🛍 Каталог</h3><p>Товары, подписки, цифровые продукты и услуги.</p></div>
        <div class='feat'><h3>💳 Оплата</h3><p>Интеграция с YooKassa и проверка статуса платежа.</p></div>
        <div class='feat'><h3>🔑 Выдача доступа</h3><p>Автоматическая выдача после подтверждения оплаты.</p></div>
        <div class='feat'><h3>🛠 Админка</h3><p>Статистика и управление прямо в Telegram-боте.</p></div>
      </div>
      """,
    )


@router.get("/payment/result", response_class=HTMLResponse)
async def payment_result() -> str:
    brand = settings.app_brand or "GateKey"
    bot_link = f"https://t.me/{settings.telegram_bot_username}" if settings.telegram_bot_username else ""
    bot_btn = f"<a class='btn btn-primary' href='{bot_link}'>Вернуться в бот</a>" if bot_link else ""
    return _page(
        f"Оплата — {brand}",
        f"""
      <h1>Оплата обрабатывается</h1>
      <p>Если платёж прошёл успешно, вернитесь в Telegram-бот и нажмите <b>«Проверить оплату»</b>. Доступ появится в разделе <b>«Мои покупки»</b>.</p>
      <p class='muted'>В локальном режиме без публичного webhook подтверждение может потребовать ручной проверки кнопкой в боте.</p>
      {bot_btn}
      <a class='btn btn-secondary' href='/'>На главную</a>
      """,
    )
