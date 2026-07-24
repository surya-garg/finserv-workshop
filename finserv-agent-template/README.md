# FinServ AI Agent Development Template

A custom Coder workspace template for developing and deploying AI agents to AWS Bedrock AgentCore in a financial services context.

## Features

- **Multi-Framework Support**: LangChain/LangGraph, LlamaIndex, and Strands Agents
- **AWS Bedrock Integration**: Pre-configured for Bedrock model inference and AgentCore deployment
- **Observability**: Fiddler AI tracing integration with S3 trace upload
- **MCP Servers**: Fiddler GenAI, LangSmith, and LlamaCloud MCP servers for AI-assisted development
- **Claude Code**: Built-in AI pair programming with Bedrock-powered Claude
- **Jupyter Notebooks**: Agent development and testing via notebook workflows
- **Persistent Storage**: EFS-backed home directories for workspace state

## Agent Projects

| Agent | Framework | Purpose |
|-------|-----------|---------|
| Fraud Detection | LangGraph | Transaction monitoring, dispute resolution, SAR filing |
| KYC Document Processing | LlamaIndex | Document extraction, validation, cross-referencing |
| KYC Onboarding | LangGraph | End-to-end KYC workflow orchestration |

## Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `namespace` | Kubernetes namespace | Yes |
| `workspace_image` | Container image | Yes |
| `efs_file_system_id` | EFS filesystem ID | Yes |
| `anthropic_model` | Claude model for development | No |
| `fiddler_api_key_agent` | Fiddler key for agent tracing | No |
| `s3_trace_bucket` | S3 bucket for traces | No |
| `mcp_api_key_fiddler` | Fiddler MCP server key | No |
| `mcp_api_key_langsmith` | LangSmith MCP server key | No |
| `mcp_api_key_llamacloud` | LlamaCloud MCP server key | No |
