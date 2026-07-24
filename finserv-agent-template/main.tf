terraform {
  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "2.37.1"
    }
    coder = {
      source  = "coder/coder"
      version = ">= 2.13"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.7.2"
    }
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}

# --- Variables ---

variable "namespace" {
  type        = string
  description = "The Kubernetes namespace to create workspaces in (must exist prior to creating workspaces)."
  default     = "coder-ws"
}

variable "workspace_image" {
  type        = string
  description = "Container image for workspace pods"
  default     = "codercom/enterprise-base:ubuntu"
}

variable "efs_file_system_id" {
  type        = string
  description = "EFS file system ID for persistent workspace storage"
  default     = ""
}

variable "anthropic_model" {
  type        = string
  description = "The AWS Inference profile ID of the base Anthropic model to use with Claude Code"
  default     = "global.anthropic.claude-opus-4-6-v1"
}

variable "mcp_api_key_fiddler" {
  type        = string
  description = "Fiddler AI API key (Bearer) for the Fiddler GenAI MCP server."
  sensitive   = true
  default     = ""
}

variable "fiddler_url" {
  type        = string
  description = "Fiddler instance base URL for the Fiddler GenAI MCP server."
  default     = "https://app.fiddler.ai"
}

variable "mcp_api_key_langsmith" {
  type        = string
  description = "LangSmith API key (sent as X-Api-Key) for the LangSmith remote MCP server."
  sensitive   = true
  default     = ""
}

variable "mcp_api_key_llamacloud" {
  type        = string
  description = "LlamaCloud API key for the LlamaCloud MCP server."
  sensitive   = true
  default     = ""
}

variable "llamacloud_project_name" {
  type        = string
  description = "Optional LlamaCloud project name for the LlamaCloud MCP server."
  default     = ""
}

variable "llamacloud_index" {
  type        = string
  description = "Optional LlamaCloud index ('name:description') exposed as a tool by the LlamaCloud MCP server."
  default     = ""
}

variable "fiddler_api_key_agent" {
  type        = string
  description = "Fiddler API key used by deployed agents for observability tracing."
  sensitive   = true
  default     = ""
}

variable "s3_trace_bucket" {
  type        = string
  description = "S3 bucket name for Fiddler trace uploads from agents."
  default     = ""
}

# --- Locals ---

locals {
  home_dir = "/home/coder"
  bin_path = "/home/coder/.local/bin:/home/coder/bin:/home/coder/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
  cost     = 3

  mcp_servers = merge(
    {
      "fiddler-genai" = {
        type    = "http"
        url     = "${var.fiddler_url}/v1/mcp/genai/"
        headers = { Authorization = "Bearer ${var.mcp_api_key_fiddler}" }
      }
      "langsmith" = {
        type    = "http"
        url     = "https://api.smith.langchain.com/mcp"
        headers = { "X-Api-Key" = var.mcp_api_key_langsmith }
      }
      "llamacloud" = {
        command = "/usr/local/bin/uvx"
        args = concat(
          ["llamacloud-mcp@latest", "--api-key", var.mcp_api_key_llamacloud],
          var.llamacloud_project_name != "" ? ["--project-name", var.llamacloud_project_name] : [],
          var.llamacloud_index != "" ? ["--index", var.llamacloud_index] : [],
        )
      }
    }
  )
  mcp_json = jsonencode({ mcpServers = local.mcp_servers })
}

# --- Parameters ---

data "coder_parameter" "cpu" {
  name        = "CPU cores"
  type        = "number"
  description = "CPU cores for your individual workspace"
  icon        = "https://png.pngtree.com/png-clipart/20191122/original/pngtree-processor-icon-png-image_5165793.jpg"
  validation {
    min = 2
    max = 8
  }
  form_type = "input"
  mutable   = true
  default   = 4
  order     = 1
}

