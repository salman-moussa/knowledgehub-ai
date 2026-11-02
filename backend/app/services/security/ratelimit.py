"""Per-user rate limit for the chat endpoints (Session 10, P3).

The limit is keyed by user, not by IP address: behind the Session 11 proxy every request comes from the proxy's
address, and in a classroom many users share one public IP. Storage is in memory (one backend process); several
workers or servers would need Redis (`Limiter(..., storage_uri="redis://...")`).
"""

import jwt
from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings


def user_or_ip(request: Request) -> str:
    # TODO(lab-10): if the Authorization header is "Bearer <token>", decode it with
    # jwt.decode(token, settings.jwt_secret.get_secret_value(), algorithms=["HS256"])
    # and return f"user:{payload['sub']}". On any jwt.InvalidTokenError or missing sub,
    # fall back to f"ip:{get_remote_address(request)}".
    raise NotImplementedError("TODO(lab-10) P3: user_or_ip")


# key_style="endpoint": the bucket is the dependency, so both chat endpoints (and every conversation id) share it.
# moving-window: any 60 seconds hold at most RATE_LIMIT_CHAT requests (a fixed window resets on the clock).
limiter = Limiter(key_func=user_or_ip, key_style="endpoint", strategy="moving-window")


@limiter.limit(settings.rate_limit_chat)
def chat_rate_limit(request: Request) -> None:
    """Dependency that counts one chat request; over the limit it raises RateLimitExceeded (429)."""
