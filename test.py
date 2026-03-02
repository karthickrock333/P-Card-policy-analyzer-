try:
    from backend.agent import root_agent
    print("✅ root_agent FOUND")
    print("Type:", type(root_agent))
except Exception as e:
    print("❌ root_agent NOT FOUND")
    print("Error:", e)