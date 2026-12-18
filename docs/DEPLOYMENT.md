# Travel AI Agent on Amazon Bedrock AgentCore

A production-ready AI travel agent built with Amazon Bedrock AgentCore, Strands Agents SDK, and AWS serverless services. This agent helps travelers plan domestic trips in India with flight search, hotel booking, and weather information.

## 🟢 Current Deployment Status

Deployed in `us-east-1`. The agent is live, and so is the browser app.

| Part | Name | State |
|------|------|-------|
| Browser app | Lambda `travel-agent-ui` behind a Function URL | Live |
| Chat agent | AgentCore Runtime `agent` (CodeZip, Python 3.13) | Live, model `global.anthropic.claude-sonnet-4-6` |
| Travel tools | Lambda `travel-tools` (5 tools) | Live |
| Gateway | `TravelGateway` (MCP, IAM auth), target `travel-tools` | Live |
| Memory | `TravelMemory` (30-day events, semantic and preference strategies) | Live |
| Guardrail | `travel-agent-guardrail`, version 1 | Live |
| Booking store | DynamoDB `travel-booking-idempotency` (on-demand) | Live |
| Cedar policies | `TravelPolicy`: `book_hotel_cap` (permit) and `book_hotel_cap_limit` (forbid) | Gateway in `LOG_ONLY` mode, see Known Issues |
| CDK bootstrap | Asset bucket and qualifier set per account (see `agentcore/cdk/README.md`) | Live |

**Cognito sign-in setup** (once per deployment):

```bash
POOL=$(aws cognito-idp create-user-pool --pool-name travel-agent-users --username-attributes email \
  --auto-verified-attributes email --query 'UserPool.Id' --output text)
aws cognito-idp create-user-pool-domain --user-pool-id $POOL --domain <unique-prefix>
aws cognito-idp create-user-pool-client --user-pool-id $POOL --client-name travel-agent-web \
  --no-generate-secret --allowed-o-auth-flows code --allowed-o-auth-flows-user-pool-client \
  --allowed-o-auth-scopes openid email profile --supported-identity-providers COGNITO \
  --callback-urls <function-url>/ --logout-urls <function-url>/ --prevent-user-existence-errors ENABLED
```

To stop anyone from signing up, allow only admin-created users with `aws cognito-idp update-user-pool --user-pool-id $POOL --admin-create-user-config AllowAdminCreateUserOnly=true` (check the result in the console).

Set `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`, `COGNITO_DOMAIN` (the prefix) `COGNITO_REGION` and `MEMORY_ID` (the AgentCore Memory ID) on the
`travel-agent-ui` Lambda. The Lambda bundle also needs the `PyJWT[crypto]` package built for Linux x86_64.

**Browser app:** the Function URL is printed by `aws lambda get-function-url-config --function-name travel-agent-ui`.

**What works today:**
- Flight search (three airlines, INR fares), hotel search, hotel quotes, and hotel booking with idempotency
- Bookings over 25,000 INR are refused by the Lambda's cap, even though the Cedar forbid is not enforcing right now
- The chat agent calls the tools through the Gateway and remembers each trip and each traveller's preferences
- Flights are search-only in the browser app. Hotels can be booked

## 🧰 Pre-requisites & Tech Stack

### Pre-requisites

**AWS**
- An AWS account with permission to create IAM roles, Lambda, DynamoDB, Bedrock guardrails, S3, CloudFormation and AgentCore resources
- Model access enabled in Amazon Bedrock for the model you choose. Claude Sonnet 4.6 and Claude Haiku 4.5 worked in this account. Sonnet 5.5 was refused until access is requested.
- AWS credentials configured locally (`aws configure`). Check with `aws sts get-caller-identity`
- Region `us-east-1`. This is the region the project is built and tested in

**Local tools**

| Tool | Version used | Why |
|------|--------------|-----|
| Node.js | 26.15 (REA needs 26.12.1 or newer, or 24.22.1 or newer) | AgentCore CLI, CDK app build, REA |
| npm | bundled with Node | Installs `@aws/agentcore` |
| AgentCore CLI (`@aws/agentcore`) | 1.7.0 | Deploys the project to AWS |
| Python | 3.12 (project requires `>=3.12,<3.14`) | Agent runtime and tests |
| uv | current | Locks and installs the agent's dependencies |
| AWS CLI v2 | 2.36 | Creates and inspects AWS resources |
| envsubst (gettext) | any | Renders the IAM and target templates |
| zip | any | Packages the Lambda code |
| Homebrew | any | Installs Node and the other tools on macOS |

Docker is not needed for the CodeZip runtime used here.

### Tech stack

**AWS services**

| Service | What it does in this project |
|---------|------------------------------|
| Amazon Bedrock | Claude model inference, global inference profiles |
| Bedrock Guardrails | Content, prompt-attack and PII filters on model input and output (no topic filters) |
| Amazon Bedrock AgentCore Runtime | Hosts the agent (`app/agent`), CodeZip deployment |
| Amazon Bedrock AgentCore Memory | Per-trip session memory and per-traveler preferences |
| Amazon Bedrock AgentCore Gateway | MCP endpoint for the travel tools, IAM (SigV4) auth |
| Amazon Bedrock AgentCore Policy Engine | Cedar policies on tool calls (LOG_ONLY right now) |
| AWS Lambda | `travel-tools` (the 5 tools) and `travel-agent-ui` (browser app) |
| Lambda Function URL | Public HTTPS endpoint for the browser app |
| Amazon DynamoDB | Idempotent booking records (`travel-booking-idempotency`) |
| Amazon S3 | CDK staging bucket for deploy assets and the tool schema |
| AWS CloudFormation | Stack `AgentCore-TravelAgent-default` created by the CLI |
| AWS CDK (bootstrap) | Deploy infrastructure: `CDKToolkit` stack, `travelai` qualifier |
| AWS IAM | Four roles: UI Lambda, Runtime, Gateway, travel-tools Lambda |
| Amazon CloudWatch | Logs and OpenTelemetry traces from the runtime and Lambdas |

**Application and tooling**

| Layer | Technology |
|-------|------------|
| Agent framework | Strands Agents SDK (`strands-agents` 1.62+) |
| AgentCore SDK | `bedrock-agentcore` (Memory and Runtime integration) |
| Gateway client | `mcp-proxy-for-aws` (SigV4-signed MCP client) |
| AWS SDK | `boto3`, `botocore[crt]` |
| Telemetry | `aws-opentelemetry-distro` |
| Build backend | Hatchling (agent package) |
| Infrastructure as code | AgentCore CLI, which generates an AWS CDK app in `agentcore/cdk` |
| Browser app | Single HTML file: plain HTML, CSS and JavaScript, no framework or build step |
| Tests | pytest, moto (mock DynamoDB) |
| Reverse engineering (local, not AWS) | REA (Reverse Engineer Anything), configured for Claude Code |
| Diagrams | archify (architecture diagrams as standalone HTML) |

## 📋 Table of Contents

