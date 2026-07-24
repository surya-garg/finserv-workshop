# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import json
import os
import logging
from bedrock_agentcore.runtime import BedrockAgentCoreApp
import kyc_document_agent
from kyc_document_agent import process_kyc_documents

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = BedrockAgentCoreApp()


@app.entrypoint
async def invoke(payload):
    """
    Process KYC document intake requests.
    
    Supports two modes:
    1. Direct submission: {"submission_id": "KYC-2024-001", "document_types": [...]}
    2. S3 document parsing: {"submission_id": "...", "s3_bucket": "...", "s3_prefix": "..."}
    
    Environment variables:
    - SYSTEM_FUNCTION_1_NAME: Lambda for document processing action group
    - IDENTITY_KB_ID: Knowledge Base ID for identity documents
    - ADDRESS_KB_ID: Knowledge Base ID for address verification  
    - INCOME_KB_ID: Knowledge Base ID for income proof
    - LLAMACLOUD_API_KEY: LlamaIndex LlamaParse API key (optional, enables OCR)
    """
    # Handle both direct payload and prompt-based invocation
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            # Treat as a natural language prompt — extract submission ID
            payload = {"prompt": payload}

    # If a prompt is provided, try to extract submission ID from it
    if "prompt" in payload and "submission_id" not in payload:
        prompt = payload["prompt"]
        # Simple extraction of KYC submission ID pattern
        import re
        match = re.search(r'KYC-\d{4}-\d{3,}', prompt)
        if match:
            payload["submission_id"] = match.group(0)
        else:
            payload["submission_id"] = "KYC-2024-001"

    submission_id = payload.get("submission_id", "KYC-2024-001")
    document_types = payload.get("document_types", ["passport", "utility_bill", "pay_stub"])
    s3_bucket = payload.get("s3_bucket", os.environ.get("KYC_DOCUMENTS_BUCKET", ""))
    s3_prefix = payload.get("s3_prefix", os.environ.get("KYC_DOCUMENTS_PREFIX", "kyc-documents/"))

    logger.info(f"Processing KYC documents for: {submission_id}")
    logger.info(f"Document types: {document_types}")
    logger.info(f"S3 source: s3://{s3_bucket}/{s3_prefix}" if s3_bucket else "Using Lambda extraction")

    result = await process_kyc_documents(
        submission_id=submission_id,
        document_types=document_types,
        s3_bucket=s3_bucket,
        s3_prefix=s3_prefix,
    )
    return json.loads(result)


if __name__ == "__main__":
    app.run()
