import os
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter
from pydantic import BaseModel


router = APIRouter()
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"

PLATFORMS = ["laborx", "reddit", "hyve", "braintrust", "sproutgigs"]
PLATFORM_KEYS = {
    "laborx": ["LABORX_WALLET"],
    "reddit": ["REDDIT_USERNAME", "REDDIT_PASSWORD"],
    "hyve": ["HYVE_WALLET"],
    "braintrust": ["BRAINTRUST_WALLET"],
    "sproutgigs": ["SPROUTGIGS_EMAIL", "SPROUTGIGS_PASSWORD"],
    "metamask": ["OWNER_WALLET_ADDRESS"],
}


def _valid_wallet(value):
    return bool(re.fullmatch(r"0x[a-fA-F0-9]{40}", (value or "").strip()))


class CredentialSave(BaseModel):
    platform: str
    email: str = ""
    password: str = ""
    username: str = ""
    wallet: str = ""


class CredentialClear(BaseModel):
    platform: str


def _read_env_lines():
    if not ENV_PATH.exists():
        return []
    return ENV_PATH.read_text(encoding="utf-8").splitlines(keepends=True)


def _write_env_updates(updates):
    env_lines = _read_env_lines()
    seen = set()

    for index, line in enumerate(env_lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0]
        if key in updates:
            env_lines[index] = f"{key}={updates[key]}\n"
            seen.add(key)

    for key, value in updates.items():
        if key not in seen:
            if env_lines and not env_lines[-1].endswith("\n"):
                env_lines[-1] = env_lines[-1] + "\n"
            env_lines.append(f"{key}={value}\n")

    ENV_PATH.write_text("".join(env_lines), encoding="utf-8")
    load_dotenv(ENV_PATH, override=True)
    for key, value in updates.items():
        os.environ[key] = value


def _remove_env_keys(keys):
    env_lines = _read_env_lines()
    output = []
    key_set = set(keys)

    for line in env_lines:
        stripped = line.strip()
        key = stripped.split("=", 1)[0] if "=" in stripped else ""
        if key in key_set:
            continue
        output.append(line)

    ENV_PATH.write_text("".join(output), encoding="utf-8")
    for key in key_set:
        os.environ.pop(key, None)
    load_dotenv(ENV_PATH, override=True)


@router.post("/credentials/save")
async def save_credentials(data: CredentialSave):
    platform = data.platform.strip().lower()
    platform_upper = platform.upper()
    updates = {}

    if platform == "metamask":
        if data.wallet and _valid_wallet(data.wallet):
            updates["OWNER_WALLET_ADDRESS"] = data.wallet.strip()
    else:
        if data.email:
            updates[f"{platform_upper}_EMAIL"] = data.email.strip()
        if data.password:
            updates[f"{platform_upper}_PASSWORD"] = data.password
        if data.username:
            updates[f"{platform_upper}_USERNAME"] = data.username.strip()
        if data.wallet and _valid_wallet(data.wallet):
            updates[f"{platform_upper}_WALLET"] = data.wallet.strip()
            updates["OWNER_WALLET_ADDRESS"] = data.wallet.strip()

    if updates:
        _write_env_updates(updates)

    print(f"[CREDENTIALS] Saved {platform_upper} credentials", flush=True)
    return {
        "status": "saved",
        "platform": platform,
        "message": f"{platform} credentials saved",
    }


@router.post("/credentials/clear")
async def clear_credentials(data: CredentialClear):
    platform = data.platform.strip().lower()
    keys = PLATFORM_KEYS.get(platform, [])
    if keys:
        _remove_env_keys(keys)
    print(f"[CREDENTIALS] Cleared {platform.upper()} credentials", flush=True)
    return {"status": "cleared", "platform": platform}


@router.delete("/credentials/clear")
async def clear_credentials_delete(platform: str):
    keys = PLATFORM_KEYS.get(platform.strip().lower(), [])
    if keys:
        _remove_env_keys(keys)
    print(f"[CREDENTIALS] Cleared {platform.upper()} credentials", flush=True)
    return {"status": "cleared", "platform": platform}


@router.get("/credentials/status")
async def get_status():
    status = {}
    owner_wallet = os.getenv("OWNER_WALLET_ADDRESS", "")

    for platform in PLATFORMS:
        platform_upper = platform.upper()
        has_wallet = bool(os.getenv(f"{platform_upper}_WALLET") or owner_wallet)
        if platform in ("laborx", "hyve", "braintrust"):
            connected = has_wallet
        else:
            has_login = bool(os.getenv(f"{platform_upper}_EMAIL") or os.getenv(f"{platform_upper}_USERNAME"))
            has_password = bool(os.getenv(f"{platform_upper}_PASSWORD"))
            connected = has_login and has_password
        status[platform] = {"connected": connected, "has_wallet": has_wallet}

    status["metamask"] = {
        "connected": bool(owner_wallet),
        "has_wallet": bool(owner_wallet),
    }
    return status
