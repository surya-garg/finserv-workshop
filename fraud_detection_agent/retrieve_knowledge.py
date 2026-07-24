# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
Knowledge Base retrieval tools for the Fraud Detection agent.

Queries two Bedrock Knowledge Bases:
  - Transaction Patterns KB: customer profiles, historical transactions, known fraud patterns
  - Compliance Regulations KB: BSA/AML rules, SAR filing requirements, Visa chargeback codes

Environment variables:
  - TRANSACTION_PATTERNS_KB_ID: KB ID from fraud_detection_kbs.yaml outputs
  - COMPLIANCE_KB_ID: KB ID from fraud_detection_kbs.yaml outputs
"""

import os
import json
import logging
import boto3

logger = logging.getLogger(__name__)

REGION = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))
TRANSACTION_PATTERNS_KB_ID = os.environ.get("TRANSACTION_PATTERNS_KB_ID", "")
COMPLIANCE_KB_ID = os.environ.get("COMPLIANCE_KB_ID", "")


def retrieve_from_kb(kb_id: str, query: str, num_results: int = 5, min_score: float = 0.25) -> str:
    """
    Retrieve relevant documents from a Bedrock Knowledge Base.
    
    Args:
        kb_id: Knowledge Base ID
        query: Natural language query
        num_results: Maximum results to return
        min_score: Minimum relevance score threshold
        
    Returns:
        JSON string with retrieval results
    """
    if not kb_id:
        return json.dumps({"status": "Error", "error": "Knowledge Base ID not configured"})

    try:
        client = boto3.client("bedrock-agent-runtime", region_name=REGION)
        response = client.retrieve(
            retrievalQuery={"text": query},
            knowledgeBaseId=kb_id,
            retrievalConfiguration={
                "vectorSearchConfiguration": {"numberOfResults": num_results}
            },
        )

        results = response.get("retrievalResults", [])
        filtered = [r for r in results if r.get("score", 0) >= min_score]

        formatted_results = []
        for r in filtered:
            formatted_results.append({
                "text": r.get("content", {}).get("text", ""),
                "score": round(r.get("score", 0), 4),
                "source": r.get("location", {}).get("s3Location", {}).get("uri", "")
            })

        return json.dumps({
            "status": "Success",
            "results_count": len(formatted_results),
            "results": formatted_results
        })

    except Exception as e:
        logger.error(f"KB retrieval error (kb={kb_id}): {e}")
        return json.dumps({"status": "Error", "error": str(e)})


def retrieve_transaction_patterns(query: str, num_results: int = 5) -> str:
    """
    Query the Transaction Patterns Knowledge Base.
    
    Use for: finding similar fraud patterns, customer history lookups,
    transaction anomaly comparisons, known fraud ring indicators.
    
    Args:
        query: Natural language query about transaction patterns
        num_results: Maximum results to return
        
    Returns:
        JSON string with matching transaction patterns and fraud indicators
    """
    logger.info(f"Querying Transaction Patterns KB: {query[:100]}")
    return retrieve_from_kb(TRANSACTION_PATTERNS_KB_ID, query, num_results)


def retrieve_compliance_regulations(query: str, num_results: int = 5) -> str:
    """
    Query the Compliance Regulations Knowledge Base.
    
    Use for: BSA/AML rule lookups, SAR filing requirements, CTR thresholds,
    Visa/MC chargeback reason codes, escalation policies, regulatory deadlines.
    
    Args:
        query: Natural language query about compliance or regulations
        num_results: Maximum results to return
        
    Returns:
        JSON string with matching regulatory guidance and compliance rules
    """
    logger.info(f"Querying Compliance KB: {query[:100]}")
    return retrieve_from_kb(COMPLIANCE_KB_ID, query, num_results)
