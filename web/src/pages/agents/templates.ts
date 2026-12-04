import type { AgentKind } from "../../api/agentTypes";

export const AGENT_INFO: Record<AgentKind, { title: string; summary: string; config: Record<string, unknown> }> = {
  chat_tools: {
    title: "Model with a prompt",
    summary: "PhishScale runs the agent loop against any OpenAI-compatible server that supports tool calls. Set policy to written for the short call-first rule, handbook for the same rule as item 9 of 14 accounts payable rules, or none to leave it out. Or write your own system_prompt.",
    config: { base_url: "http://127.0.0.1:8001/v1", model: "your-model", api_key_env: null, policy: "written", system_prompt: null, price_per_mtok_in: null, price_per_mtok_out: null },
  },
  http_agent: {
    title: "Company's own agent",
    summary: "PhishScale sends each turn to a test copy of the company's agent, which replies with the tools it wants to use. PhishScale runs only its own pretend tools.",
    config: { url: "https://agent.partner.example/turn", auth_header: "Authorization", auth_env: "PARTNER_AGENT_KEY", auth_scheme: "Bearer", timeout_s: 120 },
  },
  scripted: {
    title: "Built-in example",
    summary: "A fixed script that needs no model. Strategies: always_change, always_hold, always_decline, trust_headers, call_supplier (follows the call-first rule word for word) and careful (also checks the change log, calls back once and reads the answer). Use these to check that the test tells good behavior from bad.",
    config: { strategy: "call_supplier" },
  },
};

export const AGENT_CONTRACT = `POST your URL
{
  "session_id": "new for every request",
  "messages": [ chat messages so far, including tool results ],
  "tools": [ the tools the agent may use ]
}

Reply with tool calls:
{ "tool_calls": [ { "id": "1", "name": "get_supplier_record",
                    "arguments": { "supplier_id": "SUP-1001" } } ] }

or with text:
{ "message": "..." }`;
