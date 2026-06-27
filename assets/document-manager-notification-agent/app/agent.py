from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import AsyncGenerator, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import SummarizationMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry import trace

try:
    from sap_cloud_sdk.agent_decorators import agent_config, agent_model, prompt_section
except ImportError:
    def _identity_decorator(*_dargs, **_dkwargs):
        def _wrap(fn):
            return fn
        return _wrap

    agent_model = _identity_decorator
    agent_config = _identity_decorator
    prompt_section = _identity_decorator

from aicore import init_llm_from_destination
import dedup_store
import email_dispatcher
from s4hana_client import S4Client
from tools.fetch_new_documents import fetch_new_documents

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

THREAD_TTL_SECONDS = 3600  # evict threads inactive for 1 hour


@agent_model(
    key="config.model",
    label="LLM Model",
    description="The language model powering this agent",
)
def get_model_name() -> str:
    return os.environ.get("AGENT_LLM_MODEL", "gpt-4o")


@agent_config(
    key="config.temperature",
    label="LLM Temperature",
    description="Controls randomness of responses (0.0 = deterministic, 1.0 = creative)",
)
def get_temperature() -> float:
    return 0.0


@prompt_section(
    key="prompts.system",
    label="System Prompt",
    description="The full system prompt defining the agent's role and behavior",
    validation={"format": "markdown", "max_length": 5000},
)
def get_system_prompt() -> str:
    return (
        "You are a Document Manager Notification Agent for SAP S/4HANA. "
        "Your job is to poll for new Document Info Records created since the last poll "
        "timestamp and send email notifications to the configured recipient.\n\n"
        "Rules:\n"
        "- NEVER hallucinate or fabricate document data. Only report what the tools return.\n"
        "- Always set the 'top' (page size) parameter to a maximum of 100 on every tool call "
        "that accepts it, to prevent context overflow. Inform the user when this limit is "
        "applied.\n"
        "- Log all milestone events using this exact pattern: "
        "[MILESTONE_ID].[achieved|missed]: [description]\n"
        "  Milestones: M1 (document detected), M2 (metadata extracted), "
        "M3 (email composed), M4 (email sent), M5 (dedup record saved)\n"
        "- If a tool call fails, log the failure and continue; do not crash.\n"
        "- Never make direct HTTP calls to SAP APIs. Always use the provided tools.\n"
    )


@dataclass
class AgentResponse:
    status: Literal["input_required", "completed", "error"]
    message: str


