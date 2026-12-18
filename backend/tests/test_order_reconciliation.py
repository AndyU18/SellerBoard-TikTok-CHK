"""Conciliación por orden de TikTok: órdenes sin liquidar, comisión de más, reembolsos sin caso, ajustes (sintético)."""

from datetime import UTC, date, datetime

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import create_dev_schema, get_session, make_engine
from app.models import (
    Account,
    OrderSnapshot,
    ReturnCase,
    Settlement,
    SettlementFee,
)
from app.order_reconciliation import (
    build_order_reconciliation,
    order_reconciliation_report,
)
from app.order_reconciliation_api import router

TODAY = date(2026, 12, 18)
OLD = date(2026, 11, 1)  # 47 días: ya pasó la gracia
RECENT = date(2026, 12, 15)


def _order(oid, day=OLD, status="DELIVERED", lst=100.0, disc=20.0, total=85.0):
    return {
        "id": oid,
        "date": day,
        "status": status,
        "list_value": lst,
        "seller_discount": disc,
        "total": total,
    }


def _ok(lst=100.0, disc=20.0):
    """Filas liquidadas correctas: bruto, descuento y 6 % sobre la venta neta."""
    return {
        "gross_sales": lst,
        "seller_discount": -disc,
        "referral_fee": -0.06 * (lst - disc),
    }


def _build(orders, fees=None, settlements=None, cases=None):
    return build_order_reconciliation(
        orders, fees or {}, settlements or [], cases or {}, today=TODAY
    )


def _types(out):
    return sorted(f["type"] for f in out["findings"])


def test_clean_order_has_no_findings():
    out = _build([_order("o1")], {"o1": _ok()})
    assert out["findings"] == [] and out["summary"]["settled_orders"] == 1
    assert out["summary"]["claimable"] == 0


def test_unpaid_only_after_grace_and_if_delivered():
    out = _build(
        [
            _order("old"),  # entregada y vieja, sin liquidar
            _order("new", day=RECENT),  # aún dentro de la gracia
            _order("cancelled", status="CANCELLED"),  # cancelada: nada que cobrar
            _order("free", total=0),  # sin importe
        ]
    )
    assert _types(out) == ["unpaid"]
    f = out["findings"][0]
    assert f["order"] == "old" and f["expected"] == 80.0
    assert f["amount"] == pytest.approx(80 * 0.94)
    assert out["summary"]["claimable"] == pytest.approx(75.2)


def test_stalled_shipment_is_not_claimable():
    out = _build([_order("s1", status="IN_TRANSIT", total=50)])
    assert _types(out) == ["stalled"]
    assert out["summary"]["claimable"] == 0 and out["summary"]["at_stake"] == 50


def test_fee_rate_flags_only_charges_above_standard():
    over = {**_ok(), "referral_fee": -8.0}  # 10 % de 80 en lugar de 6 %
    promo = {
        **_ok(),
        "referral_fee": -0.03 * 80,
    }  # 3 % (promoción): no es un cobro de más
    out = _build(
        [_order("hi"), _order("lo")],
        {"hi": over, "lo": promo},
    )
    assert _types(out) == ["fee_rate"]
    f = out["findings"][0]
    assert f["order"] == "hi" and f["amount"] == pytest.approx(8.0 - 4.8)
    assert f["rate"] == pytest.approx(0.1)


def test_fully_refunded_order_is_not_a_duplicate_fee():
    """El reverso de la comisión netea a cero: no hay comisión de más ni descuento distinto."""
    rows = {
        "gross_sales": 0.0,
        "seller_discount": 0.0,
        "referral_fee": 0.0,
        "refunds": -100.0,
    }
    out = _build([_order("r1")], {"r1": rows}, cases={"r1": 80.0})
    assert out["findings"] == []


def test_refund_without_case_is_claimable():
    rows = {**_ok(), "refunds": -100.0}
    out = _build(
        [_order("r1"), _order("r2")], {"r1": rows, "r2": rows}, cases={"r2": 80.0}
    )
    assert _types(out) == ["refund_no_case"]
    assert out["findings"][0]["order"] == "r1"
    assert out["summary"]["claimable"] == 100.0


def test_gross_and_discount_mismatch():
    bad = {"gross_sales": 90.0, "seller_discount": -10.0, "referral_fee": -4.8}
    out = _build([_order("m1")], {"m1": bad})
    assert _types(out) == ["discount_mismatch", "gross_mismatch"]
    assert out["summary"]["claimable"] == 0  # solo para revisar


