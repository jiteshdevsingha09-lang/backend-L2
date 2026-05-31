import asyncio
import os
from datetime import datetime

import requests

from backend.database import SessionLocal, Payout, Transaction, Wallet, log_action, update_agent_status
from backend.websocket_manager import manager


def _has_real_value(value):
    return bool(value and not str(value).strip().startswith("your_"))


async def run_payout():
    db = SessionLocal()
    update_agent_status(db, "payout", "Checking ETH wallet for payments")
    try:
        address = os.getenv("AGENT_WALLET_ADDRESS", "").strip()
        api_key = os.getenv("ETHERSCAN_API_KEY", "").strip()

        if not _has_real_value(address) or not _has_real_value(api_key):
            log_action(
                db,
                agent="payout_agent",
                platform="Wallet",
                gig_title="scan",
                action="Waiting for wallet setup in .env",
                status="done",
            )
            print("[PAYOUT] Waiting for wallet setup in .env", flush=True)
            return

        log_action(
            db,
            agent="payout_agent",
            platform="ETH",
            gig_title="scan",
            action="Checking wallet for new payments...",
            status="running",
        )

        response = requests.get(
            "https://api.etherscan.io/api",
            params={
                "module": "account",
                "action": "txlist",
                "address": address,
                "sort": "desc",
                "apikey": api_key,
                "page": 1,
                "offset": 20,
            },
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        txs = payload.get("result", [])
        if not isinstance(txs, list):
            log_action(
                db,
                agent="payout_agent",
                platform="ETH",
                gig_title="scan",
                action="No new payments found",
                status="done",
            )
            print("[PAYOUT] No transactions found", flush=True)
            return

        new_payments = 0
        for tx in txs:
            tx_hash = tx.get("hash")
            to_address = (tx.get("to") or "").lower()
            if not tx_hash or to_address != address.lower():
                continue
            if tx.get("txreceipt_status") not in ("", "1", None):
                continue

            existing = db.query(Transaction).filter(Transaction.tx_hash == tx_hash).first()
            if existing:
                continue

            amount_eth = float(tx.get("value") or 0) / 1e18
            if amount_eth < 0.0001:
                continue

            try:
                price_response = requests.get(
                    "https://api.coingecko.com/api/v3/simple/price?ids=ethereum&vs_currencies=usd",
                    timeout=5,
                )
                price_response.raise_for_status()
                eth_price = float(price_response.json()["ethereum"]["usd"])
            except Exception:
                eth_price = 3400

            amount_usd = amount_eth * eth_price

            payout = Payout(
                gig_id=tx_hash,
                job_id=tx_hash,
                platform="ETH",
                amount_usd=amount_usd,
                amount_eth=amount_eth,
                status="received",
                received_at=datetime.utcnow(),
                checked_at=datetime.utcnow(),
            )
            db.add(payout)

            wallet = db.query(Wallet).first()
            if not wallet:
                wallet = Wallet(balance_usd=0, balance_eth=0)
                db.add(wallet)
                db.flush()
            wallet.balance_usd = float(wallet.balance_usd or 0) + amount_usd
            wallet.balance_eth = float(wallet.balance_eth or 0) + amount_eth

            transaction = Transaction(
                tx_hash=tx_hash,
                direction="in",
                amount_usd=amount_usd,
                amount_eth=amount_eth,
                to_address=tx.get("to"),
                from_address=tx.get("from"),
            )
            db.add(transaction)
            db.commit()
            new_payments += 1

            log_action(
                db,
                agent="payout_agent",
                platform="ETH",
                gig_title="Payment received",
                action=f"Received {amount_eth:.4f} ETH = ${amount_usd:.2f}",
                status="done",
                amount=amount_usd,
            )
            manager.broadcast_sync(
                {
                    "type": "payout_update",
                    "platform": "ETH",
                    "amount_usd": amount_usd,
                    "amount_eth": amount_eth,
                    "status": "received",
                }
            )
            print(f"[PAYOUT] +{amount_eth:.4f} ETH = ${amount_usd:.2f}", flush=True)

        if new_payments == 0:
            log_action(
                db,
                agent="payout_agent",
                platform="ETH",
                gig_title="scan",
                action="No new payments found",
                status="done",
            )
            print("[PAYOUT] No new ETH payments found", flush=True)

    except Exception as exc:
        log_action(
            db,
            agent="payout_agent",
            platform="ETH",
            gig_title="scan",
            action=f"Wallet scan paused: {exc}",
            status="done",
        )
        print(f"[PAYOUT ERROR] {exc}", flush=True)
    finally:
        db.close()


def run():
    asyncio.run(run_payout())
