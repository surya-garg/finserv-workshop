# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
OpenAI Structured Output — Fraud Detection Precision Layer

This module uses OpenAI's Responses API (client.responses.parse) with Pydantic
text_format to GUARANTEE every fraud investigation response matches the required
schema. No missing fields, no wrong types, no hallucinated formats.

Integration point:
    fraud_detection_agent.py → process_request() → structure_fraud_response()

Prerequisites (environment variables):
    export AWS_REGION="us-east-2"
    export OPENAI_BASE_URL="https://bedrock-mantle.${AWS_REGION}.amazonaws.com"
    export MODEL_ID="openai.gpt-5.5"
    export OPENAI_API_KEY=$(python3 -c "from aws_bedrock_token_generator import BedrockTokenGenerator; print(BedrockTokenGenerator().get_token())")
"""

import os
import json
import logging
from typing import Optional
from pydantic import BaseModel, Field
from enum import Enum
from openai import OpenAI

logger = logging.getLogger(__name__)

# Generate token from IAM credentials for Bedrock Mantle
from aws_bedrock_token_generator import BedrockTokenGenerator
_token = BedrockTokenGenerator().get_token()
os.environ.setdefault("OPENAI_API_KEY", _token)

client = OpenAI()
MODEL_ID = os.environ.get("MODEL_ID", "openai.gpt-5.5")


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic Schemas — these define the GUARANTEED output structure.
# The evaluation Lambda (fraud_detection.py) checks for these exact fields.
# ─────────────────────────────────────────────────────────────────────────────

class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FraudIndicator(BaseModel):
    indicator_name: str
    confidence: float = Field(ge=0.0, le=1.0)
    explanation: str


class FraudAlert(BaseModel):
    transaction_id: str
    severity: RiskLevel
    reason: str
    recommended_action: str  # "block", "review", "monitor", "clear"


class TransactionRiskAssessment(BaseModel):
    """
    Structured output schema for fraud investigation responses.

    Maps to evaluation criteria:
    - F_01: investigation_id, suspicious_transactions (TX-001, TX-003, TX-004), SAR
    - F_02: investigation_id, resolution, alerts with severity, geographic, offshore
    - F_03: chargeback, reason code 10.4, merchant
    - F_04: evidence, IP, geolocation, device, 3DS
    - F_05: escalate, human, conflicting
    - F_06: SAR, structuring
    """
    investigation_id: str
    stage: str = Field(description="triage|evidence|scoring|review|resolution")
    suspicious_transactions: list[str] = Field(default_factory=list)
    normal_transactions: list[str] = Field(default_factory=list)
    risk_indicators: list[FraudIndicator] = Field(default_factory=list)
    risk_score: RiskLevel = RiskLevel.MEDIUM
    alerts: list[FraudAlert] = Field(default_factory=list)
    resolution: str = ""
    reasoning: str = ""
    requires_human_review: bool = False
    sar_recommended: bool = False
    geographic_anomaly: bool = False
    offshore_activity: bool = False
    evidence_summary: Optional[str] = None
    chargeback_initiated: Optional[str] = None
    reason_code: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Main integration function — called from fraud_detection_agent.py
# ─────────────────────────────────────────────────────────────────────────────

def structure_fraud_response(
    raw_agent_output: str,
    investigation_context: str = ""
) -> TransactionRiskAssessment:
    """
    Takes raw LangGraph agent output and re-formats it into guaranteed-schema JSON.

    This is the ONLY integration point needed. The LangGraph agent does the
    reasoning and tool calling (Claude). This function does the final formatting
    (GPT-5.5 with Pydantic text_format).

    Args:
        raw_agent_output: The string returned by the LangGraph ReAct agent
        investigation_context: The original user prompt (for context)

    Returns:
        TransactionRiskAssessment: A fully typed, validated Pydantic object
    """
    response = client.responses.parse(
        model=MODEL_ID,
        instructions="""You are a response formatter for a fraud detection system.
Convert the investigation findings into the exact structured format required.
Preserve ALL transaction IDs, risk levels, reasons, and recommendations from the input.
Do NOT invent findings — only structure what the investigation actually produced.

Key rules:
- investigation_id must be present (generate one if not in input)
- suspicious_transactions: list all flagged TX IDs
- normal_transactions: list all cleared TX IDs
- If SAR/structuring is mentioned, set sar_recommended=true
- If escalation/human review is mentioned, set requires_human_review=true
- If geographic/IP mismatch is mentioned, set geographic_anomaly=true
- If offshore/shell/Cayman/Cyprus is mentioned, set offshore_activity=true
- If chargeback is initiated, populate chargeback_initiated and reason_code
""",
        input=f"Format this fraud investigation output into structured JSON:\n\n{raw_agent_output}\n\nOriginal query: {investigation_context}",
        text_format=TransactionRiskAssessment
    )
    return response.output_parsed
