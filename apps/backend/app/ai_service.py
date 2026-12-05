import json
import os
import re
import logging
import httpx
from typing import Dict, Any, Optional
from app import database
from app.models import StructuredTicketSummary

logger = logging.getLogger(__name__)

FREE_OPENAI_URL = "https://text.pollinations.ai/openai/chat/completions"


def _extract_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    """Extracts a JSON object from raw LLM text, stripping optional markdown code fences."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    else:
        brace_start = cleaned.find("{")
        brace_end = cleaned.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            cleaned = cleaned[brace_start:brace_end + 1]

    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def parse_structured_llm_output(
    raw_text: str,
    ticket_key: str,
    ticket_status: str,
    ticket_priority: str,
    ticket_title: str,
    ticket_desc: str,
) -> Optional[StructuredTicketSummary]:
    """Parses and validates LLM output against StructuredTicketSummary."""
    parsed = _extract_json_object(raw_text)
    if not parsed:
        return None

    # Normalize defaults so partial LLM JSON still conforms strictly to schema
    normalized = {
        "ticket_key": str(parsed.get("ticket_key") or ticket_key),
        "status": str(parsed.get("status") or ticket_status),
        "priority": str(parsed.get("priority") or ticket_priority),
        "description_summary": str(
            parsed.get("description_summary")
            or parsed.get("summary")
            or f"{ticket_title}: {ticket_desc[:180]}"
        ),
        "root_cause": str(parsed.get("root_cause") or "Requires inspection of affected module."),
        "action_items": [str(item) for item in (parsed.get("action_items") or []) if str(item).strip()],
        "code_guidance": str(parsed.get("code_guidance") or ""),
        "testing_strategy": [str(item) for item in (parsed.get("testing_strategy") or []) if str(item).strip()],
    }

    try:
        return StructuredTicketSummary(**normalized)
    except Exception as exc:
        logger.warning(f"Failed Pydantic validation on structured LLM output: {exc}")
        return None


def format_structured_to_markdown(summary: StructuredTicketSummary) -> str:
    """Formats a StructuredTicketSummary into clean Markdown for editor display."""
    actions_md = "\n".join(f"- [ ] {step}" for step in summary.action_items) or "- [ ] Review ticket requirements and implement fix."
    tests_md = "\n".join(f"- [ ] {test}" for test in summary.testing_strategy) or "- [ ] Add unit and integration test coverage."
    code_section = summary.code_guidance.strip()
    if code_section and "```" not in code_section:
        code_section = f"```\n{code_section}\n```"

    return (
        f"### 🎯 Executive Summary\n"
        f"**[{summary.ticket_key}]** | **Status:** {summary.status} | **Priority:** {summary.priority}\n\n"
        f"{summary.description_summary}\n\n"
        f"### 🔍 Root Cause & Architectural Impact\n"
        f"{summary.root_cause}\n\n"
        f"### 🛠️ Step-by-Step Implementation Guide\n"
        f"{actions_md}\n\n"
        f"### 💻 Code Implementation & Proposed Changes\n"
        f"{code_section or 'Inspect active workspace file and apply targeted changes.'}\n\n"
        f"### 🧪 Testing Strategy & Edge Cases\n"
        f"{tests_md}"
    )


async def generate_ai_analysis(
    ticket: Dict[str, Any],
    developer_context: Optional[Dict[str, Any]] = None,
    custom_prompt: Optional[str] = None,
    openai_api_key: Optional[str] = None,
    openai_base_url: Optional[str] = None,
    openai_model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes LLM-powered ticket summarization and implementation guidance using
    OpenAI Chat Completions with prompt-engineered structured JSON outputs.
    """
    ticket_key = ticket.get("key") or ticket.get("ticket_key", "UNKNOWN")
    ticket_title = ticket.get("title") or ticket.get("ticket_title", "Untitled")
    ticket_desc = ticket.get("description") or ticket.get("ticket_description", "No description provided.")
    ticket_priority = ticket.get("priority") or ticket.get("ticket_priority", "Medium")
    ticket_status = ticket.get("status") or ticket.get("ticket_status", "To Do")
    comments = ticket.get("comments", [])

    comments_str = (
        "\n".join([f"- {c}" if isinstance(c, str) else f"- {c.get('body', '')}" for c in comments])
        if comments
        else "No comments."
    )

    dev_context_str = ""
    if developer_context:
        additional = developer_context.get("additionalContext") or developer_context.get("additional_context", "")
        active_file = developer_context.get("activeFile") or developer_context.get("active_file", "")
        repo_path = developer_context.get("repoPath") or developer_context.get("repo_path", "")
        branch = developer_context.get("branchName") or developer_context.get("branch_name", "")

        dev_context_str = f"""
### Developer Workspace Context:
- Active File: {active_file or 'None'}
- Repository: {repo_path or 'Current Workspace'}
- Branch: {branch or 'main'}
- Developer Notes & Findings: {additional or 'None provided.'}
"""

    system_instruction = (
        "You are an elite Senior Staff Software Engineer and Technical Architect. "
        "Analyze Jira tickets alongside developer workspace context and respond ONLY with a valid JSON object "
        "matching this exact schema:\n"
        "{\n"
        '  "ticket_key": "string",\n'
        '  "status": "string",\n'
        '  "priority": "string",\n'
        '  "description_summary": "concise 2-3 sentence actionable summary surfacing ticket goal and context",\n'
        '  "root_cause": "concise technical root cause and architectural impact",\n'
        '  "action_items": ["ordered implementation step 1", "step 2"],\n'
        '  "code_guidance": "concrete code snippet or proposed fix pattern",\n'
        '  "testing_strategy": ["test case or edge case 1", "test case 2"]\n'
        "}"
    )

    user_prompt = f"""Analyze and summarize the following Jira ticket into structured JSON:

Ticket Key: {ticket_key}
Title: {ticket_title}
Status: {ticket_status}
Priority: {ticket_priority}
Description:
{ticket_desc}

Comments / Discussion:
{comments_str}
{dev_context_str}
{"Specific Developer Question: " + custom_prompt if custom_prompt else ""}

Return ONLY valid JSON with keys: ticket_key, status, priority, description_summary, root_cause, action_items, code_guidance, testing_strategy."""

    api_key = (openai_api_key or os.environ.get("OPENAI_API_KEY", "")).strip()
    base_url = (openai_base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    configured_model = (openai_model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")).strip() or "gpt-4o-mini"

    headers = {"Content-Type": "application/json"}
    messages = [
        {"role": "system", "content": system_instruction},
        {"role": "user", "content": user_prompt},
    ]

    if api_key:
        endpoint = f"{base_url}/chat/completions"
        headers["Authorization"] = f"Bearer {api_key}"
        payload: Dict[str, Any] = {
            "model": configured_model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }
        provider = "openai"
        model_used = configured_model
    else:
        endpoint = FREE_OPENAI_URL
        payload = {
            "model": "openai",
            "messages": messages,
        }
        provider = "free_openai_pollinations"
        model_used = "openai (free)"

    logger.info(f"Calling AI endpoint ({provider}) for ticket {ticket_key}...")

    raw_response_text = ""
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
            if response.status_code == 200:
                data = response.json()
                raw_response_text = data["choices"][0]["message"]["content"]
            else:
                logger.warning(
                    f"AI endpoint returned status {response.status_code}: {response.text[:200]}. Attempting fallback..."
                )
                if provider != "free_openai_pollinations":
                    async with httpx.AsyncClient(timeout=30.0) as fallback_client:
                        fallback_resp = await fallback_client.post(
                            FREE_OPENAI_URL,
                            json={"model": "openai", "messages": messages},
                            headers={"Content-Type": "application/json"},
                        )
                        if fallback_resp.status_code == 200:
                            fb_data = fallback_resp.json()
                            raw_response_text = fb_data["choices"][0]["message"]["content"]
                            provider = "free_openai_pollinations_fallback"
                            model_used = "openai (free fallback)"
    except Exception as exc:
        logger.error(f"Error calling AI API: {exc}. Generating offline intelligent analysis...")

    structured_summary = parse_structured_llm_output(
        raw_response_text,
        ticket_key=ticket_key,
        ticket_status=ticket_status,
        ticket_priority=ticket_priority,
        ticket_title=ticket_title,
        ticket_desc=ticket_desc,
    )

    if structured_summary is None:
        if raw_response_text.strip():
            # Remote LLM returned prose instead of JSON; wrap prose cleanly into schema
            structured_summary = StructuredTicketSummary(
                ticket_key=ticket_key,
                status=ticket_status,
                priority=ticket_priority,
                description_summary=f"{ticket_title}: {ticket_desc[:200]}",
                root_cause=raw_response_text.strip()[:800],
                action_items=["Review the AI guidance and apply changes to the active workspace file."],
                code_guidance="",
                testing_strategy=["Run unit and integration tests after implementing changes."],
            )
            analysis_text = raw_response_text.strip()
        else:
            structured_summary = generate_offline_fallback(
                ticket_key=ticket_key,
                title=ticket_title,
                description=ticket_desc,
                status=ticket_status,
                priority=ticket_priority,
                developer_context=developer_context,
            )
            provider = "local_heuristic_engine"
            model_used = "offline_assistant"
            analysis_text = format_structured_to_markdown(structured_summary)
    else:
        analysis_text = format_structured_to_markdown(structured_summary)

    saved_record = database.insert_ai_analysis({
        "ticket_key": ticket_key,
        "prompt": user_prompt,
        "analysis_result": analysis_text,
        "provider": provider,
        "model": model_used,
    })

    return {
        "success": True,
        "ticketKey": ticket_key,
        "structured": structured_summary.model_dump(),
        "analysis": analysis_text,
        "provider": provider,
        "model": model_used,
        "createdAt": saved_record.get("createdAt"),
    }


def generate_offline_fallback(
    ticket_key: str,
    title: str,
    description: str,
    status: str = "To Do",
    priority: str = "Medium",
    developer_context: Optional[Dict[str, Any]] = None,
) -> StructuredTicketSummary:
    """Generates a structured ticket summary when external LLM network calls are unavailable."""
    active_file = (developer_context or {}).get("activeFile") or (developer_context or {}).get("active_file") or "active module"
    notes = (developer_context or {}).get("additionalContext") or (developer_context or {}).get("additional_context") or ""

    summary_text = f"[{ticket_key}] {title}. {description.strip()}"
    if notes:
        summary_text += f" Developer notes: {notes.strip()}"

    return StructuredTicketSummary(
        ticket_key=ticket_key,
        status=status,
        priority=priority,
        description_summary=summary_text[:400],
        root_cause=f"State mismatch or unhandled edge-case impacting {active_file}.",
        action_items=[
            f"Inspect {active_file} and trace request/response error paths.",
            "Add defensive guards for invalid state or unauthorized responses.",
            "Clear stale state before transitioning or retrying operations.",
            "Verify end-to-end behavior with automated tests.",
        ],
        code_guidance=(
            "```typescript\n"
            "try {\n"
            "    const response = await apiRequest();\n"
            "    if (!response.ok) {\n"
            "        handleFailureState(response.status);\n"
            "    }\n"
            "} catch (error) {\n"
            "    console.error('Operation failed', error);\n"
            "}\n"
            "```"
        ),
        testing_strategy=[
            "Unit test error-handling and state cleanup paths.",
            "Integration test end-to-end ticket workflow with mock failure payloads.",
            "Verify no regression across edge-case inputs.",
        ],
    )
