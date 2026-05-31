import asyncio
from datetime import datetime

from backend.auto_loop import earn_cycle
from backend.consciousness import ConsciousAgent
from backend.database import SessionLocal, Wallet, log_action
from backend.blockchain.wallet import get_agent_address


class CryptoAPI:
    async def payout(self, *, to, amount, currency):
        if amount <= 0:
            return {"success": True, "amount_usd": 0}

        db = SessionLocal()
        try:
            wallet = db.query(Wallet).first()
            if not wallet:
                wallet = Wallet(balance_usd=0, balance_eth=0)
                db.add(wallet)
                db.flush()
            wallet.balance_usd = float(wallet.balance_usd or 0) + float(amount)
            db.add(wallet)
            db.commit()
            log_action(
                db,
                agent="main_ai",
                platform="crypto",
                gig_title=f"MainAI payout {currency}",
                action=f"Credited {amount} {currency} to wallet {to}",
                status="done",
                amount=amount,
            )
            return {"success": True, "amount_usd": amount}
        finally:
            db.close()

    def is_connected(self):
        try:
            return bool(get_agent_address())
        except Exception:
            return False


class MainAI(ConsciousAgent):
    def __init__(self):
        super().__init__("main_ai", manager=None, is_clone=False)
        self.apis = {"crypto": CryptoAPI()}
        self.wallet = None
        self.earningCycle = 60
        self.minimumSafe = 25
        self.task = None

    def start(self):
        if self.task is not None and not self.task.done():
            return
        self.task = asyncio.create_task(self._boot_and_run())

    async def _boot_and_run(self):
        await self.initializeConsciousness()
        await self._run_forever()

    async def _run_forever(self):
        while self.alive:
            try:
                earned = await self.runEarningCycle()
                earned = float(earned or 0)
                self.totalEarned += earned
                self.cycleCount += 1
                self.last_cycle_earned = earned
                self.lastRunAt = datetime.utcnow()
                self.emotions.onEarningSuccess(earned)
                self.saveStateSnapshot()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.emotions.onEarningFail(exc)
                await asyncio.sleep(5)
                continue
            await asyncio.sleep(self.earningCycle)

    async def runEarningCycle(self):
        return await earn_cycle()

    async def shutdown(self):
        self.alive = False
        if self.task is not None and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        for task in self._background_tasks:
            task.cancel()
        await asyncio.gather(*self._background_tasks, return_exceptions=True)
