import logging
import os

from a2a.server.agent_execution import AgentExecutor as A2AAgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import (
    InternalError,
    Part,
    TaskState,
    TextPart,
    UnsupportedOperationError,
)
from a2a.utils import new_agent_text_message, new_task
from a2a.utils.errors import ServerError

from agent import SampleAgent

if os.environ.get("JOULE_RUNTIME"):
    from mcp_tools import get_mcp_tools, set_user_token_for_tools, reset_user_token_for_tools  # noqa: E402

logger = logging.getLogger(__name__)


def _extract_bearer(headers: dict) -> str | None:
    """Extract bearer value from request headers (Joule path only)."""
    hval = headers.get("authorization") or headers.get("Authorization") or ""
    parts = hval.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


class AgentExecutor(A2AAgentExecutor):
    def __init__(self):
        self.agent = SampleAgent()

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Execute the agent and stream results back via A2A protocol.

        On Cloud Foundry (JOULE_RUNTIME not set): uses S4Client via BTP
        destination directly -- no MCP gateway.

        On Joule/Kyma (JOULE_RUNTIME=1): loads MCP tools from Agent Gateway
        before each execution (legacy path, kept for coexistence).
        """
        query = context.get_user_input()
        task = context.current_task
        if not task:
            task = new_task(context.message)
            await event_queue.enqueue_event(task)

        updater = TaskUpdater(event_queue, task.id, task.context_id)

        if os.environ.get("JOULE_RUNTIME"):
            # Joule path: MCP tools via Agent Gateway
            user_token = None
            if hasattr(context, "call_context") and hasattr(context.call_context, "state"):
                headers = context.call_context.state.get("headers", {})
                user_token = None  # Joule: set via _user_token_context

            if not user_token:
                logger.warning("No user token available -- running agent without tools")

            token_ctx = None
            try:
                async for item in self.agent.stream(query, task.context_id):
                    await self._handle_stream_item(item, updater, task)
            except Exception as e:
                logger.exception("Agent execution error (Joule path)")
                raise ServerError(error=InternalError()) from e
            finally:
                if token_ctx is not None:
                    reset_user_token_for_tools(token_ctx)  # type: ignore[name-defined]
        else:
            # CF path: S4Client via BTP destination, no MCP
            try:
                async for item in self.agent.stream(query, task.context_id):
                    await self._handle_stream_item(item, updater, task)
            except Exception as e:
                logger.exception("Agent execution error (CF path)")
                raise ServerError(error=InternalError()) from e

    @staticmethod
    async def _handle_stream_item(
        item: dict, updater: TaskUpdater, task: object
    ) -> None:
        is_task_complete = item["is_task_complete"]
        require_user_input = item["require_user_input"]
        content = item["content"]

        if require_user_input:
            await updater.update_status(
                TaskState.input_required,
                new_agent_text_message(content, task.context_id, task.id),
                final=True,
            )
        elif is_task_complete:
            await updater.add_artifact(
                [Part(root=TextPart(text=content))], name="agent_result"
            )
            await updater.complete()
        else:
            await updater.update_status(
                TaskState.working,
                new_agent_text_message(content, task.context_id, task.id),
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise ServerError(error=UnsupportedOperationError())
