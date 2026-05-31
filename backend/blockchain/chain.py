import os

from dotenv import load_dotenv
from web3 import Web3

load_dotenv()


def get_web3():
    url = os.getenv("INFURA_RPC_URL")
    w3 = Web3(Web3.HTTPProvider(url)) if url else Web3()
    if w3.is_connected():
        print("[INFURA] Connected")
        print(f"[INFURA] Block: {w3.eth.block_number}")
    else:
        print("[INFURA] Failed")
    return w3


w3 = get_web3()


def get_block_number():
    if not w3.is_connected():
        return 0
    return w3.eth.block_number


def init_chain():
    return w3
