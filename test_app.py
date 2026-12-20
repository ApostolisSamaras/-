from datetime import date, datetime, timedelta

import pytest

from main import (
    APP_TITLE_COLOR,
    COLOR_RESET,
    ERROR_COLOR,
    INPUT_PROMPT_COLOR,
    ReservationCLI,
    ReservationManager,
)


@pytest.fixture
def manager(tmp_path):
    return ReservationManager(tmp_path / "test_reservations.db")


def future_day(days=2):
    return date.today() + timedelta(days=days)


def display_date(day):
    return day.strftime("%d/%m/%Y")


def test_register_customer(manager):
    customer = manager.register_customer("  Alex Smith  ")

    assert customer.id > 0
    assert customer.name == "Alex Smith"


def test_customer_name_is_required(manager):
    with pytest.raises(ValueError, match="Customer name is required"):
        manager.register_customer("  ")


def test_add_and_view_reservation(manager):
    customer = manager.register_customer("Alex Smith")
    day = display_date(future_day())

    reservation = manager.add_reservation(customer.id, day, "14:00")

    assert reservation.customer_name == "Alex Smith"
    assert reservation.reservation_date == datetime.strptime(day, "%d/%m/%Y").date()
    assert manager.view_reservations(day) == [reservation]


@pytest.mark.parametrize("invalid_date", ["50/01/2027", "31/02/2027", "1/1/27", "2027/01/01"])
def test_only_real_dates_in_day_month_year_slash_format_are_accepted(
    manager, invalid_date
):
    with pytest.raises(ValueError, match="(?i)date"):
        manager.view_reservations(invalid_date)


def test_single_digit_day_and_month_are_accepted(manager):
    customer = manager.register_customer("Alex Smith")
    year = date.today().year + 1

    reservation = manager.add_reservation(customer.id, f"5/5/{year}", "10:00")

    assert reservation.reservation_date == date(year, 5, 5)
    assert manager.view_reservations(f"5/5/{year}") == [reservation]


def test_invalid_date_is_rejected_when_adding_reservation(manager):
    customer = manager.register_customer("Alex Smith")

    with pytest.raises(ValueError, match="(?i)date"):
        manager.add_reservation(customer.id, "50/01/2027", "14:00")


def test_view_all_reservations_returns_all_sorted(manager):
    customer = manager.register_customer("Alex Smith")
    later_day = future_day(3)
    earlier_day = future_day(2)
    later_reservation = manager.add_reservation(
        customer.id, display_date(later_day), "10:00"
    )
    second_reservation = manager.add_reservation(
        customer.id, display_date(earlier_day), "12:00"
    )
    first_reservation = manager.add_reservation(
        customer.id, display_date(earlier_day), "10:00"
    )

    assert manager.view_all_reservations() == [
        first_reservation,
        second_reservation,
        later_reservation,
    ]


def test_view_all_reservations_when_empty(manager):
    assert manager.view_all_reservations() == []


def test_cli_booking_and_all_reservations_view(manager, monkeypatch, capsys):
    date_value = future_day()
    day = f"{date_value.day}/{date_value.month}/{date_value.year}"
    inputs = iter(["1", "Alex Smith", "3", "1", day, "14:00", "2", day, "6", "0"])

    def provide_input(prompt=""):
        print(prompt, end="")
        return next(inputs)

    monkeypatch.setattr("builtins.input", provide_input)
    ReservationCLI(manager).run()

    output = capsys.readouterr().out
    assert "Reservation date (D/M/YYYY or DD/MM/YYYY)" in output
    assert "Start time (HH:MM" in output
    assert "\033[96m6. View all reservations\033[0m" in output
    assert "\033[96m1. Register customer\033[0m" in output
    assert f"{INPUT_PROMPT_COLOR}Choose an option: {COLOR_RESET}" in output
    assert f"{APP_TITLE_COLOR}Tennis Court Reservations{COLOR_RESET}" in output
    assert f"{APP_TITLE_COLOR}Goodbye.{COLOR_RESET}" in output
    assert f"{INPUT_PROMPT_COLOR}Customer name: {COLOR_RESET}" in output
    assert "\033[92mCustomer registered." in output
    assert (
        "\033[92mA booking requires a registered customer, a date, and a start time."
        in output
    )
    assert "\033[92mReservation created:" in output
    assert "\033[92mReservation #" in output
    assert f"at 14:00 - Alex Smith" in output


