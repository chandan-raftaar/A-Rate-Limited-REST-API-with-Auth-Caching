from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from app.routers import auth, users, items
from app.database import Base, engine
from app.cache import get_redis
from app.config import settings
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EXEMPT_PATHS = {"/health", "/docs", "/openapi.json", "/redoc"}

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up API...")
    Base.metadata.create_all(bind=engine)
    try:
        redis = await get_redis()
        await redis.ping()
        logger.info("Redis connected successfully")
    except Exception as e:
        logger.warning(f"Redis not available: {e}")
    yield
    logger.info("Shutting down API...")

app = FastAPI(title="Production REST API", version="1.0.0", lifespan=lifespan)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path in EXEMPT_PATHS:
        return await call_next(request)
    RATE_LIMIT = settings.RATE_LIMIT_PER_MINUTE
    try:
        redis = await get_redis()
        await redis.ping()
        forwarded = request.headers.get("X-Forwarded-For")
        ip = forwarded.split(",")[0] if forwarded else (request.client.host if request.client else "unknown")
        key = f"rate_limit:ip:{ip}"
        now = time.time()
        pipe = redis.pipeline()
        pipe.zremrangebyscore(key, 0, now - 60)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, 60)
        results = await pipe.execute()
        request_count = results[2]
        remaining = max(0, RATE_LIMIT - request_count)
        reset_at = int(now) + 60
        if request_count > RATE_LIMIT:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded. Max {RATE_LIMIT} requests/minute."},
                headers={"Retry-After": "60", "X-RateLimit-Limit": str(RATE_LIMIT), "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset_at)},
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(RATE_LIMIT)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_at)
        return response
    except Exception as e:
        logger.warning(f"Rate limiter skipped: {e}")
        return await call_next(request)

app.include_router(auth.router,  prefix="/api/v1/auth",  tags=["Authentication"])
app.include_router(users.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(items.router, prefix="/api/v1/items", tags=["Items"])

@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "healthy", "version": "1.0.0"}
