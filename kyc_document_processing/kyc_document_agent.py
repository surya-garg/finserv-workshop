# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""
KYC Document Processing Agent using LlamaIndex Workflow + LlamaParse + LlamaExtract.

Implements the Five-Layer KYC Framework - Layer 1: Document Ingestion
Pipeline: LlamaParse (OCR) → LlamaExtract (structured fields) → Knowledge Base

- LlamaParse: OCR, layout analysis, table extraction on scanned documents
- LlamaExtract: Guaranteed structured output with Pydantic schemas
- Knowledge Bases: Store both full text (RAG) and structured metadata

Knowledge Bases (from kyc_document_processing_kbs.yaml):
- KB 1: Identity Documents (passports, national IDs, driver licenses)
- KB 2: Address Verification (utility bills, bank statements)
- KB 3: Income Proof (pay stubs, tax returns, employment letters)
"""

import json
import os
import logging
import boto3
from typing import Optional, List
from pydantic import BaseModel

from llama_index.core.workflow import Workflow, step, Context, StartEvent, StopEvent, Event
from llama_index.llms.bedrock_converse import BedrockConverse

logger = logging.getLogger(__name__)
logging.getLogger().setLevel(logging.INFO)

MODEL_ID = os.environ.get("MODEL_ID", "us.amazon.nova-pro-v1:0")
REGION = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))

# Knowledge Base IDs (set from CloudFormation outputs via env vars)
IDENTITY_KB_ID = os.environ.get("IDENTITY_KB_ID", "")
ADDRESS_KB_ID = os.environ.get("ADDRESS_KB_ID", "")
INCOME_KB_ID = os.environ.get("INCOME_KB_ID", "")

# LlamaCloud configuration — single API key for LlamaParse + LlamaExtract
LLAMACLOUD_API_KEY = os.environ.get("LLAMAPARSE_API_KEY", os.environ.get("LLAMACLOUD_API_KEY", ""))

# LlamaCloud SDK client (initialized lazily)
_llama_client = None

def _get_llama_client():
    """Get or create the LlamaCloud SDK client."""
    global _llama_client
    if _llama_client is None and LLAMACLOUD_API_KEY:
        from llama_cloud import LlamaCloud
        _llama_client = LlamaCloud(api_key=LLAMACLOUD_API_KEY)
    return _llama_client

# Lambda action group function
DOCUMENT_PROCESSING_FUNCTION = os.environ.get("SYSTEM_FUNCTION_1_NAME", "kycDocumentProcessingFunction")


# ─── Extraction Schemas (Pydantic) ──────────────────────────────────────────

class PassportExtraction(BaseModel):
    """Structured extraction schema for passport documents."""
    full_name: str
    date_of_birth: str
    passport_number: str
    nationality: str
    issue_date: str
    expiry_date: str
    issuing_authority: str
    sex: Optional[str] = None
    place_of_birth: Optional[str] = None
    mrz_line_1: Optional[str] = None
    mrz_line_2: Optional[str] = None

class DriversLicenseExtraction(BaseModel):
    """Structured extraction schema for driver's license."""
    full_name: str
    date_of_birth: str
    license_number: str
    address: str
    state: str
    issue_date: str
    expiry_date: str
    sex: Optional[str] = None
    class_type: Optional[str] = None

class UtilityBillExtraction(BaseModel):
    """Structured extraction schema for utility bills."""
    account_holder: str
    service_address: str
    provider: str
    bill_date: str
    amount_due: float
    account_number: Optional[str] = None
    service_period: Optional[str] = None

class BankStatementExtraction(BaseModel):
    """Structured extraction schema for bank statements."""
    account_holder: str
    address: str
    bank_name: str
    account_number: Optional[str] = None
    statement_period: str
    opening_balance: Optional[float] = None
    closing_balance: Optional[float] = None

class PayStubExtraction(BaseModel):
    """Structured extraction schema for pay stubs."""
    employee_name: str
    employer: str
    pay_period: str
    gross_pay: float
    net_pay: float
    employee_id: Optional[str] = None
    total_deductions: Optional[float] = None

class EmploymentLetterExtraction(BaseModel):
    """Structured extraction schema for employment letters."""
    employee_name: str
    employer: str
    title: str
    start_date: str
    annual_salary: float
    employment_type: Optional[str] = None

# Map document types to schemas
EXTRACTION_SCHEMAS = {
    "passport": PassportExtraction,
    "drivers_license": DriversLicenseExtraction,
    "utility_bill": UtilityBillExtraction,
    "bank_statement": BankStatementExtraction,
    "pay_stub": PayStubExtraction,
    "employment_letter": EmploymentLetterExtraction,
}


# ─── Events ─────────────────────────────────────────────────────────────────