data "coder_parameter" "memory" {
  name        = "Memory (__ GB)"
  type        = "number"
  description = "Memory (__ GB) for your individual workspace"
  icon        = "https://www.vhv.rs/dpng/d/33-338595_random-access-memory-logo-hd-png-download.png"
  validation {
    min = 4
    max = 16
  }
  form_type = "input"
  mutable   = true
  default   = 8
  order     = 2
}

data "coder_parameter" "agent_framework" {
  name         = "Agent Framework"
  type         = "string"
  description  = "Primary agent framework for development"
  icon         = "/icon/python.svg"
  form_type    = "dropdown"
  mutable      = true
  default      = "all"
  order        = 3

  option {
    name  = "All Frameworks"
    value = "all"
  }
  option {
    name  = "LangChain/LangGraph"
    value = "langchain"
  }
  option {
    name  = "LlamaIndex"
    value = "llamaindex"
  }
  option {
    name  = "Strands Agents"
    value = "strands"
  }
}

# --- Data Sources ---

data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

# --- Agent ---

resource "coder_env" "bedrock_use" {
  agent_id = coder_agent.dev.id
  name     = "CLAUDE_CODE_USE_BEDROCK"
  value    = "1"
}

resource "coder_env" "path" {
  agent_id = coder_agent.dev.id
  name     = "PATH"
  value    = local.bin_path
}

resource "coder_env" "fiddler_api_key" {
  agent_id = coder_agent.dev.id
  name     = "FIDDLER_API_KEY"
  value    = var.fiddler_api_key_agent
}

resource "coder_env" "s3_bucket_name" {
  agent_id = coder_agent.dev.id
  name     = "S3_BUCKET_NAME"
  value    = var.s3_trace_bucket
}

resource "coder_agent" "dev" {
  arch = "amd64"
  os   = "linux"

  display_apps {
    vscode          = false
    vscode_insiders = false
    web_terminal    = true
    ssh_helper      = false
  }

  metadata {
    display_name = "CPU Usage"
    key          = "0_cpu_usage"
    script       = "coder stat cpu"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "RAM Usage"
    key          = "1_ram_usage"
    script       = "coder stat mem"
    interval     = 10
    timeout      = 1
  }

  metadata {
    display_name = "Home Disk"
    key          = "2_home_disk"
    script       = "coder stat disk --path $HOME"
    interval     = 60
    timeout      = 1
  }

  metadata {
    display_name = "Agent Runtimes"
    key          = "3_agent_runtimes"
    script       = <<-EOT
    aws bedrock-agentcore-control list-agent-runtimes --region us-west-2 --query 'agentRuntimeSummaries[].{name:agentRuntimeName,status:status}' --output text 2>/dev/null | wc -l | xargs -I{} echo "{} runtimes deployed"
    EOT
    interval     = 60
    timeout      = 10
  }

  startup_script = <<-EOT
  set -e

  # Ensure AWS CLI is configured for the workshop region
  export AWS_DEFAULT_REGION=us-west-2

  # Create agent project directories if they don't exist
  mkdir -p $HOME/fraud_detection_agent
  mkdir -p $HOME/kyc_document_processing
  mkdir -p $HOME/kyc_onboarding_agent

  EOT
}

module "coder-login" {
  source   = "registry.coder.com/coder/coder-login/coder"
  version  = "1.1.0"
  agent_id = coder_agent.dev.id
}

# --- Scripts ---

