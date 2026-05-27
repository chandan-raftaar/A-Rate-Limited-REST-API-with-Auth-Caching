from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from app.routers import auth, users, items
from app.database import Base, engine
from app.cache import get_redis
from app.rate_limiter import rate_limit_middleware
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up API...")
    Base.metadata.create_all(bind=engine)
    try:
        redis = await get_redis()
        await redis.ping()
        logger.info("Redis connected successfully")
    except Exception as e:
        logger.warning(f"Redis not available: {e}. Caching/rate-limiting will degrade gracefully.")
    yield
    logger.info("Shutting down API...")


app = FastAPI(
    title="Production REST API",
    description="Rate-limited REST API with JWT Auth & Redis Caching",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rate limiting middleware — must be added AFTER CORSMiddleware
app.middleware("http")(rate_limit_middleware)

app.include_router(auth.router,  prefix="/api/v1/auth",  tags=["Authentication"])
app.include_router(users.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(items.router, prefix="/api/v1/items", tags=["Items"])


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "healthy", "version": "1.0.0"}
