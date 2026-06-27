# Document Manager Notification Agent

An AI agent that monitors S/4HANA Document Manager for new documents and sends email notification summaries to configured recipients

## Overview

Uses A2A Protocol, LangGraph, LiteLLM, and SAP Cloud SDK.

## Structure

- `app/main.py` - A2A server entry
- `app/agent_executor.py` - Request handling
- `app/agent.py` - Agent logic
