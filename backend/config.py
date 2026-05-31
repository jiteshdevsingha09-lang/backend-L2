from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    GEMINI_API_KEY: Optional[str] = None
    FIVERR_USERNAME: Optional[str] = None
    FIVERR_PASSWORD: Optional[str] = None
    UPWORK_USERNAME: Optional[str] = None
    UPWORK_PASSWORD: Optional[str] = None
    UPWORK_CLIENT_ID: Optional[str] = None
    UPWORK_CLIENT_SECRET: Optional[str] = None
    PAYPAL_CLIENT_ID: Optional[str] = None
    PAYPAL_CLIENT_SECRET: Optional[str] = None
    PAYPAL_WEBHOOK_ID: Optional[str] = None
    PAYPAL_MODE: str = "live"
    INFURA_API_KEY: Optional[str] = None
    INFURA_RPC_URL: Optional[str] = None
    ETHERSCAN_API_KEY: Optional[str] = None
    AGENT_WALLET_PRIVATE_KEY: Optional[str] = None
    OWNER_WALLET_ADDRESS: Optional[str] = None
    WEEKLY_GOAL: int = 700
    COINGECKO_API_KEY: Optional[str] = None
    FRONTEND_URL: str = "http://localhost:5173"

    class Config:
        env_file = str(Path(__file__).resolve().parents[1] / ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()
