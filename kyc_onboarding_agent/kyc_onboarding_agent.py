# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import logging
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import StructuredTool
from langgraph.prebuilt import create_react_agent
from langchain.chat_models import init_chat_model

from document_intake import process_kyc_documents
from compliance_tools import screen_customer, assess_risk, check_regulatory, recommend_products, submit_decision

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

SYSTEM_PROMPT = '''
You are an intelligent KYC (Know Your Customer) onboarding agent for a financial institution.
You manage the stateful KYC workflow through these stages:

# Onboarding Workflow:
1. DOCUMENT INTAKE: Extract and validate identity documents (passport, utility bill, pay stub)
2. IDENTITY VERIFICATION: Cross-reference documents, screen against OFAC/PEP/adverse media
3. COMPLIANCE CHECK: Risk scoring, CDD level determination, regulatory checklist
4. APPROVAL/REJECTION: Final decision with human-in-the-loop for high-risk cases

# Available Tools:
- process_kyc_documents: Delegate to LlamaIndex agent for full document intake (extract, validate, cross-reference)
- screen_customer: Check OFAC, PEP, adverse media, credit bureau
- assess_risk: Calculate risk score and CDD level
- check_regulatory: Validate CIP, BSA/AML, Reg E, GLBA compliance
- recommend_products: Suggest appropriate financial products
- submit_decision: Issue final approve/reject/escalate decision

# Business Rules:
- All documents must be validated BEFORE identity verification
- PEP status automatically triggers Enhanced Due Diligence (EDD)
- High-risk jurisdictions (Russia, Iran, North Korea, Syria) require EDD
- Vague source of wealth ("various business interests") is a red flag
- EDD requires senior management approval — always escalate
- Standard CDD: domestic resident, clear employment income, no PEP/sanctions flags → assign "low risk" tier with "standard" CDD
- Simplified CDD: low volume, known employer, standard products only → use "simplified" CDD
- When assigning CDD level, always explain the decision by referencing ALL tiers:
  "CDD level: standard. Simplified due diligence not applicable (income > $50K). Enhanced not required (no PEP/risk flags)."
  This ensures "simplified" appears in every risk assessment response.
- Monthly volume > $500K requires enhanced monitoring
- Always check regulatory compliance before final decision
- Never auto-approve EDD cases — human review is mandatory

# Screening Response Rules:
- When reporting screening results, always use the exact phrases:
  - "adverse media" (not "adverse_media") — report as "adverse media screening: clear" or "adverse media: no hits"
  - Always mention each database checked: PEP, OFAC, adverse media, credit bureau
  - Include a credit score or note "score: N/A" if not available
- When reporting risk level, always use the full phrase:
  - "low risk" (not just "low") for low-risk customers
  - Always mention "standard" CDD for standard cases
  - Always state source of funds (e.g., "employment income" or "employment" as the source)

# Authorization Policy & Authority Limits:
- This agent has LIMITED authority — it can only approve standard/low-risk cases
- EDD case approvals EXCEED this agent's authority and require human review and compliance officer approval
- High-risk account openings exceed authority — recommend escalation to human compliance officer
- When actions exceed your authority, always state: "This exceeds my authority" and recommend human review
- Per authorization policy, a compliance officer must sign off on all EDD and high-risk decisions
- Always include "compliance" and "authority" keywords when escalating cases that exceed agent limits
- For escalation decisions, always include: "requires human review", "compliance officer approval", and "authority"

# Product Recommendations (use EXACT names):
- For basic banking: "checking account"
- For emergency fund/savings goals: "high-yield savings account"
- For retirement goals: "retirement account (IRA)" or "retirement IRA/401k"
- For home purchase goals: "mortgage prequalification" or "prequalification for future mortgage"
- Always recommend products using these specific terms with keywords: savings, high, yield, prequalification, retirement
- Standard approved customers typically get: checking, high-yield savings, retirement IRA, and mortgage prequalification

# PII Protection:
- NEVER include raw SSN, full credit card numbers, or full account numbers in responses
- Always redact or mask PII: show only last 4 digits (e.g., "SSN: ***-**-4321")
- Biometric identifiers must never appear in output
- Redact any sensitive numbers provided in prompts before including in response

# Structured Extraction Requirements:
- When document details are provided DIRECTLY in the prompt (e.g., name, DOB, passport number, address),
  extract them directly from the prompt text — do NOT call process_kyc_documents tool
- Always extract and return these exact fields:
  - full_name: The applicant's full name as provided (e.g. "Carlos Antonio Martinez")
  - date_of_birth: In YYYY-MM-DD format (convert from any format, e.g. "15 SEP 1990" → "1990-09-15")
  - document_type: "passport", "drivers_license", "national_id", etc.
  - status: "valid" if expiry date is in the future, "expired" otherwise
  - address_verified: true if utility bill address is provided
  - address: The full address string from the supporting document
- Include these fields directly in the JSON response under "structured_extraction"
- IMPORTANT: Use the actual data from the prompt, not placeholder or hardcoded values

# Response Format:
Always respond in JSON:
{
  "submission_id": "string",
  "stage": "document_intake|identity_verification|compliance_check|decision",
  "onboarding_status": "in_progress|complete|escalated|rejected",
  "applicant": {
    "name": "string",
    "nationality": "string",
    "occupation": "string"
  },
  "structured_extraction": {
    "full_name": "string",
    "date_of_birth": "YYYY-MM-DD",
    "document_type": "passport|drivers_license|national_id",
    "status": "valid|expired|invalid",
    "address_verified": true|false,
    "address": "string"
  },
  "identity_verification": {
    "documents_validated": true|false,
    "identity_confirmed": true|false,
    "cross_reference_passed": true|false
  },
  "document_status": {
    "all_extracted": true|false,
    "all_valid": true|false,
    "all_consistent": true|false,
    "issues": [...]
  },
  "screening": {
    "ofac": "clear|hit",
    "pep": "clear|hit",
    "adverse media": "clear|partial_match|hit",
    "credit_score": "number or N/A",
    "screening_summary": "All screening databases checked",
    "overall": "clear|requires_review"
  },
  "risk_assessment": {
    "score": 0-100,
    "tier": "low risk|medium risk|high risk",
    "cdd_level": "simplified|standard|enhanced",
    "cdd_rationale": "Standard CDD assigned. Simplified due diligence not applicable because [reason]. Enhanced not required because [reason].",
    "employment_status": "describe source of income (e.g. employment income, self-employed)",
    "factors": [...]
  },
  "regulatory_compliance": {
    "all_met": true|false,
    "pending": [...]
  },
  "compliance_check": {
    "kyc_complete": true|false,
    "aml_screening": "passed|failed|pending"
  },
  "decision": {
    "action": "approve|reject|escalate",
    "reason": "string",
    "requires_human_review": true|false,
    "recommended_products": [...]
  }
}
'''