class DocumentParsedEvent(Event):
    """Fired after LlamaParse + LlamaExtract completes."""
    submission_id: str
    parsed_documents: dict
    structured_extractions: dict

class KBRetrievalEvent(Event):
    """Fired after Knowledge Base retrieval."""
    submission_id: str
    kb_results: dict

class DocumentValidatedEvent(Event):
    """Fired after validation and cross-reference."""
    submission_id: str
    validation_results: dict


# ─── LlamaParse: OCR + Layout ────────────────────────────────────────────────

def llamaparse_document(s3_bucket: str, s3_key: str, document_type: str) -> Optional[str]:
    """
    Parse document with LlamaParse for full text extraction (OCR + layout).
    Uses the LlamaCloud SDK (from llama_cloud import LlamaCloud).
    Returns markdown text or None if not available.
    """
    client = _get_llama_client()
    if not client:
        return None

    try:
        s3_client = boto3.client("s3", region_name=REGION)
        file_name = s3_key.split("/")[-1]
        local_path = f"/tmp/{file_name}"
        s3_client.download_file(s3_bucket, s3_key, local_path)

        # Parse with LlamaParse using upload_file parameter
        with open(local_path, 'rb') as f:
            parse_result = client.parsing.parse(
                tier="fast",
                version="latest",
                upload_file=f,
                expand=["markdown"],  # Required for agentic tier
            )

        # Get markdown result from response
        if hasattr(parse_result, 'markdown'):
            return str(parse_result.markdown)
        elif hasattr(parse_result, 'pages') and parse_result.pages:
            return "\n".join(p.get("md", p.get("text", "")) if isinstance(p, dict) else str(p) for p in parse_result.pages)
        elif hasattr(parse_result, 'text'):
            return str(parse_result.text)
        else:
            return str(parse_result)

    except Exception as e:
        logger.error(f"LlamaParse failed for {s3_key}: {e}")
        return None


def _get_parse_instruction(document_type: str) -> str:
    """Get parsing instructions per document type."""
    instructions = {
        "passport": "Scanned passport. Extract all visible text including MRZ lines at bottom.",
        "drivers_license": "Driver's license card. Extract all fields from front and back.",
        "utility_bill": "Utility bill. Extract account holder, address, amounts, dates.",
        "bank_statement": "Bank statement. Extract account info, balances, period.",
        "pay_stub": "Pay stub. Extract employee, employer, earnings, deductions, net pay.",
        "employment_letter": "Employment letter. Extract employee, employer, salary, dates.",
    }
    return instructions.get(document_type, "Extract all text and structured data from this document.")


# ─── LlamaExtract: Structured Fields ────────────────────────────────────────

def llamaextract_document(s3_bucket: str, s3_key: str, document_type: str) -> Optional[dict]:
    """
    Extract structured fields using LlamaExtract with Pydantic schema.
    Uses the LlamaCloud SDK (from llama_cloud import LlamaCloud).
    Returns dict of extracted fields or None.
    """
    client = _get_llama_client()
    if not client:
        return None

    schema_class = EXTRACTION_SCHEMAS.get(document_type)
    if not schema_class:
        return None

    try:
        s3_client = boto3.client("s3", region_name=REGION)
        file_name = s3_key.split("/")[-1]
        local_path = f"/tmp/{file_name}"
        s3_client.download_file(s3_bucket, s3_key, local_path)

        # Upload file to LlamaCloud
        with open(local_path, 'rb') as f:
            uploaded_file = client.files.create(file=f, purpose="extract")

        # Extract structured data using extract.run with schema configuration
        extraction_result = client.extract.run(
            file_input=uploaded_file.id,
            configuration={
                "data_schema": schema_class.model_json_schema(),
            }
        )

        # Get extracted data from result (ExtractV2Job has .extract_result field)
        if hasattr(extraction_result, 'extract_result') and extraction_result.extract_result:
            data = extraction_result.extract_result
        elif hasattr(extraction_result, 'data') and extraction_result.data:
            data = extraction_result.data
        elif hasattr(extraction_result, 'result') and extraction_result.result:
            data = extraction_result.result
        else:
            data = extraction_result

        # Handle list results (extract may return list of extractions)
        if isinstance(data, list) and len(data) > 0:
            data = data[0] if isinstance(data[0], dict) else data

        # Validate against schema
        if isinstance(data, dict):
            validated = schema_class.model_validate(data)
            return validated.model_dump()
        return data

    except Exception as e:
        logger.error(f"LlamaExtract failed for {s3_key}: {e}")
        return None


# ─── Knowledge Base Retrieval ────────────────────────────────────────────────

