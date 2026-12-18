# Console Guide: Build TravelAgent in the AWS Console

This guide builds the whole TravelAgent stack by clicking through the AWS Management Console instead of running the AgentCore CLI. It covers every AgentCore service the project uses (Runtime, Memory, Gateway, Policy) and the AWS services around them (DynamoDB, Lambda, IAM, Bedrock Guardrails, Cognito).

> **Console labels.** AWS changes console wording from time to time. The labels below are the ones to look for, but where a label differs, match the field by its meaning. Every value you type comes from this repo, so the console names do not affect the design. If a screen has no field for something, the [CLI commands in DEPLOYMENT.md](DEPLOYMENT.md) do the same job.

---

## 0. Before you start

### 0.1 Choose your values

Write these down first. Every later step uses them.

| Value | Example | Used for |
|-------|---------|----------|
| Region | `us-east-1` | Everything. Use one region for the whole stack. |
| Account ID | `123456789012` | Shown top-right in the console (click your name). |
| Table name | `travel-booking-idempotency` | DynamoDB bookings |
| Travel tools Lambda | `travel-tools` | Gateway target |
| Travel tools role | `travel-tools-lambda-role` | Lambda execution role |
| Gateway role | `travel-agentcore-gateway-role` | Gateway calls the Lambda |
| Runtime role | `travel-agentcore-runtime-role` | The agent: model, memory, gateway |
| Web Lambda role | `travel-agent-ui-role` | Browser app API |
| Web Lambda | `travel-agent-ui` | Browser app |
| Guardrail | `travel-agent-guardrail` | Input and output safety |
| Memory | `TravelMemory` | Trip and traveller memory |
| Gateway | `TravelGateway` | MCP endpoint for the tools |
| Policy engine | `TravelPolicy` | Cedar rules on tool calls |
| Runtime | `agent` | The agent itself |
| Model | `global.anthropic.claude-sonnet-5-5` | The Claude model the agent calls |

### 0.2 Get the policy files

The IAM and Cedar files contain account-specific ARNs, so they are generated from templates. On your computer, from the repo root:

```bash
export ACCOUNT_ID=123456789012 AWS_REGION=us-east-1 LAMBDA_NAME=travel-tools LAMBDA_ARN=x TABLE_NAME=travel-booking-idempotency ECR_REPO=travel-agent
# Not created yet: placeholders for now. Real values come in Step 8.
export RUNTIME_ARN=x RUNTIME_ROLE_ARN=x GATEWAY_ARN=x GATEWAY_ROLE_ARN=x GATEWAY_URL=x MEMORY_ARN=x MEMORY_ID=x
export GUARDRAIL_ID=x GUARDRAIL_VERSION=1 MODEL_ID=global.anthropic.claude-sonnet-5-5   # placeholders; fill in later (see section 10)
python3 scripts/render_config.py
```

Open the rendered files you need from `iam/` and `policy/` in a text editor. You will paste them into the console.

### 0.3 Check model access

Open **Amazon Bedrock → Model access** and confirm you have access to the Claude model in section 0.1. Without it the agent fails on its first message.

---

## 1. DynamoDB: the bookings table

Console path: **DynamoDB → Tables → Create table**

1. **Table name:** `travel-booking-idempotency`
2. **Partition key:** `idempotency_key`, type **String**. Leave the sort key empty.
3. **Table settings:** choose **Default settings** (on-demand capacity).
4. Choose **Create table** and wait for status **Active**.

The Lambda writes one item per booking. The key is `owner#idempotency_key`.

---

## 2. IAM: four roles

Console path: **IAM → Roles → Create role**

You will create four roles. For each one, the steps are the same:
1. Choose the **trust policy** (the "Trusted entity type").
2. Add the **permissions** (inline policy, or the managed policy named).
3. Give it the name from the table in 0.1.

### 2.1 Runtime role: `travel-agentcore-runtime-role`

- **Trusted entity:** custom trust policy. Paste the contents of `iam/trust-agentcore.json`.
- **Permissions:** add an inline policy named `travel-agent-runtime`. Paste the contents of `iam/runtime-permissions.json` (rendered). It covers the model, the guardrail, memory, the gateway and logs.

### 2.2 Gateway role: `travel-agentcore-gateway-role`

- **Trusted entity:** custom trust policy. Paste `iam/trust-agentcore.json`.
- **Permissions:** add an inline policy named `travel-agent-gateway`. Paste `iam/gateway-permissions.json` (rendered). It lets the gateway invoke the `travel-tools` Lambda and read the policy engine.

### 2.3 Travel tools Lambda role: `travel-tools-lambda-role`

