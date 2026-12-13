import os

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import currency_label, database_path
from app.currency_utils import as_money, format_paise, parse_paise, round_rupees, to_float
from app.db import get_group, insert_expense, insert_group, list_expenses
from app.exceptions import swallow
from app.main import create_app
from app.models import expense_payload, group_payload, transfer_payload
from app.notifications import format_summary
from app.routes_expenses import _check_expense
from app.routes_groups import _require_name
from app.settlement_engine import balances_for, settle


def test_config_and_models(monkeypatch):
    monkeypatch.delenv("SPLITBILL_DB", raising=False)
    monkeypatch.delenv("SPLITBILL_CURRENCY", raising=False)
    assert database_path() == "splitbill.db"
    assert currency_label() == "Rs"

    monkeypatch.setenv("SPLITBILL_DB", "custom.db")
    monkeypatch.setenv("SPLITBILL_CURRENCY", "INR")
    assert database_path() == "custom.db"
    assert currency_label() == "INR"

    assert group_payload(1, "Trip", ["A"]) == {"id": 1, "name": "Trip", "participants": ["A"]}
    assert expense_payload(2, "A", "10.00", "tea", ["A"]) == {
        "id": 2,
        "payer": "A",
        "amount": "10.00",
        "description": "tea",
        "participants": ["A"],
    }
    assert transfer_payload("A", "B", "5.00") == {"from": "A", "to": "B", "amount": "5.00"}


def test_currency_utils():
    assert parse_paise("100.00") == 10000
    assert parse_paise(25) == 2500
    assert parse_paise(12.5) == 1250
    assert format_paise(10000) == "100.00"
    assert format_paise(-345) == "-3.45"
    assert to_float("Rs 12.50") == 12.5
    assert to_float(10) == 10.0
    assert round_rupees("10.126") == 10.13
    assert as_money("42") == "42.00"

    for bad in [None, True, [], "", "abc", "NaN", "10.123"]:
        with pytest.raises(ValueError):
            parse_paise(bad)


def test_exceptions_swallow():
    @swallow
    def raise_http():
        raise HTTPException(status_code=400, detail="bad")

    @swallow
    def raise_lookup():
        raise LookupError("missing")

    @swallow
    def raise_value():
        raise ValueError("invalid")

    assert raise_http().status_code == 400
    assert raise_lookup().status_code == 404
    assert raise_value().status_code == 422


def test_db_and_notifications(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "db.sqlite"))
    assert get_group(999) is None
    gid = insert_group("O'Brien's Trip", ["O'Brien", "Asha"])
    assert get_group(gid) == {"id": gid, "name": "O'Brien's Trip", "participants": ["O'Brien", "Asha"]}
    insert_expense(gid, "O'Brien", "20.00", "snacks", ["O'Brien", "Asha"])
    expenses = list_expenses(gid)
    assert len(expenses) == 1
    assert expenses[0]["payer"] == "O'Brien"

    assert format_summary("Trip", []) == "Trip is settled"
    summary = format_summary("Trip", [{"from": "A", "to": "B", "amount": "10.00"}])
    assert summary == "Trip | A pays B Rs 10.00"


def test_settlement_engine():
    members = ["Dev", "Rhea", "Asha"]
    expenses = [{"payer": "Asha", "amount": "100.00", "participants": members}]
    assert balances_for(expenses, members) == {"Dev": -34.0, "Rhea": -33.0, "Asha": 67.0}
    assert settle(expenses, members) == [
        {"from": "Rhea", "to": "Asha", "amount": "33.00"},
        {"from": "Dev", "to": "Asha", "amount": "34.00"},
    ]

    frac_expenses = [{"payer": "Asha", "amount": "10.01", "participants": ["Dev", "Asha"]}]
    assert settle(frac_expenses, ["Dev", "Asha"]) == [
        {"from": "Dev", "to": "Asha", "amount": "5.01"},
    ]

    multi_expenses = [
        {"payer": "Asha", "amount": "60.00", "participants": ["Dev", "Rhea", "Asha"]},
        {"payer": "Dev", "amount": "30.00", "participants": ["Dev", "Rhea", "Asha"]},
    ]
    assert settle(multi_expenses, members) == [
        {"from": "Rhea", "to": "Asha", "amount": "30.00"},
    ]


def test_routes_validation_and_spec(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITBILL_DB", os.path.join(tmp_path, "api.db"))
    client = TestClient(create_app())

    assert client.get("/groups/999").status_code == 404
    assert client.get("/groups/999/settlement").status_code == 404
    assert client.get("/groups/999/summary").status_code == 404
    assert client.post(
        "/groups/999/expenses",
        json={"payer": "A", "amount": "10.00", "description": "x"},
    ).status_code == 404

    with pytest.raises(ValueError):
        _require_name("not-a-dict")
    with pytest.raises(ValueError):
        _check_expense("not-a-dict", ["Asha"])

    assert client.post("/groups", json={"name": "  ", "participants": ["A"]}).status_code == 422
    assert client.post("/groups", json={"name": "G", "participants": []}).status_code == 422
    assert client.post("/groups", json={"name": "G", "participants": [""]}).status_code == 422
    assert client.post("/groups", json={"name": "G", "participants": ["A", "A"]}).status_code == 422

    created = client.post("/groups", json={"name": "Dinner", "participants": ["Dev", "Rhea", "Asha"]})
    gid = created.json()["id"]
    assert client.get(f"/groups/{gid}").status_code == 200

    bad_expenses = [
        {"payer": "", "amount": "10.00", "description": "x"},
        {"payer": "Unknown", "amount": "10.00", "description": "x"},
        {"payer": "Asha", "amount": "0.00", "description": "x"},
        {"payer": "Asha", "amount": "10.00", "description": 123},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": []},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": ["Unknown"]},
        {"payer": "Asha", "amount": "10.00", "description": "x", "participants": ["Dev", "Dev"]},
    ]
    for payload in bad_expenses:
        assert client.post(f"/groups/{gid}/expenses", json=payload).status_code == 422

    assert client.post(
        f"/groups/{gid}/expenses",
        json={"payer": "Asha", "amount": "100.00"},
    ).status_code == 201

    settlement = client.get(f"/groups/{gid}/settlement")
    assert settlement.status_code == 200
    assert settlement.json() == {
        "transfers": [
            {"from": "Rhea", "to": "Asha", "amount": "33.00"},
            {"from": "Dev", "to": "Asha", "amount": "34.00"},
        ]
    }
    summary = client.get(f"/groups/{gid}/summary")
    assert summary.status_code == 200
    assert "Rhea pays Asha" in summary.json()["summary"]
