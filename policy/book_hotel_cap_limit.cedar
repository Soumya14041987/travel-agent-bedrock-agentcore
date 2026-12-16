// Booking cap: refuse book_hotel above 25,000 INR. Checked by the Gateway before the Lambda runs.
forbid (
  principal == AgentCore::IamEntity::"arn:aws:iam::054037100898:role/travel-agentcore-runtime-role",
  action == AgentCore::Action::"travel-tools___book_hotel",
  resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-east-1:054037100898:gateway/travelagent-default-travelgateway-vzyx0y0xek"
)
when { context.input.amount_inr > 25000 };
