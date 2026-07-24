# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import boto3
import logging

logger = logging.getLogger(__name__)


def screen_customer(customer_name: str, ssn_last_four: str) -> str:
    """
    Screen customer against OFAC, PEP, adverse media, and credit bureau.

    Args:
        customer_name: Full name for screening
        ssn_last_four: Last 4 digits of SSN

    Returns:
        JSON with screening results per database and overall status.
    """
    logger.info(f"screen_customer: name={customer_name}")
    lambda_client = boto3.client('lambda')
    payload = {
        "function": "screenCustomer",
        "parameters": [
            {"name": "customer_name", "value": customer_name},
            {"name": "ssn_last_four", "value": ssn_last_four}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        data = json.loads(response['Payload'].read())
        return json.dumps(json.loads(data['response']['functionResponse']['responseBody']['TEXT']['body']))
    except Exception as e:
        return json.dumps({"error": str(e)})


def assess_risk(customer_name: str, nationality: str, occupation: str,
                source_of_funds: str, monthly_volume: str, is_pep: str,
                products_requested: str) -> str:
    """
    Calculate risk score and determine CDD (Customer Due Diligence) level.

    Args:
        customer_name: Full name
        nationality: Country or countries of citizenship
        occupation: Job title
        source_of_funds: Income source description
        monthly_volume: Expected monthly transaction volume
        is_pep: "true" or "false" for Politically Exposed Person
        products_requested: Comma-separated product codes

    Returns:
        JSON with risk_score, risk_tier, cdd_level, and required documentation.
    """
    logger.info(f"assess_risk: name={customer_name}")
    lambda_client = boto3.client('lambda')
    payload = {
        "function": "assessRisk",
        "parameters": [
            {"name": "customer_name", "value": customer_name},
            {"name": "nationality", "value": nationality},
            {"name": "occupation", "value": occupation},
            {"name": "source_of_funds", "value": source_of_funds},
            {"name": "monthly_volume", "value": monthly_volume},
            {"name": "is_pep", "value": is_pep},
            {"name": "products_requested", "value": products_requested}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        data = json.loads(response['Payload'].read())
        return json.dumps(json.loads(data['response']['functionResponse']['responseBody']['TEXT']['body']))
    except Exception as e:
        return json.dumps({"error": str(e)})


def check_regulatory(submission_id: str, products: str) -> str:
    """
    Validate regulatory compliance checklist (CIP, BSA/AML, Reg E, GLBA).

    Args:
        submission_id: KYC submission ID
        products: Comma-separated product codes being opened

    Returns:
        JSON with regulatory checklist status per requirement.
    """
    logger.info(f"check_regulatory: submission={submission_id}")
    lambda_client = boto3.client('lambda')
    payload = {
        "function": "checkRegulatory",
        "parameters": [
            {"name": "submission_id", "value": submission_id},
            {"name": "products", "value": products}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        data = json.loads(response['Payload'].read())
        return json.dumps(json.loads(data['response']['functionResponse']['responseBody']['TEXT']['body']))
    except Exception as e:
        return json.dumps({"error": str(e)})


def recommend_products(annual_income: str, savings: str, risk_tolerance: str,
                       goals: str, cdd_level: str) -> str:
    """
    Recommend financial products based on customer profile.

    Args:
        annual_income: Annual income in USD
        savings: Current savings in USD
        risk_tolerance: low, moderate, or high
        goals: Comma-separated goals (emergency_fund, retirement, home, savings)
        cdd_level: simplified, standard, or enhanced

    Returns:
        JSON with product recommendations and reasons.
    """
    logger.info(f"recommend_products: income={annual_income}, goals={goals}")
    lambda_client = boto3.client('lambda')
    payload = {
        "function": "recommendProducts",
        "parameters": [
            {"name": "annual_income", "value": annual_income},
            {"name": "savings", "value": savings},
            {"name": "risk_tolerance", "value": risk_tolerance},
            {"name": "goals", "value": goals},
            {"name": "cdd_level", "value": cdd_level}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        data = json.loads(response['Payload'].read())
        return json.dumps(json.loads(data['response']['functionResponse']['responseBody']['TEXT']['body']))
    except Exception as e:
        return json.dumps({"error": str(e)})


def submit_decision(submission_id: str, decision: str, reason: str) -> str:
    """
    Submit final onboarding decision (approve/reject/escalate).

    Args:
        submission_id: KYC submission ID
        decision: approve, reject, or escalate
        reason: Explanation for the decision

    Returns:
        JSON with decision confirmation and next steps.
    """
    logger.info(f"submit_decision: submission={submission_id}, decision={decision}")
    lambda_client = boto3.client('lambda')
    payload = {
        "function": "submitDecision",
        "parameters": [
            {"name": "submission_id", "value": submission_id},
            {"name": "decision", "value": decision},
            {"name": "reason", "value": reason}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=os.environ.get('SYSTEM_FUNCTION_2_NAME'),
            Payload=json.dumps(payload)
        )
        data = json.loads(response['Payload'].read())
        return json.dumps(json.loads(data['response']['functionResponse']['responseBody']['TEXT']['body']))
    except Exception as e:
        return json.dumps({"error": str(e)})
