"""Job runner settings. Read from env so the shared Settings dataclass stays untouched."""
import os
from dataclasses import dataclass


@dataclass
class JobsConfig:
    max_concurrency: int = 2          # jobs running at once
    max_attempts: int = 3             # first run + retries
    backoff_base_seconds: float = 2.0  # retry n waits base * 2**(n-1), capped
    backoff_max_seconds: float = 60.0
    job_timeout_seconds: float = 900.0  # hard cap for one attempt
    poll_interval_seconds: float = 0.5  # dispatcher wake-up when idle
    auto_resume: bool = True          # requeue jobs a restart interrupted
    max_queued: int = 20              # queued + running + retrying jobs; more are refused with 429 (0 = unlimited)

    def __post_init__(self):
        if self.max_concurrency < 1 or self.max_attempts < 1:
            raise ValueError("JOBS_MAX_CONCURRENCY and JOBS_MAX_ATTEMPTS must be at least 1")

    @classmethod
    def from_env(cls):
        return cls(
            max_concurrency=int(os.getenv("JOBS_MAX_CONCURRENCY", "2")),
            max_attempts=int(os.getenv("JOBS_MAX_ATTEMPTS", "3")),
            backoff_base_seconds=float(os.getenv("JOBS_BACKOFF_BASE_SECONDS", "2")),
            backoff_max_seconds=float(os.getenv("JOBS_BACKOFF_MAX_SECONDS", "60")),
            job_timeout_seconds=float(os.getenv("JOBS_TIMEOUT_SECONDS", "900")),
            poll_interval_seconds=float(os.getenv("JOBS_POLL_INTERVAL_SECONDS", "0.5")),
            auto_resume=os.getenv("JOBS_AUTO_RESUME", "true").lower() == "true",
            max_queued=int(os.getenv("JOBS_MAX_QUEUED", "20")),
        )
