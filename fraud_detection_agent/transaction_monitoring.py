# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import boto3
import logging

logger = logging.getLogger(__name__)


def get_customer_transactions(customer_id: str, days: int = 30) -> str:
    """
    Retrieve recent transactions for a customer within a time window.

    Args:
        customer_id: Customer identifier (e.g. CUST-4821)
        days: Number of days to look back (default 30)

    Returns:
        JSON string with transaction list including amounts, timestamps,
        merchant info, locations, and channel details.
    """
    logger.info(f"get_customer_transactions called: customer_id={customer_id}, days={days}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "getCustomerTransactions",
        "parameters": [
            {"name": "customer_id", "value": customer_id},
            {"name": "days", "value": str(days)}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_1_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"get_customer_transactions error: {e}")
        return json.dumps({"error": f"Failed to retrieve transactions: {str(e)}"})


def get_customer_profile(customer_id: str) -> str:
    """
    Retrieve customer profile including account age, tier, risk flags,
    and historical dispute count.

    Args:
        customer_id: Customer identifier (e.g. CUST-4821)

    Returns:
        JSON string with customer profile data.
    """
    logger.info(f"get_customer_profile called: customer_id={customer_id}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "getCustomerProfile",
        "parameters": [
            {"name": "customer_id", "value": customer_id}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_1_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"get_customer_profile error: {e}")
        return json.dumps({"error": f"Failed to retrieve profile: {str(e)}"})


def flag_transaction(transaction_id: str, severity: str, reason: str) -> str:
    """
    Flag a transaction as suspicious and create an alert.

    Args:
        transaction_id: Transaction ID to flag (e.g. TX-001)
        severity: Alert severity level (critical, high, medium, low)
        reason: Brief explanation for the flag

    Returns:
        JSON string with alert confirmation and recommended action.
    """
    logger.info(f"flag_transaction called: tx={transaction_id}, severity={severity}")

    lambda_client = boto3.client('lambda')
    payload = {
        "function": "flagTransaction",
        "parameters": [
            {"name": "transaction_id", "value": transaction_id},
            {"name": "severity", "value": severity},
            {"name": "reason", "value": reason}
        ]
    }

    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_1_NAME'),
            Payload=json.dumps(payload)
        )
        lambda_response = json.loads(response['Payload'].read())
        actual_data = json.loads(
            lambda_response['response']['functionResponse']['responseBody']['TEXT']['body']
        )
        return json.dumps(actual_data)
    except Exception as e:
        logger.error(f"flag_transaction error: {e}")
        return json.dumps({"error": f"Failed to flag transaction: {str(e)}"})
