"""Sets environment variables, IAM policy files and optional Cognito JWT inbound auth on the CLI project's
'agent' runtime. Edits agentcore/agentcore.json; run it before `agentcore deploy`.

Environment variables read: MEMORY_ID, GATEWAY_URL, GUARDRAIL_ID, GUARDRAIL_VERSION, MODEL_ID,
AWS_REGION, COGNITO_USER_POOL_ID, COGNITO_CLIENT_ID. Empty values are skipped.
"""

import json
import os
import sys
from pathlib import Path

SPEC = Path("agentcore/agentcore.json")
RUNTIME_NAME = "agent"
ENV_KEYS = ["MEMORY_ID", "GATEWAY_URL", "GUARDRAIL_ID", "GUARDRAIL_VERSION", "MODEL_ID"]
POLICY_FILES = ["iam/runtime-permissions.json"]


def main() -> int:
    spec = json.loads(SPEC.read_text())
    runtime = next((r for r in spec.get("runtimes", []) if r.get("name") == RUNTIME_NAME), None)
    if runtime is None:
        print(f"runtime '{RUNTIME_NAME}' not found in {SPEC}", file=sys.stderr)
        return 1

    # Keep variables this script does not manage; replace only the ones it sets.
    kept = [e for e in runtime.get("envVars", []) if e.get("name") not in ENV_KEYS]
    runtime["envVars"] = kept + [{"name": k, "value": os.environ[k]} for k in ENV_KEYS if os.environ.get(k)]
    runtime["additionalPolicies"] = POLICY_FILES

    pool = os.environ.get("COGNITO_USER_POOL_ID", "")
    client = os.environ.get("COGNITO_CLIENT_ID", "")
    region = os.environ.get("AWS_REGION", "us-east-1")
    if pool and client and os.environ.get("ALLOW_RUNTIME_JWT") != "1":
        # The runtime still takes traveler_id from the payload, so a JWT authorizer would let any
        # signed-in user call the runtime as another traveler. Opt in only after the runtime reads
        # the identity from the verified token (docs/DEPLOYMENT.md, "Read Traveler ID from JWT").
        print("refusing to enable the Cognito JWT authorizer: set ALLOW_RUNTIME_JWT=1 to override",
              file=sys.stderr)
        return 1
    if pool and client:
        runtime["authorizerType"] = "CUSTOM_JWT"
        runtime["authorizerConfiguration"] = {
            "customJwtAuthorizer": {
                "discoveryUrl": f"https://cognito-idp.{region}.amazonaws.com/{pool}/.well-known/openid-configuration",
                "allowedClients": [client],
            }
        }

    SPEC.write_text(json.dumps(spec, indent=2) + "\n")
    print(f"configured runtime '{RUNTIME_NAME}': env={[e['name'] for e in runtime['envVars']]}, "
          f"authorizer={runtime.get('authorizerType', 'AWS_IAM')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
