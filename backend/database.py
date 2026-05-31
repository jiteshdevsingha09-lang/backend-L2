import asyncio
from datetime import datetime
from pathlib import Path
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Text
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from backend.websocket_manager import manager

DATABASE_PATH = Path(__file__).resolve().parents[1] / "agentx.db"
engine = create_engine(f"sqlite:///{DATABASE_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()


class Gig(Base):
    __tablename__ = "gigs"
    id = Column(Integer, primary_key=True)
    gig_id = Column(String, unique=True)
    title = Column(String)
    platform = Column(String)
    budget = Column(Float)
    client = Column(String)
    status = Column(String, default="found")
    proposal = Column(Text, nullable=True)
    output_path = Column(String, nullable=True)
    delivery_message = Column(Text, nullable=True)
    paid = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Legacy fields kept so existing routes/UI code can continue to read rows.
    description = Column(String, nullable=True)
    delivery_days = Column(Integer, default=3)
    url = Column(String, nullable=True, unique=True)
    applied_at = Column(DateTime, nullable=True)
    accepted_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    job_id = Column(String, nullable=True)
    category = Column(String, nullable=True)


class Payout(Base):
    __tablename__ = "payouts"
    id = Column(Integer, primary_key=True)
    gig_id = Column(String)
    platform = Column(String)
    amount_usd = Column(Float)
    amount_eth = Column(Float)
    status = Column(String)
    received_at = Column(DateTime)

    # Legacy fields kept for wallet/history compatibility.
    job_id = Column(String, nullable=True)
    checked_at = Column(DateTime, default=datetime.utcnow)


class Wallet(Base):
    __tablename__ = "wallet"
    id = Column(Integer, primary_key=True)
    balance_usd = Column(Float, default=0)
    balance_eth = Column(Float, default=0)


class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    tx_hash = Column(String, nullable=False, unique=True)
    direction = Column(String, nullable=False)
    amount_usd = Column(Float, nullable=False)
    amount_eth = Column(Float, nullable=False)
    to_address = Column(String, nullable=True)
    from_address = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentStatus(Base):
    __tablename__ = "agent_status"
    id = Column(Integer, primary_key=True, index=True)
    platform = Column(String, nullable=True)
    current_step = Column(String, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)


class AgentLog(Base):
    __tablename__ = "agent_logs"
    id = Column(Integer, primary_key=True)
    time = Column(DateTime, default=datetime.utcnow)
    agent = Column(String)
    platform = Column(String)
    gig_title = Column(String)
    client = Column(String, nullable=True)
    amount = Column(Float, nullable=True)
    action = Column(String)
    status = Column(String)





def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def update_agent_status(db, platform: str, current_step: str):
    status = db.query(AgentStatus).order_by(AgentStatus.updated_at.desc()).first()
    if not status:
        status = AgentStatus(platform=platform, current_step=current_step, updated_at=datetime.utcnow())
    else:
        status.platform = platform
        status.current_step = current_step
        status.updated_at = datetime.utcnow()
    db.add(status)
    db.commit()
    db.refresh(status)
    try:
        manager.broadcast_sync({
            "type": "agent_status",
            "platform": platform,
            "step": current_step,
        })
    except Exception:
        pass
    return status


def log_action(db, agent, platform, gig_title, action, status, client=None, amount=None):
    log = AgentLog(
        agent=agent,
        platform=platform,
        gig_title=gig_title,
        client=client,
        amount=amount,
        action=action,
        status=status,
    )
    db.add(log)
    db.commit()
    return log
