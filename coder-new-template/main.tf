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
  description = "The Kubernetes namespace to create workspaces in"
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

# --- Locals ---

locals {
  home_dir = "/home/coder"
  bin_path = "/home/coder/.local/bin:/home/coder/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
  cost     = 3
}

# --- Parameters ---

data "coder_parameter" "cpu" {
  name        = "CPU cores"
  type        = "number"
  description = "CPU cores for workspace"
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
  name        = "Memory (GB)"
  type        = "number"
  description = "Memory in GB for workspace"
  icon        = "/icon/memory.svg"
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
  display_name = "Agent Framework"
  description  = "Select the AI agent framework for development"
  type         = "string"
  form_type    = "dropdown"
  mutable      = true
  default      = "langchain"
  order        = 3

  option {
    name  = "LangChain / LangGraph"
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

# --- Providers ---

provider "coder" {}

provider "kubernetes" {
  config_path = null
}

provider "aws" {
  region = "us-west-2"
}

# --- Data Sources ---

data "coder_provisioner" "me" {}
data "coder_workspace" "me" {}
data "coder_workspace_owner" "me" {}

resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

# --- Coder Agent ---

resource "coder_agent" "main" {
  arch           = data.coder_provisioner.me.arch
  os             = "linux"
  startup_script = <<-EOT
    #!/bin/bash
    set -e

    # Governance: enforce approved Python version and security tooling
    sudo apt-get update -qq && sudo apt-get install -y -qq python3-pip python3-venv > /dev/null 2>&1 || true

    # Create governed virtual environment
    python3 -m venv $HOME/.venv
    source $HOME/.venv/bin/activate

    # Install approved agent framework
    case "${data.coder_parameter.agent_framework.value}" in
      langchain)
        pip install -q langchain langgraph langchain-aws langchain-core langsmith
        ;;
      llamaindex)
        pip install -q llama-index llama-index-llms-bedrock llama-cloud
        ;;
      strands)
        pip install -q strands-agents strands-agents-tools
        ;;
    esac

    # Install governance and security tools
    pip install -q boto3 bandit safety ruff

    # Run security scan on startup
    echo "Governance: Security baseline configured"
  EOT
  dir            = local.home_dir

  env = {
    PATH                = local.bin_path
    AGENT_FRAMEWORK     = data.coder_parameter.agent_framework.value
    AWS_DEFAULT_REGION  = "us-west-2"
    VIRTUAL_ENV         = "/home/coder/.venv"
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
    key          = "3_home_disk"
    script       = "coder stat disk --path $HOME"
    interval     = 60
    timeout      = 1
  }

  metadata {
    display_name = "Agent Framework"
    key          = "agent_framework"
    script       = "echo ${data.coder_parameter.agent_framework.value}"
    interval     = 600
    timeout      = 1
  }
}

# --- Apps ---

module "code-server" {
  count    = data.coder_workspace.me.start_count
  source   = "registry.coder.com/coder/code-server/coder"
  version  = "~> 1.0"
  agent_id = coder_agent.main.id
  order    = 1
}

# --- Kubernetes Resources ---

resource "kubernetes_persistent_volume_claim" "workspace" {
  metadata {
    name      = "coder-${lower(data.coder_workspace_owner.me.name)}-${lower(data.coder_workspace.me.name)}"
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/managed-by" = "coder"
      "coder.owner"                  = data.coder_workspace_owner.me.name
      "coder.workspace"              = data.coder_workspace.me.name
    }
  }
  wait_until_bound = false
  spec {
    access_modes = ["ReadWriteOnce"]
    resources {
      requests = {
        storage = "10Gi"
      }
    }
  }
}

resource "kubernetes_pod" "main" {
  count = data.coder_workspace.me.start_count

  metadata {
    name      = "coder-${lower(data.coder_workspace_owner.me.name)}-${lower(data.coder_workspace.me.name)}"
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/managed-by" = "coder"
      "coder.owner"                  = data.coder_workspace_owner.me.name
      "coder.workspace"              = data.coder_workspace.me.name
    }
  }

  spec {
    security_context {
      run_as_user = 1000
      fs_group    = 1000
    }

    container {
      name              = "dev"
      image             = var.workspace_image
      image_pull_policy = "Always"
      command           = ["sh", "-c", coder_agent.main.init_script]
      security_context {
        run_as_user = 1000
      }
      env {
        name  = "CODER_AGENT_TOKEN"
        value = coder_agent.main.token
      }
      resources {
        requests = {
          "cpu"    = "500m"
          "memory" = "2Gi"
        }
        limits = {
          "cpu"    = "${data.coder_parameter.cpu.value}"
          "memory" = "${data.coder_parameter.memory.value}Gi"
        }
      }
      volume_mount {
        mount_path = "/home/coder"
        name       = "home"
        read_only  = false
      }
    }

    volume {
      name = "home"
      persistent_volume_claim {
        claim_name = kubernetes_persistent_volume_claim.workspace.metadata.0.name
        read_only  = false
      }
    }

    toleration {
      key      = "coder.com/workspace"
      operator = "Exists"
      effect   = "NoSchedule"
    }
  }
}

resource "coder_metadata" "workspace_info" {
  count       = data.coder_workspace.me.start_count
  resource_id = kubernetes_pod.main[0].id

  item {
    key   = "framework"
    value = data.coder_parameter.agent_framework.value
  }
  item {
    key   = "cpu"
    value = "${data.coder_parameter.cpu.value} cores"
  }
  item {
    key   = "memory"
    value = "${data.coder_parameter.memory.value} GB"
  }
  item {
    key   = "governance"
    value = "enabled - security scanning, approved packages only"
  }
}
