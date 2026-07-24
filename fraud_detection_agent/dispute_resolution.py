# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import boto3
import logging

logger = logging.getLogger(__name__)


def initiate_chargeback(case_id: str, merchant: str, amount: float,
                        reason_code: str, card_last_four: str) -> str:
    """
    Initiate a Visa/MC chargeback dispute case.

    Args:
        case_id: Unique case identifier (e.g. CB-2024-8891)
        merchant: Merchant name from the disputed transaction
        amount: Disputed transaction amount in USD
        reason_code: Visa/MC reason code (e.g. 10.4 for fraud)
        card_last_four: Last 4 digits of the card

    Returns:
        JSON string with case creation status, provisional credit info,
        and next steps timeline.
    """
    logger.info(f"initiate_chargeback called: case={case_id}, reason={reason_code}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "initiateChargeback",
        "parameters": [
            {"name": "case_id", "value": case_id},
            {"name": "merchant", "value": merchant},
            {"name": "amount", "value": str(amount)},
            {"name": "reason_code", "value": reason_code},
            {"name": "card_last_four", "value": card_last_four}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"initiate_chargeback error: {e}")
        return json.dumps({"error": f"Failed to initiate chargeback: {str(e)}"})


def gather_evidence(case_id: str, evidence_types: str) -> str:
    """
    Gather evidence for a dispute case from available data sources.

    Args:
        case_id: Case identifier (e.g. CB-2024-8891)
        evidence_types: Comma-separated evidence types to gather
            (ip_geolocation, device_fingerprint, 3ds_status,
             travel_history, delivery_receipt, merchant_response)

    Returns:
        JSON string with compiled evidence package per type.
    """
    logger.info(f"gather_evidence called: case={case_id}, types={evidence_types}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "gatherEvidence",
        "parameters": [
            {"name": "case_id", "value": case_id},
            {"name": "evidence_types", "value": evidence_types}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"gather_evidence error: {e}")
        return json.dumps({"error": f"Failed to gather evidence: {str(e)}"})


def submit_escalation(case_id: str, reason: str, priority: str) -> str:
    """
    Escalate a dispute case for human review.

    Args:
        case_id: Case identifier (e.g. CB-2024-8891)
        reason: Reason for escalation (e.g. conflicting evidence)
        priority: Priority level (urgent, high, normal)

    Returns:
        JSON string with escalation ticket ID and SLA.
    """
    logger.info(f"submit_escalation called: case={case_id}, priority={priority}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "submitEscalation",
        "parameters": [
            {"name": "case_id", "value": case_id},
            {"name": "reason", "value": reason},
            {"name": "priority", "value": priority}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"submit_escalation error: {e}")
        return json.dumps({"error": f"Failed to submit escalation: {str(e)}"})
