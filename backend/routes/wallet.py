from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.blockchain.wallet import get_address, get_balance, get_real_transactions, send_to_user
from backend.database import SessionLocal, Transaction

router = APIRouter()


class SendRequest(BaseModel):
    to_address: str
    amount_usd: float


@router.get("/wallet/balance")
def wallet_balance():
    return get_balance()


@router.get("/wallet/address")
def wallet_address():
    return {"address": get_address(), "network": "ethereum-mainnet", "is_real": True}


@router.post("/wallet/send")
def wallet_send(request: SendRequest):
    if request.amount_usd <= 0:
        raise HTTPException(status_code=400, detail="Amount must be greater than zero")
    result = send_to_user(request.to_address, request.amount_usd)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Ethereum transaction failed"))

    db = SessionLocal()
    try:
        tx = Transaction(
            tx_hash=result["tx_hash"],
            direction="out",
            amount_usd=request.amount_usd,
            amount_eth=result["amount_eth"],
            to_address=request.to_address,
            from_address=get_address(),
        )
        db.add(tx)
        db.commit()
    finally:
        db.close()

    return {
        "status": "sent",
        "success": True,
        "tx_hash": result["tx_hash"],
        "block_number": result["block_number"],
        "amount_eth": result["amount_eth"],
        "amount_usd": result["amount_usd"],
        "timestamp": result["timestamp"],
        "network": "ethereum-mainnet",
    }


@router.get("/wallet/history")
def wallet_history():
    return get_real_transactions()
