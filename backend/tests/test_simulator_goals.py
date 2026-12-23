"""Escenarios con metas: foto de cifras, metas y su evaluación, comparación, filtro contra el simulador original y endpoint (ES/EN)."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from app.db import get_session
from app.inventory_simulator_api import router
from app.inventory_simulator_goals import (
    GOAL_METRICS,
    INFO_METRICS,
    MAX_GOALS,
    GoalError,
    change_since,
    compare_table,
    evaluate_goals,
    status_of,
    summarize,
    validate_goals,
)
from app.inventory_simulator_goals_api import router as goals_router
from app.inventory_simulator_scenarios_api import router as scenarios_router
from app.models import SimulatorScenario
from tests.test_inventory_simulator import maker  # noqa: F401

URL = "/api/inventory-simulator/goal-scenarios"
ORIGINAL = "/api/inventory-simulator/scenarios"
OPTIMAL = {"sku": "XMAS-1", "start": "2027-09-01", "units": 600, "n_sims": 200}
EXTREMES = {**OPTIMAL, "cases": 20}
BASE = {"sku": "XMAS-1", "price": 0.1, "volume": 0.2}


def client(maker):  # noqa: F811
    app = FastAPI()
    for r in (router, scenarios_router, goals_router):
        app.include_router(r)

    async def override():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    )


def row(tool, metrics, goals=(), name="x"):
    return SimulatorScenario(
        id=1,
        name=name,
        sku="A",
        channel=None,
        body={"tool": tool, "params": {}},
        summary={"metrics": metrics, "goals": list(goals), "cutoff": None},
        created_by=None,
    )


# ----------------------------------------------------------------------------------------------------------- foto
def test_summarize_takes_the_flat_figures_of_each_tool():
    optimal = summarize(
        "optimal",
        {
            "best": {
                "profit_mean": 100.0,
                "profit_p10": 40.0,
                "p_loss": 0.05,
                "p_sold_deadline": 0.9,
                "capital": 500.0,
                "units": 300,
                "price": 20.0,
                "ads_budget": 50.0,
            },
            "gain_mean": 12.0,
        },
    )
    assert (
        optimal["profit_mean"] == 100.0
        and optimal["gain_mean"] == 12.0
        and optimal["units"] == 300.0
    )
    extremes = summarize(
        "extremes",
        {
            "n_cases": 100,
            "summary": {
                "share_broken": 0.06,
                "share_losing": 0.04,
                "share_stalled": 0.05,
                "profit": {"worst": -50.0, "p50": 80.0},
            },
            "cases": [{"metrics": {"profit_mean": 90.0}}],
            "robust": {"min_broken_units": 500},
        },
    )
    assert extremes["base_profit_mean"] == 90.0 and extremes["profit_worst"] == -50.0
    assert extremes["share_broken"] == 0.06 and extremes["robust_units"] == 500.0
    base = summarize(
        "base",
        {
            "scenario": {"profit": 10.0, "margin": 0.2, "sales": 50.0},
            "delta": {"profit": 3.0},
            "breakeven_volume": None,
            "inputs": {"price": 0.1, "volume": 0.2, "cost": 0.0},
        },
    )
    assert (
        base["profit"] == 10.0
        and base["profit_delta"] == 3.0
        and base["breakeven_volume"] is None
    )
    assert base["price_change"] == 0.1


def test_summarize_survives_missing_pieces_and_rejects_an_unknown_tool():
    assert all(v is None for v in summarize("optimal", {}).values())
    assert summarize("extremes", {})["base_profit_mean"] is None
    with pytest.raises(GoalError, match="tool"):
        summarize("nope", {})


def test_every_goal_figure_comes_out_of_the_summary():
    empty = {
        "optimal": summarize("optimal", {}),
        "extremes": summarize("extremes", {}),
        "base": summarize("base", {}),
    }
    for tool, metrics in GOAL_METRICS.items():
        assert set(metrics) | set(INFO_METRICS[tool]) == set(empty[tool])


# ----------------------------------------------------------------------------------------------------------- metas
def test_goals_are_validated_against_the_tool():
    ok = validate_goals(
        "optimal",
        [
            {"metric": "profit_mean", "target": 1000},
            {"metric": "p_loss", "target": 0.05},
        ],
    )
    assert ok == [
        {"metric": "profit_mean", "target": 1000.0},
        {"metric": "p_loss", "target": 0.05},
    ]
    for goals, code in (
        (
            [{"metric": "share_broken", "target": 0.1}],
            "goal_metric",
        ),  # cifra de otra herramienta
        (
            [
                {"metric": "profit_mean", "target": 1},
                {"metric": "profit_mean", "target": 2},
            ],
            "goal_duplicate",
        ),
        ([{"metric": "profit_mean", "target": None}], "goal_target"),
        ([{"metric": "profit_mean", "target": float("nan")}], "goal_target"),
        ([{"metric": "profit_mean", "target": True}], "goal_target"),
        ([{"metric": "profit_mean", "target": 1}] * (MAX_GOALS + 1), "goals_count"),
    ):
        with pytest.raises(GoalError, match=code):
            validate_goals("optimal", goals)
    with pytest.raises(GoalError, match="tool"):
        validate_goals("nope", [])
    assert validate_goals("base", []) == []


def test_a_goal_is_met_in_the_direction_of_its_figure():
    metrics = {"profit_mean": 1200.0, "p_loss": 0.08, "capital": 5000.0}
    goals = [
        {"metric": "profit_mean", "target": 1000},  # mínimo: 1200 ≥ 1000
        {"metric": "p_loss", "target": 0.05},  # máximo: 0.08 > 0.05
        {"metric": "capital", "target": 5100},  # máximo: 5000 ≤ 5100 por poco
    ]
    a, b, c = evaluate_goals("optimal", metrics, goals)
    assert a["met"] and a["gap"] == pytest.approx(200) and not a["near"]
    assert not b["met"] and b["gap"] == pytest.approx(-0.03)
    assert (
        c["met"] and c["gap"] == pytest.approx(100) and c["near"]
    )  # sobra menos del 5 % de la meta


def test_a_goal_exactly_on_target_is_met_and_a_missing_figure_is_unknown():
    exact, missing = evaluate_goals(
        "optimal",
        {"profit_mean": 1000.0},
        [
            {"metric": "profit_mean", "target": 1000},
            {"metric": "p_loss", "target": 0.1},
        ],
    )
    assert exact["met"] and exact["gap"] == 0 and exact["near"]
    assert (
        missing["unknown"]
        and not missing["met"]
        and missing["value"] is None
        and missing["gap"] is None
    )


def test_status_summarizes_the_goals():
    def e(*met):
        return [{"met": m} for m in met]

    assert status_of([]) == "none"
    assert status_of(e(True, True)) == "met"
    assert status_of(e(False, False)) == "unmet"
    assert status_of(e(True, False)) == "partial"


def test_change_since_is_now_minus_saved_where_both_exist():
    assert change_since({"a": 10.0, "b": 5.0}, {"a": 12.0, "b": None, "c": 1.0}) == {
        "a": 2.0,
        "b": None,
        "c": None,
    }


# ------------------------------------------------------------------------------------------------------ comparación
def test_compare_marks_the_best_by_each_figures_direction_and_skips_ties():
    a = row(
        "optimal",
        {"profit_mean": 100.0, "p_loss": 0.1, "capital": 10.0, "units": 5},
        name="a",
    )
    b = row(
        "optimal",
        {"profit_mean": 150.0, "p_loss": 0.2, "capital": 10.0, "units": 9},
        name="b",
    )
    b.id = 2
    out = compare_table([a, b])
    by = {r["key"]: r for r in out["metrics"]}
    assert by["profit_mean"]["best"] == 1  # más es mejor
    assert by["p_loss"]["best"] == 0  # menos es mejor
    assert by["capital"]["best"] is None  # empate
    assert by["units"]["best"] is None and by["units"]["info"]  # solo informa
    assert out["tool"] == "optimal" and [s["name"] for s in out["scenarios"]] == [
        "a",
        "b",
    ]


def test_compare_refuses_scenarios_of_different_tools():
    with pytest.raises(GoalError, match="mixed"):
        compare_table([row("optimal", {}), row("base", {})])


# ----------------------------------------------------------------------------------------------------------- API
@pytest.mark.asyncio
async def test_a_base_scenario_is_saved_with_its_goals_and_evaluated(maker):  # noqa: F811
    goals = [{"metric": "profit", "target": 1}, {"metric": "margin", "target": 0.99}]
    async with client(maker) as c:
        res = await c.post(
            URL,
            json={
                "name": "Precio +10 %",
                "tool": "base",
                "params": BASE,
                "goals": goals,
            },
        )
        assert res.status_code == 200, res.text
        d = res.json()
        assert (
            d["tool"] == "base" and d["sku"] == "XMAS-1" and d["name"] == "Precio +10 %"
        )
        assert (
            d["metrics"]["profit"] is not None and d["metrics"]["price_change"] == 0.1
        )
        by = {e["metric"]: e for e in d["evaluation"]}
        assert by["profit"]["met"] and not by["margin"]["met"]
        assert d["status"] == "partial"
        one = (await c.get(f"{URL}/{d['id']}")).json()
        assert one["params"]["price"] == 0.1 and one["params"]["sku"] == "XMAS-1"


@pytest.mark.asyncio
async def test_optimal_and_extremes_scenarios_are_saved_and_listed_by_tool(maker):  # noqa: F811
    async with client(maker) as c:
        opt = await c.post(
            URL,
            json={
                "name": "Óptimo",
                "tool": "optimal",
                "params": OPTIMAL,
                "goals": [{"metric": "p_loss", "target": 1}],
            },
        )
        ext = await c.post(
            URL,
            json={
                "name": "Extremos",
                "tool": "extremes",
                "params": EXTREMES,
                "goals": [{"metric": "share_broken", "target": 1}],
            },
        )
        assert opt.status_code == 200, opt.text
        assert ext.status_code == 200, ext.text
        assert (
            opt.json()["metrics"]["profit_mean"] is not None
            and opt.json()["status"] == "met"
        )
        assert (
            ext.json()["metrics"]["share_broken"] is not None
            and ext.json()["status"] == "met"
        )
        allrows = (await c.get(URL)).json()
        only = (await c.get(URL, params={"tool": "extremes"})).json()
        other = (await c.get(URL, params={"sku": "NOPE"})).json()
    assert [s["name"] for s in allrows["scenarios"]] == [
        "Extremos",
        "Óptimo",
    ]  # los más nuevos primero
    assert [s["tool"] for s in only["scenarios"]] == ["extremes"] and other[
        "scenarios"
    ] == []
    assert allrows["tools"]["optimal"]["goals"][0] == {
        "metric": "profit_mean",
        "higher_is_better": True,
    }
    assert allrows["limit"] > 0 and allrows["max_goals"] == MAX_GOALS


@pytest.mark.asyncio
async def test_goal_scenarios_and_original_scenarios_do_not_mix(maker):  # noqa: F811
    async with client(maker) as c:
        mine = await c.post(
            URL, json={"name": "Base", "tool": "base", "params": BASE, "goals": []}
        )
        orig = await c.post(
            ORIGINAL,
            json={
                "sku": "XMAS-1",
                "units": 300,
                "start": "2027-09-01",
                "n_sims": 200,
                "name": "Lote 300",
            },
        )
        assert mine.status_code == orig.status_code == 200, (mine.text, orig.text)
        goals_list = (await c.get(URL)).json()["scenarios"]
        original_list = (await c.get(ORIGINAL)).json()["scenarios"]
        cross = await c.get(f"{URL}/{orig.json()['id']}")
        gone = await c.delete(f"{URL}/{orig.json()['id']}")
    assert [s["name"] for s in goals_list] == ["Base"]
    assert [s["name"] for s in original_list] == ["Lote 300"]
    assert cross.status_code == 404 and gone.status_code == 404


@pytest.mark.asyncio
async def test_refresh_reruns_with_todays_data_without_writing(maker):  # noqa: F811
    async with client(maker) as c:
        saved = (
            await c.post(
                URL,
                json={
                    "name": "Base",
                    "tool": "base",
                    "params": BASE,
                    "goals": [{"metric": "profit", "target": 1}],
                },
            )
        ).json()
        res = await c.post(f"{URL}/{saved['id']}/refresh")
        again = (await c.get(f"{URL}/{saved['id']}")).json()
    assert res.status_code == 200, res.text
    d = res.json()
    assert d["current"]["metrics"]["profit"] == pytest.approx(
        saved["metrics"]["profit"]
    )  # mismos datos: igual
    assert d["change"]["profit"] == pytest.approx(0) and d["current"]["status"] == "met"
    assert again["metrics"] == saved["metrics"]  # lo guardado no cambió


@pytest.mark.asyncio
async def test_goals_can_be_changed_and_the_snapshot_stays(maker):  # noqa: F811
    async with client(maker) as c:
        saved = (
            await c.post(
                URL,
                json={
                    "name": "Base",
                    "tool": "base",
                    "params": BASE,
                    "goals": [{"metric": "profit", "target": 1}],
                },
            )
        ).json()
        assert saved["status"] == "met"
        res = await c.put(
            f"{URL}/{saved['id']}/goals",
            json={"goals": [{"metric": "profit", "target": 1e12}]},
        )
        bad = await c.put(
            f"{URL}/{saved['id']}/goals",
            json={"goals": [{"metric": "p_loss", "target": 0.1}]},
        )
        cleared = await c.put(f"{URL}/{saved['id']}/goals", json={"goals": []})
        missing = await c.put(f"{URL}/9999/goals", json={"goals": []})
    assert res.status_code == 200 and res.json()["status"] == "unmet"
    assert res.json()["metrics"] == saved["metrics"]
    assert bad.status_code == 422 and missing.status_code == 404
    assert cleared.json()["status"] == "none" and cleared.json()["goals"] == []


@pytest.mark.asyncio
async def test_scenarios_are_compared_and_deleted(maker):  # noqa: F811
    async with client(maker) as c:
        a = (
            await c.post(
                URL, json={"name": "A", "tool": "base", "params": BASE, "goals": []}
            )
        ).json()
        b = (
            await c.post(
                URL,
                json={
                    "name": "B",
                    "tool": "base",
                    "params": {**BASE, "price": 0.3},
                    "goals": [],
                },
            )
        ).json()
        e = (
            await c.post(
                URL,
                json={"name": "E", "tool": "extremes", "params": EXTREMES, "goals": []},
            )
        ).json()
        table = await c.get(URL + "/compare", params={"ids": [a["id"], b["id"]]})
        mixed = await c.get(URL + "/compare", params={"ids": [a["id"], e["id"]]})
        few = await c.get(URL + "/compare", params={"ids": [a["id"]]})
        absent = await c.get(URL + "/compare", params={"ids": [a["id"], 9999]})
        gone = await c.delete(f"{URL}/{a['id']}")
        again = await c.delete(f"{URL}/{a['id']}")
    assert table.status_code == 200 and table.json()["tool"] == "base"
    profit = next(r for r in table.json()["metrics"] if r["key"] == "profit")
    assert profit["best"] == 1  # el +30 % de precio deja más
    assert mixed.status_code == few.status_code == absent.status_code == 422
    assert gone.json() == {"id": a["id"], "removed": True} and again.status_code == 404


@pytest.mark.asyncio
async def test_the_limit_per_tool_and_product_is_enforced(maker, monkeypatch):  # noqa: F811
    import app.inventory_simulator_goals as goals_module

    monkeypatch.setattr(goals_module, "MAX_PER_TOOL", 1)
    body = {"name": "A", "tool": "base", "params": BASE, "goals": []}
    async with client(maker) as c:
        first = await c.post(URL, json=body)
        second = await c.post(URL, json={**body, "name": "B"})
        other_tool = await c.post(
            URL, json={"name": "C", "tool": "extremes", "params": EXTREMES, "goals": []}
        )
    assert first.status_code == 200 and second.status_code == 409
    assert other_tool.status_code == 200  # el tope es por herramienta


@pytest.mark.asyncio
async def test_bad_input_is_refused_in_both_languages(maker):  # noqa: F811
    async with client(maker) as c:
        ok = {"name": "A", "tool": "base", "params": BASE, "goals": []}
        no_name = await c.post(
            URL, json={**ok, "name": "   "}, headers={"Accept-Language": "en"}
        )
        bad_params = await c.post(URL, json={**ok, "params": {"price": 99}})
        bad_params_en = await c.post(
            URL, json={**ok, "params": {"price": 99}}, headers={"Accept-Language": "en"}
        )
        bad_goal = await c.post(
            URL, json={**ok, "goals": [{"metric": "share_broken", "target": 0.1}]}
        )
        bad_goal_en = await c.post(
            URL,
            json={**ok, "goals": [{"metric": "share_broken", "target": 0.1}]},
            headers={"Accept-Language": "en"},
        )
        bad_tool = await c.post(URL, json={**ok, "tool": "lab"})
        all_channels = await c.post(
            URL, json={**ok, "tool": "optimal", "params": {**OPTIMAL, "channel": "ALL"}}
        )
        all_channels_en = await c.post(
            URL,
            json={**ok, "tool": "extremes", "params": {**EXTREMES, "channel": "ALL"}},
            headers={"Accept-Language": "en"},
        )
        unknown_sku = await c.post(URL, json={**ok, "params": {"sku": "NOPE"}})
        missing = await c.get(f"{URL}/9999", headers={"Accept-Language": "en"})
        missing_refresh = await c.post(f"{URL}/9999/refresh")
    assert no_name.status_code == 422  # el nombre vacío lo corta el modelo
    assert bad_params.status_code == bad_params_en.status_code == 422
    assert (
        "no son válidos" in bad_params.json()["detail"]
        and "not valid" in bad_params_en.json()["detail"]
    )
    assert bad_goal.status_code == bad_goal_en.status_code == 422
    assert (
        "no admite meta" in bad_goal.json()["detail"]
        and "does not take a goal" in bad_goal_en.json()["detail"]
    )
    assert bad_tool.status_code == 422 and all_channels.status_code == 422
    assert (
        "channel mix" in all_channels_en.json()["detail"]
        and unknown_sku.status_code == 404
    )
    assert (
        missing.status_code == 404
        and "does not exist" in missing.json()["detail"]
        and missing_refresh.status_code == 404
    )