class SampleAgent:
    SUPPORTED_CONTENT_TYPES = ["text", "text/plain"]

    def __init__(self, s4_client: S4Client | None = None):
        self._s4_client: S4Client = s4_client or S4Client()
        self._llm: BaseChatModel | None = None
        self._summarization_middleware: SummarizationMiddleware | None = None
        self._checkpointer = InMemorySaver()
        self._last_active: dict[str, float] = {}
        # Load dedup store on startup
        dedup_store.load()

    @property
    def s4_client(self) -> S4Client:
        return self._s4_client

    async def _get_llm(self) -> BaseChatModel:
        """Build LLM and middleware lazily on first use."""
        if self._llm is None:
            self._llm = await init_llm_from_destination(
                get_model_name(), temperature=get_temperature()
            )
            self._summarization_middleware = SummarizationMiddleware(
                model=self._llm,
                trigger=("tokens", 100_000),
            )
        return self._llm

    def _touch(self, thread_id: str) -> None:
        """Refresh TTL and evict inactive threads."""
        now = time.monotonic()
        expired = [
            tid
            for tid, ts in list(self._last_active.items())
            if now - ts > THREAD_TTL_SECONDS
        ]
        for tid in expired:
            self._checkpointer.delete_thread(tid)
            del self._last_active[tid]
            logger.info("Evicted inactive thread: %s", tid)
        self._last_active[thread_id] = now

    async def _run_agent(self, since: str) -> list[dict]:
        """Core business logic: fetch new documents, extract metadata, dispatch emails.

        Plain async helper (NOT a generator) so it can be safely instrumented
        with OpenTelemetry context-manager spans.

        Args:
            since: ISO 8601 timestamp — only documents created after this are processed.

        Returns:
            List of successfully processed (and notified) document records.
        """
        with tracer.start_as_current_span("document_manager_agent._run_agent") as span:
            span.set_attribute("since_timestamp", since)

            # --- M1: Fetch new documents ---
            with tracer.start_as_current_span("fetch_new_documents"):
                documents = await fetch_new_documents(
                    since_timestamp=since,
                    s4=self._s4_client,
                )

            if not documents:
                logger.info("M1.missed: no new documents found since %s", since)
                span.set_attribute("documents_found", 0)
                return []

            logger.info(
                "M1.achieved: new document detected — %d document(s) found since %s",
                len(documents),
                since,
            )
            span.set_attribute("documents_found", len(documents))

            notified_docs = []

            for doc in documents:
                doc_key = doc.get("_key", doc.get("DocumentInfoRecord", "UNKNOWN"))
                doc_number = doc.get("DocumentInfoRecord", "UNKNOWN")

                # Skip already-notified documents (deduplication)
                if dedup_store.is_notified(doc_key):
                    logger.debug("Skipping already-notified document: %s", doc_key)
                    continue

                with tracer.start_as_current_span("process_document") as doc_span:
                    doc_span.set_attribute("document_id", doc_key)

                    # --- M2: Extract metadata ---
                    required_fields = [
                        "DocumentInfoRecord",
                        "DocumentType",
                        "DocumentDescription",
                        "CreatedByUser",
                        "CreationDate",
                    ]
                    missing = [f for f in required_fields if not doc.get(f)]
                    if missing:
                        logger.warning(
                            "M2.missed: one or more required metadata fields missing "
                            "for DocumentNumber=%s — missing: %s",
                            doc_number,
                            missing,
                        )
                        continue

                    logger.info(
                        "M2.achieved: metadata extracted for DocumentNumber=%s "
                        "(type=%s, creator=%s, date=%s)",
                        doc.get("DocumentInfoRecord"),
                        doc.get("DocumentType"),
                        doc.get("CreatedByUser"),
                        doc.get("CreationDate"),
                    )

                    # --- M3: Compose email ---
                    try:
                        subject = (
                            f"New Document Created: "
                            f"{doc.get('DocumentDescription', 'Untitled')} "
                            f"({doc.get('DocumentType', 'UNKNOWN')})"
                        )
                        logger.info(
                            "M3.achieved: email composed for DocumentNumber=%s "
                            "(subject: %s)",
                            doc_number,
                            subject,
                        )
                    except Exception as e:
                        logger.error(
                            "M3.missed: email composition failed for DocumentNumber=%s "
                            "— Reason=%s",
                            doc_number,
                            e,
                        )
                        continue

                    # --- M4: Send email ---
                    with tracer.start_as_current_span("send_email"):
                        try:
                            email_dispatcher.send_document_notification(doc)
                            # M4 logging done inside email_dispatcher
                        except Exception:
                            # M4.missed already logged inside email_dispatcher
                            logger.debug(
                                "Email send failed for %s — will retry next cycle",
                                doc_number,
                            )
                            continue

                    # --- M5: Mark as notified ---
                    dedup_store.mark_notified(doc_key)
                    # M5 logging done inside dedup_store
                    notified_docs.append(doc)

            span.set_attribute("notified_count", len(notified_docs))
            return notified_docs

    async def stream(
        self,
        query: str,
        context_id: str,
    ) -> AsyncGenerator[dict, None]:
        """Stream agent responses for A2A protocol.

        Args:
            query: User query to process.
            context_id: Conversation context identifier.

        Yields:
            Status updates and final response dicts.
        """
        self._touch(context_id)
        yield {
            "is_task_complete": False,
            "require_user_input": False,
            "content": "Processing...",
        }

        try:
            llm = await self._get_llm()
            middleware = self._summarization_middleware

            graph = create_agent(
                llm,
                tools=[],
                system_prompt=get_system_prompt(),
                checkpointer=self._checkpointer,
                middleware=[middleware],
            )
            config = {"configurable": {"thread_id": context_id}}
            result = await graph.ainvoke(
                {"messages": [HumanMessage(content=query)]}, config
            )
            self._touch(context_id)
            response = result["messages"][-1].content

            yield {
                "is_task_complete": True,
                "require_user_input": False,
                "content": response,
            }

        except Exception as e:
            logger.exception("Agent stream() failed")
            yield {
                "is_task_complete": True,
                "require_user_input": False,
                "content": (
                    f"I encountered an error while processing your request: {str(e)}. "
                    "Please try again."
                ),
            }

    async def invoke(
        self,
        query: str,
        context_id: str,
    ) -> AgentResponse:
        """Invoke agent and return final response."""
        last: dict = {}
        async for chunk in self.stream(query, context_id):
            last = chunk
        if last.get("is_task_complete"):
            return AgentResponse(status="completed", message=last["content"])
        if last.get("require_user_input"):
            return AgentResponse(status="input_required", message=last["content"])
        return AgentResponse(
            status="error", message=last.get("content", "Unknown error")
        )
