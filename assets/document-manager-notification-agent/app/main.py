import os

# JOULE_RUNTIME guard: Joule/Kyma telemetry only — no-op on Cloud Foundry
if os.environ.get("JOULE_RUNTIME"):
    from sap_cloud_sdk.aicore import set_aicore_config
    from sap_cloud_sdk.core.telemetry import auto_instrument
    set_aicore_config()
    auto_instrument()

import logging

import uvicorn
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentSkill

from agent_executor import AgentExecutor
from opentelemetry.instrumentation.starlette import StarletteInstrumentor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))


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
    StarletteInstrumentor().instrument_app(app)
    return app


# WSGI/ASGI application object for gunicorn (CF) and uvicorn
application = build_app()

if __name__ == "__main__":
    logger.info(f"Starting A2A server at http://{HOST}:{PORT}")
    uvicorn.run(application, host=HOST, port=PORT)