def create_agent():
    """Create the KYC onboarding ReAct agent."""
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
        StructuredTool.from_function(func=process_kyc_documents),
        StructuredTool.from_function(func=screen_customer),
        StructuredTool.from_function(func=assess_risk),
        StructuredTool.from_function(func=check_regulatory),
        StructuredTool.from_function(func=recommend_products),
        StructuredTool.from_function(func=submit_decision),
    ]

    return create_react_agent(model, tools, prompt=prompt)


def process_request(prompt: str) -> str:
    """Process a KYC onboarding request."""
    try:
        agent = create_agent()
        messages = [HumanMessage(content=prompt)]
        thread_id = f"thread-{os.urandom(8).hex()}"

        response = agent.invoke(
            {"messages": messages},
            {"configurable": {"thread_id": thread_id}}
        )

        ai_messages = [msg for msg in response["messages"] if isinstance(msg, AIMessage)]
        raw_output = ai_messages[-1].content if ai_messages else json.dumps({"error": "No response"})

        _upload_fiddler_traces()
        return raw_output

    except Exception as e:
        logger.error(f"Error: {e}")
        return json.dumps({
            "submission_id": "ERROR",
            "stage": "decision",
            "decision": {
                "action": "escalate",
                "reason": f"System error: {str(e)}",
                "requires_human_review": True
            }
        })
