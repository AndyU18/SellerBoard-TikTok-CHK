import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.action_api import router as action_router
from app.ads_api import router as ads_router
from app.analytics_api import router as analytics_router
from app.anomalies_api import router as anomalies_router
from app.api import router
from app.assistant_api import router as assistant_router
from app.cancellations_api import router as cancellations_router
from app.carrier_delivery_api import router as carrier_delivery_router
from app.chartdata_dinero import router as chartdata_dinero_router
from app.chartdata_operacion import router as chartdata_operacion_router
from app.chartdata_pedidos import router as chartdata_pedidos_router
from app.chartdata_precios import router as chartdata_precios_router
from app.chartdata_productos import router as chartdata_productos_router
from app.chartdata_resumen import router as chartdata_resumen_router
from app.config import settings
from app.content_sales_api import router as content_sales_router
from app.cost_risk_api import router as cost_risk_router
from app.creator_profit_api import router as creator_profit_router
from app.creator_return_api import router as creator_return_router
from app.credential_audit_api import router as security_router
from app.data_trust_api import router as data_trust_router
from app.db import SessionLocal, init_db
from app.distribution_api import router as distribution_router
from app.export_api import router as export_router
from app.insights_api import router as insights_router
from app.inventory_simulator_api import router as inventory_simulator_router
from app.inventory_simulator_calibration_api import (
    router as inventory_simulator_calibration_router,
)
from app.inventory_simulator_deviation_api import (
    router as inventory_simulator_deviation_router,
)
from app.inventory_simulator_goals_api import router as inventory_simulator_goals_router
from app.inventory_simulator_promo_events_api import (
    router as inventory_simulator_promo_events_router,
)
from app.inventory_simulator_scenarios_api import (
    router as inventory_simulator_scenarios_router,
)
from app.min_price_api import router as min_price_router
from app.nav_access import nav_guard
from app.notifications_api import router as notifications_router
from app.notify import digest_loop
from app.order_profit_api import router as order_profit_router
from app.order_reconciliation_api import router as order_reconciliation_router
from app.planner_api import router as planner_router
from app.price_advice_api import router as price_advice_router
from app.price_elasticity_api import router as price_elasticity_router
from app.product_funnel_api import router as product_funnel_router
from app.promo_effect_api import router as promo_effect_router
from app.purchases_cashflow_api import router as purchases_cashflow_router
from app.redo_api import router as redo_router
from app.roles_admin_api import router as roles_admin_router
from app.sample_policy_api import router as sample_policy_router
from app.season_close_api import router as season_close_router
from app.season_forecast_api import router as season_forecast_router
from app.settlement_aging_api import router as settlement_aging_router
from app.settlement_api import router as settlement_router
from app.simulator_api import router as simulator_router
from app.sku_api import router as sku_router
from app.sku_profit_api import router as sku_profit_router
from app.state_demand_api import router as state_demand_router
from app.sync_jobs import auto_sync_loop
from app.sync_manual_api import router as sync_manual_router
from app.tiktok_ads_api import router as tiktok_ads_router
from app.tiktok_creator_api import router as tiktok_creator_router
from app.tiktok_creator_market_api import router as tiktok_creator_market_router
from app.tiktok_extra_api import router as tiktok_extra_router
from app.tiktok_organic_api import router as tiktok_organic_router
from app.tiktok_report_api import router as tiktok_report_router
from app.tiktok_service_api import router as tiktok_service_router
from app.users_admin_api import router as users_admin_router
from app.users_api import router as users_router
from app.walmart_api import router as walmart_router
from app.walmart_payments_api import router as walmart_payments_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await init_db()
    # Tareas de fondo: sincronización automática y resumen por correo/Slack (este último no hace nada
    # mientras CHK_DIGEST_ENABLED sea falso o no haya canales configurados).
    tasks = []
    if settings.auto_sync_enabled:
        tasks.append(asyncio.create_task(auto_sync_loop(SessionLocal)))
    if settings.digest_enabled:
        tasks.append(asyncio.create_task(digest_loop(SessionLocal)))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="CHK Profit", lifespan=lifespan, dependencies=[Depends(nav_guard)])
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(analytics_router)
app.include_router(planner_router)
app.include_router(distribution_router)
app.include_router(redo_router)
app.include_router(ads_router)
app.include_router(chartdata_dinero_router)
app.include_router(action_router)
app.include_router(walmart_router)
app.include_router(tiktok_organic_router)
app.include_router(tiktok_extra_router)
app.include_router(tiktok_creator_router)
app.include_router(tiktok_service_router)
app.include_router(tiktok_creator_market_router)
app.include_router(security_router)
app.include_router(walmart_payments_router)
app.include_router(cost_risk_router)
app.include_router(settlement_aging_router)  # antes que settlement_router: "/aging" no debe caer en "/{id}/waterfall"
app.include_router(sample_policy_router)
app.include_router(min_price_router)
app.include_router(price_advice_router)
app.include_router(purchases_cashflow_router)
app.include_router(season_close_router)
app.include_router(order_profit_router)
app.include_router(cancellations_router)
app.include_router(order_reconciliation_router)
app.include_router(product_funnel_router)
app.include_router(promo_effect_router)
app.include_router(state_demand_router)
app.include_router(carrier_delivery_router)
app.include_router(price_elasticity_router)
app.include_router(creator_return_router)
app.include_router(inventory_simulator_router)
app.include_router(inventory_simulator_scenarios_router)
app.include_router(inventory_simulator_goals_router)
app.include_router(inventory_simulator_calibration_router)
app.include_router(inventory_simulator_deviation_router)
app.include_router(sync_manual_router)
app.include_router(inventory_simulator_promo_events_router)
app.include_router(sku_profit_router)
app.include_router(season_forecast_router)
app.include_router(settlement_router)
app.include_router(creator_profit_router)
app.include_router(content_sales_router)
app.include_router(anomalies_router)
app.include_router(data_trust_router)
app.include_router(simulator_router)
app.include_router(chartdata_pedidos_router)
app.include_router(chartdata_productos_router)
app.include_router(chartdata_resumen_router)
app.include_router(chartdata_precios_router)
app.include_router(chartdata_operacion_router)
app.include_router(assistant_router)
app.include_router(notifications_router)
app.include_router(sku_router)
app.include_router(export_router)
app.include_router(tiktok_report_router)
app.include_router(tiktok_ads_router)
app.include_router(insights_router)
app.include_router(roles_admin_router)
app.include_router(users_admin_router)
app.include_router(users_router)
