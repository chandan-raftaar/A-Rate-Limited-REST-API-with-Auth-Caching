import time
import logging
from fastapi import Request, HTTPException, status
from app.cache import get_redis
from app.config import settings

logger = logging.getLogger(__name__)

EXEMPT_PATHS = {"/health", "/docs", "/openapi.json", "/redoc"}


async def rate_limit_middleware(request: Request, call_next):
    """
    Sliding window rate limiter using Redis.
    Falls back to allowing the request if Redis is unavailable.
    """
    if request.url.path in EXEMPT_PATHS:
        return await call_next(request)

    client_id = _get_client_id(request)
    limit = settings.RATE_LIMIT_PER_MINUTE

    try:
        redis = await get_redis()
        key = f"rate_limit:{client_id}"
        now = time.time()
        window_start = now - 60

        pipe = redis.pipeline()
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, 60)
        results = await pipe.execute()

        request_count = results[2]
        remaining = max(0, limit - request_count)
        reset_at = int(now) + 60

        # Check BEFORE calling next — don't process the request if over limit
        if request_count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded. Max {limit} requests/minute.",
                headers={
                    "Retry-After": "60",
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_at),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_at)
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Rate limiter error (allowing request): {e}")
        return await call_next(request)


def _get_client_id(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        import hashlib
        return "user:" + hashlib.md5(auth[7:20].encode()).hexdigest()[:12]

    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return "ip:" + forwarded_for.split(",")[0].strip()

    return "ip:" + (request.client.host if request.client else "unknown")
