import os

# JOULE_RUNTIME guard: Joule/Kyma telemetry only — no-op on Cloud Foundry
if os.environ.get("JOULE_RUNTIME"):
    from sap_cloud_sdk.aicore import set_aicore_config
    from sap_cloud_sdk.core.telemetry import auto_instrument
    set_aicore_config()
    auto_instrument()

import asyncio
import logging
from contextlib import asynccontextmanager

import uvicorn
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentSkill
from starlette.applications import Starlette

from agent_executor import AgentExecutor
from opentelemetry.instrumentation.starlette import StarletteInstrumentor
from poller import run_poll_loop

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))


_poller_agent = None


def _get_poller_agent():
    from agent import SampleAgent
    global _poller_agent
    if _poller_agent is None:
        _poller_agent = SampleAgent()
    return _poller_agent


async def _run_agent(since: str) -> list:
    """Adapter that calls the agent's core business logic for the poller."""
    return await _get_poller_agent()._run_agent(since)


@asynccontextmanager
async def lifespan(app: Starlette):
    task = asyncio.create_task(run_poll_loop(_run_agent))
    logger.info("MILESTONE: polling loop started")
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def build_app():
    """Build and return the A2A Starlette application."""
    skill = AgentSkill(
        id="document-manager-notification-agent",
        name="document-manager-notification-agent",
        description=(
            "An AI agent that monitors S/4HANA Document Manager for new documents "
            "and sends email notification summaries to configured recipients"
        ),
        tags=["document", "manager", "notification", "agent", "s4hana", "email"],
        examples=[
            "Check for new documents and send notifications",
            "What new documents were created today in S/4HANA Document Manager?",
        ],
    )
    agent_card = AgentCard(
        name="document-manager-notification-agent",
        description=(
            "An AI agent that monitors S/4HANA Document Manager for new documents "
            "and sends email notification summaries to configured recipients"
        ),
        url=os.environ.get("AGENT_PUBLIC_URL", f"http://{HOST}:{PORT}/"),
        version="1.0.0",
        default_input_modes=["text", "text/plain"],
        default_output_modes=["text", "text/plain"],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        skills=[skill],
    )
    server = A2AStarletteApplication(
        agent_card=agent_card,
        http_handler=DefaultRequestHandler(
            agent_executor=AgentExecutor(),
            task_store=InMemoryTaskStore(),
        ),
    )
    app = server.build()
    app.router.lifespan_context = lifespan
    StarletteInstrumentor().instrument_app(app)
    return app


# WSGI/ASGI application object for gunicorn (CF) and uvicorn
application = build_app()

if __name__ == "__main__":
    logger.info(f"Starting A2A server at http://{HOST}:{PORT}")
    uvicorn.run(application, host=HOST, port=PORT)
