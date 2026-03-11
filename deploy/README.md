# HD1D Finance Platform - Centralized Deployment System

This directory contains a centralized deployment system for all services in the HD1D Finance Platform.

## Overview

Instead of maintaining separate `deploy.sh` and `cloudbuild.yaml` files for each service, we use:

1. **One common `cloudbuild.yaml`** - Handles all Docker-based deployments
2. **One universal `deploy.sh`** - Orchestrates deployments for any service
3. **Per-service `deploy.config.yaml`** - Defines service-specific configuration
4. **Per-service `env/` folder** - Contains environment-specific configs (gitignored)

## Quick Start

```bash
# Deploy web frontend to development
./deploy/deploy.sh web dev

# Deploy API to UAT
./deploy/deploy.sh api uat

# Deploy to production
./deploy/deploy.sh looker-ca-langgraph prod

# Preview what would be deployed (dry run)
./deploy/deploy.sh web dev --dry-run

# Initialize environment config files for a service
./deploy/deploy.sh api dev --init-env

# List all available services
./deploy/deploy.sh --list
```

## Environments

The deployment system supports **flexible environment naming**. Any filename in the `env/` folder (without `.yaml` extension) can be used as an environment name.

### Default Environments (with auto project ID)

| Environment | Project ID | Usage |
|-------------|------------|-------|
| `dev` | `hd-onedata-dev` | Development & testing |
| `uat` | `hd-onedata-uat` | User acceptance testing |
| `prod` | `hd-procurement-poc-gemini` | Production |

### Custom Environments

You can create any custom environment by adding a yaml file to `<service>/env/`:

```bash
# Create internal-prod.yaml for internal production
./deploy/deploy.sh web internal-prod --init-env

# Create staging.yaml
./deploy/deploy.sh api staging --init-env
```

**Important:** Custom environments must specify `project_id` in their yaml file or via `--project-id` CLI flag.

## Available Services

| Service | Directory | Description |
|---------|-----------|-------------|
| `web` | `/web` | HD1D Finance Platform Web Frontend |
| `api` | `/api` | HD1D Finance Platform Backend API |
| `looker-ca-langgraph` | `/looker-ca-langgraph` | Looker Conversational Analytics API |
| `aiops-api` | `/aiops-api` | AIOps API |
| `apigee-api` | `/apigee-api` | Apigee API Catalog |
| `access-control-api` | `/access-control-api` | OneAccessControl API |

## Usage

### Basic Deployment

```bash
./deploy/deploy.sh <service-name> <environment>
```

### Options

| Option | Description |
|--------|-------------|
| `--project-id ID` | Override the default project ID |
| `--region REGION` | Override the default region (default: us-central1) |
| `--service-account SA` | Override the service account email |
| `--async` | Submit build without waiting for completion |
| `--dry-run` | Preview deployment without executing |
| `--init-env` | Create env/ folder with template files for service |
| `--list` | List all available services |
| `--help` | Show help message |

### Examples

```bash
# Deploy to development
./deploy/deploy.sh web dev

# Deploy to UAT
./deploy/deploy.sh api uat

# Deploy to production with custom region
./deploy/deploy.sh aiops-api prod --region us-east1

# Deploy using custom environment (e.g., internal-prod.yaml)
./deploy/deploy.sh web internal-prod

# Deploy with a specific service account
./deploy/deploy.sh api prod --service-account custom-sa@project.iam.gserviceaccount.com

# Async deployment (don't wait for completion)
./deploy/deploy.sh web prod --async

# Dry run to see what would be deployed
./deploy/deploy.sh api dev --dry-run

# Deploy to a custom project
./deploy/deploy.sh web dev --project-id my-custom-project

# Initialize environment config files (creates dev, uat, prod templates)
./deploy/deploy.sh api dev --init-env

# Initialize a specific custom environment template
./deploy/deploy.sh web internal-prod --init-env
```

## Configuration Structure

Each service can have:

1. **Base Configuration** (`deploy.config.yaml`) - Common settings for all environments
2. **Environment Configs** (`env/dev.yaml`, `env/uat.yaml`, `env/prod.yaml`) - Environment-specific overrides

```
├── api/
│   ├── deploy.config.yaml   # Base configuration
│   ├── env/
│   │   ├── dev.yaml         # Dev environment config (gitignored)
│   │   ├── uat.yaml         # UAT environment config (gitignored)
│   │   ├── prod.yaml        # Prod environment config (gitignored)
│   │   ├── internal-prod.yaml  # Custom env config (gitignored)
│   │   └── .gitkeep         # Preserves folder in git
│   ├── Dockerfile
│   └── ...
```

## Service Configuration

### Base Configuration (`deploy.config.yaml`)

```yaml
# Service Information
service_name: my-service-name
description: "My Service Description"
repository: hd1d-finance-platform

# Docker Configuration
dockerfile: Dockerfile

# Cloud Run Configuration
port: 8080
memory: 1Gi
cpu: 1
min_instances: 0
max_instances: 10
timeout: 300s
concurrency: 80

# Security & Access
allow_unauthenticated: false
enable_iap: false
no_cpu_throttling: false
session_affinity: false
ingress: all

# Environment Variables (supports ${PROJECT_ID} and ${ENVIRONMENT} placeholders)
env_vars: "KEY1=value1,KEY2=value2"

# Secrets (format: ENV_VAR=secret-name:version)
secrets: "API_KEY=my-secret:latest"
```

