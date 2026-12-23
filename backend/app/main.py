"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.api.v1.router import api_router
from app.core.rate_limit import InMemoryRateLimiter

# Configure logging
configure_logging()
logger = get_logger(__name__)

def create_app(environment: str = settings.ENVIRONMENT) -> FastAPI:
    """Build the API with environment-appropriate documentation and middleware."""
    docs_enabled = environment == "development"
    application = FastAPI(
        title=settings.API_TITLE,
        version=settings.API_VERSION,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    upload_limiter = InMemoryRateLimiter(settings.UPLOAD_RATE_LIMIT_PER_MINUTE)
    upload_path = f"{settings.API_V1_PREFIX.rstrip('/')}/documents/upload"

    @application.middleware("http")
    async def harden_responses_and_limit_uploads(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        response: Response
        if (
            request.method == "POST"
            and request.url.path.rstrip("/") == upload_path
        ):
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    declared_size = int(content_length)
                except ValueError:
                    declared_size = -1
                if declared_size > settings.max_file_size_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Upload exceeds the maximum file size"},
                        headers={"Retry-After": "60"},
                    )

            client_key = request.client.host if request.client else "unknown"
            retry_after = upload_limiter.retry_after(client_key)
            if retry_after is not None:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Upload rate limit exceeded"},
                    headers={"Retry-After": str(retry_after)},
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=()",
        )
        if not docs_enabled:
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )
    application.include_router(api_router, prefix=settings.API_V1_PREFIX)

    @application.on_event("startup")
    async def startup_event():
        """Application startup event."""
        logger.info(
            "application_starting",
            environment=environment,
            api_version=settings.API_VERSION,
        )

    @application.on_event("shutdown")
    async def shutdown_event():
        """Application shutdown event."""
        logger.info("application_shutting_down")

    @application.get("/health")
    async def health_check():
        """Health check endpoint."""
        return {
            "status": "healthy",
            "environment": environment,
            "version": settings.API_VERSION,
        }

    @application.get("/")
    async def root():
        """Return basic API status without exposing route documentation."""
        response = {
            "message": "Project Intelligence AI API",
            "version": settings.API_VERSION,
        }
        if docs_enabled:
            response["docs"] = "/docs"
        return response

    return application


app = create_app()
