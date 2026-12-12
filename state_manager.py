"""
state_manager.py — In-memory session store with TTL, dedup, rate limit, CAS.

TTL + Dedup Invariant:
  - TTL = 15 minutes
  - Dedup window = 60 seconds
  - Background cleanup threshold = 16 minutes (TTL + 60s grace)
  - Dedup MUST run BEFORE TTL evaluation
  - Session deletion MUST NOT happen before dedup check
  - Background cleanup uses 16-min threshold to preserve dedup near TTL boundary
"""

import time
import threading
import logging
from quote import Quote

logger = logging.getLogger("montpret")

SESSION_TTL = 900  # 15 minutes
DEDUP_TTL = 60  # seconds
RATE_WINDOW = 10  # seconds
RATE_LIMIT = 5  # max per window (allow 5, block 6th)
CLEANUP_THRESHOLD = 960  # 16 minutes (TTL + 60s grace)
CLEANUP_INTERVAL = 300  # 5 minutes


# ---------------------------------------------------------------------------
# Metrics (global counters)
# ---------------------------------------------------------------------------
class Metrics:
    def __init__(self):
        self.dedupe_hit_count: int = 0
        self.optimistic_conflict_count: int = 0
        self.rate_limit_block_count: int = 0

    def to_dict(self) -> dict:
        return {
            "dedupe_hit_count": self.dedupe_hit_count,
            "optimistic_conflict_count": self.optimistic_conflict_count,
            "rate_limit_block_count": self.rate_limit_block_count,
        }


metrics = Metrics()


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------
class Session:
    __slots__ = (
        "user_id",
        "stage",
        "version",
        "last_quote",
        "invalid_attempts",
        "last_activity",
        "temp_diameter",
        "temp_length",
        "temp_quantity",
        "temp_transport_zone",
        "temp_name",
        "temp_phone",
        "greeting_sent",
        "_dedup",
        "_rate_ts",
    )

    def __init__(self, user_id: str):
        self.user_id = user_id
        self.stage = "MENU"
        self.version = 0
        self.last_quote: Quote | None = None
        self.invalid_attempts = 0
        self.last_activity: float = time.time()
        self.temp_diameter: str | None = None
        self.temp_length: str | None = None
        self.temp_quantity: int | None = None
        self.temp_transport_zone: str | None = None
        self.temp_name: str | None = None
        self.temp_phone: str | None = None
        self.greeting_sent: bool = False
        self._dedup: dict[str, tuple[str | None, float]] = {}
        self._rate_ts: list[float] = []

    def touch(self):
        self.last_activity = time.time()

    def is_expired(self) -> bool:
        return (time.time() - self.last_activity) > SESSION_TTL

    def has_active_quote(self) -> bool:
        if self.last_quote is None:
            return False
        elapsed = time.time() - self.last_quote.created_at_utc.timestamp()
        return elapsed <= SESSION_TTL

    def increment_version(self) -> int:
        self.version += 1
        return self.version


class StateManager:
    def __init__(self):
        self._sessions: dict[str, Session] = {}
        self._cleanup_timer: threading.Timer | None = None

    # ----- Session access -----

    def get_or_create_session(self, user_id: str) -> Session:
        """
        Return existing session (even if expired) or create a new one.
        Does NOT delete or reset expired sessions — TTL is evaluated
        explicitly by the orchestrator AFTER dedup.
        """
        existing = self._sessions.get(user_id)
        if existing is not None:
            return existing

        sess = Session(user_id)
        self._sessions[user_id] = sess
        return sess

    def reset_session(self, user_id: str) -> Session:
        """
        Delete full session object and create fresh one.
        Called by orchestrator AFTER dedup passes and TTL is detected.
        Fresh session: stage=MENU, version=0, invalid_attempts=0,
        last_quote=None, empty dedup cache.
        """
        sess = Session(user_id)
        self._sessions[user_id] = sess
        return sess

    def delete_session(self, user_id: str):
        self._sessions.pop(user_id, None)

    # ----- Dedup (runs BEFORE TTL evaluation) -----

    def check_dedup(self, session: Session, message_sid: str) -> str | None:
        """
        Purge entries older than 60s, then check if MessageSid processed.
        Returns cached response key or None.
        """
        now = time.time()
        expired = [
            sid
            for sid, (_, ts) in session._dedup.items()
            if now - ts > DEDUP_TTL
        ]
        for sid in expired:
            del session._dedup[sid]

        entry = session._dedup.get(message_sid)
        if entry:
            metrics.dedupe_hit_count += 1
            return entry[0]
        return None

    def record_dedup(
        self, session: Session, message_sid: str, response_key: str | None = None
    ):
        session._dedup[message_sid] = (response_key, time.time())

    # ----- Rate Limit -----

    def check_rate_limit(self, session: Session) -> bool:
        """Returns True if request should be BLOCKED."""
        now = time.time()
        session._rate_ts = [
            ts for ts in session._rate_ts if now - ts <= RATE_WINDOW
        ]
        if len(session._rate_ts) >= RATE_LIMIT:
            metrics.rate_limit_block_count += 1
            return True
        session._rate_ts.append(now)
        return False

    # ----- CAS -----

    def compare_and_swap(self, session: Session, expected_version: int) -> bool:
        """
        On conflict: increments optimistic_conflict_count, does NOT mutate state.
        """
        if session.version != expected_version:
            metrics.optimistic_conflict_count += 1
            return False
        session.increment_version()
        return True

    # ----- Background Cleanup -----

    def start_cleanup_loop(self):
        """Start the periodic background cleanup. Call once at startup."""
        self._run_cleanup()

    def stop_cleanup_loop(self):
        if self._cleanup_timer:
            self._cleanup_timer.cancel()
            self._cleanup_timer = None

    def _run_cleanup(self):
        """Delete sessions where now - last_activity > 16 minutes."""
        try:
            now = time.time()
            to_delete = [
                uid
                for uid, sess in self._sessions.items()
                if now - sess.last_activity > CLEANUP_THRESHOLD
            ]
            for uid in to_delete:
                del self._sessions[uid]

            if to_delete:
                logger.info(
                    "background_cleanup: purged %d expired sessions",
                    len(to_delete),
                )
        except Exception as exc:
            logger.error("background_cleanup error: %s", exc, exc_info=True)
        finally:
            self._cleanup_timer = threading.Timer(
                CLEANUP_INTERVAL, self._run_cleanup
            )
            self._cleanup_timer.daemon = True
            self._cleanup_timer.start()


# Module-level singleton
state_manager = StateManager()