### Configuration Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `service_name` | string | required | Cloud Run service name |
| `description` | string | "" | Service description |
| `repository` | string | hd1d-finance-platform | Artifact Registry repository |
| `dockerfile` | string | Dockerfile | Dockerfile path |
| `port` | int | 8080 | Container port |
| `memory` | string | 1Gi | Memory allocation |
| `cpu` | int | 1 | CPU allocation |
| `min_instances` | int | 0 | Minimum instances |
| `max_instances` | int | 10 | Maximum instances |
| `timeout` | string | 300s | Request timeout |
| `concurrency` | int | 80 | Max concurrent requests per instance |
| `allow_unauthenticated` | bool | false | Allow public access |
| `enable_iap` | bool | false | Enable Identity-Aware Proxy |
| `no_cpu_throttling` | bool | false | Disable CPU throttling |
| `session_affinity` | bool | false | Enable session affinity |
| `ingress` | string | all | Ingress setting (all, internal, internal-and-cloud-load-balancing) |
| `env_vars` | string | "" | Environment variables (comma-separated) |
| `secrets` | string | "" | Secret Manager secrets |

### Environment Configuration (`env/<environment>.yaml`)

Environment config files are **gitignored** and can contain sensitive values. They override the base configuration.

**All fields from `deploy.config.yaml` can be overridden in env yaml files.**

```yaml
# =============================================================================
# api - PROD Environment Configuration
# =============================================================================
# This file is gitignored - DO NOT commit sensitive values to git.
# All values here override the base deploy.config.yaml settings.
# =============================================================================

# Project Configuration (optional - defaults based on environment)
# project_id: hd-procurement-poc-gemini

# Service Name (optional - deploy to a different Cloud Run service name)
service_name: my-api-prod

# Service Account (optional - overrides default)
# Use full email format: service-account-name@project-id.iam.gserviceaccount.com
service_account: custom-sa@hd-procurement-poc-gemini.iam.gserviceaccount.com

# Repository (optional - Artifact Registry repository name)
# repository: hd1d-platform

# Dockerfile (optional - path to Dockerfile)
# dockerfile: Dockerfile

# Environment Variables
# Format: KEY=value,KEY2=value2
env_vars: "ENVIRONMENT=prod,PROJECT_ID=hd-procurement-poc-gemini,LOG_LEVEL=warn"

# Secrets (format: ENV_VAR=secret-name:version)
secrets: "API_KEY=api-key-secret:latest,DB_PASSWORD=db-password:latest"

# Override Cloud Run settings for this environment
port: 8080
memory: 2Gi
cpu: 2
min_instances: 2
max_instances: 20
timeout: 300s
concurrency: 80

# Security and access settings
allow_unauthenticated: false
enable_iap: false
no_cpu_throttling: false
session_affinity: false
ingress: all
```

### Configuration Priority

Values are resolved in this order (highest priority first):
1. **CLI flags** (`--service-account`, `--project-id`, `--region`)
2. **Environment config** (`env/<environment>.yaml`)
3. **Base config** (`deploy.config.yaml`)
4. **Default values**

### Environment Variables Merging

Environment variables from both base config and env config are **merged**:
- Base config: `NODE_ENV=production`
- Env config: `LOG_LEVEL=debug,API_URL=https://api.dev.example.com`
- Result: `NODE_ENV=production,LOG_LEVEL=debug,API_URL=https://api.dev.example.com`

## Adding a New Service

1. Create a `deploy.config.yaml` in your service directory:

```yaml
service_name: my-new-service
description: "My New Service"
repository: hd1d-finance-platform
dockerfile: Dockerfile
port: 8080
memory: 1Gi
cpu: 1
min_instances: 0
max_instances: 10
timeout: 300s
concurrency: 80
allow_unauthenticated: false
enable_iap: false
env_vars: "ENVIRONMENT=${ENVIRONMENT}"
```

2. Make sure you have a `Dockerfile` in your service directory

3. Deploy:

```bash
./deploy/deploy.sh my-new-service dev
```

4. (Optional) Initialize environment configs:

```bash
./deploy/deploy.sh my-new-service dev --init-env
```

This creates `my-new-service/env/` folder with template files for each environment.

## Architecture

```
├── deploy/
│   ├── cloudbuild.yaml      # Common Cloud Build configuration
│   ├── deploy.sh            # Universal deployment script
│   └── README.md            # This file
├── web/
│   ├── deploy.config.yaml   # Web service config
│   ├── env/                 # Environment configs (gitignored)
│   │   ├── dev.yaml
│   │   ├── uat.yaml
│   │   ├── prod.yaml
│   │   └── .gitkeep
│   ├── Dockerfile
│   └── ...
├── api/
│   ├── deploy.config.yaml   # API service config
│   ├── env/                 # Environment configs (gitignored)
│   │   ├── dev.yaml
│   │   ├── uat.yaml
│   │   ├── prod.yaml
│   │   └── .gitkeep
│   ├── Dockerfile
│   └── ...
└── ...
```

## Troubleshooting

### Authentication Error

```bash
gcloud auth login
gcloud auth application-default login
```

### Permission Denied

Make sure the service account has the required permissions:
- Cloud Build Editor
- Cloud Run Admin
- Artifact Registry Writer
- Service Account User

### Build Fails

Check Cloud Build logs:
```bash
gcloud builds list --project=<project-id> --limit=5
gcloud builds describe <build-id> --project=<project-id>
```

## Legacy Deploy Scripts

The individual `deploy.sh` scripts in each service directory are kept for backward compatibility but are deprecated. Please use the centralized deployment system.

## Support

For issues or questions, contact the platform team.