def test_cli_explains_malformed_date_separator(manager, monkeypatch, capsys):
    inputs = iter(["2", "5=5/2027", "0"])

    def provide_input(prompt=""):
        print(prompt, end="")
        return next(inputs)

    monkeypatch.setattr("builtins.input", provide_input)
    ReservationCLI(manager).run()

    assert (
        f"{ERROR_COLOR}Error: Date must use slashes in D/M/YYYY format "
        f"(for example, 5/5/2027){COLOR_RESET}"
    ) in capsys.readouterr().out


def test_cli_rejects_impossible_date(manager, monkeypatch, capsys):
    inputs = iter(["2", "50/01/2027", "0"])

    def provide_input(prompt=""):
        print(prompt, end="")
        return next(inputs)

    monkeypatch.setattr("builtins.input", provide_input)
    ReservationCLI(manager).run()

    assert (
        f"{ERROR_COLOR}Error: Enter a real date in DD/MM/YYYY format"
        f"{COLOR_RESET}"
    ) in capsys.readouterr().out


def test_cli_colors_invalid_menu_choice_red(manager, monkeypatch, capsys):
    inputs = iter(["invalid", "0"])

    def provide_input(prompt=""):
        print(prompt, end="")
        return next(inputs)

    monkeypatch.setattr("builtins.input", provide_input)
    ReservationCLI(manager).run()

    assert (
        f"{ERROR_COLOR}Choose a number from 0 to 6.{COLOR_RESET}"
        in capsys.readouterr().out
    )


def test_cli_colors_title_and_goodbye(manager, monkeypatch, capsys):
    inputs = iter(["0"])

    def provide_input(prompt=""):
        print(prompt, end="")
        return next(inputs)

    monkeypatch.setattr("builtins.input", provide_input)
    ReservationCLI(manager).run()

    output = capsys.readouterr().out
    assert f"{APP_TITLE_COLOR}Tennis Court Reservations{COLOR_RESET}" in output
    assert f"{APP_TITLE_COLOR}Goodbye.{COLOR_RESET}" in output


def test_conflicting_reservation_is_rejected(manager):
    first_customer = manager.register_customer("Alex Smith")
    second_customer = manager.register_customer("Sam Lee")
    day = display_date(future_day())
    manager.add_reservation(first_customer.id, day, "14:00")

    with pytest.raises(ValueError, match="Already reserved for that timestamp"):
        manager.add_reservation(second_customer.id, day, "14:00")


def test_overlapping_one_hour_reservations_are_rejected(manager):
    first_customer = manager.register_customer("Alex Smith")
    second_customer = manager.register_customer("Sam Lee")
    day = display_date(future_day())
    manager.add_reservation(first_customer.id, day, "10:00")

    with pytest.raises(ValueError, match="Already reserved for that timestamp"):
        manager.add_reservation(second_customer.id, day, "10:30")


@pytest.mark.parametrize("slot", ["09:00", "21:30", "22:00"])
def test_reservations_must_be_within_opening_hours(manager, slot):
    customer = manager.register_customer("Alex Smith")

    with pytest.raises(ValueError, match="between 10:00 and 21:00"):
        manager.add_reservation(customer.id, display_date(future_day()), slot)


def test_reservation_must_be_in_the_future(manager):
    customer = manager.register_customer("Alex Smith")
    yesterday = display_date(date.today() - timedelta(days=1))

    with pytest.raises(ValueError, match="in the future"):
        manager.add_reservation(customer.id, yesterday, "10:00")


def test_search_by_reservation_and_customer(manager):
    customer = manager.register_customer("Alex Smith")
    reservation = manager.add_reservation(
        customer.id, display_date(future_day()), "14:00"
    )

    assert manager.search_reservations(reservation_id=reservation.id) == [reservation]
    assert manager.search_reservations(customer="alex smith") == [reservation]
    assert manager.search_reservations(customer=customer.id) == [reservation]


def test_cancel_reservation_frees_slot(manager):
    first_customer = manager.register_customer("Alex Smith")
    second_customer = manager.register_customer("Sam Lee")
    day = display_date(future_day())
    reservation = manager.add_reservation(first_customer.id, day, "14:00")

    assert manager.cancel_reservation(reservation.id) is True
    assert manager.cancel_reservation(reservation.id) is False
    assert (
        manager.add_reservation(second_customer.id, day, "14:00").customer_id
        == second_customer.id
    )


def test_reservation_requires_existing_customer(manager):
    with pytest.raises(ValueError, match="Customer not found"):
        manager.add_reservation(999, display_date(future_day()), "14:00")
