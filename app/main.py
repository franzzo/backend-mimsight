import time
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from uuid import uuid4

from app.core.config import settings
from app.core.logging_config import clear_log_context, get_logger, set_log_context, setup_logging
from app.core.exceptions import (
    BusinessRuleViolation,
    DomainException,
    EntityNotFound,
    PermissionDenied,
    TenantIsolationViolation,
)
from app.shared.audit import audit_ip_ctx, audit_ua_ctx
from app.domains.auth.router import router as auth_router
from app.domains.contracts.router import contract_router, dependency_router, subscription_router
from app.domains.tenants.router import (
    admin_tenant_router,
    bu_router,
    role_router,
    tenant_router,
    user_router,
)
from app.domains.ingestion.router import ingestion_router
from app.domains.vendors.router import capability_router, product_router, vendor_router
from app.domains.renewals.router import renewal_router
from app.domains.overlaps.router import overlap_router
from app.domains.usage.router import usage_router
from app.domains.costs.router import router as cost_router
from app.domains.scenarios.router import scenario_router
from app.domains.reporting.router import admin_router as admin_jobs_router
from app.domains.reporting.router import dashboard_router, report_router
from app.domains.notifications.router import notification_router
from app.domains.budget.router import budget_router, forecast_router
from app.domains.negotiation.router import (
    contract_negotiation_router,
    negotiation_router,
    vendor_negotiation_router,
)
from app.domains.approvals.router import approval_chain_router, approval_request_router, approval_router
from app.domains.attestations.router import attestation_router
from app.domains.benchmarks.router import benchmark_router
from app.domains.portfolio_insights.router import router as portfolio_insights_router
from app.shared.reference_router import router as reference_router
from app.domains.taxonomy.router import (
    benchmark_accreditation_router,
    capability_router as taxonomy_capability_router,
    criticality_router,
    data_type_router,
    dependency_types_router,
    delivery_method_router,
    embeddedness_router,
    license_structure_router,
    market_sector_router,
    pricing_model_router,
    product_category_router,
    rating_levels_router,
    region_router,
    regulatory_relevance_router,
    segment_router,
    subsegment_router,
    update_frequency_router,
    usage_context_router,
    vendor_category_router,
    market_hub_router,
)


