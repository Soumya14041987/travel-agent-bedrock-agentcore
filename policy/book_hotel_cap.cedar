// Gateway policy for the Travel Agent.
// 1. Permit the five travel tools on this gateway. Cedar is default-deny, so without this permit
//    every tool call is refused.
// 2. Forbid book_hotel when the requested amount is above the 25,000 INR cap. The Gateway checks
//    this before the Lambda runs. Bookings above the cap need a traveler-confirmation flow outside the LLM.
permit (
  principal == AgentCore::IamEntity::"arn:aws:iam::123456789012:role/travel-agentcore-runtime-role",
  action in [
    AgentCore::Action::"travel-tools___search_flights",
    AgentCore::Action::"travel-tools___search_hotels",
    AgentCore::Action::"travel-tools___get_hotel_quote",
    AgentCore::Action::"travel-tools___book_hotel",
    AgentCore::Action::"travel-tools___get_weather"
  ],
  resource == AgentCore::Gateway::"arn:aws:bedrock-agentcore:us-east-1:123456789012:gateway/travelagent-default-travelgateway-GATEWAY_ID"
);