- **Trusted entity:** AWS service → **Lambda**. (Or paste `iam/lambda-trust.json`.)
- **Permissions:**
  - Attach the managed policy **AWSLambdaBasicExecutionRole** (logs).
  - Add an inline policy named `travel-tools-bookings`. Paste `iam/lambda-permissions.json` (rendered). It allows `GetItem` and `PutItem` on the bookings table.

### 2.4 Browser app role: `travel-agent-ui-role`

- **Trusted entity:** AWS service → **Lambda**. (Or paste `iam/web-lambda-trust.json`.)
- **Permissions:**
  - Attach **AWSLambdaBasicExecutionRole**.
  - Add an inline policy named `travel-agent-ui`. Paste `iam/web-lambda-permissions.json` (rendered). It lets the app invoke the runtime, read and delete bookings, and delete the user's memory. The `RUNTIME_ARN` and `MEMORY_ARN` placeholders must already hold real values, so render again once section 8 and section 6 are done.

---

## 3. Lambda: the travel tools

Console path: **Lambda → Functions → Create function**

1. Choose **Author from scratch**.
2. **Function name:** `travel-tools`. **Runtime:** **Python 3.13**. **Architecture:** **x86_64** (the Lambda needs no extra packages).
3. **Execution role:** *Use an existing role* → `travel-tools-lambda-role`.
4. Choose **Create function**.

**Upload the code.** The function is one file, `lambda/travel_tools/lambda_function.py`:

1. On the **Code** tab, delete the placeholder code.
2. Create a new file named `lambda_function.py` in the editor and paste the contents of the repo file. Or zip the file (`zip -j travel-tools.zip lambda/travel_tools/lambda_function.py`) and choose **Upload from → .zip file**.
3. Set **Handler** (under **Runtime settings**) to `lambda_function.lambda_handler`.

**Configuration:**
- **General configuration:** timeout **10 seconds**, memory **256 MB**.
- **Environment variables:**

  | Key | Value |
  |-----|-------|
  | `IDEMPOTENCY_TABLE` | `travel-booking-idempotency` |
  | `BOOKING_HARD_CAP_INR` | `25000` |
  | `SEARCH_CACHE_TTL_SECONDS` | `300` |

Copy the function's **ARN** from the top of the page. You need it in section 6.

---

## 4. Bedrock Guardrail

Console path: **Amazon Bedrock → Guardrails → Create guardrail**

1. **Name:** `travel-agent-guardrail`. **Blocked input message:** `Sorry, I can't help with that in this travel assistant.`
2. **Blocked output message:** `I can't share that. I can help with your trip plans instead.`
3. **Content filters:** turn on the filters below. Set the strength as shown (input / output).

   | Filter | Input | Output |
   |--------|-------|--------|
   | Prompt attacks | High | None |
   | Hate | High | High |
   | Insults | Medium | Medium |
   | Sexual | High | High |
   | Violence | High | High |
   | Misconduct | Medium | Medium |

4. **Denied topics:** none. Visa and medical questions are declined by the agent's prompt instead.
5. **Sensitive information filters:**
   - PII type **Credit or debit card number** → **Block**.
   - PII types **Phone** and **Email** → **Anonymize**.
   - **Custom regex** (add three, action **Block**). Use the names and patterns from `guardrail/guardrail.json`:
     - `IN_PASSPORT`: `\b[A-PR-WYa-pr-wy][1-9]\d{6}\b`
     - `IN_AADHAAR`: `\b[2-9]\d{3}\s?\d{4}\s?\d{4}\b`
     - `IN_PAN`: `\b[A-Z]{5}[0-9]{4}[A-Z]\b`
6. Choose **Create guardrail**.
7. On the guardrail page, choose **Create version**. Note the **Guardrail ID** and the **Version** number. The runtime needs both.

---

## 5. AgentCore Memory: `TravelMemory`

Console path: **Amazon Bedrock AgentCore → Memory → Create memory**

1. **Name:** `TravelMemory`.
2. **Short-term memory event expiry:** **30 days**.
3. **Long-term memory strategies:** add two.
   - **Semantic memory** (facts). Name: `facts`. Namespace: `/users/{actorId}/facts`.
   - **User preference memory**. Name: `preferences`. Namespace: `/users/{actorId}/preferences`.
   The `{actorId}` part is filled in by the agent with the traveller's ID. Keep the braces as typed.
4. Choose **Create**. Wait until the status is **Active**.
5. Copy the **Memory ID** (format `TravelMemory-xxxxxxxx`) and the **Memory ARN**. You need both.