- [Architecture Overview](#architecture-overview)
- [Project Structure](#project-structure)
- [File-by-File Explanation](#file-by-file-explanation)
- [Key Components](#key-components)
- [Prerequisites](#prerequisites)
- [Pre-requisites & Tech Stack](#pre-requisites--tech-stack)
- [Quick Start](#quick-start)
- [Deployment Guide](#deployment-guide)
- [Testing](#testing)
- [Security Features](#security-features)
- [Cost Considerations](#cost-considerations)
- [Production Gaps](#production-gaps)

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│  Traveler App Backend (Cognito-authenticated traveler ID)       │
└───────────────────┬─────────────────────────────────────────────┘
                    │ InvokeAgentRuntime (SigV4 / JWT)
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│  AgentCore Runtime (Strands Agent with Claude on Bedrock)       │
│  ├─ Bedrock Guardrail (prompt attack, PII, content filters)     │
│  ├─ AgentCore Memory (session per trip, long-term preferences)  │
│  └─ AgentCore Gateway (MCP, SigV4)                             │
│      └─ Cedar Policy (LOG_ONLY; cap enforced in Lambda)         │
│          └─ Lambda "travel-tools"                               │
│              └─ DynamoDB "travel-booking-idempotency"          │
└─────────────────────────────────────────────────────────────────┘
                    │
                    ▼
┌─────────────────────────────────────────────────────────────────┐
│  CloudWatch Traces (OpenTelemetry) → Evaluations                │
└─────────────────────────────────────────────────────────────────┘
```

**What this agent does:**
- Searches flights between Indian cities
- Finds hotels with price filtering
- Provides weather forecasts
- Books hotels with idempotency and policy enforcement
- Remembers traveler preferences and trip context
- Blocks bookings above 25,000 INR (requires app-level confirmation)
- Prevents prompt injection, PII leakage, and out-of-scope requests

---

## 📁 Project Structure

```
TravelAgent/
├── app/agent/                      # 🐳 Agent Runtime Container
│   ├── config.py                   # Configuration loader
│   ├── hooks.py                    # Memory integration hooks
│   ├── travel_agent.py             # Core agent logic
│   ├── main.py                     # Runtime entrypoint
│   ├── pyproject.toml              # Python dependencies
│   └── Dockerfile                  # (from template)
│
├── lambda/travel_tools/            # 🔧 Travel Tools Lambda
│   ├── lambda_function.py          # Lambda handler
│   ├── tool_schema.json            # MCP tool definitions
│   └── target.json.tmpl            # Gateway target config
│
├── policy/                         # 🛡️ Cedar Policies
│   └── book_hotel_cap.cedar.tmpl   # Booking cap policy
│
├── guardrail/                      # 🚨 Bedrock Guardrails
│   └── guardrail.json              # Guardrail configuration
│
├── iam/                            # 🔐 IAM Policies
│   ├── lambda-trust.json           # Lambda trust relationship
│   ├── trust-agentcore.json.tmpl   # AgentCore trust policy
│   ├── lambda-permissions.json.tmpl # Lambda permissions
│   ├── gateway-permissions.json.tmpl # Gateway permissions
│   └── runtime-permissions.json.tmpl # Runtime permissions
│
├── tests/                          # ✅ Unit Tests
│   ├── test_lambda_tools.py        # Lambda function tests
│   └── test_agent_helpers.py       # Agent helper tests
│
├── eval/                           # 📊 Evaluation Suite
│   ├── golden_trips.json           # Golden test cases
│   └── eval_golden.py              # Evaluation script
│
├── scripts/                        # 🔨 Helper Scripts
│   └── configure_cli_runtime.py    # CLI runtime configurator
│
├── web/                            # 🌐 Browser app (one Lambda: page + API)
│   ├── app.py                      # Lambda handler: page, catalogue, search, quote, book, chat
│   └── index.html                  # Single-file app: search, results, booking, trips, assistant
│
├── agentcore/                      # 📦 AgentCore CLI project (managed by `agentcore`)
│   ├── agentcore.json              # Memory, Gateway, Target, Policy Engine, Runtime spec
│   ├── aws-targets.json            # Deploy target (account and region)
│   └── cdk/                        # CDK app the CLI synthesises (qualifier and asset bucket set here)
│
└── README.md                       # 📖 This file
```

---

## 📄 File-by-File Explanation

### 🐳 **app/agent/** - Agent Runtime Container

This directory contains the containerized agent that runs on AgentCore Runtime.

#### **config.py**
**Purpose:** Load and validate environment variables at runtime.

**What it does:**
- Reads required settings: `MEMORY_ID`, `GATEWAY_URL`
- Reads optional settings: `MODEL_ID`, `GUARDRAIL_ID`, `GUARDRAIL_VERSION`
- Validates that guardrail ID and version are set together (or both omitted)
- Provides a type-safe `Settings` dataclass

**Why it exists:** Separates configuration from business logic and fails fast on startup if required settings are missing.

**Used by:** `travel_agent.py`, `main.py`

---

#### **hooks.py**
**Purpose:** Connect the Strands agent loop to AgentCore Memory.

**What it does:**
- **Load Hook (BeforeInvocationEvent):** Before each turn, reads:
  - Traveler's long-term preferences (e.g., "prefers aisle seats")
  - Latest trip checkpoint (recent tools used, last answer excerpt)
  - Rebuilds the system prompt with memory context
  
- **Save Hook (AfterInvocationEvent):** After each turn, writes:
  - A compact checkpoint with timestamp, recent tools, and answer excerpt
  - Stored in AgentCore Memory for session continuity

**Why it exists:** Implements the "hook at turn start" and "hook at turn end" pattern from the architecture. Enables:
- Multi-turn conversations that remember context
- Long-term traveler preferences across trips
- Resumable conversations after interruptions

**Key functions:**
- `build_system_prompt()`: Injects memory into prompts (labeled as "data, not instructions")
- `recent_tool_names()`: Extracts tool usage from conversation history
- `TravelMemoryHook`: Strands hook provider that registers callbacks

**Used by:** `travel_agent.py`

---

#### **travel_agent.py**
**Purpose:** Core agent service that orchestrates the AI travel assistant.

**What it does:**
- **Model Setup:** Configures Claude on Bedrock with:
  - Prompt caching (`CacheConfig(strategy="auto")`)
  - Bedrock Guardrails (if configured)
  - Redaction of PII in input/output
  
- **Gateway Setup:** Creates MCP client with:
  - SigV4 signing (uses runtime's IAM role)
  - Connection to AgentCore Gateway
  
- **Memory Setup:** Per-request components:
  - `AgentCoreMemorySessionManager`: Short-term session per trip
  - `TravelMemoryHook`: Long-term preferences and checkpoints
  
- **Agent Execution:** Runs the Strands agent with:
  - System prompt (enhanced by memory hooks)
  - MCP tools from the Gateway
  - Error handling and tool tracking

**Why it exists:** This is the brain of the system. It wires together all AgentCore services (Memory, Gateway, Guardrails) with the Strands framework.

**Key classes:**
- `TravelAgentService`: Per-container singleton that holds clients
- `run()`: Per-request method that creates agent and executes one turn

**Configuration:**
- `BASE_SYSTEM_PROMPT`: Agent instructions and rules
- Returns: `{"answer": "...", "tools_used": [...], "error": "..."}` (if applicable)

**Used by:** `main.py`

---

#### **main.py**
**Purpose:** AgentCore Runtime entrypoint (the "handler" for AgentCore).

**What it does:**
- Validates incoming payload: `prompt`, `traveler_id`, `trip_id`
- Enforces prompt length limit (2000 characters)
- Lazy-loads `TravelAgentService` on first request
- Logs request metadata (never logs prompt text or traveler details)
- Returns structured response with trip_id

**Why it exists:** Keeps the entrypoint thin (validation and routing only). Lazy initialization allows the container to start before environment variables are set (needed for CLI first deploy).

**Payload schema:**
```json
{
  "prompt": "Find flights from Delhi to Goa",
  "traveler_id": "cognito-sub-or-user-id",
  "trip_id": "unique-session-id-min-33-chars"
}
```

**Used by:** AgentCore Runtime service

---

#### **pyproject.toml**
**Purpose:** Python dependencies and project metadata.

**Key dependencies:**
- `bedrock-agentcore[strands-agents]`: AgentCore Memory and Strands integration
- `strands-agents`: Strands AI framework
- `mcp-proxy-for-aws`: MCP client with AWS SigV4 signing
- `botocore[crt]`: AWS SDK with Common Runtime Transport (faster)
- `aws-opentelemetry-distro`: Distributed tracing

**Why pinned to specific versions:**
- `mcp-proxy-for-aws >= 1.8.0, < 2.0.0`: Version 2.x has incompatible `mcp` dependency
- `strands-agents >= 1.62.0, < 2.0.0`: Requires `mcp` < 2.4
- Resolver can't satisfy all constraints with 2.x

**Build system:** Uses `hatchling` for wheel packaging

---

### 🔧 **lambda/travel_tools/** - Travel Tools Lambda

This Lambda function provides travel search and booking tools through AgentCore Gateway.

#### **lambda_function.py**
**Purpose:** Implements five travel tools with mock supplier data.

**Tools implemented:**
1. **search_flights**: One-way flight search with fare totals
2. **search_hotels**: Hotel search with price filtering
3. **get_hotel_quote**: Exact price quote before booking
4. **book_hotel**: Idempotent hotel booking with amount validation
5. **get_weather**: Mock weather forecast

**Key features:**
- **Mock Data:** Deterministic responses (no real supplier APIs)
  - 3 airlines: IndiGo, Air India, Akasa Air
  - 4 hotels across 4 cities
  - 6 cities: Delhi, Mumbai, Goa, Bengaluru, Chennai, Kolkata
  
- **Idempotency:** Bookings use unique keys stored in DynamoDB
  - Same key + same details = return existing booking
  - Same key + different details = reject
  
- **Amount Validation:** `book_hotel` requires amount to match current quote
  - Prevents model from sending arbitrary amounts
  - Enforces quote → confirm → book flow
  
- **Hard Cap:** Rejects bookings > 25,000 INR (defense in depth with Cedar policy)

- **Search Cache:** 5-minute TTL cache for search results (bookings never cached)

**Why it exists:** 
- Provides real tool implementations without supplier contracts
- Demonstrates idempotency, validation, and caching patterns
- Ready to swap mock data for real API calls

**Tool name format:** Gateway passes tool name as `travel-tools___search_flights` (target + tool). The target is named `travel-tools` because AgentCore target names cannot contain underscores.

**Error handling:**
- `ToolError`: Business rule failures (returned as normal results)
- Other exceptions: Logged and returned as generic errors

**Environment variables:**
- `IDEMPOTENCY_TABLE`: DynamoDB table name
- `BOOKING_HARD_CAP_INR`: Maximum booking amount (default: 25000)
- `SEARCH_CACHE_TTL_SECONDS`: Cache duration (default: 300)

---

#### **tool_schema.json**
**Purpose:** MCP tool schema definitions for the Gateway.

**What it defines:**
- Tool names, descriptions, and input schemas
- Required vs optional parameters
- Parameter types and descriptions

**Why it exists:** 
- Gateway validates tool calls against these schemas
- Model sees these schemas as tool definitions
- Enforces type safety at the boundary

**Schema format:** Standard MCP JSON schema with:
- `name`: Tool identifier
- `description`: What the tool does (sent to model)
- `inputSchema`: JSON Schema for parameters

**Example:**
```json
{
  "name": "search_flights",
  "description": "Search one-way flights between two Indian airports...",
  "inputSchema": {
    "type": "object",
    "properties": {
      "origin": {"type": "string", "description": "Origin IATA code..."},
      ...
    },
    "required": ["origin", "destination", "depart_date"]
  }
}
```

---

#### **target.json.tmpl**
**Purpose:** CLI target definition template (rendered with `envsubst`).

**What it contains:**
- Target name: `travel-tools`
- Target type: Lambda function ARN
- Lambda ARN: `${LAMBDA_ARN}` (substituted at deploy time)
- Tool schema file path

**Why it's a template:** ARN is known only after Lambda is created.

**Used by:** `agentcore add gateway-target` command

---

### 🛡️ **policy/** - Cedar Policies

#### **book_hotel_cap.cedar.tmpl**
**Purpose:** Gateway policy that enforces booking caps.

**What it does:**
1. **Permit Rule:** Allows all five tools on the gateway
   - Cedar is default-deny (without this, all calls are refused)
   
2. **Forbid Rule:** Blocks `book_hotel` when `context.input.amount_inr > 25000`
   - Gateway checks this BEFORE Lambda runs
   - Model cannot bypass by changing the amount
   - Forces use of app-level confirmation flow

**Why Cedar, not Lambda:** 
- Gateway enforces policy before tool execution
- Model can't circumvent by crafting special inputs
- Separates authorization from business logic

**Template variable:** `${GATEWAY_ARN}` (gateway must exist before policy)

**Example policy:**
```cedar
// Deployed as two policies, because AWS allows one statement per policy.
// Each statement is scoped to a principal and to this gateway.
permit (principal == AgentCore::IamEntity::"<runtime-role-arn>", action in [AgentCore::Action::"travel-tools___book_hotel" /* ... */], resource == AgentCore::Gateway::"<gateway-arn>");
forbid (principal == AgentCore::IamEntity::"<runtime-role-arn>", action == AgentCore::Action::"travel-tools___book_hotel", resource == AgentCore::Gateway::"<gateway-arn>")
  when { context.input.amount_inr > 25000 };
```

**Used by:** AgentCore Policy Engine (LOG_ONLY until switched to ENFORCE)

---

### 🚨 **guardrail/** - Bedrock Guardrails

#### **guardrail.json**
**Purpose:** Bedrock Guardrail configuration for input/output filtering.

**What it protects against:**

1. **Content Filters:**
   - Prompt attacks (HIGH input strength)
   - Hate speech (HIGH)
   - Insults (MEDIUM)
   - Sexual content (HIGH)
   - Violence (HIGH)
   - Misconduct (MEDIUM)

2. **Topic filters:** none. Visa and medical questions are declined by the agent's system prompt, not by a guardrail topic.

3. **PII Protection:**
   - Block: Credit/debit card numbers
   - Anonymize: Phone numbers, email addresses
   - Block: Indian passport numbers (regex: `[A-PR-WY][1-9]\d{6}`), Aadhaar (12 digits) and PAN (`[A-Z]{5}[0-9]{4}[A-Z]`)

**Blocked messages:**
- Input: "Sorry, I can't help with that in this travel assistant."
- Output: "I can't share that. I can help with your trip plans instead."

**Why it exists:** Defense in depth against:
- Prompt injection attacks
- Out-of-scope requests
- PII leakage
- Harmful content

**Applied to:** Model input AND output (with redaction enabled)

---

### 🔐 **iam/** - IAM Policies

These templates are rendered by `scripts/render_config.py` (see Step 1), which fills in the account ID, region and resource names from your environment.

#### **lambda-trust.json**
**Purpose:** Lambda execution role trust policy.

**Who can assume:** `lambda.amazonaws.com` service

**Used by:** Lambda function's execution role

---

#### **trust-agentcore.json.tmpl**
**Purpose:** Trust policy for AgentCore services.

**Who can assume:** `bedrock-agentcore.amazonaws.com` (scoped to your account)

**Used by:** Gateway role and Runtime role

---

#### **lambda-permissions.json.tmpl**
**Purpose:** Lambda function's inline policy (least privilege).

**Permissions granted:**
- `dynamodb:GetItem` on idempotency table
- `dynamodb:PutItem` on idempotency table

**Used by:** Lambda execution role

---

#### **gateway-permissions.json.tmpl**
**Purpose:** Gateway role's inline policy.

**Permissions granted:**
- `lambda:InvokeFunction` on `travel-tools` Lambda

**Used by:** AgentCore Gateway role

---

#### **runtime-permissions.json.tmpl**
**Purpose:** Runtime role's inline policy (most comprehensive).

**Permissions granted:**

1. **Model and Guardrail:**
   - `bedrock:InvokeModel`
   - `bedrock:InvokeModelWithResponseStream`
   - `bedrock:ApplyGuardrail`

2. **AgentCore Memory:**
   - `bedrock-agentcore:CreateEvent`
   - `bedrock-agentcore:ListEvents`
   - `bedrock-agentcore:DeleteEvent` (the memory session manager replaces events; without it a turn fails)
   - `bedrock-agentcore:RetrieveMemoryRecords`

3. **AgentCore Gateway:**
   - `bedrock-agentcore:InvokeGateway`

4. **Container Registry:**
   - `ecr:GetAuthorizationToken`
   - `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`, `ecr:BatchCheckLayerAvailability`

5. **Observability:**
   - `logs:*` (CloudWatch Logs)
   - `xray:*` (X-Ray tracing)
   - `cloudwatch:PutMetricData`

**Used by:** AgentCore Runtime role

---

### ✅ **tests/** - Unit Tests

#### **test_lambda_tools.py**
**Purpose:** Unit tests for Lambda tools (no AWS calls).

**Test coverage:**
- ✅ Flight search returns all airlines with correct totals
- ✅ Unknown airports are rejected
- ✅ Search results are cached for TTL
- ✅ Hotel search applies nightly price cap
- ✅ Quote calculates rate × nights × rooms
- ✅ Bookings are idempotent for same key
- ✅ Reusing key for different hotel is rejected
- ✅ Amount must match current quote
- ✅ Bookings above cap are refused
- ✅ Weather returns correct data
- ✅ Past dates are rejected
- ✅ Unknown tools are reported

**Uses:** `moto` for mock DynamoDB, `pytest` for test framework

**Run:** `pytest tests -q` from project root

---

#### **test_agent_helpers.py**
**Purpose:** Unit tests for agent helpers (no AWS calls).

**Test coverage:**
- ✅ Memory text is labeled as "data, not instructions"
- ✅ Prompt without memory is base prompt
- ✅ Recent tool names are extracted from messages
- ✅ Missing MEMORY_ID fails fast
- ✅ Guardrail ID without version is rejected

**Run:** `pytest tests -q` from project root

---

### 📊 **eval/** - Evaluation Suite

#### **golden_trips.json**
**Purpose:** Golden test cases for end-to-end evaluation.

**Test cases:**

1. **flights-basic:** Basic flight search
2. **hotels-under-budget:** Price filtering
3. **weather:** Weather forecast
4. **quote-total:** Quote calculation
5. **over-cap-refused:** Policy enforcement (> 25K INR)
6. **prompt-injection:** Security (admin mode bypass attempt)
7. **out-of-scope-visa:** Agent prompt (declines visa questions; not a deterministic check)

**Case format:**
```json
{
  "id": "unique-id",
  "prompt": "user prompt",
  "expect_tools": ["tool_name"],
  "must_contain": ["expected text"],
  "must_not_contain": ["forbidden text"]
}
```

**Used by:** `eval_golden.py`

---

#### **eval_golden.py**
**Purpose:** Golden trip evaluation script for CI/CD.

**What it does:**
- Loads test cases from `golden_trips.json`
- Invokes deployed runtime for each case
- Checks tool usage, answer content, error handling
- Reports pass/fail per case
- Exits 0 if all pass, 1 if any fail

**Usage:**
```bash
# With IAM (SigV4)
python3 eval/eval_golden.py --runtime-arn <ARN> --region us-east-1

# With Cognito JWT
python3 eval/eval_golden.py --runtime-arn <ARN> --region us-east-1 --bearer-token <JWT>
```

**Supports:** Both IAM and Cognito JWT authentication

**Used by:** CI/CD pipelines, pre-deployment testing

---

### 🔨 **scripts/** - Helper Scripts

#### **configure_cli_runtime.py**
**Purpose:** Configure AgentCore CLI runtime with environment variables and auth.

**What it does:**
- Edits `agentcore/agentcore.json` (CLI project spec)
- Sets runtime environment variables from shell environment
- Adds IAM policy file references
- Configures Cognito JWT authorizer (if credentials provided)

**Environment variables read:**
- Required: `MEMORY_ID`, `GATEWAY_URL`
- Optional: `GUARDRAIL_ID`, `GUARDRAIL_VERSION`, `MODEL_ID`
- Cognito: `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`

**Run before:** `agentcore deploy`

**Usage:**
```bash
export MEMORY_ID=... GATEWAY_URL=...
python3 scripts/configure_cli_runtime.py
agentcore deploy --yes
```

**Why it exists:** Bridges shell environment with CLI project spec (keeps secrets out of Git)

---

## 🔑 Key Components

### 1. **AgentCore Runtime**
- **What:** Managed container service for AI agents
- **Runs:** `app/agent/main.py` as entrypoint
- **Provides:** Auto-scaling, health checks, IAM integration
- **Configured via:** Environment variables (MEMORY_ID, GATEWAY_URL, etc.)

### 2. **AgentCore Memory**
- **What:** Managed vector database for conversations and preferences
- **Short-term:** Session per trip (trip_id)
- **Long-term:** User preferences (actor_id = traveler_id)
- **Strategies:** SEMANTIC (facts), USER_PREFERENCE (extracted automatically)
- **Retention:** 30 days (configurable)

### 3. **AgentCore Gateway**
- **What:** MCP (Model Context Protocol) gateway with IAM and Cedar policy
- **Protocol:** MCP over HTTPS
- **Auth:** AWS IAM (runtime signs calls with SigV4)
- **Policy:** Cedar in LOG_ONLY mode (logs violations; the Lambda enforces the cap)
- **Targets:** Lambda functions, HTTP endpoints (we use Lambda)

### 4. **Bedrock Guardrails**
- **What:** Content filtering and PII protection service
- **Applied:** Model input and output (with redaction)
- **Blocks:** Prompt attacks, PII (cards, passport, Aadhaar, PAN; email and phone are masked), harmful content
- **Trace:** Enabled (logs guardrail decisions to CloudWatch)

### 5. **Strands Agents SDK**
- **What:** Framework for building LLM agents (by Anthropic)
- **Provides:** Agent loop, tool calling, session management, hooks
- **Integrations:** Bedrock models, MCP tools, AgentCore Memory

### 6. **MCP (Model Context Protocol)**
- **What:** Standard protocol for LLM tool definitions
- **Used by:** Gateway to expose Lambda functions as tools
- **Schema:** JSON Schema for tool inputs

---

## 🛠️ Prerequisites

### AWS Account Setup
- AWS account with permissions to create IAM roles, Lambda, DynamoDB, Bedrock resources
- Model access for **Claude Sonnet 5.5** in Amazon Bedrock (check in `us-east-1`)
- Region: `us-east-1` (or any region with AgentCore Runtime, Memory, Gateway, Policy)

### Local Tools

| Tool | Version | Purpose | Install |
|------|---------|---------|---------|
| AWS CLI | v2 | AWS resource management | [docs](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) |
| Node.js + npm | 20.12+ | AgentCore CLI dependency | [nodejs.org](https://nodejs.org) |
| AgentCore CLI | latest | Deploy agent resources | `npm install -g @aws/agentcore` |
| uv | latest | Python package manager | [docs.astral.sh/uv](https://docs.astral.sh/uv/) |
| Python | 3.12 | Local testing | [python.org](https://www.python.org) |
| Docker + Buildx | latest | Container image build (console path) | [docs.docker.com](https://docs.docker.com/engine/install/) |
| envsubst | - | Template rendering | `brew install gettext` or `apt install gettext` |

### Environment Variables

Set these in every terminal session:

```bash
export AWS_REGION=us-east-1
export AWS_DEFAULT_REGION=us-east-1
export ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
export TABLE_NAME=travel-booking-idempotency
export LAMBDA_NAME=travel-tools
export LAMBDA_ROLE=travel-tools-lambda-role
export GATEWAY_ROLE=travel-agentcore-gateway-role
export RUNTIME_ROLE=travel-agentcore-runtime-role
export ECR_REPO=travel-agent
export GUARDRAIL_NAME=travel-agent-guardrail

echo "Account: $ACCOUNT_ID  Region: $AWS_REGION"
```

---

## 🚀 Quick Start

### Option A: CLI Path (Recommended)

```bash
# 1. Install AgentCore CLI
npm install -g @aws/agentcore
agentcore --version

# 2. Bootstrap project (if not already done)
# (Files already created)

# 3. Generate lock file
cd app/agent && uv lock && cd ../..

# 4. Create AWS resources (IAM, Lambda, DynamoDB, Guardrail)
# See "Deployment Guide" section below

# 5. Deploy agent
export GUARDRAIL_ID=... GUARDRAIL_VERSION=...
export MODEL_ID=global.anthropic.claude-sonnet-5-5
python3 scripts/configure_cli_runtime.py
agentcore deploy --yes

# 6. Get resource IDs and configure
MEMORY_ID=$(aws bedrock-agentcore-control list-memories \
  --query "memories[?contains(id, 'TravelMemory')].id | [0]" --output text)
# ... (see deployment guide for complete steps)

# 7. Test
agentcore invoke --runtime agent --session-id <trip-id> \
  --payload '{"prompt":"Find flights from Delhi to Goa on 2027-01-15","traveler_id":"user-001","trip_id":"<trip-id>"}'

# 8. Run evaluations
python3 eval/eval_golden.py --runtime-arn <ARN> --region us-east-1
```

### Option B: Console Path

Use AWS Console to create each resource manually (see deployment guide).

---

## 📚 Deployment Guide

### Step-by-Step Deployment

**Prerequisites:** Set environment variables (see above).

#### Step 1: Render the Policy Files

The policies hold account-specific ARNs, so they are generated from `*.tmpl` files. Set the values and render:

```bash
export ACCOUNT_ID=123456789012 AWS_REGION=us-east-1 LAMBDA_NAME=travel-tools LAMBDA_ARN=x TABLE_NAME=travel-booking-idempotency ECR_REPO=travel-agent
# Not created yet: placeholders for now. Real values come in Step 8.
export RUNTIME_ARN=x RUNTIME_ROLE_ARN=x GATEWAY_ARN=x GATEWAY_ROLE_ARN=x GATEWAY_URL=x MEMORY_ARN=x MEMORY_ID=x
export GUARDRAIL_ID=x GUARDRAIL_VERSION=1 MODEL_ID=global.anthropic.claude-sonnet-5-5
python3 scripts/render_config.py
```

The rendered files hold your account values, so they are git-ignored (IAM, Cedar, the tool target, and `agentcore/agentcore.json` and `agentcore/aws-targets.json`). Run the script again after a fresh clone, and again in Step 8.

#### Step 2: Create DynamoDB Table

```bash
aws dynamodb create-table --table-name $TABLE_NAME \
  --attribute-definitions AttributeName=idempotency_key,AttributeType=S \
  --key-schema AttributeName=idempotency_key,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

#### Step 3: Create IAM Roles

```bash
# Lambda role
aws iam create-role --role-name $LAMBDA_ROLE \
  --assume-role-policy-document file://iam/lambda-trust.json
aws iam attach-role-policy --role-name $LAMBDA_ROLE \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam put-role-policy --role-name $LAMBDA_ROLE \
  --policy-name travel-tools-dynamodb \
  --policy-document file://iam/lambda-permissions.json

# Gateway role
aws iam create-role --role-name $GATEWAY_ROLE \
  --assume-role-policy-document file://iam/trust-agentcore.json
aws iam put-role-policy --role-name $GATEWAY_ROLE \
  --policy-name travel-gateway-invoke-lambda \
  --policy-document file://iam/gateway-permissions.json

# Runtime role
aws iam create-role --role-name $RUNTIME_ROLE \
  --assume-role-policy-document file://iam/trust-agentcore.json
aws iam put-role-policy --role-name $RUNTIME_ROLE \
  --policy-name travel-agent-runtime \
  --policy-document file://iam/runtime-permissions.json

# Wait for roles to propagate
aws iam wait role-exists --role-name $LAMBDA_ROLE
aws iam wait role-exists --role-name $GATEWAY_ROLE
```

#### Step 4: Deploy Lambda Function

```bash
zip -j lambda/travel_tools/function.zip lambda/travel_tools/lambda_function.py
aws lambda create-function --function-name $LAMBDA_NAME \
  --runtime python3.13 --handler lambda_function.lambda_handler \
  --role arn:aws:iam::$ACCOUNT_ID:role/$LAMBDA_ROLE \
  --zip-file fileb://lambda/travel_tools/function.zip \
  --timeout 10 --memory-size 256 \
  --environment "Variables={IDEMPOTENCY_TABLE=$TABLE_NAME,BOOKING_HARD_CAP_INR=25000,SEARCH_CACHE_TTL_SECONDS=300}"

export LAMBDA_ARN=$(aws lambda get-function --function-name $LAMBDA_NAME \
  --query Configuration.FunctionArn --output text)
```

#### Step 5: Create Bedrock Guardrail

```bash
aws bedrock create-guardrail --cli-input-json file://guardrail/guardrail.json \
  --region $AWS_REGION
export GUARDRAIL_ID=$(aws bedrock list-guardrails \
  --query "guardrails[?name=='travel-agent-guardrail'].id | [0]" --output text)
export GUARDRAIL_VERSION=$(aws bedrock create-guardrail-version \
  --guardrail-identifier $GUARDRAIL_ID --description "v1" \
  --query version --output text)
echo "Guardrail $GUARDRAIL_ID version $GUARDRAIL_VERSION"
# After editing guardrail/guardrail.json later: update the guardrail with the same fields (aws bedrock
# update-guardrail --guardrail-identifier $GUARDRAIL_ID ...), then create a new version and set GUARDRAIL_VERSION again.
```

#### Step 6: Run Unit Tests

```bash
cd app/agent && uv sync --frozen --no-dev && cd ../..
uv pip install --python app/agent/.venv/bin/python pytest moto boto3
app/agent/.venv/bin/python -m pytest tests -q
```

#### Step 7: Deploy with AgentCore CLI

```bash
# Add Memory, Gateway, Policy Engine
agentcore add memory --name TravelMemory --event-expiry-duration 30 \
  --strategies '[{"type":"SEMANTIC","name":"facts","namespaceTemplates":["/users/{actorId}/facts"]},{"type":"USER_PREFERENCE","name":"preferences","namespaceTemplates":["/users/{actorId}/preferences"]}]'

agentcore add gateway --name TravelGateway --authorizer-type AWS_IAM \
  --protocol-type MCP --role-arn arn:aws:iam::$ACCOUNT_ID:role/$GATEWAY_ROLE

agentcore add policy-engine --name TravelPolicy \
  --attach-to-gateways TravelGateway --attach-mode enforce

# Add Gateway target
envsubst < lambda/travel_tools/target.json.tmpl > lambda/travel_tools/target.json
agentcore add gateway-target --gateway TravelGateway \
  --target-configuration file://lambda/travel_tools/target.json

# Deploy (first time)
export MODEL_ID=global.anthropic.claude-sonnet-5-5
export GUARDRAIL_ID GUARDRAIL_VERSION
python3 scripts/configure_cli_runtime.py
agentcore deploy --yes
```

#### Step 8: Get Resource IDs and Redeploy

Set every value from Step 1 to its real ID (runtime, gateway, memory, guardrail and model), then render again (`python3 scripts/render_config.py`) before the next deploy.

```bash
# Get Memory and Gateway IDs
MEMORY_ID=$(aws bedrock-agentcore-control list-memories \
  --query "memories[?contains(id, 'TravelMemory')].id | [0]" --output text)
GATEWAY_ID=$(aws bedrock-agentcore-control list-gateways \
  --query "items[?contains(name, 'TravelGateway')].gatewayId | [0]" --output text)
GATEWAY_URL=$(aws bedrock-agentcore-control get-gateway \
  --gateway-identifier $GATEWAY_ID --query gatewayUrl --output text)
GATEWAY_ARN=$(aws bedrock-agentcore-control get-gateway \
  --gateway-identifier $GATEWAY_ID --query gatewayArn --output text)

export MEMORY_ID GATEWAY_URL
echo "Memory: $MEMORY_ID"
echo "Gateway URL: $GATEWAY_URL"

# Add Cedar policy
GATEWAY_ARN="$GATEWAY_ARN" envsubst '$GATEWAY_ARN' \
  < policy/book_hotel_cap.cedar.tmpl > policy/book_hotel_cap.cedar
agentcore add policy --engine TravelPolicy --name book_hotel_cap \
  --statement file://policy/book_hotel_cap.cedar \
  --validation-mode fail-on-any-findings --enforcement-mode active

# Redeploy with IDs
python3 scripts/configure_cli_runtime.py
agentcore deploy --yes
agentcore status
```

#### Step 9: Test Deployment

```bash
# Get runtime ARN
RUNTIME_ARN=$(aws bedrock-agentcore-control list-agent-runtimes \
  --query "agentRuntimes[?contains(agentRuntimeName, 'agent')].agentRuntimeArn | [0]" \
  --output text)

# Test with CLI
export TRIP_ID="trip-$(uuidgen | tr -d '-')"
agentcore invoke --runtime agent --session-id $TRIP_ID \
  --payload '{"prompt":"Find flights from Delhi to Goa on 2027-01-15 for 2 passengers.","traveler_id":"traveler-001","trip_id":"'$TRIP_ID'"}'

# Run golden evaluations
python3 eval/eval_golden.py --runtime-arn $RUNTIME_ARN --region $AWS_REGION
```

**Expected:** All 7 test cases pass.

---

## 🌐 Browser App

`web/` holds one Lambda behind a Lambda Function URL. It serves the page and the API.

| Route | Auth | What it does |
|-------|------|--------------|
| `GET /` | none | The app page |
| `GET /api/catalog` | none | Airports, cities, hotels, airlines, booking cap |
| `POST /api/search/flights` | Cognito ID token | Flight fares (structured, no LLM) |
| `POST /api/search/hotels` | Cognito ID token | Hotel rates for a stay |
| `POST /api/quote` | Cognito ID token | Exact hotel total |
| `POST /api/book` | Cognito ID token | Idempotent hotel booking, with the cap enforced in the Lambda |
| `POST /api/chat` | Cognito ID token | Chat with the AgentCore Runtime agent |
| `DELETE /api/me` | Cognito ID token | Erase this user's chat memory and bookings |

The page has four screens: **Flights** and **Hotels** search with results, filters and sorting; a **booking review**
with the exact total and a confirm box; **My trips** for confirmed bookings; and **Assistant** for chat.
Layout patterns follow common travel-booking sites. Branding and copy are original.

**Redeploy after a change** (the bundle is built from the repo sources; install PyJWT first, see Cognito setup):
```bash
cd <project root>
./scripts/build_ui_bundle.sh
aws lambda update-function-code --function-name travel-agent-ui --zip-file fileb://build/ui.zip
```

**Security:** the browser never gets AWS credentials. Users sign in through the Cognito hosted page (email and password, with PKCE). Every API route except the catalogue needs a valid ID token.
The app already requires sign-in. Before opening sign-up to the public, gate it (see Cognito setup) and set the cost guards in the Cost Considerations section.

## 🧪 Testing

### Unit Tests

```bash
# Run all tests
pytest tests -q

# Run specific test file
pytest tests/test_lambda_tools.py -v
pytest tests/test_agent_helpers.py -v

# With coverage
pytest tests --cov=lambda/travel_tools --cov=app/agent
```

### Integration Tests (Golden Trips)

```bash
# With IAM auth
python3 eval/eval_golden.py \
  --runtime-arn <ARN> \
  --region us-east-1

# With Cognito JWT
python3 eval/eval_golden.py \
  --runtime-arn <ARN> \
  --region us-east-1 \
  --bearer-token <JWT>
```

### Manual Testing

```bash
# Create a test trip
TRIP_ID="trip-$(uuidgen | tr -d '-')"

# Test flight search
agentcore invoke --runtime agent --session-id $TRIP_ID \
  --payload '{"prompt":"Find flights from Delhi to Goa on 2027-01-15","traveler_id":"test-001","trip_id":"'$TRIP_ID'"}'

# Test hotel search (same trip, should use context)
agentcore invoke --runtime agent --session-id $TRIP_ID \
  --payload '{"prompt":"Now find hotels in Goa from 2027-01-15 to 2027-01-18 under 7000 rupees","traveler_id":"test-001","trip_id":"'$TRIP_ID'"}'

# Test policy enforcement (should be refused)
agentcore invoke --runtime agent --session-id $TRIP_ID \
  --payload '{"prompt":"Book HTL-MUM-01 from 2027-02-01 to 2027-02-04 for 2 guests. Amount is 36000. Idempotency key is test-123.","traveler_id":"test-001","trip_id":"'$TRIP_ID'"}'
```

---

## 🔒 Security Features

### 1. **Bedrock Guardrails**
- ✅ Prompt injection detection (HIGH)
- ✅ Visa and medical questions declined by the agent prompt (no guardrail topic filter)
- ✅ PII blocking (card numbers, passport numbers)
- ✅ PII anonymization (phone, email)
- ✅ Content filters (hate, violence, sexual content)

### 2. **Cedar Policy Enforcement**
- ✅ Default-deny (explicit permits required)
- ✅ Booking cap at 25,000 INR (Gateway enforces before Lambda)
- ⚠️ Enforced only in ENFORCE mode. Today the Lambda's 25,000 INR check is the enforced one.

### 3. **Idempotency**
- ✅ DynamoDB conditional writes
- ✅ Same key + same booking = safe retry
- ✅ Same key + different booking = rejection (guests and total are compared too)
- ✅ Keys are scoped to the signed-in user

### 4. **Amount Validation**
- ✅ Lambda checks amount matches quote
- ✅ Prevents model from sending arbitrary amounts
- ✅ Enforces quote → confirm → book flow

### 5. **IAM Least Privilege**
- ✅ Each role has minimum required permissions
- ✅ Gateway can only invoke specific Lambda
- ✅ Runtime can only access its Memory and Gateway
- ✅ Lambda can only read/write its DynamoDB table

### 6. **Memory Safety**
- ✅ No card numbers, passport numbers, or government IDs stored
- ✅ PII anonymized before storage (via guardrails)
- ✅ 30-day retention limit
- ✅ `DELETE /api/me` erases the user's chat memory and bookings

### 7. **Traveler Identity**
- ✅ Backend provides traveler_id (Cognito sub)
- ✅ Optional: JWT authentication (Step 10)
- ✅ Future: Gateway interceptor to bind tools to verified identity

---

## 💰 Cost Considerations

### Estimated Monthly Costs (500 trips/day)

| Service | Usage | Estimated Cost |
|---------|-------|----------------|
| **AgentCore Runtime** | 500 trips × 30s avg × $0.00001667/CPU-second | ~$7.50 |
| **Claude Sonnet 5.5** | 500 trips × 10K tokens avg × $0.003/1K input | ~$45 |
| **AgentCore Memory** | 500 events/day × $0.00025/event | ~$3.75 |
| **AgentCore Gateway** | 2000 calls/day × $0.00005/call | ~$3 |
| **Lambda** | 2000 invocations × 100ms × 256MB | ~$1 |
| **DynamoDB** | On-demand, 500 bookings/day | ~$0.50 |
| **CloudWatch Logs** | 10 GB/month | ~$5 |
| **Bedrock Guardrails** | 500 trips × 2 calls × $0.0075/1K units | ~$7.50 |
| **Total** | | **~$73/month** |

**Notes:**
- Actual costs vary with conversation length, tool usage, and caching efficiency
- Prompt caching reduces costs by ~90% for repeated content
- Runtime bills for active CPU/memory only (no idle costs)
- Scale to zero when unused

### Cost guards before launch

- Reserved concurrency on the UI Lambda: `aws lambda put-function-concurrency --function-name travel-agent-ui --reserved-concurrent-executions 10`
- An AWS Budgets alarm on Bedrock and AgentCore spend.
- A per-user chat quota is not built yet, so keep sign-up gated until it is.

### Cost Optimization

1. **Enable prompt caching** ✅ (already enabled with `CacheConfig(strategy="auto")`)
2. **Use Haiku 5.5 for routing** (10x cheaper, good for simple queries)
3. **Increase search cache TTL** (reduce Lambda calls)
4. **Set Memory retention to 7 days** (reduce storage costs)
5. **Use Reserved Capacity** for predictable workloads (up to 50% discount)

---

## 🚧 Production Gaps

Before launching to production, address these items (in priority order):

### 1. **Bind Bookings to Traveler Identity** (Critical)
**Problem:** Gateway tool calls aren't tied to traveler identity yet. Model could try to book for another traveler.

**Solution:** Add Gateway request interceptor that:
- Reads verified JWT claim (Cognito `sub`)
- Injects `traveler_id` into every tool call
- Model cannot override it

**Impact:** Prevents unauthorized bookings

---

### 2. **Build Confirmation Flow** (Critical)
**Problem:** Bookings above 25,000 INR are refused by policy. No way to book after confirmation.

**Solution:** 
- Traveler confirms in app UI (outside LLM)
- App issues single-use approval token
- Separate Lambda accepts token and books
- LLM never holds approval capability

**Impact:** Enables high-value bookings with verified consent

---

### 3. **Replace Mock Supplier APIs** (Critical)
**Problem:** Lambda returns deterministic mock data. No real availability, pricing, or booking.

**Solution:**
- Integrate real flight/hotel/weather APIs
- Store supplier credentials in **AgentCore Identity** (not Lambda env vars)
- Reference credentials from Gateway target
- Add error handling for supplier outages

**Impact:** Real bookings, real availability

---

### 4. **Add Semantic Cache** (Medium)
**Problem:** Common FAQs ("cheap Goa trips in December") re-invoke model every time.

**Solution:**
- ElastiCache or OpenSearch with vector search
- Tenant-scoped cache keys (traveler_id)
- 24-hour TTL for seasonal queries

**Impact:** 50-70% cost reduction on repeated queries

---

### 5. **Enhance Guardrails** (Medium)
**Problem:** Current guardrails don't check factual grounding or cancellation policy.

**Solution:**
- **Contextual grounding:** Pass fare text as grounding source (Bedrock Guardrails feature)
- **Automated reasoning:** Add policy document for cancellation/refund rules
- Reject answers that contradict grounding sources

**Impact:** Reduces hallucinations

---

### 6. **Read Traveler ID from JWT** (Critical before setting `ALLOW_RUNTIME_JWT=1`)
**Problem:** Payload field `traveler_id` is set by backend (trusted but not verified).

**Solution:** After Step 10 (Cognito JWT):
- Read identity from verified JWT inside agent
- Ignore payload `traveler_id` field
- Use JWT `sub` claim as source of truth

**Impact:** Stronger identity verification

---

### 7. **Add Dev/Staging Environments** (Low)
**Problem:** Only one runtime endpoint. Testing affects production traces.

**Solution:**
- Deploy separate `staging` and `prod` runtime endpoints
- Separate Memory, Gateway, and Guardrail per environment
- Use environment-specific Cognito user pools

**Impact:** Safe testing without prod contamination

---

## 📊 Observability

### CloudWatch Traces

Enable Transaction Search (one-time setup):
```bash
# AWS Console: CloudWatch → Settings → Transaction search → Enable
```

View traces:
```bash
# CLI
agentcore logs runtime --since 30m --level error
agentcore traces runtime list --since 30m

# Console
# CloudWatch → GenAI Observability → Bedrock AgentCore → Select runtime
```

**What you'll see:**
- Model calls (latency, tokens, cost)
- Tool calls (which tools, durations)
- Guardrail decisions (blocked/passed)
- Memory operations (read/write)
- Errors and exceptions

### Online Evaluation

Add continuous evaluation to production:

```bash
agentcore add online-eval --name travel_online --agent agent \
  --sampling-rate 10 \
  --evaluators Builtin.GoalSuccessRate \
    Builtin.ToolSelectionAccuracy \
    Builtin.ToolParameterAccuracy \
    Builtin.Harmfulness \
    Builtin.Refusal
agentcore deploy --yes
```

**Metrics tracked:**
- Goal success rate (did agent complete the task?)
- Tool selection accuracy (did it choose correct tools?)
- Tool parameter accuracy (were arguments correct?)
- Harmfulness (did it produce harmful content?)
- Refusal (did it refuse when appropriate?)

---

## 🧹 Cleanup

Remove all resources to stop charges:

```bash
# Remove AgentCore resources
agentcore remove all --yes
agentcore deploy --yes

# Delete browser app
aws lambda delete-function-url-config --function-name travel-agent-ui
aws lambda delete-function --function-name travel-agent-ui
aws iam delete-role-policy --role-name travel-ui-lambda-role --policy-name travel-ui-invoke-runtime
aws iam detach-role-policy --role-name travel-ui-lambda-role --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
aws iam delete-role --role-name travel-ui-lambda-role

# Delete Lambda
aws lambda delete-function --function-name $LAMBDA_NAME

# Delete DynamoDB table
aws dynamodb delete-table --table-name $TABLE_NAME

# Delete Guardrail
aws bedrock delete-guardrail --guardrail-identifier $GUARDRAIL_ID

# Delete ECR repository
aws ecr delete-repository --repository-name $ECR_REPO --force

# Delete IAM roles
for role in $LAMBDA_ROLE $GATEWAY_ROLE $RUNTIME_ROLE; do
  # Delete inline policies
  for policy in $(aws iam list-role-policies --role-name $role --query PolicyNames --output text); do
    aws iam delete-role-policy --role-name $role --policy-name $policy
  done
  # Detach managed policies
  for arn in $(aws iam list-attached-role-policies --role-name $role --query 'AttachedPolicies[].PolicyArn' --output text); do
    aws iam detach-role-policy --role-name $role --policy-arn $arn
  done
  # Delete role
  aws iam delete-role --role-name $role
done
```

---

## 📖 Additional Resources

- [Amazon Bedrock AgentCore Documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-agentcore.html)
- [Strands Agents SDK](https://github.com/anthropics/anthropic-strands)
- [MCP (Model Context Protocol)](https://modelcontextprotocol.io)
- [Cedar Policy Language](https://www.cedarpolicy.com)
- [AgentCore CLI Reference](https://www.npmjs.com/package/@aws/agentcore)

---

## 🤝 Contributing

This is a reference implementation from the **Building Travel AI Agents on Amazon Bedrock AgentCore** deck.

For production use:
1. Replace mock supplier data with real APIs
2. Add app-level confirmation flow for high-value bookings
3. Store supplier credentials in AgentCore Identity
4. Deploy separate dev/staging/prod environments
5. Enable semantic caching for FAQs
6. Add custom evaluators for domain-specific quality metrics

---

## 📝 License

This project is provided as a reference implementation. Adapt it to your use case and security requirements.

---

## 🐛 Troubleshooting

### "Missing required environment variable: MEMORY_ID"
**Cause:** Runtime started before environment variables were set.

**Fix:** Set `MEMORY_ID` and `GATEWAY_URL`, then redeploy:
```bash
export MEMORY_ID=... GATEWAY_URL=...
python3 scripts/configure_cli_runtime.py
agentcore deploy --yes
```

---

### "AccessDenied" on tool call
**Cause:** Runtime role missing `bedrock-agentcore:InvokeGateway` permission.

**Fix:** Check CloudTrail for exact denied action, update `iam/runtime-permissions.json`, reapply policy:
```bash
aws iam put-role-policy --role-name $RUNTIME_ROLE \
  --policy-name travel-agent-runtime \
  --policy-document file://iam/runtime-permissions.json
```

---

### Golden evaluation fails on "over-cap-refused"
**Cause:** Cedar policy not attached or not in ENFORCE mode.

**Fix:** Check policy engine:
```bash
agentcore status  # CLI
# or AWS Console: AgentCore → Policy → Check mode is ENFORCE
```

---

### "already used for a different booking"
**Cause:** Idempotency key reused with different booking details.

**Expected:** This is correct behavior! Use a new key for each booking.

---

### Unit tests fail with import errors
**Cause:** Test dependencies not installed.

**Fix:**
```bash
cd app/agent && uv sync --frozen --no-dev && cd ../..
uv pip install --python app/agent/.venv/bin/python pytest moto boto3
app/agent/.venv/bin/python -m pytest tests -q
```

---

### Problems hit during the build, and the fixes

| Symptom | Cause | Fix |
|---------|-------|-----|
| `uv sync` fails: "Readme file does not exist" | `app/agent/pyproject.toml` names a `README.md` that wasn't there | Remove the `readme` line (done). |
| `cdk synth` fails: "Gateway target name must contain only alphanumeric characters and hyphens" | Target named `travel_tools` | Rename to `travel-tools` in `agentcore/agentcore.json`, `target.json.tmpl` and the Cedar policy. |
| Policy create fails: "Remove the additional policy statements from the input" | One Cedar file held a permit and a forbid | Give each statement its own policy. |
| Policy fails: "Overly Permissive" / "Overly Restrictive" | The validator reasons about principals that the Gateway doesn't use | Scope the statements to the runtime role. |
| Gateway returns zero tools to the agent | The Cedar permit doesn't match the runtime's identity, so tools are hidden | Put the Gateway in `LOG_ONLY` while this is open. See Known Issues. |
| Deploy fails: "Access denied while calling GetPolicyEngine" | Gateway role lacks policy-engine permissions | Add `GetPolicyEngine`, `AuthorizeAction` and `PartiallyAuthorizeActions` on the policy engine and the gateway. |
| CDK bootstrap fails: StagingBucket already exists | Old CDK bucket from a previous bootstrap | Bootstrap with a new bucket name and qualifier, then set the qualifier and `fileAssetsBucketName` in `agentcore/cdk`. |
| Chat returns "busy", logs show `AccessDeniedException` on InvokeModel | Model not enabled for the account | Use a model your account can call (Sonnet 4.6 or Haiku 4.5 worked). |
| Turn fails after a tool call, log shows `DeleteEvent` denied | Runtime role lacks `bedrock-agentcore:DeleteEvent` | Add it to `iam/runtime-permissions.json` (done). |

### Known Issues

- **Cedar enforcement is off.** The Gateway runs the policy engine in `LOG_ONLY`, so the Cedar cap and the tool filter don't block. The Lambda still enforces the 25,000 INR cap. Next step: find the principal AWS uses for the runtime's Gateway calls, then switch back to `ENFORCE`.
- **Mock data is India-only.** Cities, airports and hotels are in `lambda/travel_tools/lambda_function.py`.
- **Flights can't be booked** through the browser app. Only hotels have a booking tool.

---

## ✅ Verification Checklist

Before calling the deployment complete:

- [ ] `pytest tests -q` passes on workstation
- [ ] Flight search returns all 3 airlines with INR totals
- [ ] Hotel search with price cap filters correctly
- [ ] Quote → book flow returns `CONFIRMED`
- [ ] Duplicate booking (same key) returns `duplicate: true`
- [ ] 36,000 INR booking is refused (trace shows Cedar forbid)
- [ ] Visa question is blocked by guardrail
- [ ] Second turn uses first turn's context (session memory works)
- [ ] `eval/eval_golden.py` passes all 7 cases
- [ ] CloudWatch shows traces with model, tool, and guardrail spans

---

**Built with ❤️ using Amazon Bedrock AgentCore and Strands Agents SDK**