def test_adjustments_and_statement_gaps():
    settlements = [
        {  # ajuste manual sin orden y neto que sí cuadra
            "ext": "s1",
            "date": OLD,
            "status": "paid",
            "gross": 0,
            "fees": 0,
            "shipping": 0,
            "adjustment": -1175.0,
            "net": -1175.0,
        },
        {  # el neto no cuadra con bruto − tarifas − envío + ajustes
            "ext": "s2",
            "date": OLD,
            "status": "paid",
            "gross": 100,
            "fees": 10,
            "shipping": 5,
            "adjustment": 0,
            "net": 90.0,
        },
        {  # en proceso: cuenta como pendiente, no como pagada
            "ext": "s3",
            "date": RECENT,
            "status": "processing",
            "gross": 50,
            "fees": 5,
            "shipping": 0,
            "adjustment": 0,
            "net": 45.0,
        },
    ]
    out = _build([], settlements=settlements)
    assert [a["amount"] for a in out["adjustments"]] == [-1175.0]
    assert [g["settlement"] for g in out["statement_gaps"]] == ["s2"]
    assert out["statement_gaps"][0]["diff"] == 5.0
    s = out["summary"]
    assert s["pending_settlements"] == 1 and s["pending_net"] == 45.0
    assert s["paid_net"] == pytest.approx(-1085.0)
    assert s["adjustments_total"] == -1175.0


def test_empty():
    out = _build([])
    assert out["summary"]["findings"] == 0 and out["by_type"] == []


@pytest_asyncio.fixture
async def maker():
    engine = make_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(create_dev_schema)
    m = async_sessionmaker(engine, expire_on_commit=False)
    async with m() as s:
        acc = Account(channel_code="tiktok_shop", name="tiktok_shop_us")
        s.add(acc)
        await s.flush()

        def snap(ext, day, status="DELIVERED", sample=False):
            return OrderSnapshot(
                account_id=acc.id,
                external_order_id=ext,
                order_date=day,
                ordered_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
                status=status,
                is_sample=sample,
                list_value=100,
                seller_discount=20,
                total_amount=85,
            )

        s.add_all(
            [
                snap("paid", OLD),
                snap("unpaid", OLD),
                snap("sample", OLD, sample=True),  # las muestras no se cobran
                snap("refunded", OLD),
            ]
        )
        st = Settlement(
            account_id=acc.id,
            external_id="st1",
            statement_date=OLD,
            status="paid",
            gross_amount=200,
            fees_amount=9.6,
            net_payout=190.4,
        )
        s.add(st)
        await s.flush()

        def fee(order, concept, amount, kind="revenue"):
            s.add(
                SettlementFee(
                    settlement_id=st.id,
                    account_id=acc.id,
                    statement_id="st1",
                    transaction_id=f"t-{order}",
                    external_order_id=order,
                    concept=concept,
                    kind=kind,
                    amount=amount,
                    fee_date=OLD,
                )
            )

        for order in ("paid", "refunded"):
            fee(order, "gross_sales", 100)
            fee(order, "seller_discount", -20)
            fee(order, "referral_fee", -4.8, "fee")
        fee("refunded", "refunds", -100)  # reembolso sin caso registrado
        s.add(
            ReturnCase(
                account_id=acc.id,
                external_id="c1",
                kind="return",
                status="RETURN_OR_REFUND_REQUEST_COMPLETE",
                external_order_id="paid",
                case_date=OLD,
                refund_total=0,
            )
        )
        await s.commit()
    yield m
    await engine.dispose()


@pytest.mark.asyncio
async def test_report_from_db(maker):
    async with maker() as s:
        out = await order_reconciliation_report(s, today=TODAY)
    assert out["summary"]["orders"] == 3  # sin la muestra
    assert out["summary"]["settled_orders"] == 2
    found = {(f["type"], f["order"]) for f in out["findings"]}
    assert found == {("unpaid", "unpaid"), ("refund_no_case", "refunded")}

    async with maker() as s:
        none = await order_reconciliation_report(
            s, today=TODAY, start=date(2026, 12, 1)
        )
    assert none["summary"]["orders"] == 0


@pytest.mark.asyncio
async def test_endpoint_validates_grace_days(maker):
    app = FastAPI()
    app.include_router(router)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as c:
        ok = await c.get("/api/order-reconciliation", params={"grace_days": 30})
        bad = await c.get("/api/order-reconciliation", params={"grace_days": 0})
    assert ok.status_code == 200 and ok.json()["summary"]["grace_days"] == 30
    assert bad.status_code == 422
