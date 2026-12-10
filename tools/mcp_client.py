import os, asyncio, certifi, sys
from typing import cast

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from pathlib import Path
from langchain_groq import ChatGroq
#from custom_weather_mcp_server import OPENWEATHER_API_KEY

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()


BASE = Path(__file__).resolve().parent.parent   # project root (parent of tools/)
load_dotenv(BASE / ".env")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
AVIATION_STACK_API_KEY = os.getenv("AVIATIONSTACK_API_KEY")

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is missing. Please add it to your .env file.")


# =======================
# LLM
# =======================

llm = ChatGroq(
    model="openai/gpt-oss-120b",
    api_key=GROQ_API_KEY,
    max_retries=8,
    timeout=120,
)


client = MultiServerMCPClient(
    {
        "travily": {
            "transport": "streamable_http",
            "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}"
        },
        "aviationstack": {
            "transport": "stdio",
            "command": "uvx",
            "args": [
            "aviationstack-mcp"
            ],
            "env": {
                "AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY
            }
            },
        "weather": {
            "transport": "stdio",
            "command": sys.executable,     # the interpreter running this app (.venv)
            "args": [str(BASE / "custom_weather_mcp_server.py")],
            "env": {**os.environ, "OPENWEATHER_API_KEY": OPENWEATHER_API_KEY},
        },

    }
)

# Check if the client is connected to all servers
async def get_all_tools():

    tools = await client.get_tools()

    print("\nAvailable MCP Tools:\n")

    for tool in tools:
        print(tool.name)

    return tools

#==============================================
# Tavily and Aviation Tools
#==============================================

search_tool = None
aviation_tools = {}

async def initialize_mcp():

    global search_tool
    global aviation_tools

#    if search_tool is not None and aviation_tools:
    if search_tool is not None:
        return

    tools = await client.get_tools()

    print("\nAvailable MCP Tools:\n")

    for tool in tools:
        print(tool.name)

    search_tool = next(
        tool
        for tool in tools
        if tool.name == "tavily_search"
    )

    aviation_tools = {
        tool.name: tool
        for tool in tools
        if tool.name != "tavily_search"
    }

# This function can be used to call the tavily_search tool with a query in backend.py
async def tavily_mcp_search(query: str):
    await initialize_mcp()
    result = await search_tool.ainvoke(
        {
            "query": query
        }
    )
    return result

async def aviation_mcp_call(
    tool_name: str,
    tool_args: dict = None
):
    tools = await client.get_tools()

    tool = next(
        t for t in tools
        if t.name == tool_name
    )

    result = await tool.ainvoke(
        tool_args or {}
    )

    return result


# ==================================
# Weather Tools
# ==================================

weather_tool = None
forecast_tool = None


#async def initialize_weather_tools():
 #   global weather_tool, forecast_tool

  #  if weather_tool is None:
   #     return

   # tools = await client.get_tools()

#    weather_tool = next(
 #       t for t in tools
  #      if t.name == "get_current_weather"
   # )

    #forecast_tool = next(
     #   t for t in tools
      #  if t.name == "get_forecast"
    #)

weather_tool = None
forecast_tool = None

async def initialize_weather_tools():
    global weather_tool, forecast_tool

    if weather_tool is not None and forecast_tool is not None:
        return

    tools = await client.get_tools(server_name="weather")
    by_name = {t.name: t for t in tools}
    weather_tool = by_name["get_current_weather"]
    forecast_tool = by_name["get_forecast"]

async def weather_mcp_search(city: str):
    await initialize_weather_tools()

    return await weather_tool.ainvoke(
        {
            "city": city
        }
    )

async def forecast_mcp_search(city: str):

    await initialize_weather_tools()

    return await forecast_tool.ainvoke(
        {
            "city": city
        }
    )


# ===========================================
# Destination Extractor
# ===========================================

def extract_destination(query: str):

    prompt = f"""
            Extract only the destination city or country 
          
            Query:
            {query}
    
            Return only destination name. 
            """

    response = llm.invoke(prompt)

    return response.content.strip()