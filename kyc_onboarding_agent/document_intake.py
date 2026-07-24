# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import os
import json
import uuid
import boto3
import logging

logger = logging.getLogger(__name__)


def process_kyc_documents(submission_id: str, document_types: str = "passport,utility_bill,pay_stub") -> str:
    """
    Delegate KYC document processing to the LlamaIndex AgentCore runtime.
    Performs extraction, validation, and cross-referencing of identity documents.

    Args:
        submission_id: KYC submission ID (e.g. KYC-2024-001)
        document_types: Comma-separated document types to process

    Returns:
        JSON with document intake summary including extracted fields,
        validation status, and cross-reference consistency.
    """
    logger.info(f"process_kyc_documents: delegating to LlamaIndex runtime for {submission_id}")

    runtime_name = os.environ.get('KYC_DOCUMENT_RUNTIME_NAME', 'kyc-document-processing-agent')

    # Resolve runtime ARN
    control_client = boto3.client('bedrock-agentcore-control')
    runtime_arn = None
    try:
        runtimes = control_client.list_agent_runtimes()
        for rt in runtimes.get('agentRuntimes', []):
            if rt['agentRuntimeName'] == runtime_name:
                runtime_arn = rt['agentRuntimeArn']
                break
    except Exception as e:
        logger.error(f"Failed to resolve runtime: {e}")
        return json.dumps({"error": f"Cannot find LlamaIndex runtime '{runtime_name}': {e}"})

    if not runtime_arn:
        return json.dumps({"error": f"LlamaIndex runtime '{runtime_name}' not found"})

    # Invoke LlamaIndex AgentCore runtime
    agentcore_client = boto3.client('bedrock-agentcore')
    payload = {
        "submission_id": submission_id,
        "document_types": [dt.strip() for dt in document_types.split(",")]
    }

    try:
        response = agentcore_client.invoke_agent_runtime(
            agentRuntimeArn=runtime_arn,
            qualifier="DEFAULT",
            traceId=str(uuid.uuid4()),
            contentType="application/json",
            payload=json.dumps(payload)
        )

        # Parse response
        events = []
        for event in response.get("response", []):
            events.append(event.decode("utf-8"))
        result = "".join(events)

        # Try to parse as JSON
        try:
            return json.dumps(json.loads(result))
        except json.JSONDecodeError:
            return result

    except Exception as e:
        logger.error(f"Failed to invoke LlamaIndex runtime: {e}")
        return json.dumps({"error": f"LlamaIndex runtime invocation failed: {e}"})