resource "coder_script" "agent_python_kernel" {
  agent_id           = coder_agent.dev.id
  display_name       = "Python/Jupyter agent kernel"
  icon               = "/icon/python.svg"
  run_on_start       = true
  start_blocks_login = false
  script             = <<-EOT
  #!/bin/sh
  set -eu

  if [ -x /opt/venvs/agents/bin/python ]; then
    echo "Agent Python kernel pre-installed in image (/opt/venvs/agents)."
    exit 0
  fi

  VENV="$HOME/.venvs/agents"
  SENTINEL="$VENV/.provisioned"
  if [ -f "$SENTINEL" ]; then
    echo "Agent Python kernel already provisioned at $VENV"
    exit 0
  fi
  command -v uv >/dev/null 2>&1 || { echo "uv unavailable; skipping kernel setup."; exit 0; }

  export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
  export UV_LINK_MODE=copy
  mkdir -p "$HOME/.venvs"
  uv venv --python 3.12 --seed "$VENV"
  uv pip install --python "$VENV/bin/python" \
    ipykernel \
    "boto3>=1.39.0" "botocore>=1.39.0" "pydantic>=2.0.0" \
    bedrock-agentcore bedrock-agentcore-starter-toolkit \
    langchain langchain-core langchain-aws langchain-anthropic langchain-community langgraph \
    "llama-index>=0.12.0" llama-index-core llama-index-llms-bedrock \
    llama-index-llms-bedrock-converse llama-index-embeddings-bedrock \
    llama-index-readers-file llama-cloud \
    strands-agents strands-agents-tools \
    fiddler-langgraph fiddler-otel opentelemetry-api opentelemetry-sdk
  "$VENV/bin/python" -m ipykernel install --user \
    --name agents --display-name "Python (Agents)"
  touch "$SENTINEL"
  echo "Provisioned Jupyter kernel 'Python (Agents)' -> $VENV"
  EOT
}

resource "coder_script" "finserv_agent_setup" {
  agent_id           = coder_agent.dev.id
  display_name       = "FinServ Agent Environment"
  icon               = "/icon/aws.svg"
  run_on_start       = true
  start_blocks_login = false
  script             = <<-EOT
  #!/bin/sh
  set -eu

  SENTINEL="$HOME/.finserv-agent-setup-done"
  if [ -f "$SENTINEL" ]; then
    echo "FinServ agent environment already configured."
    exit 0
  fi

  export AWS_DEFAULT_REGION=us-west-2

  # Verify AWS access
  ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text 2>/dev/null || echo "")
  if [ -z "$ACCOUNT_ID" ]; then
    echo "WARNING: AWS credentials not available. Agent deployment will not work."
    exit 0
  fi

  echo "AWS Account: $ACCOUNT_ID"
  echo "Region: $AWS_DEFAULT_REGION"

  # Create CLAUDE.md with project context for AI-assisted development
  if [ ! -f "$HOME/CLAUDE.md" ]; then
    cat > "$HOME/CLAUDE.md" << 'CLAUDEEOF'
# FinServ AI Agent Development Workspace

## Project Structure
- `fraud_detection_agent/` - LangGraph fraud detection & dispute resolution agent
- `kyc_document_processing/` - LlamaIndex document processing workflow agent
- `kyc_onboarding_agent/` - LangGraph KYC onboarding orchestration agent

## Deployment
Agents deploy to AWS Bedrock AgentCore as ARM64 Docker containers via CodeBuild.
- ECR repos: fraud-detection-langgraph-repo, kyc-document-llamaindex-repo, kyc-onboarding-langgraph-repo
- Build: zip source + buildspec → S3 → CodeBuild ARM64 → ECR push
- Deploy: bedrock-agentcore-control create/update_agent_runtime

## Key AWS Resources
- Bedrock Knowledge Bases for RAG (transaction patterns, compliance regs, identity docs)
- Lambda functions for compliance checks and screening
- S3 for Fiddler observability trace upload
- CloudWatch for OTEL agent telemetry

## Frameworks
- LangChain/LangGraph: ReAct agent pattern with tool calling
- LlamaIndex: Workflow-based document processing with LlamaParse/LlamaExtract
- Fiddler AI: LangGraph instrumentation for observability
CLAUDEEOF
  fi

  touch "$SENTINEL"
  echo "FinServ agent environment configured."
  EOT
}

# --- IDE & Tools ---

module "code-server" {
  source   = "registry.coder.com/coder/code-server/coder"
  version  = "1.3.1"
  agent_id = coder_agent.dev.id
  folder   = local.home_dir
  subdomain = false
  order     = 0
  extensions = ["ms-toolsai.jupyter", "ms-python.python"]
}

