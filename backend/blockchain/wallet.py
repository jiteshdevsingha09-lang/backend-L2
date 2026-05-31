import os
from datetime import datetime

import requests
from dotenv import load_dotenv
from eth_account import Account
from web3 import Web3

from .chain import w3

load_dotenv()


def _eth_price_usd():
    response = requests.get(
        "https://api.coingecko.com/api/v3/simple/price",
        params={"ids": "ethereum", "vs_currencies": "usd"},
        timeout=5,
    )
    response.raise_for_status()
    return float(response.json()["ethereum"]["usd"])


def _owner_address():
    address = os.getenv("OWNER_WALLET_ADDRESS", "")
    return Web3.to_checksum_address(address) if address else ""


def get_balance():
    try:
        address = _owner_address()
        if not address:
            raise RuntimeError("OWNER_WALLET_ADDRESS is missing")
        wei = w3.eth.get_balance(address)
        eth = float(w3.from_wei(wei, "ether"))
        eth_price = _eth_price_usd()
        usd = eth * eth_price
        block = w3.eth.block_number if w3.is_connected() else 0
        return {
            "balance_eth": eth,
            "balance_usd": round(usd, 2),
            "eth_balance": eth,
            "usd_balance": round(usd, 2),
            "eth": eth,
            "usd": round(usd, 2),
            "address": address,
            "block": block,
            "block_number": block,
            "is_real": True,
            "network": "ethereum-mainnet",
        }
    except Exception as e:
        print(f"[WALLET ERROR] {e}")
        return {
            "balance_eth": 0,
            "balance_usd": 0,
            "eth_balance": 0,
            "usd_balance": 0,
            "eth": 0,
            "usd": 0,
            "address": os.getenv("OWNER_WALLET_ADDRESS", ""),
            "block": 0,
            "block_number": 0,
            "is_real": True,
            "network": "ethereum-mainnet",
        }


def send_to_user(to_address, amount_usd):
    try:
        eth_price = _eth_price_usd()
        amount_eth = float(amount_usd) / eth_price
        private_key = os.getenv("AGENT_WALLET_PRIVATE_KEY")
        if not private_key:
            raise RuntimeError("AGENT_WALLET_PRIVATE_KEY is missing")
        account = Account.from_key(private_key)
        nonce = w3.eth.get_transaction_count(account.address)
        tx = {
            "nonce": nonce,
            "to": Web3.to_checksum_address(to_address),
            "value": w3.to_wei(amount_eth, "ether"),
            "gas": 21000,
            "gasPrice": w3.eth.gas_price,
            "chainId": 1,
        }
        signed = w3.eth.account.sign_transaction(tx, private_key)
        raw_transaction = getattr(signed, "rawTransaction", None) or signed.raw_transaction
        tx_hash = w3.eth.send_raw_transaction(raw_transaction)
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        return {
            "success": True,
            "tx_hash": tx_hash.hex(),
            "block_number": receipt.blockNumber,
            "amount_eth": amount_eth,
            "amount_usd": amount_usd,
            "timestamp": str(datetime.utcnow()),
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def get_real_transactions():
    try:
        address = os.getenv("OWNER_WALLET_ADDRESS", "")
        api_key = os.getenv("ETHERSCAN_API_KEY")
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
            timeout=20,
        )
        response.raise_for_status()
        txs = response.json().get("result", [])
        if not isinstance(txs, list):
            return []
        return [
            {
                "hash": tx["hash"],
                "tx_hash": tx["hash"],
                "from": tx["from"],
                "from_address": tx["from"],
                "to": tx["to"],
                "to_address": tx["to"],
                "amount_eth": float(tx["value"]) / 1e18,
                "amount_usd": 0,
                "timestamp": datetime.fromtimestamp(int(tx["timeStamp"])).strftime("%Y-%m-%d %H:%M:%S"),
                "created_at": datetime.fromtimestamp(int(tx["timeStamp"])).isoformat() + "Z",
                "status": "completed" if tx.get("txreceipt_status") == "1" else "failed",
                "type": "in" if tx["to"].lower() == address.lower() else "out",
                "direction": "in" if tx["to"].lower() == address.lower() else "out",
            }
            for tx in txs
        ]
    except Exception as e:
        print(f"[TX ERROR] {e}")
        return []


def get_address():
    return os.getenv("OWNER_WALLET_ADDRESS", "")


def get_agent_address():
    return os.getenv("AGENT_WALLET_ADDRESS", "")


def initialize_wallet():
    return get_address()


def receive_payment(amount_usd, job_id):
    raise RuntimeError("Real mode does not mint or simulate received blockchain payments")


def get_transactions():
    return get_real_transactions()
