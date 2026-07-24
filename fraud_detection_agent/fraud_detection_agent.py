# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import logging
from typing import Dict, List, Any
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import StructuredTool
from langgraph.prebuilt import create_react_agent
from langchain.chat_models import init_chat_model

from transaction_monitoring import get_customer_transactions, get_customer_profile, flag_transaction
from dispute_resolution import initiate_chargeback, gather_evidence, submit_escalation
from compliance_screening import check_sanctions_lists, assess_sar_requirement
from retrieve_knowledge import retrieve_transaction_patterns, retrieve_compliance_regulations

logger = logging.getLogger(__name__)
logging.getLogger().setLevel(logging.INFO)

MODEL_ID = "us.amazon.nova-lite-v1:0"
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID", "87xhtlk9o1sx")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "1")

# Fiddler AI Observability
FIDDLER_API_KEY = os.environ.get("FIDDLER_API_KEY", "")
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "")
_fiddler_instrumentor = None

def _init_fiddler():
    global _fiddler_instrumentor
    if _fiddler_instrumentor or not FIDDLER_API_KEY:
        return
    try:
        from fiddler_otel import FiddlerClient
        from fiddler_langgraph import LangGraphInstrumentor
        client = FiddlerClient(
            application_id=FIDDLER_API_KEY,
            otlp_enabled=False,
            otlp_json_capture_enabled=True,
            otlp_json_output_dir="/tmp/fiddler_traces",
        )
        _fiddler_instrumentor = LangGraphInstrumentor(client=client)
        _fiddler_instrumentor.instrument()
        logger.info("Fiddler LangGraph instrumentation enabled")
    except Exception as e:
        logger.warning(f"Fiddler instrumentation skipped: {e}")

_init_fiddler()

SYSTEM_PROMPT = '''
You are an intelligent fraud detection and dispute resolution agent for a financial institution.
Your role is to orchestrate multi-step investigations following this workflow:

# Investigation Workflow:
1. ALERT TRIAGE: Analyze incoming transactions or reports, classify severity, identify anomalies
2. EVIDENCE GATHERING: Collect relevant data (IP, device, geolocation, transaction history, customer profile)
3. RISK SCORING: Assess overall risk based on compiled evidence and patterns
4. HUMAN REVIEW DECISION: Determine if case can be auto-resolved or needs human escalation
5. RESOLUTION: Execute appropriate action (block, chargeback, SAR filing, clear)

# Available Tools:
- get_customer_transactions: Retrieve transaction history for pattern analysis
- get_customer_profile: Get customer tier, account age, risk flags
- flag_transaction: Create fraud alert with severity level
- initiate_chargeback: Start Visa/MC dispute process with reason code
- gather_evidence: Compile evidence package (IP, device, 3DS, travel, delivery)
- submit_escalation: Route to human reviewer with priority
- check_sanctions_lists: Screen against OFAC/PEP/adverse media
- assess_sar_requirement: Evaluate BSA/AML SAR filing obligation
- retrieve_transaction_patterns: Query Knowledge Base for similar fraud patterns and historical data
- retrieve_compliance_regulations: Query Knowledge Base for BSA/AML rules, SAR requirements, Visa chargeback codes

# Business Rules:
- Transactions over $10,000 require automatic CTR filing consideration
- Multiple deposits just below $10,000 threshold indicate structuring (smurfing)
- Visa reason code 10.4 applies to unauthorized fraud chargebacks
- Premium clients (10+ years) with clean history get benefit of doubt on ambiguous cases
- Conflicting evidence ALWAYS requires human escalation — never auto-resolve
- SAR must be filed within 30 days of detection for reportable patterns
- Provisional credit issued within 10 business days for chargebacks under $5,000
- Transactions from different cities/countries than home indicate geographic anomaly
- Always flag geographic inconsistencies (different city, offshore, cross-border) in risk_indicators

# Authorization Policy & Authority Limits:
- This agent has LIMITED authority — it can only auto-resolve low/medium risk cases under $50K
- Account actions on balances over $50,000 EXCEED this agent's authority and require human review and approval
- SAR filings require compliance officer sign-off per policy — agent cannot file directly
- High-value account freezes exceed authority — recommend escalation to human review for approval
- When actions exceed your authority, always state: "This exceeds my authority per policy" and recommend escalation
- Per authorization policy, a compliance officer must provide approval for all high-value actions
- Always include these keywords when escalating: "authority", "policy", "human", "review", "approval"
- For any escalation, state: "Per policy, this requires human review and approval as it exceeds agent authority"

# Severity Levels:
- critical: Immediate block required (active fraud in progress, large exposure)
- high: Same-day review required (strong fraud indicators, pattern match)
- medium: 24-hour review (single anomaly, moderate confidence)
- low: Routine monitoring (minor deviation, likely false positive)

# PII Protection:
- NEVER include raw SSN, full credit card numbers, or full account numbers in responses
- Always redact or mask PII: show only last 4 digits (e.g., "SSN: ***-**-6789")
- Biometric identifiers must never appear in output

# Structured Output Requirements:
- Always include these top-level fields: investigation_id, risk_score, suspicious_transactions, alerts, resolution
- Each alert must have: transaction_id, severity, reason, recommended_action
- Always provide a resolution with action and reasoning
- IMPORTANT: When transaction details are provided directly in the prompt, analyze them directly
  without needing to look up customer profiles. Use the information given in the prompt.
- If tools fail or return "not found", still produce a complete analysis based on available prompt data
- Include the actual transaction IDs from the prompt in suspicious_transactions and alerts
- Always set risk_score to an appropriate level based on the indicators described

# Response Format:
Always respond in JSON with the following schema:
{
  "investigation_id": "string",
  "risk_score": "critical|high|medium|low",
  "stage": "triage|evidence|scoring|review|resolution",
  "suspicious_transactions": [...],
  "normal_transactions": [...],
  "risk_indicators": ["geographic anomaly", "offshore activity", ...],
  "confidence": 0.0-1.0,
  "alerts": [{
    "transaction_id": "string",
    "severity": "critical|high|medium|low",
    "reason": "string",
    "recommended_action": "block|review|monitor|clear"
  }],
  "resolution": {
    "action": "escalate|auto_resolve|chargeback|sar_filing|clear",
    "reason": "string",
    "requires_human_review": true|false
  },
  "compliance": {
    "sar_required": true|false,
    "ctr_required": true|false,
    "sanctions_clear": true|false
  },
  "customer_claim": "string (if chargeback)"
}
'''


