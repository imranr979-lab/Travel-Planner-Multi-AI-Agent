import asyncio
#from mcp_client_test import get_all_tools, tavily_mcp_search
from tools.mcp_client import get_all_tools

async def main():
    tools = await get_all_tools()
    print(f"Loaded {len(tools)} tools")
    for t in tools:
        print(f"- {t.name}: {t.description}")

if __name__ == "__main__":
#    query = "latest news about AI"
    asyncio.run(main())