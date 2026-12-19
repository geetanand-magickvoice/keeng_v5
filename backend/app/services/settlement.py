"""Bill waterfall. The parts must add back to the gross or checkout is refused.

Order: package credit, membership discount, bonus wallet, loyalty points,
real wallet, then cash / UPI / card.
Points are earned only on real wallet plus the cash tender.
"""

from __future__ import annotations

from dataclasses import dataclass


class SettlementError(Exception):
    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


def _rupee(value: float) -> float:
    return round(float(value or 0), 2)


@dataclass(frozen=True)
class Settlement:
    gross: float
    package: float
    membership_discount: float
    bonus: float
    points: float
    points_count: int
    real_wallet: float
    tender: float
    earned_points: int

    def as_dict(self) -> dict:
        return {
            "gross": self.gross,
            "package": self.package,
            "membershipDiscount": self.membership_discount,
            "bonus": self.bonus,
            "points": self.points,
            "pointsCount": self.points_count,
            "realWallet": self.real_wallet,
            "tender": self.tender,
            "earnedPoints": self.earned_points,
        }

    def tallies(self) -> bool:
        parts = (
            self.package
            + self.membership_discount
            + self.bonus
            + self.points
            + self.real_wallet
            + self.tender
        )
        return abs(parts - self.gross) <= 0.02


def settle(
    *,
    gross: float,
    service_gross: float,
    package_cover: float = 0,
    membership_percent: float = 0,
    bonus_balance: float = 0,
    bonus_use: float | None = None,
    points_balance: int = 0,
    point_value: float = 1,
    points_use: int = 0,
    real_balance: float = 0,
    real_use: float = 0,
    points_per_hundred: int = 0,
    loyalty_on: bool = True,
    wallet_on: bool = True,
    membership_on: bool = True,
    packages_on: bool = True,
) -> Settlement:
    """Apply the waterfall. Raises SettlementError when a requested amount cannot fit."""
    gross = _rupee(gross)
    service_gross = _rupee(min(max(service_gross, 0), gross))
    if gross < 0:
        raise SettlementError("Bill total cannot be negative", "bad_bill")

    package = _rupee(package_cover) if packages_on else 0.0
    if package - service_gross > 0.001 or package - gross > 0.001:
        raise SettlementError("Package credit is larger than the services on this bill", "package_too_big")
    if not packages_on and package_cover > 0:
        raise SettlementError("Packages are turned off", "packages_off")

    member_base = _rupee(max(0, service_gross - package))
    percent = float(membership_percent or 0) if membership_on else 0.0
    if percent < 0 or percent > 100:
        raise SettlementError("Membership discount must be between 0 and 100", "bad_membership")
    membership_discount = _rupee(member_base * percent / 100) if membership_on else 0.0
    if not membership_on and membership_percent:
        membership_discount = 0.0

    remaining = _rupee(gross - package - membership_discount)
    if remaining < -0.001:
        raise SettlementError("Discounts are larger than the bill", "over_discount")

    if not wallet_on and ((bonus_use or 0) > 0 or real_use > 0):
        raise SettlementError("Wallet is turned off", "wallet_off")

    bonus_balance = _rupee(bonus_balance) if wallet_on else 0.0
    # None means the desk did not cap bonus, so bonus is used before anything else.
    if not wallet_on:
        bonus = 0.0
    elif bonus_use is None:
        bonus = _rupee(min(bonus_balance, remaining))
    else:
        asked = _rupee(bonus_use)
        if asked - bonus_balance > 0.001:
            raise SettlementError(f"Bonus wallet has ₹{bonus_balance:,.2f}", "bonus_short")
        if asked - remaining > 0.001:
            raise SettlementError("Bonus is larger than the amount still due", "bonus_too_big")
        bonus = asked
    remaining = _rupee(remaining - bonus)

    each = _rupee(point_value or 0)
    if not loyalty_on and points_use:
        raise SettlementError("Loyalty points are turned off", "loyalty_off")
    count = int(points_use or 0) if loyalty_on else 0
    if count < 0:
        raise SettlementError("Points cannot be negative", "bad_points")
    if count > int(points_balance or 0):
        raise SettlementError(f"Only {int(points_balance or 0)} points are available", "not_enough_points")
    if count and each <= 0:
        raise SettlementError("Set a rupee value for a point before redeeming", "loyalty_off")
    points_value = _rupee(count * each)
    if points_value - remaining > 0.001:
        cap = int(remaining // each) if each else 0
        raise SettlementError(f"This bill can use at most {cap} points", "too_many_points")
    remaining = _rupee(remaining - points_value)

    real_balance = _rupee(real_balance) if wallet_on else 0.0
    asked_real = _rupee(real_use) if wallet_on else 0.0
    if asked_real - real_balance > 0.001:
        raise SettlementError(f"Real wallet has ₹{real_balance:,.2f}", "wallet_short")
    if asked_real - remaining > 0.001:
        raise SettlementError("Real wallet is larger than the amount still due", "wallet_too_big")
    real = asked_real
    tender = _rupee(remaining - real)

    rate = int(points_per_hundred or 0) if loyalty_on else 0
    earn_base = _rupee(real + tender)
    earned = int(earn_base // 100) * rate if rate > 0 else 0

    result = Settlement(
        gross=gross,
        package=package,
        membership_discount=membership_discount,
        bonus=bonus,
        points=points_value,
        points_count=count,
        real_wallet=real,
        tender=tender,
        earned_points=earned,
    )
    if not result.tallies():
        raise SettlementError("This bill does not tally. Checkout is blocked.", "bill_mismatch")
    return result
