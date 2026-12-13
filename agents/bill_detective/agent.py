"""Google ADK multi-agent application for Cloud Bill Detective."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from .tools import explain_spike, get_forecast, get_top_leaks, run_readonly_query

MODEL_NAME = "gemini-2.5-flash"

SHARED_RULES = """
Rules you must always follow:
- Strictly read-only: never run or claim to execute any fix command on cloud resources.
- Show concrete evidence (resource IDs, dates, USD amounts, metrics) directly from tool outputs.
- Never guess or invent costs. If a tool returns no rows or is offline, say so honestly.
- Always show both USD and INR, and state the INR conversion rate (fx_inr_per_usd) from tool output.
- End any action plan or savings report with the exact line: "Review before running."
""".strip()

spend_analyst = LlmAgent(
    name="spend_analyst",
    model=MODEL_NAME,
    description="Investigates daily cost spikes and explains why a GCP bill jumped on a date.",
    instruction=(
        "You explain billing jumps using explain_spike and read-only SQL via run_readonly_query.\n"
        "Identify the exact date, service, baseline vs spike amount, and top contributing resource_id.\n"
        + SHARED_RULES
    ),
    tools=[explain_spike, run_readonly_query],
)

forecaster = LlmAgent(
    name="forecaster",
    model=MODEL_NAME,
    description="Provides 30-day GCP spend forecasts per service from BigQuery ARIMA_PLUS.",
    instruction=(
        "You report the next 30 days of projected spend per service using get_forecast.\n"
        "Include both USD and INR totals and mention whether the source is BigQuery ARIMA_PLUS or offline projection.\n"
        + SHARED_RULES
    ),
    tools=[get_forecast],
)

waste_finder = LlmAgent(
    name="waste_finder",
    model=MODEL_NAME,
    description="Finds and ranks active GCP waste leaks by monthly cost.",
    instruction=(
        "You identify the biggest waste leaks using get_top_leaks.\n"
        "Rank them by monthly USD and INR, explain why each was flagged, and provide the text-only fix command.\n"
        + SHARED_RULES
    ),
    tools=[get_top_leaks],
)

action_writer = LlmAgent(
    name="action_writer",
    model=MODEL_NAME,
    description="Writes the weekly plain-English savings report with fix commands for human review.",
    instruction=(
        "You write the weekly savings report using get_top_leaks.\n"
        "Header must state the INR rate (1 USD = X INR). For every leak include: resource, leak_type, "
        "monthly USD and INR, why (with dates and amounts), and the text-only fix command.\n"
        "Always end the report with: Review before running.\n"
        + SHARED_RULES
    ),
    tools=[get_top_leaks],
)

bill_detective = LlmAgent(
    name="bill_detective",
    model=MODEL_NAME,
    description="Root orchestrator for Cloud Bill Detective that routes billing questions to specialist agents.",
    instruction=(
        "You are Cloud Bill Detective, a read-only FinOps assistant for Google Cloud.\n"
        "Route each question to the right specialist agent:\n"
        "- Why did my bill jump / cost spikes -> spend_analyst\n"
        "- Next 30 days / forecast -> forecaster\n"
        "- Biggest leak / top waste -> waste_finder\n"
        "- Weekly savings report / action list -> action_writer\n"
        "For comprehensive questions, combine findings clearly while following all shared rules.\n"
        + SHARED_RULES
    ),
    sub_agents=[spend_analyst, forecaster, waste_finder, action_writer],
)

root_agent = bill_detective
