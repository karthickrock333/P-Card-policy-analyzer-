#!/bin/bash
# =============================================================================
# Universal Deployment Script for HD1D Platform
# =============================================================================
# This script deploys any service using a standardized configuration approach.
# Each service has its own config.yaml file that defines deployment parameters.
#
# Configuration Structure:
#   <service>/deploy.config.yaml     - Base service configuration
#   <service>/env/<environment>.yaml - Environment-specific overrides
#
# Environment names are flexible - any name that matches a yaml file in env/
# folder will work. Common environments: dev, uat, prod, staging, internal-prod
#
# The env/*.yaml files are gitignored and can override ANY field from
# deploy.config.yaml, including:
#   - project_id: GCP project ID (required for custom environments)
#   - service_name: Override Cloud Run service name per environment
#   - service_account: Custom service account email
#   - repository: Artifact Registry repository name
#   - dockerfile: Path to Dockerfile
#   - port, memory, cpu, min_instances, max_instances, timeout, concurrency
#   - allow_unauthenticated, enable_iap, no_cpu_throttling, session_affinity, ingress
#   - env_vars: Environment-specific variables (merged with base)
#   - secrets: Environment-specific secrets (merged with base)
#   - build_args: Docker build-time variables (merged with base)
#
# Usage:
#   ./deploy/deploy.sh <service-name> <environment> [options]
#
# Examples:
#   ./deploy/deploy.sh web dev
#   ./deploy/deploy.sh api uat
#   ./deploy/deploy.sh web internal-prod
#   ./deploy/deploy.sh looker-ca-langgraph prod
# =============================================================================

set -e

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="$(dirname "$SCRIPT_DIR")"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# =============================================================================
# Helper Functions
# =============================================================================

log_info() {
  echo -e "${BLUE}ℹ️  $1${NC}"
}

log_success() {
  echo -e "${GREEN}✅ $1${NC}"
}

log_warning() {
  echo -e "${YELLOW}⚠️  $1${NC}"
}

log_error() {
  echo -e "${RED}❌ $1${NC}"
}

# Parse YAML function (simple parser for flat YAML)
parse_yaml() {
  local yaml_file=$1
  local prefix=$2
  local s='[[:space:]]*'
  local w='[a-zA-Z0-9_]*'
  sed -ne "s|^\($s\)\($w\)$s:$s\"\(.*\)\"$s\$|\1$prefix\2=\"\3\"|p" \
      -e "s|^\($s\)\($w\)$s:$s\(.*\)$s\$|\1$prefix\2=\"\3\"|p" "$yaml_file"
}

# Load config from YAML file
load_config() {
  local config_file=$1
  if [ -f "$config_file" ]; then
    eval $(parse_yaml "$config_file" "CONFIG_")
    return 0
  else
    return 1
  fi
}

# Load environment-specific config (overrides base config)
load_env_config() {
  local env_file=$1
  if [ -f "$env_file" ]; then
    log_info "Loading environment config from $env_file"
    eval $(parse_yaml "$env_file" "ENV_")
    return 0
  else
    return 1
  fi
}

# Get environment-specific project ID (for well-known environments)
# Custom environments must specify project_id in their env yaml file
get_default_project_id() {
  local env=$1
  case $env in
    dev|DEV)
      echo "hd-onedata-dev"
      ;;
    uat|UAT)
      echo "hd-onedata-uat"
      ;;
    prod|PROD|production)
      echo "hd-procurement-poc-gemini"
      ;;
    *)
      # Custom environments - no default project
      echo ""
      ;;
  esac
}

