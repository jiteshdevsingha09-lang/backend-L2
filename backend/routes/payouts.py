from fastapi import APIRouter, Depends
from backend.database import get_db, Payout
from sqlalchemy.orm import Session

router = APIRouter()


@router.get("/payouts")
def payouts_status(db: Session = Depends(get_db)):
    payouts = db.query(Payout).order_by(Payout.received_at.desc()).all()
    result = {}
    for payout in payouts:
        if payout.platform not in result:
            checked_at = payout.received_at or payout.checked_at
            result[payout.platform] = {
                "platform": payout.platform,
                "last_amount_usd": payout.amount_usd,
                "last_amount_eth": payout.amount_eth,
                "status": payout.status,
                "checked_at": checked_at.isoformat() + "Z" if checked_at else None,
                "received_at": payout.received_at.isoformat() + "Z" if payout.received_at else None,
            }
    return result