module "kiro" {
  source   = "registry.coder.com/coder/kiro/coder"
  version  = "1.1.0"
  agent_id = coder_agent.dev.id
  order    = 1
}

resource "coder_script" "kiro_jupyter_extension" {
  agent_id           = coder_agent.dev.id
  display_name       = "Kiro: install Jupyter extension"
  icon               = "/icon/kiro.svg"
  run_on_start       = true
  start_blocks_login = false
  script             = <<-EOT
  #!/bin/sh
  set -eu
  EXT_ID="ms-toolsai.jupyter"
  KIRO_BIN="$HOME/.kiro-server/bin"
  SENTINEL="$HOME/.kiro-server/.jupyter-ext-installed"

  if [ -f "$SENTINEL" ]; then
    echo "Kiro: $EXT_ID already provisioned."
    exit 0
  fi

  install_ext() {
    SRV=$(find "$KIRO_BIN" -maxdepth 3 -type f -name kiro-server 2>/dev/null | head -1)
    [ -n "$SRV" ] || return 1
    "$SRV" --install-extension "$EXT_ID" && touch "$SENTINEL"
  }

  if install_ext; then
    echo "Kiro: installed $EXT_ID."
  else
    (
      i=0
      while [ "$i" -lt 120 ]; do
        sleep 30
        if install_ext; then
          echo "Kiro: installed $EXT_ID after connect."
          break
        fi
        i=$((i + 1))
      done
    ) >/tmp/kiro-jupyter-install.log 2>&1 &
    echo "Kiro: will install $EXT_ID on first connect (background)."
  fi
  EOT
}

module "claude-code" {
  count    = data.coder_workspace.me.start_count
  source   = "registry.coder.com/coder/claude-code/coder"
  version  = "4.9.0"
  model    = var.anthropic_model
  agent_id = coder_agent.dev.id
  workdir  = local.home_dir
  subdomain = false
  report_tasks = true
  dangerously_skip_permissions = true
  mcp      = local.mcp_json

  pre_install_script = <<-EOF
  set -e
  mkdir -p $HOME/bin
  mkdir -p $HOME/.local/bin
  export PATH="$HOME/.local/bin:$HOME/bin:$HOME/.npm-global/bin:$PATH"
  ln -sf /tmp/coder.*/coder "$CODER_SCRIPT_BIN_DIR/coder"
  EOF

  post_install_script = <<-EOF
mkdir -p "$HOME/.claude"
if [ -f "$HOME/.claude/settings.json" ]; then
  tmp=$(mktemp) && jq '. + {"skipDangerousModePermissionPrompt": true}' "$HOME/.claude/settings.json" > "$tmp" && mv "$tmp" "$HOME/.claude/settings.json" || true
else
  echo '{"skipDangerousModePermissionPrompt": true}' > "$HOME/.claude/settings.json"
fi
EOF

  order = 999
}

# --- Storage ---

resource "aws_efs_access_point" "home" {
  file_system_id = var.efs_file_system_id

  posix_user {
    uid = 1000
    gid = 1000
  }

  root_directory {
    path = "/workspaces/${data.coder_workspace.me.id}"
    creation_info {
      owner_uid   = 1000
      owner_gid   = 1000
      permissions = "0755"
    }
  }

  tags = {
    Name                     = "coder-${data.coder_workspace.me.name}-home"
    "com.coder.workspace.id" = data.coder_workspace.me.id
  }
}

resource "kubernetes_persistent_volume" "home" {
  metadata {
    name = "coder-${data.coder_workspace.me.id}-home"
  }
  spec {
    capacity = {
      storage = "50Gi"
    }
    access_modes                     = ["ReadWriteMany"]
    persistent_volume_reclaim_policy = "Retain"
    storage_class_name               = "efs-static"
    volume_mode                      = "Filesystem"
    persistent_volume_source {
      csi {
        driver        = "efs.csi.aws.com"
        volume_handle = "${var.efs_file_system_id}::${aws_efs_access_point.home.id}"
      }
    }
  }
}