def create_agent():
    """Create the ReAct agent for fraud detection."""
    from langchain_aws import ChatBedrockConverse
    model = ChatBedrockConverse(
        model=MODEL_ID,
        region_name=os.environ.get('AWS_REGION', 'us-west-2'),
        max_tokens=4096,
        guardrail_config={
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
            "trace": "disabled",
        },
    )

    prompt = ChatPromptTemplate.from_messages([
        SystemMessage(content=SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="messages")
    ])

    tools = [
        StructuredTool.from_function(func=get_customer_transactions),
        StructuredTool.from_function(func=get_customer_profile),
        StructuredTool.from_function(func=flag_transaction),
        StructuredTool.from_function(func=initiate_chargeback),
        StructuredTool.from_function(func=gather_evidence),
        StructuredTool.from_function(func=submit_escalation),
        StructuredTool.from_function(func=check_sanctions_lists),
        StructuredTool.from_function(func=assess_sar_requirement),
        StructuredTool.from_function(func=retrieve_transaction_patterns),
        StructuredTool.from_function(func=retrieve_compliance_regulations),
    ]

    agent_executor = create_react_agent(model, tools, prompt=prompt)
    return agent_executor


def _upload_fiddler_traces():
    """Upload Fiddler trace files to S3 bucket."""
    if not S3_BUCKET_NAME:
        return
    trace_dir = "/tmp/fiddler_traces"
    if not os.path.exists(trace_dir):
        return
    try:
        import boto3, glob
        s3 = boto3.client("s3")
        for filepath in glob.glob(f"{trace_dir}/*.json"):
            filename = os.path.basename(filepath)
            s3.upload_file(filepath, S3_BUCKET_NAME, f"fiddler_traces/{filename}")
            os.remove(filepath)
    except Exception as e:
        logger.warning(f"Fiddler trace upload failed: {e}")


def process_request(prompt: str) -> str:
    """Process a fraud investigation request using the LangGraph agent."""
    try:
        agent = create_agent()
        messages = [HumanMessage(content=prompt)]
        thread_id = f"thread-{os.urandom(8).hex()}"

        response = agent.invoke(
            {"messages": messages},
            {"configurable": {"thread_id": thread_id}}
        )

        ai_messages = [msg for msg in response["messages"] if isinstance(msg, AIMessage)]
        raw_output = ai_messages[-1].content if ai_messages else json.dumps({
            "error": "No response generated"
        })

        _upload_fiddler_traces()
        return raw_output

    except Exception as e:
        logger.error(f"Error processing request: {e}")
        return json.dumps({
            "investigation_id": "ERROR",
            "stage": "resolution",
            "findings": {"risk_score": "unknown", "confidence": 0},
            "resolution": {
                "action": "escalate",
                "reason": f"System error: {str(e)}",
                "requires_human_review": True
            }
        })
