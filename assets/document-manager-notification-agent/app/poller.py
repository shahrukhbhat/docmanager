"""Polling scheduler for the Document Manager Notification Agent.

Runs a background loop that invokes the agent's document detection logic
at a configurable interval. Each cycle is isolated: exceptions are caught
and logged so the poller continues running even if a single cycle fails.
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# Polling interval in seconds (default: 10 minutes)
POLL_INTERVAL_SECONDS = int(os.environ.get("POLL_INTERVAL_SECONDS", "600"))

# Path to persist the last successful poll timestamp
LAST_POLL_PATH = os.environ.get("LAST_POLL_PATH", "/tmp/last_poll.json")

# Default look-back window when no prior timestamp exists (24 hours ago)
_DEFAULT_LOOKBACK_SECONDS = 86400


def load_last_poll_timestamp() -> str:
    """Load the timestamp of the last successful poll cycle.

    Returns:
        ISO 8601 timestamp string. Defaults to 24 hours ago if no prior
        timestamp is persisted.
    """
    path = Path(LAST_POLL_PATH)
    if path.exists():
        try:
            data = json.loads(path.read_text())
            ts = data.get("last_poll")
            if ts:
                logger.debug("Loaded last poll timestamp: %s", ts)
                return ts
        except Exception as e:
            logger.warning("Failed to read last poll timestamp from %s: %s", path, e)

    # Default: look back _DEFAULT_LOOKBACK_SECONDS
    fallback = datetime.now(timezone.utc)
    fallback_ts = fallback.isoformat()
    logger.info(
        "No prior poll timestamp found — defaulting to %s", fallback_ts
    )
    return fallback_ts


def save_last_poll_timestamp(timestamp: str) -> None:
    """Persist the last successful poll timestamp to disk.

    Args:
        timestamp: ISO 8601 timestamp string.
    """
    path = Path(LAST_POLL_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"last_poll": timestamp}))
        logger.debug("Saved last poll timestamp: %s", timestamp)
    except Exception as e:
        logger.warning("Failed to save last poll timestamp to %s: %s", path, e)


async def run_poll_loop(run_agent_fn) -> None:
    """Run the polling loop indefinitely.

    On each tick, calls `run_agent_fn(since)` with the last poll timestamp.
    Exceptions within a cycle are caught and logged; the loop continues.

    Args:
        run_agent_fn: Async callable `(since: str) -> list[dict]` — the agent's
                      document detection function.
    """
    cycle = 0
    interval = POLL_INTERVAL_SECONDS
    logger.info("Polling loop started with interval=%ds", interval)

    while True:
        cycle += 1
        since = load_last_poll_timestamp()
        now_ts = datetime.now(timezone.utc).isoformat()

        logger.info(
            "POLL.started: cycle=%d, interval=%ds, since=%s",
            cycle,
            interval,
            since,
        )

        new_doc_count = 0
        try:
            docs = await run_agent_fn(since)
            new_doc_count = len(docs) if docs else 0
            # Update the poll timestamp only on success
            save_last_poll_timestamp(now_ts)
        except Exception as e:
            logger.error(
                "POLL.error: cycle=%d – exception in agent run: %s",
                cycle,
                e,
            )

        logger.info(
            "POLL.completed: cycle=%d, new_docs=%d",
            cycle,
            new_doc_count,
        )

        await asyncio.sleep(interval)