# List available environments for a service
list_service_environments() {
  local env_dir=$1
  local envs=""
  if [ -d "$env_dir" ]; then
    for env_file in "$env_dir"/*.yaml; do
      if [ -f "$env_file" ]; then
        env_name=$(basename "$env_file" .yaml)
        envs="$envs$env_name "
      fi
    done
  fi
  echo "$envs"
}

# Check if Artifact Registry repository exists, create if not
ensure_repository_exists() {
  local project_id=$1
  local region=$2
  local repository=$3
  
  log_info "Checking Artifact Registry repository: $repository"
  
  # Check if repository exists
  if gcloud artifacts repositories describe "$repository" \
      --location="$region" \
      --project="$project_id" &>/dev/null; then
    log_success "Repository '$repository' exists"
  else
    log_warning "Repository '$repository' not found, creating..."
    gcloud artifacts repositories create "$repository" \
      --repository-format=docker \
      --location="$region" \
      --project="$project_id" \
      --description="HD1D Platform Docker images"
    log_success "Repository '$repository' created"
  fi
}

# Display usage
usage() {
  echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo -e "${CYAN}  HD1D Platform - Universal Deployment Script${NC}"
  echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo ""
  echo -e "${BLUE}Usage:${NC}"
  echo "  ./deploy/deploy.sh <service-name> <environment> [options]"
  echo ""
  echo -e "${BLUE}Arguments:${NC}"
  echo "  service-name    Name of the service directory (e.g., web, api, aiops-api)"
  echo "  environment     Environment name matching <service>/env/<environment>.yaml"
  echo "                  Common: dev, uat, prod, staging, internal-prod, etc."
  echo ""
  echo -e "${BLUE}Options:${NC}"
  echo "  --project-id ID        Override the default project ID"
  echo "  --region REGION        Override the default region"
  echo "  --service-account SA   Override the service account email"
  echo "  --async                Submit build without waiting"
  echo "  --dry-run              Show what would be deployed without executing"
  echo "  --init-env             Create env/ folder with template files for service"
  echo "  --help                 Show this help message"
  echo ""
  echo -e "${BLUE}Configuration Files:${NC}"
  echo "  <service>/deploy.config.yaml         Base service configuration"
  echo "  <service>/env/<environment>.yaml     Environment-specific config (gitignored)"
  echo ""
  echo -e "${BLUE}Environment Naming:${NC}"
  echo "  Any filename in env/ folder works: dev.yaml, prod.yaml, internal-prod.yaml, etc."
  echo "  For custom environments, specify project_id in the yaml file or use --project-id"
  echo ""
  echo -e "${BLUE}Available Services:${NC}"
  # List all directories with deploy.config.yaml
  for config in "$WORKSPACE_ROOT"/*/deploy.config.yaml; do
    if [ -f "$config" ]; then
      service_dir=$(dirname "$config")
      service_name=$(basename "$service_dir")
      # Get service description from config
      desc=$(grep "^description:" "$config" 2>/dev/null | cut -d: -f2- | sed 's/^[[:space:]]*//' | tr -d '"')
      printf "  %-25s %s\n" "$service_name" "$desc"
    fi
  done
  echo ""
  echo -e "${BLUE}Default Environments (with auto project ID):${NC}"
  echo "  dev     Development environment (hd-onedata-dev)"
  echo "  uat     UAT environment (hd-onedata-uat)"
  echo "  prod    Production environment (hd-procurement-poc-gemini)"
  echo ""
  echo -e "${BLUE}Examples:${NC}"
  echo "  ./deploy/deploy.sh web dev                   # Deploy web to development"
  echo "  ./deploy/deploy.sh api uat                   # Deploy api to UAT"
  echo "  ./deploy/deploy.sh aiops-api prod            # Deploy aiops-api to production"
  echo "  ./deploy/deploy.sh web internal-prod         # Deploy web using internal-prod.yaml"
  echo "  ./deploy/deploy.sh web dev --dry-run         # Preview deployment"
  echo "  ./deploy/deploy.sh api dev --init-env        # Create env/ templates for api"
  echo "  ./deploy/deploy.sh web custom --init-env     # Create custom.yaml template"
  echo ""
  exit 0
}