---

## 6. AgentCore Gateway: `TravelGateway`

Console path: **Amazon Bedrock AgentCore → Gateways → Create gateway**

The gateway is the only door the agent uses to reach the tools.

**6.1 Create the gateway**

1. **Name:** `TravelGateway`.
2. **Protocol:** **MCP**.
3. **Inbound authorization:** **AWS IAM**. Only callers with a SigV4 signature (the runtime) can reach the gateway.
4. **Service role:** *Use an existing role* → `travel-agentcore-gateway-role`.
5. Leave semantic search **off**.
6. Choose **Create gateway** and wait until the status is **Ready**.
7. Copy the gateway's **URL** (ends in `/mcp`) and its **ARN**. The runtime needs the URL. The policy engine needs the ARN.

**6.2 Add the tool target**

1. On the gateway page, choose **Add target** (or **Add another target**).
2. **Target name:** `travel-tools`.
3. **Target type:** **Lambda function**. Paste the `travel-tools` function ARN from section 3.
4. **Tool schema:** upload or paste `lambda/travel_tools/tool_schema.json`. It defines five tools: `search_flights`, `search_hotels`, `get_hotel_quote`, `book_hotel` and `get_weather`.
5. **Outbound authorization:** the gateway role invokes the Lambda (set by section 2.2).
6. Choose **Create target** and wait until it is **Ready**.

---

## 7. AgentCore Policy engine: `TravelPolicy`

Console path: **Amazon Bedrock AgentCore → Policy engines → Create policy engine**

Create the engine **after** the gateway (section 6), because you attach it to the gateway.

**7.1 Create the engine**

1. **Name:** `TravelPolicy`.
2. Choose **Create**.

**7.2 Add two Cedar policies**

Create one policy at a time, pasting the rendered Cedar text:

1. **Name:** `book_hotel_cap`. **Source:** paste `policy/book_hotel_cap.cedar` (rendered). It permits the five tools for the runtime role.
2. **Name:** `book_hotel_cap_limit`. **Source:** paste `policy/book_hotel_cap_limit.cedar` (rendered). It forbids `book_hotel` above 25,000 INR.
3. Set **Validation mode** to **Fail on any findings** for `book_hotel_cap` and **Ignore all findings** for `book_hotel_cap_limit`, matching the repo's settings.

**7.3 Attach the engine to the gateway in LOG_ONLY mode**

1. Open `TravelGateway` → **Edit** (or **Policy engine**).
2. **Policy engine:** `TravelPolicy`.
3. **Mode:** **LOG_ONLY**. The policies are evaluated and the decisions are logged, but nothing is blocked yet.
4. Save.

> **Why LOG_ONLY.** The repo ships in LOG_ONLY because the runtime's principal has not been verified against the gateway's logs yet. Read the decisions in CloudWatch first. Switch the mode to **ENFORCE** only after the decisions match what you expect (see the Troubleshooting section of DEPLOYMENT.md). The 25,000 INR cap is enforced by the Lambda either way.

---

## 8. AgentCore Runtime: the `agent`

Console path: **Amazon Bedrock AgentCore → Agent runtimes → Create agent runtime**

The agent is the Python code in `app/agent/`. The console takes a zip of that code with its dependencies.

**8.1 Build the code package** (on your computer, from the repo root)

The runtime runs on ARM64 Linux, so the dependencies must be built on an ARM64 Linux machine. Use an ARM EC2 instance (for example `t4g`) or an ARM CloudShell if your region has one.

> **Do not cross-build from a Mac or an x86 laptop.** The dependency `caio` (pulled in by the OpenTelemetry distribution) compiles a native module. Building it for Linux ARM64 from another machine fails with "built wheel … is not compatible". If you cannot get an ARM64 Linux machine, skip this section and let the AgentCore CLI build the package (`agentcore deploy`, see [DEPLOYMENT.md](DEPLOYMENT.md)).

On the ARM64 Linux machine, from the repo root:

```bash
mkdir -p build/agent
(cd app/agent && uv export --frozen --no-dev --no-hashes --no-emit-project > ../../build/requirements.txt)
uv pip install --target build/agent -r build/requirements.txt --python-version 3.13
cp app/agent/*.py build/agent/
(cd build/agent && zip -q -r ../agent.zip .)
```

Copy `build/agent.zip` back to the machine you use for the console, then upload it in 8.2. The entrypoint is `main.py`, at the top of the zip.

**8.2 Create the runtime**

