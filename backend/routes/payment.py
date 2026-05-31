import os

import requests
from fastapi import APIRouter
from pydantic import BaseModel


router = APIRouter()

OWNER_WALLET = os.getenv("OWNER_WALLET", "0x68763Aaf039Ef1bcadA4A4dC8fc0F306f9033b14")
REQUIRED_USD = 90


class VerifyRequest(BaseModel):
    tx_hash: str


def _eth_price():
    response = requests.get(
        "https://api.coingecko.com/api/v3/simple/price",
        params={"ids": "ethereum", "vs_currencies": "usd"},
        timeout=5,
    )
    response.raise_for_status()
    return float(response.json()["ethereum"]["usd"])


@router.post("/payment/verify")
async def verify_payment(data: VerifyRequest):
    try:
        tx_hash = data.tx_hash.strip()
        if not tx_hash:
            return {"verified": False, "message": "Please enter your transaction hash."}

        response = requests.get(
            "https://api.etherscan.io/api",
            params={
                "module": "proxy",
                "action": "eth_getTransactionByHash",
                "txhash": tx_hash,
                "apikey": os.getenv("ETHERSCAN_API_KEY", ""),
            },
            timeout=15,
        )
        response.raise_for_status()
        result = response.json().get("result")

        if not result:
            return {
                "verified": False,
                "message": "Transaction not found. Please wait 1 minute and try again.",
            }

        to_address = (result.get("to") or "").lower()
        if to_address != OWNER_WALLET.lower():
            return {
                "verified": False,
                "message": "Payment not sent to correct wallet address.",
            }

        value_wei = int(result.get("value", "0"), 16)
        value_eth = value_wei / 1e18
        eth_price = _eth_price()
        value_usd = value_eth * eth_price

        if value_usd < (REQUIRED_USD * 0.95):
            return {
                "verified": False,
                "message": f"Payment too low. Received ${value_usd:.2f} but need ${REQUIRED_USD}.",
            }

        return {
            "verified": True,
            "message": "Payment verified! Welcome to AgentX.",
            "amount_eth": round(value_eth, 6),
            "amount_usd": round(value_usd, 2),
            "tx_hash": tx_hash,
        }
    except Exception as exc:
        return {"verified": False, "message": f"Verification error: {exc}"}


@router.get("/payment/eth-price")
async def get_eth_price():
    try:
        price = _eth_price()
        return {
            "eth_price": price,
            "required_usd": REQUIRED_USD,
            "required_eth": round(REQUIRED_USD / price, 6),
        }
    except Exception:
        return {
            "eth_price": 3400,
            "required_usd": REQUIRED_USD,
            "required_eth": 0.0265,
        }
