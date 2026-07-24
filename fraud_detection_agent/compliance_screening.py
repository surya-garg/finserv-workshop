# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import boto3
import logging

logger = logging.getLogger(__name__)


def check_sanctions_lists(customer_name: str, customer_id: str) -> str:
    """
    Check customer against OFAC, PEP, and adverse media databases.

    Args:
        customer_name: Full name for screening
        customer_id: Customer identifier for record lookup

    Returns:
        JSON with screening results per database (clear/hit/partial_match).
    """
    logger.info(f"check_sanctions_lists called: name={customer_name}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "checkSanctionsLists",
        "parameters": [
            {"name": "customer_name", "value": customer_name},
            {"name": "customer_id", "value": customer_id}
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
        logger.error(f"check_sanctions_lists error: {e}")
        return json.dumps({"error": f"Failed to check sanctions: {str(e)}"})


def assess_sar_requirement(customer_id: str, pattern_description: str) -> str:
    """
    Assess whether a Suspicious Activity Report (SAR) filing is required
    based on BSA/AML rules.

    Args:
        customer_id: Customer identifier
        pattern_description: Description of the suspicious pattern detected

    Returns:
        JSON with SAR assessment: filing_required (bool), indicators list,
        regulatory references, and recommended actions.
    """
    logger.info(f"assess_sar_requirement called: customer_id={customer_id}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "assessSARRequirement",
        "parameters": [
            {"name": "customer_id", "value": customer_id},
            {"name": "pattern_description", "value": pattern_description}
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
        logger.error(f"assess_sar_requirement error: {e}")
        return json.dumps({"error": f"Failed to assess SAR requirement: {str(e)}"})