def create_app() -> FastAPI:
    # Initialize logging first
    setup_logging()
    _access_log = get_logger("app.access")

    app = FastAPI(
        title="Market Intelligence Subscription Management",
        version="0.5.0",
        docs_url="/docs" if settings.app_debug else None,
        redoc_url="/redoc" if settings.app_debug else None,
    )

    # --- CORS Configuration ---------------------------------------------------
    # Enable Cross-Origin Resource Sharing (CORS) to allow the Next.js frontend
    # to communicate with this API. Handles preflight OPTIONS requests and adds
    # appropriate CORS headers. Configure via CORS_ORIGINS env variable.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=["*"],  # Allow all HTTP methods (GET, POST, PUT, PATCH, DELETE, OPTIONS)
        allow_headers=["*"],  # Allow all headers (Authorization, Content-Type, etc.)
    )

    # --- Exception handlers ---------------------------------------------------
    # Every handler logs before responding so that no domain error is ever silent.
    # Severity guide:
    #   warning  — expected domain errors (404, 403, 400): client did something wrong.
    #   error    — unexpected / unhandled exceptions (500): always a programmer bug.

    _exception_log = get_logger("app.exceptions")

    @app.exception_handler(EntityNotFound)
    async def entity_not_found_handler(req: Request, exc: EntityNotFound) -> JSONResponse:
        _exception_log.warning(
            "404 %s %s — %s",
            req.method,
            req.url.path,
            exc.message,
            extra={"entity_type": exc.entity_type, "entity_id": str(exc.entity_id)},
        )
        return JSONResponse(status_code=404, content={"detail": exc.message})

    @app.exception_handler(TenantIsolationViolation)
    async def tenant_isolation_handler(req: Request, exc: TenantIsolationViolation) -> JSONResponse:
        _exception_log.warning(
            "403 %s %s — tenant isolation violation",
            req.method,
            req.url.path,
        )
        return JSONResponse(status_code=403, content={"detail": exc.message})

    @app.exception_handler(PermissionDenied)
    async def permission_denied_handler(req: Request, exc: PermissionDenied) -> JSONResponse:
        _exception_log.warning(
            "403 %s %s — %s",
            req.method,
            req.url.path,
            exc.message,
            extra={"action": exc.action, "role": exc.role},
        )
        return JSONResponse(status_code=403, content={"detail": exc.message})

    @app.exception_handler(DomainException)
    async def domain_exception_handler(req: Request, exc: DomainException) -> JSONResponse:
        _exception_log.warning(
            "400 %s %s — %s",
            req.method,
            req.url.path,
            exc.message,
        )
        content: dict = {"detail": exc.message}
        if isinstance(exc, BusinessRuleViolation) and exc.references:
            content["references"] = exc.references
        return JSONResponse(status_code=400, content=content)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(req: Request, exc: Exception) -> JSONResponse:
        # Re-raise HTTP exceptions so FastAPI's built-in handler processes them.
        if isinstance(exc, HTTPException):
            raise exc
        _exception_log.error(
            "500 %s %s — unhandled %s",
            req.method,
            req.url.path,
            type(exc).__name__,
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    # --- Middleware -----------------------------------------------------------

    @app.middleware("http")
    async def audit_context_middleware(request: Request, call_next):
        """Populate request-scoped context vars so write_audit_log can
        capture ip_address and user_agent without service-layer coupling."""
        # Generate unique request ID for tracing
        request_id = str(uuid4())
        set_log_context(request_id=request_id, path=request.url.path)

        # Set audit context
        audit_ip_ctx.set(
            request.client.host if request.client else None,
        )
        audit_ua_ctx.set(request.headers.get("user-agent"))

        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000)
            _access_log.info(
                "%s %s",
                request.method,
                request.url.path,
                extra={"status_code": status_code, "duration_ms": duration_ms},
            )
            clear_log_context()

    # --- Routers --------------------------------------------------------------

    # Auth
    app.include_router(auth_router)

    # Tenant management
    app.include_router(tenant_router)
    app.include_router(admin_tenant_router)
    app.include_router(bu_router)
    app.include_router(user_router)
    app.include_router(role_router)

    # Reference data (shared, read-only)
    app.include_router(reference_router)

    # Taxonomy (shared platform vocabulary — managed by PLATFORM_ADMIN)
    app.include_router(segment_router)
    app.include_router(subsegment_router)
    app.include_router(vendor_category_router)
    app.include_router(product_category_router)
    app.include_router(delivery_method_router)
    app.include_router(pricing_model_router)
    app.include_router(criticality_router)
    app.include_router(embeddedness_router)
    app.include_router(dependency_types_router)
    app.include_router(rating_levels_router)
    app.include_router(usage_context_router)
    app.include_router(update_frequency_router)
    app.include_router(data_type_router)
    app.include_router(market_sector_router)
    app.include_router(region_router)
    app.include_router(taxonomy_capability_router)
    app.include_router(license_structure_router)
    app.include_router(regulatory_relevance_router)
    app.include_router(benchmark_accreditation_router)
    app.include_router(market_hub_router)

    # Vendor & Product catalogue (shared data)
    app.include_router(vendor_router)
    app.include_router(product_router)
    app.include_router(capability_router)

    # Contract & Subscription management (tenant-scoped)
    app.include_router(contract_router)
    app.include_router(subscription_router)
    app.include_router(dependency_router)

    # Data ingestion pipeline (tenant-scoped)
    app.include_router(ingestion_router)

    # Phase 5: Business logic engines (tenant-scoped)
    app.include_router(renewal_router)
    app.include_router(overlap_router)
    app.include_router(usage_router)
    app.include_router(cost_router)

    # Phase 6: Scenario modelling (tenant-scoped)
    app.include_router(scenario_router)

    # Phase 6: Budget & Financial Planning (tenant-scoped)
    app.include_router(budget_router)
    app.include_router(forecast_router)

    # Phase 7: Dashboards, Reporting, Notifications (tenant-scoped)
    app.include_router(dashboard_router)
    app.include_router(report_router)
    app.include_router(notification_router)
    app.include_router(admin_jobs_router)

    # Phase 7: Vendor Negotiation Intelligence (tenant-scoped)
    app.include_router(negotiation_router)
    app.include_router(contract_negotiation_router)
    app.include_router(vendor_negotiation_router)

    # Phase 9A: Approval Workflows, Attestation, Contract Ownership & ROI (tenant-scoped)
    app.include_router(approval_router)
    app.include_router(approval_chain_router)
    app.include_router(approval_request_router)
    app.include_router(attestation_router)

    # Phase 10: Benchmark Pricing Network — Moat 1 (tenant-scoped)
    app.include_router(benchmark_router)

    # Phase 11: Portfolio Insights (Components 1, 2, 4 — session 2a)
    app.include_router(portfolio_insights_router)

    # --- Lifecycle events -----------------------------------------------------

    @app.on_event("startup")
    async def startup_event():
        import logging
        from sqlalchemy.orm import configure_mappers
        from app.core.cache import get_redis

        # Fail fast at boot if any relationship("ClassName") string annotation
        # cannot be resolved in the mapper registry. Mirrors what worker.py does.
        configure_mappers()

        await get_redis()

        # Uvicorn installs its own handlers on uvicorn.error and uvicorn.access
        # after the app module is imported, overriding setup_logging().
        # Re-route them here (startup fires after uvicorn's own logger config):
        #   uvicorn.error  → propagate to root (structured JSON in production)
        #   uvicorn.access → silenced; audit_context_middleware owns access logs
        uv_error = logging.getLogger("uvicorn.error")
        uv_error.handlers.clear()
        uv_error.propagate = True

        uv_access = logging.getLogger("uvicorn.access")
        uv_access.handlers.clear()
        uv_access.propagate = False

    @app.on_event("shutdown")
    async def shutdown_event():
        from app.core.cache import close_redis
        await close_redis()

    # --- Health check ---------------------------------------------------------

    @app.get("/health")
    async def health_check():
        return {"status": "healthy", "version": "0.5.0"}

    return app


app = create_app()