1. **Name:** `agent`.
2. **Code source:** **Upload a zip** → `build/agent.zip` from 8.1.
3. **Runtime:** **Python 3.13**. **Architecture:** **ARM64**.
4. **Entrypoint:** `main.py`.
5. **Execution role:** *Use an existing role* → `travel-agentcore-runtime-role`.
6. **Inbound authorization:** **AWS IAM**. The web Lambda reaches the runtime with its own IAM role.
7. **Environment variables:**

   | Key | Value |
   |-----|-------|
   | `MEMORY_ID` | the Memory ID from section 5 |
   | `GATEWAY_URL` | the gateway URL from section 6 (ends in `/mcp`) |
   | `GUARDRAIL_ID` | the guardrail ID from section 4 |
   | `GUARDRAIL_VERSION` | the guardrail version from section 4 |
   | `MODEL_ID` | `global.anthropic.claude-sonnet-5-5` (or the model you checked in 0.3) |

8. Choose **Create agent runtime** and wait until its status is **Ready**.
9. Copy the **Runtime ARN** (format `arn:aws:bedrock-agentcore:…:runtime/agent-…`) and the **Endpoint** (the `DEFAULT` endpoint). The web app needs the ARN.

> **Config drift.** The repo's `agentcore/agentcore.json` pins `MODEL_ID` to `global.anthropic.claude-sonnet-4-6`, and `app/agent/config.py` defaults to `claude-sonnet-5-5`. Pick one value and use it in both places. Console-created runtimes do not read `agentcore.json`.

---

## 9. Amazon Cognito: sign-in

Console path: **Amazon Cognito → User pools → Create user pool**

**9.1 The user pool**

1. **Sign-in options:** **Email**. **Username:** email.
2. **Self-registration:** turn it **on** only for a public launch. For a private test, turn it **off** and create users yourself (see the cost note in DEPLOYMENT.md).
3. **Required attributes:** **email**.
4. **Email delivery:** **Send email with Cognito** (for testing).
5. Create the pool. Copy the **User pool ID** (format `us-east-1_xxxxxxx`).

**9.2 The hosted domain**

1. On the pool, open **App integration → Domain**.
2. Choose **Create Cognito domain** and pick a unique prefix (for example `travel-agent-yourname`). Note the prefix.

**9.3 The app client**

1. Open **App integration → App clients → Create app client**.
2. **Application type:** **Public client** (no client secret). The browser uses PKCE.
3. **Allowed OAuth flows:** **Authorization code grant**. **Scopes:** `openid`, `email`, `profile`.
4. **Identity providers:** **Cognito user pool** only.
5. **Callback URL** and **Sign-out URL:** the browser app's Function URL with a trailing `/` (add it after section 10.3; edit the client then).
6. Choose **Create**. Copy the **Client ID**.

---

## 10. The browser app: `travel-agent-ui`

Console path: **Lambda → Functions → Create function**

**10.1 Build the bundle** (on your computer)

```bash
./scripts/build_ui_bundle.sh
```

This writes `build/ui.zip`, which holds `app.py`, `index.html` and `lambda_function.py`.

The PyJWT library must be bundled for Linux. Run these from the repo root, after the build script above:

```bash
uv pip install --target build/ui-deps "PyJWT[crypto]" --python-platform x86_64-manylinux2014 --python-version 3.13 --only-binary=:all:
(cd build/ui-deps && zip -q -r ../ui.zip .)
```

The second command adds the packages to `build/ui.zip`, so upload that one file. The packages sit at the top of the zip, next to `app.py`.

**10.2 Create the function**

1. **Function name:** `travel-agent-ui`. **Runtime:** **Python 3.13**. **Architecture:** **x86_64**.
2. **Execution role:** *Use an existing role* → `travel-agent-ui-role`.
3. Choose **Create function**, then **Upload from → .zip file** → `build/ui.zip`.
4. **Handler:** `app.lambda_handler`.
5. **Timeout:** **30 seconds**. **Memory:** **512 MB**.
6. **Environment variables:**

   | Key | Value |
   |-----|-------|
   | `RUNTIME_ARN` | the runtime ARN from section 8 |
   | `MEMORY_ID` | the Memory ID from section 5 |
   | `COGNITO_USER_POOL_ID` | from section 9.1 |
   | `COGNITO_CLIENT_ID` | from section 9.3 |
   | `COGNITO_DOMAIN` | the prefix from section 9.2 |
   | `COGNITO_REGION` | `us-east-1` |
   | `IDEMPOTENCY_TABLE` | `travel-booking-idempotency` |
   | `BOOKING_HARD_CAP_INR` | `25000` |
   | `SEARCH_CACHE_TTL_SECONDS` | `300` |