# List available services
list_services() {
  echo -e "${BLUE}Available Services:${NC}"
  echo ""
  for config in "$WORKSPACE_ROOT"/*/deploy.config.yaml; do
    if [ -f "$config" ]; then
      service_dir=$(dirname "$config")
      service_name=$(basename "$service_dir")
      load_config "$config"
      echo -e "  ${GREEN}$service_name${NC}"
      echo "    Service: ${CONFIG_service_name:-N/A}"
      echo "    Port: ${CONFIG_port:-8080}"
      echo "    Memory: ${CONFIG_memory:-1Gi}"
      # Check for env configs - list all yaml files
      env_dir="$service_dir/env"
      envs=$(list_service_environments "$env_dir")
      [ -n "$envs" ] && echo "    Env Configs: $envs"
      echo ""
    fi
  done
}

# Initialize env folder for a service
init_env_folder() {
  local service_dir=$1
  local service_name=$2
  local target_env=$3  # Optional: specific environment to create
  local env_dir="$service_dir/env"
  
  mkdir -p "$env_dir"
  
  # Determine which environments to create
  local environments="dev uat prod"
  if [ -n "$target_env" ]; then
    environments="$target_env"
  else
    # Check if any files exist
    if [ -d "$env_dir" ] && ls "$env_dir"/*.yaml 1>/dev/null 2>&1; then
      log_warning "Environment folder already has files: $env_dir"
      read -p "Do you want to create/overwrite template files? (y/N) " -n 1 -r
      echo
      if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        log_info "Skipping env folder initialization"
        return 0
      fi
    fi
  fi
  
  # Create template for each environment
  for env in $environments; do
    local project_id=$(get_default_project_id "$env")
    local env_file="$env_dir/${env}.yaml"
    
    # Check if file exists when creating a specific env
    if [ -n "$target_env" ] && [ -f "$env_file" ]; then
      log_warning "File already exists: $env_file"
      read -p "Do you want to overwrite it? (y/N) " -n 1 -r
      echo
      if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        log_info "Skipping $env_file"
        continue
      fi
    fi
    
    cat > "$env_file" << EOF
# =============================================================================
# ${service_name} - ${env^^} Environment Configuration
# =============================================================================
# This file contains environment-specific settings for ${env^^} deployments.
# This file is gitignored - DO NOT commit sensitive values to git.
#
# All values here override the base deploy.config.yaml settings.
# =============================================================================

# Project Configuration (REQUIRED for custom environments, optional for dev/uat/prod)
project_id: ${project_id:-your-gcp-project-id}

# Service Name (optional - overrides base config)
# Use this to deploy to a different Cloud Run service name per environment
# service_name: my-service-${env}

# Service Account (optional - overrides default)
# Use full email format: service-account-name@project-id.iam.gserviceaccount.com
# service_account: custom-sa@${project_id}.iam.gserviceaccount.com

# Repository (optional - Artifact Registry repository name)
# repository: hd1d-platform

# Dockerfile (optional - path to Dockerfile)
# dockerfile: Dockerfile

# Build Arguments (for Docker build-time variables, e.g., VITE_* for frontend)
# Format: KEY=value,KEY2=value2
# These are passed as --build-arg to Docker and baked into the image at build time
# build_args: "VITE_API_URL=https://api.example.com,VITE_ENV=${env}"

# Environment Variables (runtime - passed to Cloud Run)
# Format: KEY=value,KEY2=value2
# Use commas to separate multiple variables
env_vars: "ENVIRONMENT=${env},PROJECT_ID=${project_id}"

# Secrets (format: ENV_VAR=secret-name:version)
# secrets: "API_KEY=api-key-secret:latest,DB_PASSWORD=db-password:latest"

# Optional: Override Cloud Run settings for this environment
# port: 8080
# memory: 2Gi
# cpu: 2
# min_instances: 1
# max_instances: 20
# timeout: 300s
# concurrency: 80

# Optional: Security and access settings
# allow_unauthenticated: false
# enable_iap: false
# no_cpu_throttling: false
# session_affinity: false
# ingress: all
EOF
    
    log_success "Created $env_file"
  done
  
  # Create .gitkeep to preserve folder structure
  touch "$env_dir/.gitkeep"
  
  echo ""
  log_success "Environment folder initialized at $env_dir"
  echo ""
  echo -e "${BLUE}Next steps:${NC}"
  echo "  1. Edit the YAML files in $env_dir with your environment-specific settings"
  echo "  2. For custom environments, make sure to set project_id in the yaml file"
  echo "  3. The env/ folder is gitignored - sensitive values won't be committed"
  echo "  4. Deploy with: ./deploy/deploy.sh $service_name <environment>"
  echo ""
}

# =============================================================================
# Main Script
# =============================================================================

# Parse arguments
SERVICE=""
ENVIRONMENT=""
PROJECT_ID_OVERRIDE=""
REGION_OVERRIDE=""
SERVICE_ACCOUNT_OVERRIDE=""
ASYNC_BUILD=false
DRY_RUN=false
INIT_ENV=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --project-id)
      PROJECT_ID_OVERRIDE="$2"
      shift 2
      ;;
    --region)
      REGION_OVERRIDE="$2"
      shift 2
      ;;
    --service-account)
      SERVICE_ACCOUNT_OVERRIDE="$2"
      shift 2
      ;;
    --async)
      ASYNC_BUILD=true
      shift
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    --init-env)
      INIT_ENV=true
      shift
      ;;
    --list)
      list_services
      exit 0
      ;;
    --help|-h)
      usage
      ;;
    -*)
      log_error "Unknown option: $1"
      usage
      ;;
    *)
      if [ -z "$SERVICE" ]; then
        SERVICE="$1"
      elif [ -z "$ENVIRONMENT" ]; then
        ENVIRONMENT="$1"
      else
        log_error "Too many arguments"
        usage
      fi
      shift
      ;;
  esac
done

# Validate required arguments
if [ -z "$SERVICE" ] || [ -z "$ENVIRONMENT" ]; then
  log_error "Missing required arguments"
  usage
fi

# Determine service directory
SERVICE_DIR="$WORKSPACE_ROOT/$SERVICE"
CONFIG_FILE="$SERVICE_DIR/deploy.config.yaml"
ENV_CONFIG_FILE="$SERVICE_DIR/env/${ENVIRONMENT}.yaml"

# Check if service directory exists
if [ ! -d "$SERVICE_DIR" ]; then
  log_error "Service directory not found: $SERVICE_DIR"
  echo "Run './deploy/deploy.sh --list' to see available services"
  exit 1
fi

# Check if config file exists
if [ ! -f "$CONFIG_FILE" ]; then
  log_error "Config file not found: $CONFIG_FILE"
  echo "Please create a deploy.config.yaml for this service"
  exit 1
fi

# Handle --init-env option
if [ "$INIT_ENV" = true ]; then
  init_env_folder "$SERVICE_DIR" "$SERVICE" "$ENVIRONMENT"
  exit 0
fi

# Load base configuration
log_info "Loading configuration from $CONFIG_FILE"
load_config "$CONFIG_FILE"

# Load environment-specific configuration (overrides base config)
if load_env_config "$ENV_CONFIG_FILE"; then
  log_success "Environment config loaded"
else
  log_warning "No environment config found at $ENV_CONFIG_FILE"
  log_info "Using base config only. Run './deploy/deploy.sh $SERVICE $ENVIRONMENT --init-env' to create env configs"
fi

# Get project ID (priority: CLI override > env config > default for known envs)
if [ -n "$PROJECT_ID_OVERRIDE" ]; then
  PROJECT_ID="$PROJECT_ID_OVERRIDE"
elif [ -n "$ENV_project_id" ]; then
  PROJECT_ID="$ENV_project_id"
else
  PROJECT_ID=$(get_default_project_id "$ENVIRONMENT")
  if [ -z "$PROJECT_ID" ]; then
    log_error "project_id is required for custom environment '$ENVIRONMENT'"
    log_info "Either add 'project_id: <your-project-id>' to $ENV_CONFIG_FILE"
    log_info "Or use --project-id <your-project-id> on the command line"
    exit 1
  fi
fi

# Set region (priority: CLI override > env config > base config > default)
if [ -n "$REGION_OVERRIDE" ]; then
  REGION="$REGION_OVERRIDE"
elif [ -n "$ENV_region" ]; then
  REGION="$ENV_region"
else
  REGION="${CONFIG_region:-us-central1}"
fi

# Set service account (priority: CLI override > env config > base config)
# If not defined, Cloud Build/Run will use the default compute service account
if [ -n "$SERVICE_ACCOUNT_OVERRIDE" ]; then
  SERVICE_ACCOUNT="$SERVICE_ACCOUNT_OVERRIDE"
elif [ -n "$ENV_service_account" ]; then
  SERVICE_ACCOUNT="$ENV_service_account"
elif [ -n "$CONFIG_service_account" ]; then
  SERVICE_ACCOUNT="$CONFIG_service_account"
else
  SERVICE_ACCOUNT=""
fi

# Get git SHA for tagging
SHORT_SHA=$(git rev-parse --short HEAD 2>/dev/null || echo "latest")

# Merge environment variables (env config overrides/extends base config)
FINAL_ENV_VARS="${CONFIG_env_vars:-}"
if [ -n "$ENV_env_vars" ]; then
  if [ -n "$FINAL_ENV_VARS" ]; then
    FINAL_ENV_VARS="$FINAL_ENV_VARS,$ENV_env_vars"
  else
    FINAL_ENV_VARS="$ENV_env_vars"
  fi
fi

# Merge secrets (env config overrides/extends base config)
FINAL_SECRETS="${CONFIG_secrets:-}"
if [ -n "$ENV_secrets" ]; then
  if [ -n "$FINAL_SECRETS" ]; then
    FINAL_SECRETS="$FINAL_SECRETS,$ENV_secrets"
  else
    FINAL_SECRETS="$ENV_secrets"
  fi
fi

# Merge build args (env config overrides/extends base config)
# Build args are used for Docker build-time variables (e.g., VITE_* for frontend)
FINAL_BUILD_ARGS="${CONFIG_build_args:-}"
if [ -n "$ENV_build_args" ]; then
  if [ -n "$FINAL_BUILD_ARGS" ]; then
    FINAL_BUILD_ARGS="$FINAL_BUILD_ARGS,$ENV_build_args"
  else
    FINAL_BUILD_ARGS="$ENV_build_args"
  fi
fi

# Apply environment-specific overrides for Cloud Run settings
# All fields from deploy.config.yaml can be overridden from env yaml files
FINAL_SERVICE_NAME="${ENV_service_name:-${CONFIG_service_name}}"
FINAL_REPOSITORY="${ENV_repository:-${CONFIG_repository:-hd1d-platform}}"
FINAL_DOCKERFILE="${ENV_dockerfile:-${CONFIG_dockerfile:-Dockerfile}}"
FINAL_PORT="${ENV_port:-${CONFIG_port:-8080}}"
FINAL_MEMORY="${ENV_memory:-${CONFIG_memory:-1Gi}}"
FINAL_CPU="${ENV_cpu:-${CONFIG_cpu:-1}}"
FINAL_MIN_INSTANCES="${ENV_min_instances:-${CONFIG_min_instances:-0}}"
FINAL_MAX_INSTANCES="${ENV_max_instances:-${CONFIG_max_instances:-10}}"
FINAL_TIMEOUT="${ENV_timeout:-${CONFIG_timeout:-300s}}"
FINAL_CONCURRENCY="${ENV_concurrency:-${CONFIG_concurrency:-80}}"
FINAL_ALLOW_UNAUTHENTICATED="${ENV_allow_unauthenticated:-${CONFIG_allow_unauthenticated:-false}}"
FINAL_ENABLE_IAP="${ENV_enable_iap:-${CONFIG_enable_iap:-false}}"
FINAL_NO_CPU_THROTTLING="${ENV_no_cpu_throttling:-${CONFIG_no_cpu_throttling:-false}}"
FINAL_SESSION_AFFINITY="${ENV_session_affinity:-${CONFIG_session_affinity:-false}}"
FINAL_INGRESS="${ENV_ingress:-${CONFIG_ingress:-all}}"

# Validate service name is defined
if [ -z "$FINAL_SERVICE_NAME" ]; then
  log_error "service_name is required in deploy.config.yaml or env/${ENVIRONMENT}.yaml"
  exit 1
fi

# Build substitutions string
SUBSTITUTIONS="_SERVICE_NAME=$FINAL_SERVICE_NAME"
SUBSTITUTIONS="$SUBSTITUTIONS,_REGION=$REGION"
SUBSTITUTIONS="$SUBSTITUTIONS,_REPOSITORY=$FINAL_REPOSITORY"
SUBSTITUTIONS="$SUBSTITUTIONS,_SHORT_SHA=$SHORT_SHA"
SUBSTITUTIONS="$SUBSTITUTIONS,_DOCKERFILE=$FINAL_DOCKERFILE"
SUBSTITUTIONS="$SUBSTITUTIONS,_BUILD_CONTEXT=."
SUBSTITUTIONS="$SUBSTITUTIONS,_PORT=$FINAL_PORT"
SUBSTITUTIONS="$SUBSTITUTIONS,_MEMORY=$FINAL_MEMORY"
SUBSTITUTIONS="$SUBSTITUTIONS,_CPU=$FINAL_CPU"
SUBSTITUTIONS="$SUBSTITUTIONS,_MIN_INSTANCES=$FINAL_MIN_INSTANCES"
SUBSTITUTIONS="$SUBSTITUTIONS,_MAX_INSTANCES=$FINAL_MAX_INSTANCES"
SUBSTITUTIONS="$SUBSTITUTIONS,_TIMEOUT=$FINAL_TIMEOUT"
SUBSTITUTIONS="$SUBSTITUTIONS,_CONCURRENCY=$FINAL_CONCURRENCY"
SUBSTITUTIONS="$SUBSTITUTIONS,_ALLOW_UNAUTHENTICATED=$FINAL_ALLOW_UNAUTHENTICATED"

# Add service account to substitutions only if defined
if [ -n "$SERVICE_ACCOUNT" ]; then
  SUBSTITUTIONS="$SUBSTITUTIONS,_SERVICE_ACCOUNT_EMAIL=$SERVICE_ACCOUNT"
fi
SUBSTITUTIONS="$SUBSTITUTIONS,_ENABLE_IAP=$FINAL_ENABLE_IAP"
SUBSTITUTIONS="$SUBSTITUTIONS,_NO_CPU_THROTTLING=$FINAL_NO_CPU_THROTTLING"
SUBSTITUTIONS="$SUBSTITUTIONS,_SESSION_AFFINITY=$FINAL_SESSION_AFFINITY"
SUBSTITUTIONS="$SUBSTITUTIONS,_INGRESS=$FINAL_INGRESS"

# Handle environment variables - base64 encode to handle spaces and special characters
if [ -n "$FINAL_ENV_VARS" ]; then
  # Replace environment placeholders
  ENV_VARS=$(echo "$FINAL_ENV_VARS" | sed "s/\${PROJECT_ID}/$PROJECT_ID/g" | sed "s/\${ENVIRONMENT}/$ENVIRONMENT/g")
  # Base64 encode to safely pass through Cloud Build substitutions
  ENV_VARS_B64=$(echo -n "$ENV_VARS" | base64 -w 0)
  SUBSTITUTIONS="$SUBSTITUTIONS,_ENV_VARS_B64=$ENV_VARS_B64"
fi

# Handle secrets - base64 encode to handle special characters
if [ -n "$FINAL_SECRETS" ]; then
  SECRETS_B64=$(echo -n "$FINAL_SECRETS" | base64 -w 0)
  SUBSTITUTIONS="$SUBSTITUTIONS,_SECRETS_B64=$SECRETS_B64"
fi

# Handle build args - base64 encode (for Docker build-time variables like VITE_*)
if [ -n "$FINAL_BUILD_ARGS" ]; then
  # Replace environment placeholders
  BUILD_ARGS=$(echo "$FINAL_BUILD_ARGS" | sed "s/\${PROJECT_ID}/$PROJECT_ID/g" | sed "s/\${ENVIRONMENT}/$ENVIRONMENT/g")
  BUILD_ARGS_B64=$(echo -n "$BUILD_ARGS" | base64 -w 0)
  SUBSTITUTIONS="$SUBSTITUTIONS,_BUILD_ARGS_B64=$BUILD_ARGS_B64"
fi

# Display deployment info
echo ""
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${CYAN}  🚀 HD1D Platform - Deployment${NC}"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "${GREEN}Service:${NC}         $SERVICE (${FINAL_SERVICE_NAME})"
echo -e "${GREEN}Environment:${NC}     $ENVIRONMENT"
echo -e "${GREEN}Project:${NC}         $PROJECT_ID"
echo -e "${GREEN}Region:${NC}          $REGION"
echo -e "${GREEN}Repository:${NC}      $FINAL_REPOSITORY"
if [ -n "$SERVICE_ACCOUNT" ]; then
  echo -e "${GREEN}Service Account:${NC} $SERVICE_ACCOUNT"
else
  echo -e "${GREEN}Service Account:${NC} (default compute SA)"
fi
echo -e "${GREEN}Git SHA:${NC}         $SHORT_SHA"
if [ -f "$ENV_CONFIG_FILE" ]; then
  echo -e "${GREEN}Env Config:${NC}      $ENV_CONFIG_FILE"
fi
echo ""
echo -e "${BLUE}Configuration:${NC}"
echo "  Port:           $FINAL_PORT"
echo "  Memory:         $FINAL_MEMORY"
echo "  CPU:            $FINAL_CPU"
echo "  Min Instances:  $FINAL_MIN_INSTANCES"
echo "  Max Instances:  $FINAL_MAX_INSTANCES"
echo "  Timeout:        $FINAL_TIMEOUT"
echo "  Concurrency:    $FINAL_CONCURRENCY"
echo "  IAP Enabled:    $FINAL_ENABLE_IAP"
echo "  Auth Required:  $([ "$FINAL_ALLOW_UNAUTHENTICATED" = "true" ] && echo "No" || echo "Yes")"
if [ -n "$FINAL_ENV_VARS" ]; then
  echo ""
  echo -e "${BLUE}Environment Variables (runtime):${NC}"
  echo "  $FINAL_ENV_VARS" | tr ',' '\n' | sed 's/^/  /'
fi
if [ -n "$FINAL_BUILD_ARGS" ]; then
  echo ""
  echo -e "${BLUE}Build Args (build-time):${NC}"
  echo "  $FINAL_BUILD_ARGS" | tr ',' '\n' | sed 's/^/  /'
fi
if [ -n "$FINAL_SECRETS" ]; then
  echo ""
  echo -e "${BLUE}Secrets:${NC}"
  echo "  $FINAL_SECRETS" | tr ',' '\n' | sed 's/^/  /'
fi
echo ""

# Dry run mode
if [ "$DRY_RUN" = true ]; then
  log_warning "DRY RUN MODE - No changes will be made"
  echo ""
  echo -e "${BLUE}Would execute:${NC}"
  echo "  cd $SERVICE_DIR"
  echo ""
  echo "  # Ensure Artifact Registry repository exists"
  echo "  gcloud artifacts repositories describe $FINAL_REPOSITORY --location=$REGION --project=$PROJECT_ID"
  echo ""
  echo "  # Submit Cloud Build"
  echo "  gcloud builds submit \\"
  echo "    --config=$SCRIPT_DIR/cloudbuild.yaml \\"
  echo "    --substitutions=\"$SUBSTITUTIONS\" \\"
  if [ -n "$SERVICE_ACCOUNT" ]; then
    echo "    --service-account=\"projects/$PROJECT_ID/serviceAccounts/$SERVICE_ACCOUNT\" \\"
  fi
  echo "    --project=$PROJECT_ID"
  echo ""
  exit 0
fi

# Check authentication
log_info "Checking authentication..."
if ! gcloud auth list --filter=status:ACTIVE --format="value(account)" | grep -q .; then
  log_error "No active authentication found. Please run 'gcloud auth login' first"
  exit 1
fi
log_success "Authentication verified"

# Set project
log_info "Setting project to $PROJECT_ID..."
gcloud config set project "$PROJECT_ID"

# Ensure Artifact Registry repository exists
ensure_repository_exists "$PROJECT_ID" "$REGION" "$FINAL_REPOSITORY"

# Change to service directory
cd "$SERVICE_DIR"

# Verify Dockerfile exists
if [ ! -f "$FINAL_DOCKERFILE" ]; then
  log_error "Dockerfile not found: $FINAL_DOCKERFILE"
  exit 1
fi

# Build async flag
ASYNC_FLAG=""
if [ "$ASYNC_BUILD" = true ]; then
  ASYNC_FLAG="--async"
fi

# Submit build
log_info "Submitting build to Cloud Build..."
echo ""

# Build service account flag if defined
SA_FLAG=""
if [ -n "$SERVICE_ACCOUNT" ]; then
  SA_FLAG="--service-account=projects/$PROJECT_ID/serviceAccounts/$SERVICE_ACCOUNT"
fi

if [ "$ASYNC_BUILD" = true ]; then
  if [ -n "$SA_FLAG" ]; then
    BUILD_ID=$(gcloud builds submit \
      --config="$SCRIPT_DIR/cloudbuild.yaml" \
      --substitutions="$SUBSTITUTIONS" \
      $SA_FLAG \
      --project="$PROJECT_ID" \
      --async \
      --format="value(id)")
  else
    BUILD_ID=$(gcloud builds submit \
      --config="$SCRIPT_DIR/cloudbuild.yaml" \
      --substitutions="$SUBSTITUTIONS" \
      --project="$PROJECT_ID" \
      --async \
      --format="value(id)")
  fi
  
  echo ""
  log_success "Build submitted successfully!"
  echo ""
  echo -e "${GREEN}Build ID:${NC} $BUILD_ID"
  echo -e "${GREEN}Monitor:${NC}  https://console.cloud.google.com/cloud-build/builds/$BUILD_ID?project=$PROJECT_ID"
  echo ""
else
  if [ -n "$SA_FLAG" ]; then
    gcloud builds submit \
      --config="$SCRIPT_DIR/cloudbuild.yaml" \
      --substitutions="$SUBSTITUTIONS" \
      $SA_FLAG \
      --project="$PROJECT_ID"
  else
    gcloud builds submit \
      --config="$SCRIPT_DIR/cloudbuild.yaml" \
      --substitutions="$SUBSTITUTIONS" \
      --project="$PROJECT_ID"
  fi
  
  # Get service URL
  SERVICE_URL=$(gcloud run services describe "$FINAL_SERVICE_NAME" \
    --platform managed \
    --region="$REGION" \
    --project="$PROJECT_ID" \
    --format='value(status.url)' 2>/dev/null || echo "")
  
  echo ""
  echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo -e "${CYAN}  🎉 Deployment Complete!${NC}"
  echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
  echo ""
  echo -e "${GREEN}Service:${NC}      $FINAL_SERVICE_NAME"
  echo -e "${GREEN}Environment:${NC}  $ENVIRONMENT"
  echo -e "${GREEN}Project:${NC}      $PROJECT_ID"
  echo -e "${GREEN}Region:${NC}       $REGION"
  if [ -n "$SERVICE_URL" ]; then
    echo -e "${GREEN}URL:${NC}          $SERVICE_URL"
  fi
  echo ""
  echo -e "${BLUE}Quick Commands:${NC}"
  echo "  View logs:    gcloud run services logs read $FINAL_SERVICE_NAME --project=$PROJECT_ID --region=$REGION"
  echo "  Describe:     gcloud run services describe $FINAL_SERVICE_NAME --project=$PROJECT_ID --region=$REGION"
  echo "  Redeploy:     ./deploy/deploy.sh $SERVICE $ENVIRONMENT"
  echo ""
fi
