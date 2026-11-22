# BMS Agents

Hybrid **Rust + Python** AI & Autonomous Agents runtime (`theshoaibme/agents`).

## Folder Structure

```text
agents/
├── Cargo.toml / Cargo.lock   # Rust crate manifest
├── src/                      # Rust gateway, call-sim, guardrails, prompt manager, router
├── main.py                   # Python FastAPI server entrypoint
├── client.py                 # LLM client wrapper
├── config.py                 # Python settings loader
├── requirements.txt          # Python dependencies
├── agents/                   # Domain agents (orchestrator, sales, order, payment, logistics, etc.)
├── core/                     # Base agent, guardrails, prompt loader
├── bridge/                   # Hybrid bridge (browser, memory, orchestration, sandbox, tools, voice)
├── runtime/                  # Runtime policies, coalescing, slot-fill, RBAC gate
├── tools/                    # Agent tool registry & business tools
├── lang/                     # Language detection & lexicon
├── mcp_server/               # MCP server entrypoint
├── templates/                # Profile & overlay templates
├── config/                   # YAML configuration (agents, models, routing, call_profiles, tools)
├── prompts/                  # Role, route, system, and template prompts
├── data/                     # Benchmark datasets
├── docs/                     # API documentation (API.md) & Postman collection (api.json)
├── scripts/                  # CLI & verification scripts (sim_call.py, test_agents.py, test_all_endpoints.sh)
└── tests/                    # Rust integration tests & Python pytest suite
```

## Quick Start

```bash
# Rust gateway tests
cargo test

# Python test suite
pytest -q

# Run Python FastAPI server
uvicorn main:app --reload

# Run CallSim CLI
python scripts/sim_call.py --offline
```
