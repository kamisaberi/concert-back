"""Organizer wallet ledger helpers."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PayoutRequest, WalletTransaction


async def balances(session: AsyncSession, organizer_id: int) -> dict:
    credits = (
        await session.execute(
            select(func.coalesce(func.sum(WalletTransaction.amount_toman), 0)).where(
                WalletTransaction.organizer_id == organizer_id,
                WalletTransaction.direction == "credit",
            )
        )
    ).scalar_one()
    debits = (
        await session.execute(
            select(func.coalesce(func.sum(WalletTransaction.amount_toman), 0)).where(
                WalletTransaction.organizer_id == organizer_id,
                WalletTransaction.direction == "debit",
            )
        )
    ).scalar_one()
    pending_payouts = (
        await session.execute(
            select(func.coalesce(func.sum(PayoutRequest.amount_toman), 0)).where(
                PayoutRequest.organizer_id == organizer_id,
                PayoutRequest.status == "pending",
            )
        )
    ).scalar_one()
    paid_payouts = (
        await session.execute(
            select(func.coalesce(func.sum(PayoutRequest.amount_toman), 0)).where(
                PayoutRequest.organizer_id == organizer_id,
                PayoutRequest.status == "paid",
            )
        )
    ).scalar_one()

    available = int(credits) - int(debits)
    return {
        "available_balance_toman": available,
        "locked_pre_event_balance_toman": 0,
        "total_withdrawn_toman": int(paid_payouts),
        "pending_payouts_toman": int(pending_payouts),
        "gross_credited_toman": int(credits),
        "total_debited_toman": int(debits),
    }


async def record_transaction(
    session: AsyncSession,
    *,
    organizer_id: int,
    tx_type: str,
    direction: str,
    amount: int,
    description: str,
    order_id: int | None = None,
    payout_id: int | None = None,
    gross: int = 0,
    commission: int = 0,
    net: int = 0,
    status: str = "available",
) -> WalletTransaction:
    tx = WalletTransaction(
        organizer_id=organizer_id,
        order_id=order_id,
        payout_id=payout_id,
        type=tx_type,
        direction=direction,
        amount_toman=amount,
        gross_toman=gross,
        commission_toman=commission,
        net_toman=net,
        description=description,
        status=status,
    )
    session.add(tx)
    await session.flush()
    return tx
