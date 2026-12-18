<div align="center">

# ✈️ TravelAgent on Amazon Bedrock AgentCore

**An AI travel assistant and a booking web app, built on Amazon Bedrock AgentCore and the Strands Agents SDK.**

Search flights and hotels, get exact quotes, book with a cap-enforced total, and let the agent remember each trip and each traveller's preferences.

[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![AWS](https://img.shields.io/badge/AWS-AgentCore-FF9900?logo=amazonaws&logoColor=white)](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-agentcore.html)
[![Strands](https://img.shields.io/badge/Strands%20Agents-SDK-7C3AED)](https://strandsagents.com/)
[![Tests](https://img.shields.io/badge/tests-37%20passing-22C55E)](#testing)

[Features](#-features) · [Architecture](#-architecture) · [Quick start](#-quick-start) · [Deploy](#-deploy) · [Docs](#-documentation) · [Contributing](#-contributing)

</div>

---

## ✨ Features

- **🤖 Chat agent:** a Claude model on Amazon Bedrock, with a Strands agent that calls travel tools through an AgentCore Gateway.
- **🧠 Memory:** short-term memory per trip, and long-term preferences per traveller, stored in AgentCore Memory.
- **🛫 Flights and hotels:** fare search for flights, stay search and exact quotes for hotels.
- **🔒 Safe bookings:** idempotent bookings in DynamoDB. A booking above the cap (25,000 INR by default) is refused.
- **🛡️ Guardrails:** Bedrock Guardrails block prompt attacks, harmful content, and card, passport, Aadhaar and PAN numbers. Email and phone numbers are masked. Visa and medical questions are declined by the agent's prompt, not by a topic filter.
- **🌐 Browser app:** a single-file web app with search, results with filters and sorting, a booking review step, trips and an assistant.
- **🔐 Sign-in:** Amazon Cognito user pool with email sign-up. The browser uses the authorization code flow with PKCE, and the API verifies every request's ID token.
- **📦 Infrastructure as code:** deployed with the AgentCore CLI, which generates an AWS CDK app.

## 🏗️ Architecture

```text
 Browser ──Cognito sign-in, then HTTPS──▶ UI Lambda (Function URL)
                                  │
                ┌─────────────────┴──────────────────┐
                │ chat                               │ search / quote / book
                ▼                                    ▼
      AgentCore Runtime (agent)              travel-tools Lambda ◀──┐
        │      │       │                              │               │
        │      │       └── Memory                    ▼               │
        │      └── Guardrail                    DynamoDB (bookings)  │
        ▼                                                             │
     Bedrock (Claude)          AgentCore Gateway (MCP, SigV4) ────────┘
                                  │
                                  └── Cedar policy engine
```

Each component, its IAM role and its deploy step are described in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## 📁 Repository layout

```text
.
├── app/agent/          Agent runtime: Strands agent, memory hooks, entrypoint
├── lambda/travel_tools Travel tools Lambda (5 tools) and Gateway target template
├── web/                Browser app: index.html (UI) and app.py (Lambda API)
├── agentcore/          AgentCore CLI project spec and generated CDK app
├── policy/             Cedar policies for the Gateway
├── guardrail/          Bedrock Guardrail definition
├── iam/                IAM trust and permission policies (templates and rendered)
├── scripts/            Helper to set runtime environment variables
├── eval/               Golden-trip evaluation cases and runner
├── tests/              Unit tests (no AWS calls)
└── docs/               Full deployment guide and reference
```

## 🚀 Quick start

**Requirements:** an AWS account with Bedrock model access, AWS credentials, Node.js 24 or newer, Python 3.12, and [uv](https://docs.astral.sh/uv/).

```bash
# 1. Install dependencies for the agent and the tests
cd app/agent && uv sync --frozen --no-dev && cd ../..
uv pip install --python app/agent/.venv/bin/python pytest moto boto3

# 2. Run the unit tests
app/agent/.venv/bin/python -m pytest tests -q
```

## 🌍 Deploy

The deployment is step by step in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). It covers DynamoDB, IAM roles, the Lambda, the guardrail, AgentCore Memory, the Gateway, the Cedar policy, the runtime, and the browser app.

Summary:

1. Render the policy files with `python3 scripts/render_config.py` (they hold account-specific ARNs). Then create the DynamoDB table, IAM roles, `travel-tools` Lambda and Bedrock guardrail.
2. Install the AgentCore CLI and create the project: `agentcore add memory | gateway | gateway-target | runtime`.
3. Set runtime environment variables with `scripts/configure_cli_runtime.py`, then run `agentcore deploy`.
4. Deploy the browser app (`web/`) as a Lambda with a Function URL.

> [!IMPORTANT]
> Use a model your account can call. Check Bedrock model access in the console first. Your `GUARDRAIL_ID` and `GUARDRAIL_VERSION` come from step 1.

## 🧪 Testing

```bash
app/agent/.venv/bin/python -m pytest tests -q        # unit tests, no AWS calls
```

The golden-trip evaluation runs against a deployed runtime:

```bash
python3 eval/eval_golden.py --runtime-arn <RUNTIME_ARN> --region us-east-1
```

## 🧭 Known limitations

- **Cedar enforcement is off.** The Gateway policy engine runs in `LOG_ONLY`. The 25,000 INR booking cap is still enforced in the travel-tools Lambda.
- **Mock supplier data.** Flights, hotels and weather come from deterministic mock data for India. Replace it with real supplier APIs before production.
- **Flights are search-only** in the browser app. Only hotels can be booked.
- **No roles yet.** Every signed-in user is a traveller. There is no admin or agent role.
- **Demo bookings.** A hotel booking is saved to DynamoDB only. No hotel is contacted and nothing is charged. It shows in "My trips" only in the browser that made it.
- **Sample data.** Weather, fares and rates are sample data, and the agent says so when it quotes them.
- **Runtime trusts `traveler_id`.** Do not enable the Cognito JWT authorizer (`ALLOW_RUNTIME_JWT=1`) until the runtime reads identity from the verified token.
- **No privacy notice yet.** *Delete my data* erases chat memory and bookings. The Cognito account itself stays; remove it with `aws cognito-idp admin-delete-user`. Chat memory is kept for 30 days.

## 📚 Documentation

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): full deployment guide, file-by-file reference, troubleshooting, and cost notes
- [SECURITY](#-security): reporting and hardening notes

## 🛡️ Security

- The browser never gets AWS credentials. The UI Lambda calls the runtime with its own IAM role.
- Every API route except the catalogue needs a valid Cognito ID token. The Lambda checks the signature against the user pool's public keys, the audience, the issuer, and the expiry.
- Through the browser app, the chat traveller ID comes from the token's `sub`, so a user can't chat as someone else. The runtime itself still trusts the `traveler_id` payload field, so keep its access IAM-only.
- Secrets are not stored in the repo. Keep `agentcore/.env.local` and any access keys out of version control (see `.gitignore`).
- Least-privilege IAM: each role has only the actions it needs. The runtime role includes `DeleteEvent` for the memory session manager.
- The policy files are rendered from templates, so the account ID is not in them. `agentcore/` is managed by the AgentCore CLI and still holds the account ID and resource IDs, and the account ID is in git history. Keep the repo private, or rewrite history and move `agentcore/` values to placeholders before making it public.

## 🤝 Contributing

Contributions are welcome. Please:

1. Fork the repo and create a branch from `main`.
2. Run `app/agent/.venv/bin/python -m pytest tests -q` and make sure it passes.
3. Keep changes small and explain the reason in the pull request.

## 📄 License

No license file has been added yet. Add a `LICENSE` file before publishing the repo publicly.

---

<div align="center">

Built with [Amazon Bedrock AgentCore](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-agentcore.html) and the [Strands Agents SDK](https://strandsagents.com/).

</div>
