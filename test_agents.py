import asyncio
import json
from agents.orchestrator import orchestrator


async def run_tests():
    print("=== Testing BMS Autonomous Agent Workforce ===")

    # Test 1: Triage Agent (Language & Intent detection)
    print("\n--- Test 1: Triage Agent (Bangla inquiry) ---")
    res1 = await orchestrator.dispatch(
        user_input="Bhai apnader shop ta kothay? ar eid collection kobe asbe?",
        context={"tenant_id": "tenant_123", "tenant_name": "Apex Footwear"}
    )
    print(f"Routed To: {res1.get('routed_agent')}")
    print(f"Model: {res1.get('model_used')}")
    print(f"Latency: {res1.get('total_latency_ms')} ms")
    print(f"Output: {res1.get('output')}")

    # Test 2: Order & Address Parsing (Banglish address)
    print("\n--- Test 2: Order & Address Agent (Banglish messy address) ---")
    res2 = await orchestrator.dispatch(
        user_input="Ami 2 ta polo shirt nibo. Delivery address: House 42, Road 11, Banani, Dhaka. Phone: 01711223344",
        context={"tenant_id": "tenant_123"}
    )
    print(f"Routed To: {res2.get('routed_agent')}")
    print(f"Model: {res2.get('model_used')}")
    print(f"Latency: {res2.get('total_latency_ms')} ms")
    print(f"Output: {res2.get('output')}")
    print(f"Steps: {json.dumps(res2.get('steps'), indent=2)}")

    # Test 3: Inventory Agent (Deep reasoning on stock & reorder)
    print("\n--- Test 3: Inventory Agent (Reorder calculation) ---")
    res3 = await orchestrator.dispatch(
        user_input="Analyze stock for SKU POLO-BLK-L. Current stock is 10 units, selling 5 units per day with 5-day supplier lead time.",
        context={"tenant_id": "tenant_123"}
    )
    print(f"Routed To: {res3.get('routed_agent')}")
    print(f"Model: {res3.get('model_used')}")
    print(f"Latency: {res3.get('total_latency_ms')} ms")
    print(f"Output: {res3.get('output')}")
    print(f"Steps: {json.dumps(res3.get('steps'), indent=2)}")

    print("\n=== All Agent Tests Finished ===")


if __name__ == "__main__":
    asyncio.run(run_tests())