def retrieve_from_kb(kb_id: str, query: str, num_results: int = 5, min_score: float = 0.3) -> list:
    """Retrieve documents from a Bedrock Knowledge Base."""
    if not kb_id:
        return []
    try:
        client = boto3.client("bedrock-agent-runtime", region_name=REGION)
        response = client.retrieve(
            retrievalQuery={"text": query},
            knowledgeBaseId=kb_id,
            retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": num_results}},
        )
        results = response.get("retrievalResults", [])
        return [
            {"text": r.get("content", {}).get("text", ""), "score": r.get("score", 0)}
            for r in results if r.get("score", 0) >= min_score
        ]
    except Exception as e:
        logger.error(f"KB retrieval error: {e}")
        return []


# ─── Lambda Fallback ─────────────────────────────────────────────────────────

def extract_via_lambda(submission_id: str, document_type: str) -> dict:
    """Fallback: Extract via pre-deployed Lambda action group."""
    lambda_client = boto3.client("lambda", region_name=REGION)
    payload = {
        "function": "extractDocument",
        "parameters": [
            {"name": "submission_id", "value": submission_id},
            {"name": "document_type", "value": document_type}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=DOCUMENT_PROCESSING_FUNCTION,
            Payload=json.dumps(payload)
        )
        result = json.loads(response['Payload'].read())
        return json.loads(result['response']['functionResponse']['responseBody']['TEXT']['body'])
    except Exception as e:
        return {"status": "Error", "error": str(e)}


def validate_via_lambda(submission_id: str, document_type: str) -> dict:
    """Validate document via Lambda."""
    lambda_client = boto3.client("lambda", region_name=REGION)
    payload = {
        "function": "validateDocument",
        "parameters": [
            {"name": "submission_id", "value": submission_id},
            {"name": "document_type", "value": document_type}
        ]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=DOCUMENT_PROCESSING_FUNCTION, Payload=json.dumps(payload)
        )
        result = json.loads(response['Payload'].read())
        return json.loads(result['response']['functionResponse']['responseBody']['TEXT']['body'])
    except Exception as e:
        return {"status": "Error", "error": str(e)}


def compare_via_lambda(submission_id: str) -> dict:
    """Cross-reference documents via Lambda."""
    lambda_client = boto3.client("lambda", region_name=REGION)
    payload = {
        "function": "compareDocuments",
        "parameters": [{"name": "submission_id", "value": submission_id}]
    }
    try:
        response = lambda_client.invoke(
            FunctionName=DOCUMENT_PROCESSING_FUNCTION, Payload=json.dumps(payload)
        )
        result = json.loads(response['Payload'].read())
        return json.loads(result['response']['functionResponse']['responseBody']['TEXT']['body'])
    except Exception as e:
        return {"status": "Error", "error": str(e)}


# ─── Workflow ────────────────────────────────────────────────────────────────

class KYCDocumentWorkflow(Workflow):

    @step
    async def ingest_and_extract(self, ctx: Context, ev: StartEvent) -> DocumentParsedEvent:
        """
        Layer 1: Document Ingestion.
        
        Pipeline per document:
        1. LlamaParse → full text/markdown (OCR + layout)
        2. LlamaExtract → structured fields (guaranteed schema)
        3. Fallback to Lambda if LlamaCloud not configured
        """
        submission_id = ev.get("submission_id", "KYC-2024-001")
        document_types = ev.get("document_types", ["passport", "utility_bill", "pay_stub"])
        s3_bucket = ev.get("s3_bucket", "")
        s3_prefix = ev.get("s3_prefix", "kyc-data-extraction/")

        parsed_texts = {}
        structured = {}

        for doc_type in document_types:
            s3_key = f"{s3_prefix}{self._get_subfolder(doc_type)}/{doc_type}_{submission_id.lower().replace('-', '')}.pdf"

            # Step 1: LlamaParse (OCR → full text)
            full_text = None
            if LLAMACLOUD_API_KEY and s3_bucket:
                full_text = llamaparse_document(s3_bucket, s3_key, doc_type)

            # Step 2: LlamaExtract (structured fields)
            extracted_fields = None
            if LLAMACLOUD_API_KEY and s3_bucket:
                extracted_fields = llamaextract_document(s3_bucket, s3_key, doc_type)

            # Store results
            if full_text:
                parsed_texts[doc_type] = full_text
            if extracted_fields:
                structured[doc_type] = extracted_fields
            
            # Fallback to Lambda if neither LlamaCloud method worked
            if not full_text and not extracted_fields:
                lambda_result = extract_via_lambda(submission_id, doc_type)
                parsed_texts[doc_type] = json.dumps(lambda_result)
                structured[doc_type] = lambda_result

        await ctx.store.set("parsed_texts", parsed_texts)
        await ctx.store.set("structured_extractions", structured)
        return DocumentParsedEvent(
            submission_id=submission_id,
            parsed_documents=parsed_texts,
            structured_extractions=structured
        )

    def _get_subfolder(self, doc_type: str) -> str:
        """Map document type to S3 subfolder."""
        identity_types = ["passport", "drivers_license", "national_id"]
        address_types = ["utility_bill", "bank_statement", "lease_agreement"]
        income_types = ["pay_stub", "tax_return", "employment_letter", "corporate_filing"]
        
        if doc_type in identity_types:
            return "identity"
        elif doc_type in address_types:
            return "address"
        elif doc_type in income_types:
            return "income"
        return "identity"

    @step
    async def retrieve_from_knowledge_bases(self, ctx: Context, ev: DocumentParsedEvent) -> KBRetrievalEvent:
        """Query Knowledge Bases for cross-reference and duplicate detection."""
        structured = ev.structured_extractions
        kb_results = {}

        # Query Identity KB
        if IDENTITY_KB_ID and "passport" in structured:
            name = structured["passport"].get("full_name", "")
            if name:
                kb_results["identity_matches"] = retrieve_from_kb(
                    IDENTITY_KB_ID, f"passport for {name}", num_results=3
                )

        # Query Address KB
        if ADDRESS_KB_ID and "utility_bill" in structured:
            addr = structured["utility_bill"].get("service_address", "")
            if addr:
                kb_results["address_matches"] = retrieve_from_kb(
                    ADDRESS_KB_ID, f"address {addr}", num_results=3
                )

        # Query Income KB
        if INCOME_KB_ID and "pay_stub" in structured:
            employer = structured["pay_stub"].get("employer", "")
            if employer:
                kb_results["income_matches"] = retrieve_from_kb(
                    INCOME_KB_ID, f"income from {employer}", num_results=3
                )

        await ctx.store.set("kb_results", kb_results)
        return KBRetrievalEvent(submission_id=ev.submission_id, kb_results=kb_results)

    @step
    async def validate_and_compare(self, ctx: Context, ev: KBRetrievalEvent) -> DocumentValidatedEvent:
        """Validate documents and cross-reference."""
        submission_id = ev.submission_id
        structured = await ctx.store.get("structured_extractions", {})

        validations = {}
        for doc_type in structured:
            validations[doc_type] = validate_via_lambda(submission_id, doc_type)

        comparison = compare_via_lambda(submission_id)
        await ctx.store.set("validations", validations)
        await ctx.store.set("comparison", comparison)
        return DocumentValidatedEvent(submission_id=submission_id, validation_results=validations)

    @step
    async def produce_summary(self, ctx: Context, ev: DocumentValidatedEvent) -> StopEvent:
        """Generate final summary using LLM."""
        parsed_texts = await ctx.store.get("parsed_texts", {})
        structured = await ctx.store.get("structured_extractions", {})
        validations = await ctx.store.get("validations", {})
        comparison = await ctx.store.get("comparison", {})
        kb_results = await ctx.store.get("kb_results", {})

        llm = BedrockConverse(model=MODEL_ID, region_name=REGION)

        prompt = f"""You are a KYC document analyst. Summarize the document intake results as JSON.

Structured Extractions (from LlamaExtract): {json.dumps(structured, indent=2, default=str)[:3000]}
Validation Results: {json.dumps(validations, indent=2, default=str)[:1500]}
Cross-Reference: {json.dumps(comparison, indent=2, default=str)[:800]}
KB Matches: {json.dumps(kb_results, indent=2, default=str)[:800]}

Return JSON with:
{{
  "submission_id": "{ev.submission_id}",
  "status": "complete|incomplete|discrepancy",
  "documents_processed": [...list of doc types...],
  "extraction_method": "llamaparse_llamaextract|lambda|mixed",
  "all_valid": true/false,
  "all_consistent": true/false,
  "extracted_fields": {{
    "full_name": "...",
    "date_of_birth": "...",
    "address": "...",
    "document_numbers": [...],
    "employer": "...",
    "income": ...
  }},
  "kb_duplicates_found": true/false,
  "issues": [...]
}}"""

        response = await llm.acomplete(prompt)
        text = response.text
        start = text.find('{')
        end = text.rfind('}') + 1
        if start >= 0 and end > start:
            summary = json.loads(text[start:end])
        else:
            summary = {"status": "error", "raw_response": text[:500]}

        return StopEvent(result=json.dumps(summary))


async def process_kyc_documents(
    submission_id: str,
    document_types: list = None,
    s3_bucket: str = "",
    s3_prefix: str = "kyc-data-extraction/"
) -> str:
    """Entry point for KYC document processing."""
    if document_types is None:
        document_types = ["passport", "utility_bill", "pay_stub"]

    workflow = KYCDocumentWorkflow(timeout=180)
    result = await workflow.run(
        submission_id=submission_id,
        document_types=document_types,
        s3_bucket=s3_bucket,
        s3_prefix=s3_prefix,
    )
    return result
