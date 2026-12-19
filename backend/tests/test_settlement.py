"""The checkout waterfall has to tally, and points are earned only on money paid."""

from app.services.settlement import SettlementError, settle


def test_example_bill_earns_points_only_on_real_wallet_and_cash():
    # ₹1000 = bonus 200 + points 100 + real wallet 500 + cash 200. Earn on 700.
    result = settle(
        gross=1000,
        service_gross=1000,
        bonus_balance=200,
        bonus_use=200,
        points_balance=100,
        point_value=1,
        points_use=100,
        real_balance=5000,
        real_use=500,
        points_per_hundred=10,
    )
    assert result.bonus == 200
    assert result.points == 100
    assert result.real_wallet == 500
    assert result.tender == 200
    assert result.earned_points == 70
    assert result.tallies()


def test_bonus_is_used_before_points_when_the_desk_does_not_cap_it():
    result = settle(
        gross=1000,
        service_gross=1000,
        bonus_balance=200,
        bonus_use=None,
        points_balance=1000,
        point_value=1,
        points_use=100,
        real_balance=0,
        real_use=0,
        points_per_hundred=10,
    )
    assert result.bonus == 200
    assert result.points == 100
    assert result.tender == 700
    assert result.earned_points == 70


def test_package_is_zero_and_skips_membership_discount():
    result = settle(
        gross=1000,
        service_gross=1000,
        package_cover=1000,
        membership_percent=10,
        points_per_hundred=10,
    )
    assert result.package == 1000
    assert result.membership_discount == 0
    assert result.tender == 0
    assert result.earned_points == 0
    assert result.tallies()


def test_membership_applies_only_to_services_left_after_package():
    # Services 800 + product 200. Package covers 300 of the service. 10% of the other 500.
    result = settle(
        gross=1000,
        service_gross=800,
        package_cover=300,
        membership_percent=10,
        points_per_hundred=10,
    )
    assert result.package == 300
    assert result.membership_discount == 50
    assert result.tender == 650
    assert result.tallies()


def test_points_can_pay_the_whole_remainder():
    result = settle(
        gross=100,
        service_gross=100,
        points_balance=100,
        point_value=1,
        points_use=100,
        points_per_hundred=10,
    )
    assert result.points == 100
    assert result.tender == 0
    assert result.earned_points == 0


def test_checkout_refuses_more_points_than_the_bill_can_hold():
    try:
        settle(
            gross=100,
            service_gross=100,
            bonus_balance=40,
            bonus_use=40,
            points_balance=200,
            point_value=1,
            points_use=80,
        )
    except SettlementError as exc:
        assert exc.code == "too_many_points"
    else:
        raise AssertionError("expected too_many_points")
