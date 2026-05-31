import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.blockchain.chain import w3
from backend.blockchain.wallet import get_balance
from backend.config import settings
from backend.database import init_db
from backend.kill_switch import check_kill_switch, reset_weekly
from backend.main_ai import MainAI
from backend.routes.credentials import router as credentials_router
from backend.routes.dashboard import router as dashboard_router
from backend.routes.payment import router as payment_router
from backend.routes.payouts import router as payouts_router
from backend.routes.wallet import router as wallet_router
from backend.websocket_manager import manager

scheduler = AsyncIOScheduler(timezone="UTC")
main_ai = None

app = FastAPI(title="AgentX Backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(dashboard_router)
app.include_router(wallet_router)
app.include_router(payouts_router)
app.include_router(credentials_router, tags=["credentials"])
app.include_router(payment_router, tags=["payment"])


@app.on_event("startup")
async def startup_event():
    global auto_loop_task
    init_db()

    if w3.is_connected():
        print(f"[OK] Infura connected Block #{w3.eth.block_number}", flush=True)
    else:
        print("[FAIL] Infura not connected", flush=True)

    balance = get_balance()
    print(f"[OK] Wallet: {balance['address']} = ${balance['balance_usd']}", flush=True)

    if not scheduler.running:
        scheduler.add_job(lambda: check_kill_switch(), "interval", hours=1, id="kill_switch", replace_existing=True)
        scheduler.add_job(
            lambda: check_kill_switch(),
            "cron",
            day_of_week="sun",
            hour=23,
            minute=59,
            second=59,
            id="kill_switch_deadline",
            replace_existing=True,
        )
        scheduler.add_job(reset_weekly, "cron", day_of_week="mon", hour=0, minute=1, id="weekly_reset", replace_existing=True)
        scheduler.start()

    check_kill_switch()
    global main_ai
    main_ai = MainAI()
    main_ai.start()
    print("[AGENTX] Main AI started", flush=True)


@app.on_event("shutdown")
async def shutdown_event():
    if main_ai is not None:
        await main_ai.shutdown()
    if scheduler.running:
        scheduler.shutdown(wait=False)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
