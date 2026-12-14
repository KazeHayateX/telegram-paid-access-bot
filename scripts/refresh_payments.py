import asyncio, json, uuid
from sqlalchemy import select
from app.core.db import SessionLocal
from app.core.models import Order, Payment
from app.modules.payments.yookassa import client as yk

async def refresh_pending():
    async with SessionLocal() as db:
        rows = (await db.execute(select(Payment, Order).join(Order, Order.id==Payment.order_id).where(Payment.status=='pending', Payment.provider_payment_id.is_not(None)).order_by(Payment.created_at.desc()).limit(50))).all()
        print('PENDING=', len(rows))
        for p, o in rows:
            if not yk.enabled:
                print('YK_DISABLED'); return
            remote = await yk.get_payment(p.provider_payment_id)
            print('payment', p.provider_payment_id, 'remote=', remote.get('status'))
            if remote.get('status') == 'succeeded' and p.status != 'succeeded':
                # reuse webhook processor logic via minimal local call
                from app.modules.payments.service import process_yookassa_webhook
                res = await process_yookassa_webhook(db, {'event':'payment.succeeded','object':{'id':p.provider_payment_id,'status':'succeeded'}})
                print('updated', res)

asyncio.run(refresh_pending())