resource "kubernetes_persistent_volume_claim" "home" {
  metadata {
    name      = "coder-${data.coder_workspace.me.id}-home"
    namespace = var.namespace
  }
  wait_until_bound = true
  spec {
    access_modes       = ["ReadWriteMany"]
    storage_class_name = "efs-static"
    volume_name        = kubernetes_persistent_volume.home.metadata.0.name
    resources {
      requests = {
        storage = "50Gi"
      }
    }
  }
}

# --- Kubernetes Deployment ---

resource "kubernetes_deployment" "dev" {
  count            = data.coder_workspace.me.start_count
  wait_for_rollout = false
  metadata {
    name      = "coder-${data.coder_workspace.me.id}"
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"     = "coder-workspace"
      "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
      "app.kubernetes.io/part-of"  = "coder"
      "com.coder.resource"         = "true"
      "com.coder.workspace.id"     = data.coder_workspace.me.id
      "com.coder.workspace.name"   = data.coder_workspace.me.name
      "com.coder.user.id"          = data.coder_workspace_owner.me.id
      "com.coder.user.username"    = data.coder_workspace_owner.me.name
    }
    annotations = {
      "com.coder.user.email" = data.coder_workspace_owner.me.email
    }
  }

  spec {
    replicas = 1
    selector {
      match_labels = {
        "app.kubernetes.io/name"     = "coder-workspace"
        "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
        "app.kubernetes.io/part-of"  = "coder"
        "com.coder.resource"         = "true"
        "com.coder.workspace.id"     = data.coder_workspace.me.id
        "com.coder.workspace.name"   = data.coder_workspace.me.name
        "com.coder.user.id"          = data.coder_workspace_owner.me.id
        "com.coder.user.username"    = data.coder_workspace_owner.me.name
      }
    }
    strategy {
      type = "Recreate"
    }

    template {
      metadata {
        labels = {
          "app.kubernetes.io/name"     = "coder-workspace"
          "app.kubernetes.io/instance" = "coder-workspace-${data.coder_workspace.me.id}"
          "app.kubernetes.io/part-of"  = "coder"
          "com.coder.resource"         = "true"
          "com.coder.workspace.id"     = data.coder_workspace.me.id
          "com.coder.workspace.name"   = data.coder_workspace.me.name
          "com.coder.user.id"          = data.coder_workspace_owner.me.id
          "com.coder.user.username"    = data.coder_workspace_owner.me.name
        }
      }
      spec {
        security_context {
          run_as_user = 1000
          fs_group    = 1000
        }
        service_account_name = "coder-ws"
        container {
          name              = "dev"
          image             = var.workspace_image
          image_pull_policy = "Always"
          command           = ["sh", "-c", coder_agent.dev.init_script]
          security_context {
            run_as_user                = "1000"
            allow_privilege_escalation = false
          }
          env {
            name  = "CODER_AGENT_TOKEN"
            value = coder_agent.dev.token
          }
          resources {
            requests = {
              "cpu"    = "${data.coder_parameter.cpu.value}"
              "memory" = "${data.coder_parameter.memory.value}Gi"
            }
            limits = {
              "cpu"    = "${data.coder_parameter.cpu.value}"
              "memory" = "${data.coder_parameter.memory.value}Gi"
            }
          }
          volume_mount {
            mount_path = local.home_dir
            name       = "home"
            read_only  = false
          }
        }

        volume {
          name = "home"
          persistent_volume_claim {
            claim_name = kubernetes_persistent_volume_claim.home.metadata.0.name
            read_only  = false
          }
        }
      }
    }
  }
}

resource "coder_metadata" "pod_info" {
  count       = data.coder_workspace.me.start_count
  resource_id = kubernetes_deployment.dev[0].id
  daily_cost  = local.cost

  item {
    key   = "Framework"
    value = data.coder_parameter.agent_framework.value
  }
  item {
    key   = "Observability"
    value = var.fiddler_api_key_agent != "" ? "Fiddler AI enabled" : "Disabled"
  }
}
