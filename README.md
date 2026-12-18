<div align="center">

# ✈️ TravelAgent on Amazon Bedrock AgentCore

**An AI travel assistant and a booking web app, built on Amazon Bedrock AgentCore and the Strands Agents SDK.**

Search flights and hotels, get exact quotes, book with a cap-enforced total, and let the agent remember each trip and each traveller's preferences.

[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![AWS](https://img.shields.io/badge/AWS-AgentCore-FF9900?logo=amazonaws&logoColor=white)](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-agentcore.html)
[![Strands](https://img.shields.io/badge/Strands%20Agents-SDK-7C3AED)](https://strandsagents.com/)
[![Tests](https://img.shields.io/badge/tests-58%20passing-22C55E)](#-testing)

[Project](#-project) · [About](#-about) · [Prerequisites](#-prerequisites) · [Tech stack](#-tech-stack) · [Step by step](#-step-by-step) · [Testing](#-testing) · [Limitations](#-known-limitations)

</div>

---

## 📌 Project

TravelAgent is a demo of a travel-booking product with an AI assistant in front of it. There are two ways in:

- **A web app** where a signed-in user searches flights and hotels, reviews a price, and books a hotel.
- **A chat assistant** that answers in plain language and calls the same travel tools behind the scenes.

Both use the same travel tools, so the answers match what the web app shows.

> **Status: demo.** The flight, hotel and weather data is sample data. Hotel bookings are saved but no hotel is contacted and nothing is charged.

## 💡 About

The project shows how the pieces of an AI agent fit together on AWS:

| Piece | What it does, in one line |
|-------|---------------------------|
| **Agent** | The chat brain. It reads the user's message, decides which tool to call, and writes the answer. |
| **Tools** | Search flights, search hotels, get a quote, book a hotel, get the weather. |
| **Gateway** | The safe door between the agent and the tools. Only allowed calls get through. |
| **Memory** | Remembers each trip's conversation and each traveller's preferences. |
| **Guardrail** | Blocks prompt attacks and sensitive numbers such as card and passport numbers. |
| **Web app** | The browser screens: search, results, booking review, trips and chat. |
| **Sign-in** | Email sign-up and sign-in. Every request is checked against a signed token. |

**Rules the system enforces:**
- A booking above **25,000 INR** is refused, whatever the chat says.
- Booking the same request twice does not create two bookings.
- The price the user confirms is the price that gets booked.
- Users can delete their chat history and bookings from the app.

## 🧰 Prerequisites

You need:

- **An AWS account** with access to Amazon Bedrock models, and permission to create the services listed in the tech stack.
- **AWS credentials** on your machine (for example through `aws configure`).
- **Bedrock model access** for the Claude model you choose. Check it in the Bedrock console first.
- **Python 3.12** and [uv](https://docs.astral.sh/uv/) (installs the agent's dependencies).
- **Node.js 24 or newer** (for the AgentCore CLI and the CDK app).
- **AWS CLI** and **Git**.

## 🧱 Tech stack

| Layer | Technology |
|-------|-----------|
| AI model | Claude on Amazon Bedrock |
| Agent framework | Strands Agents SDK (Python) |
| Agent hosting | Amazon Bedrock AgentCore Runtime |
| Tool access | AgentCore Gateway (MCP) with a Cedar policy engine |
| Memory | AgentCore Memory (short-term per trip, long-term per traveller) |
| Safety | Bedrock Guardrails |
| Tools backend | AWS Lambda (`travel-tools`), with DynamoDB for bookings |
| Web app | One HTML page (`web/index.html`) and a Lambda API (`web/app.py`) behind a Function URL |
| Sign-in | Amazon Cognito user pool (email, PKCE, ID-token checks) |
| Infrastructure | AgentCore CLI, which generates an AWS CDK app |
| Tests | pytest, moto |

## 🪜 Step by step

This is the short version. The full commands and the reasons behind each step are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

**Phase 1: Set up your values**
1. Choose a region, for example `us-east-1`, and note your account ID.
2. Run `python3 scripts/render_config.py` with those values. It creates the policy files from their templates.

**Phase 2: Build the AWS basics**
3. Create the DynamoDB table for bookings.
4. Create the IAM roles, so each part has only the permissions it needs.
5. Deploy the `travel-tools` Lambda.
6. Create the Bedrock guardrail and note its ID and version.

**Phase 3: Build the agent**
7. Install the AgentCore CLI and add the memory, gateway, policy and runtime.
8. Set the runtime's settings with `scripts/configure_cli_runtime.py`, then run `agentcore deploy`.
9. Note the runtime, gateway and memory IDs, render the policies again, and redeploy.

**Phase 4: Add the web app**
10. Create the Cognito user pool and its app client.
11. Build the browser bundle with `./scripts/build_ui_bundle.sh`.
12. Deploy it as the `travel-agent-ui` Lambda, and turn on its Function URL.
13. Open the URL, sign up, search, book a demo hotel and try the chat.

**Phase 5: Check it works**
14. Run the unit tests and the golden-trip evaluation (see [Testing](#-testing)).

> [!IMPORTANT]
> Use a model your account can call. Check Bedrock model access in the console first. The guardrail ID and version from phase 2 go into the runtime's settings in phase 3.

## 🧪 Testing

Unit tests need no AWS account:

```bash
cd app/agent && uv sync --frozen --no-dev && cd ../..
uv pip install --python app/agent/.venv/bin/python pytest moto boto3
app/agent/.venv/bin/python -m pytest tests -q
```

The golden-trip evaluation runs against a deployed runtime:

```bash
python3 eval/eval_golden.py --runtime-arn <RUNTIME_ARN> --region us-east-1
```

## 📁 Repository layout

```text
.
├── app/agent/           Agent runtime: Strands agent, memory hooks, entrypoint
├── lambda/travel_tools/ Travel tools Lambda (5 tools) and Gateway target template
├── web/                 Browser app: index.html (UI) and app.py (Lambda API)
├── agentcore/           AgentCore CLI project spec and generated CDK app
├── policy/              Cedar policy templates for the Gateway
├── guardrail/           Bedrock Guardrail definition
├── iam/                 IAM policy templates (*.tmpl are rendered into *.json)
├── scripts/             render_config.py, build_ui_bundle.sh, configure_cli_runtime.py
├── eval/                Golden-trip evaluation cases and runner
├── tests/               Unit tests (no AWS calls)
└── docs/                Full deployment guide and reference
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

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): full deployment guide, file-by-file reference, troubleshooting and cost notes
- [docs/CONSOLE_GUIDE.md](docs/CONSOLE_GUIDE.md): build the whole stack in the AWS console, service by service (no CLI needed)
- [agentcore/cdk/README.md](agentcore/cdk/README.md): per-account CDK settings

## 🛡️ Security

- The browser never gets AWS credentials. The UI Lambda calls the runtime with its own IAM role.
- Every API route except the catalogue needs a valid Cognito ID token. The Lambda checks the signature against the user pool's public keys, the audience, the issuer and the expiry.
- Through the browser app, the chat traveller ID comes from the token's `sub`, so a user can't chat as someone else. The runtime itself still trusts the `traveler_id` payload field, so keep its access IAM-only.
- Secrets are not stored in the repo. Keep `agentcore/.env.local` and any access keys out of version control (see `.gitignore`).
- Least-privilege IAM: each role has only the actions it needs.
- The policy files are rendered from templates, so the account ID is not in them. `agentcore/` is managed by the AgentCore CLI and still holds the account ID and resource IDs, and the account ID is in git history. Keep the repo private, or rewrite history and move `agentcore/` values to placeholders before making it public.

## 🤝 Contributing

1. Fork the repo and create a branch from `main`.
2. Run `app/agent/.venv/bin/python -m pytest tests -q` and make sure it passes.
3. Keep changes small and explain the reason in the pull request.

## 👋 Follow along

- **LinkedIn:** [aiops-genai-developer](https://www.linkedin.com/in/aiops-genai-developer)
- **AWS Builder Center:** [builder.aws.com](https://builder.aws.com/)
- **Medium:** [@soumya14041987](https://medium.com/@soumya14041987)
- **YouTube:** [@soumyadipchatterjee2267](https://www.youtube.com/@soumyadipchatterjee2267)
- **X:** [@AIWithSoumya](https://x.com/AIWithSoumya)

## 📄 License

No license file has been added yet. Add a `LICENSE` file before publishing the repo publicly.

---

<div align="center">

Built with [Amazon Bedrock AgentCore](https://docs.aws.amazon.com/bedrock/latest/userguide/agents-agentcore.html) and the [Strands Agents SDK](https://strandsagents.com/).

</div>