**10.3 Turn on the public URL**

1. On the function, open **Configuration → Function URL → Create function URL**.
2. **Auth type:** **NONE**. The app checks every API call's Cognito token itself.
3. Copy the **Function URL**.
4. Go back to the Cognito app client (9.3) and set **Callback URL** and **Sign-out URL** to the Function URL with a trailing `/`.
5. Re-render the IAM policies if you have not yet (section 0.2) so `web-lambda-permissions.json` has the real runtime and memory ARNs, then update the role's inline policy `travel-agent-ui` with the new content.

---

## 11. Check it works

Work through these in order. Stop at the first failure and fix it before going on.

1. **Lambda test:** on `travel-tools`, **Test** with an event of `{"origin":"DEL","destination":"GOI","depart_date":"2030-01-15","passengers":2}`. The tool name comes from the Gateway, so the test may report `unknown tool`. That is expected. A `Test` run that returns `{"error": ...}` shows the code is loaded.
2. **Gateway:** on `TravelGateway`, check the target status is **Ready** and the tools list shows five tools.
3. **Runtime logs:** open the runtime's **CloudWatch logs** and check the start-up messages have no `Missing required environment variable`.
4. **Browser app:** open the Function URL, sign up with your email, and confirm the sign-in page redirects back.
5. **Search:** search flights DEL to GOI. You should see three fares.
6. **Booking:** book a Goa hotel. Confirm the review shows the total, then book. The result shows a demo reference.
7. **Chat:** ask "What is the weather in Goa on 2030-01-15?". The answer should say it is sample data.
8. **Cap:** ask the chat to book a Mumbai hotel above 25,000 INR. It should be refused.
9. **Delete data:** open **My trips → Delete my data**. Sign-in should end and the bookings should be gone.

Check the gateway's policy decisions in CloudWatch. In LOG_ONLY mode you will see the decisions, but nothing is blocked.

---

## 12. Clean up (in this order)

Delete in the reverse order of creation, so nothing is left pointing at something that no longer exists:

1. Lambda `travel-agent-ui` and its Function URL.
2. Cognito user pool.
3. AgentCore runtime `agent`.
4. AgentCore Gateway target `travel-tools`, then the gateway `TravelGateway`.
5. AgentCore policy engine `TravelPolicy` (after detaching it from the gateway).
6. AgentCore Memory `TravelMemory`.
7. Bedrock guardrail `travel-agent-guardrail` (delete its versions first).
8. Lambda `travel-tools`.
9. DynamoDB table `travel-booking-idempotency`.
10. IAM roles: `travel-agent-ui-role`, `travel-agentcore-runtime-role`, `travel-agentcore-gateway-role`, `travel-tools-lambda-role`.
11. CloudWatch log groups for each Lambda and the runtime.

---

## 13. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Runtime stays in **Creating** or fails | Zip built for the wrong architecture, or missing dependency | Rebuild with `--python-platform aarch64-manylinux2014` (section 8.1) and check the runtime's CloudWatch logs |
| Chat says the assistant is unavailable | Runtime ARN wrong, or role lacks `bedrock-agentcore:InvokeAgentRuntime` | Check the `RUNTIME_ARN` env var and the `travel-agent-ui` policy |
| `AccessDeniedException` from the model | Model access not granted, or model ID wrong | Check section 0.3 and `MODEL_ID` |
| Tools return `unknown tool` in Lambda test | Expected: the tool name comes from the Gateway | Test through the agent instead |
| Gateway calls fail with access denied | Gateway role missing `lambda:InvokeFunction` | Check section 2.2 |
| Booking refused: `does not match the current quote` | Price changed between quote and booking, or a stale page | Reopen the booking review and confirm the new total |
| Sign-in loops back to the sign-in page | Callback URL in Cognito does not match the Function URL | Fix the callback URL (section 9.3) |
| Guardrail blocks normal travel text | Filter too strict | Lower the input strength for that filter, then create a new guardrail version and update `GUARDRAIL_VERSION` |

---

## Sources

- AgentCore getting started (console and CLI): https://aws.amazon.com/bedrock/agentcore/getting-started
- AgentCore developer guide, get started: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-toolkit.html
- Create an AgentCore gateway: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-create.html
- Gateway console creation: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-create-console.md
- Gateway inbound authorization: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-inbound-auth.html
- Gateway prerequisites and permissions: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-prerequisites-permissions.html
- Policy getting started: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-getting-started.html
- Gateway with a Memory connector (console): https://docs.amazonaws.cn/bedrock-agentcore/latest/devguide/memory-gateway-connector-console.html
