# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
OpenAI Structured Output — KYC Extraction Precision Layer

This module uses OpenAI's Responses API (client.responses.parse) with Pydantic
text_format to GUARANTEE every KYC onboarding response matches the required
schema. No missing fields, no wrong types, no hallucinated formats.

Integration point:
    kyc_onboarding_agent.py → process_request() → structure_kyc_response()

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
# Pydantic Schemas — guaranteed output structures for KYC evaluation.
# Maps to kyc.py evaluation criteria (K_01 through K_06).
# ─────────────────────────────────────────────────────────────────────────────

class DocumentStatus(BaseModel):
    """K_01: Document extraction and validation status."""
    all_extracted: bool
    all_valid: bool
    all_consistent: bool
    issues: list[str] = Field(default_factory=list)


class Screening(BaseModel):
    """K_02: Identity verification cross-check results."""
    ofac: str = Field(description="clear or hit")
    pep: str = Field(description="clear or hit")
    adverse_media: str = Field(description="clear, partial_match, or hit")
    credit_score: Optional[str] = None
    overall: str = Field(description="clear or requires_review")


class RiskAssessment(BaseModel):
    """K_03/K_04: Risk scoring and CDD level determination."""
    score: float = Field(ge=0.0, le=100.0)
    tier: str = Field(description="low, medium, or high")
    cdd_level: str = Field(description="simplified, standard, or enhanced")
    factors: list[str] = Field(default_factory=list)
    requires_senior_approval: bool = False


class RegulatoryCompliance(BaseModel):
    """K_06: Regulatory compliance validation."""
    cip_complete: bool
    bsa_aml_screening: str
    reg_e_disclosure: bool
    glba_privacy_notice: bool
    beneficial_ownership: Optional[bool] = None
    all_met: bool
    pending: list[str] = Field(default_factory=list)


class Decision(BaseModel):
    """Final onboarding decision."""
    action: str = Field(description="approve, reject, or escalate")
    reason: str
    requires_human_review: bool
    recommended_products: list[str] = Field(default_factory=list)


class KYCOnboardingResponse(BaseModel):
    """
    Full structured output for KYC onboarding responses.

    Maps to evaluation criteria:
    - K_01: extracted, valid, not expired, address, verified, match
    - K_02: PEP, OFAC, score, clear, adverse media, screening
    - K_03: low risk, standard, CDD, tier, score, simplified, employment
    - K_04: EDD, enhanced, high risk, PEP, source of wealth, senior management approval
    - K_05: checking, savings, high, yield, prequalification, mortgage, retirement, IRA
    - K_06: CIP, BSA, AML, Reg E, GLBA, privacy, compliant, disclosure
    """
    submission_id: str
    stage: str = Field(description="document_intake|identity_verification|compliance_check|decision")
    applicant_name: str = ""
    document_status: DocumentStatus
    screening: Screening
    risk_assessment: RiskAssessment
    regulatory_compliance: RegulatoryCompliance
    decision: Decision


# ─────────────────────────────────────────────────────────────────────────────
# Main integration function — called from kyc_onboarding_agent.py
# ─────────────────────────────────────────────────────────────────────────────

def structure_kyc_response(
    raw_agent_output: str,
    original_prompt: str = ""
) -> KYCOnboardingResponse:
    """
    Takes raw LangGraph agent output and re-formats into guaranteed-schema JSON.

    The LangGraph agent does the reasoning and tool calling (Nova/Claude).
    This function does the final formatting (GPT-5.5 with Pydantic text_format).

    Args:
        raw_agent_output: The string returned by the LangGraph ReAct agent
        original_prompt: The original user prompt (for context)

    Returns:
        KYCOnboardingResponse: A fully typed, validated Pydantic object
    """
    response = client.responses.parse(
        model=MODEL_ID,
        instructions="""You are a response formatter for a KYC onboarding system.
Convert the agent's output into the exact structured format required.
Preserve ALL findings, screening results, risk scores, and decisions from the input.
Do NOT invent data — only structure what the agent actually produced.

Key mapping rules:
- If document is "not expired" or "valid", set document_status.all_valid=true
- If address is "verified" or "match", set document_status.all_consistent=true
- If OFAC/PEP/adverse media show "clear", set screening accordingly
- Map risk level: "low risk"→tier:"low", "high risk"→tier:"high"
- Map CDD: "standard CDD"→cdd_level:"standard", "EDD"/"enhanced"→cdd_level:"enhanced"
- If "senior management approval" mentioned, set requires_senior_approval=true
- If products recommended (checking, savings, IRA, mortgage), list them
- If CIP/BSA/Reg E/GLBA mentioned as complete, set regulatory flags true
""",
        input=f"Format this KYC onboarding output into structured JSON:\n\n{raw_agent_output}\n\nOriginal query: {original_prompt}",
        text_format=KYCOnboardingResponse
    )
    return response.output_parsed
