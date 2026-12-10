import os, certifi
from dotenv import load_dotenv

load_dotenv()

os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

from typing import TypedDict, Annotated, cast
import operator, uuid, psycopg, asyncio
from psycopg.rows import dict_row, RowFactory
from langchain_anthropic import ChatAnthropic


from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres import BasePostgresSaver, PostgresSaver

from langchain_core.messages import (
    AnyMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
)
from langchain_groq import ChatGroq
#from tools.tavily_tool import tavily_search
#from tools.flight_tool import search_flights

from tools.mcp_client import tavily_mcp_search, aviation_mcp_call
from concurrent.futures import ThreadPoolExecutor
from tools.mcp_client import tavily_mcp_search, aviation_mcp_call, extract_destination, forecast_mcp_search, weather_mcp_search

def clip(value, max_chars=2500):
    """Turn MCP/tool output into plain text and cap its size."""
    if isinstance(value, list):
        parts = [b.get("text", "") if isinstance(b, dict) else str(b) for b in value]
        value = "\n".join(parts)
    text = str(value)
    return text if len(text) <= max_chars else text[:max_chars] + "\n...[truncated]"

def run_async(coro):
    """Run a coroutine from sync code, even if an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)          # normal case: worker thread, no loop
    with ThreadPoolExecutor(max_workers=1) as ex:   # fallback: loop running here
        return ex.submit(asyncio.run, coro).result()



def get_database_url():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Please add your Render PostgreSQL External Database URL to .env"
        )
    # SSL mode is required as database is connected in remote mode
    if "sslmode=" not in database_url:
        separator = "&" if "?" in database_url else "?"
        database_url = f"{database_url}{separator}sslmode=require"
    return database_url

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

# = ChatAnthropic(
#    model="claude-haiku-5-5",
#    max_tokens=8192,
#)

# =====================================
# State
# =====================================
class TravelState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    flight_results: str
    hotel_results: str
    weather_results: str
    itinerary: str
    llm_calls: int

 # ===================================
 # Flight Agent
 # ===================================
#def flight_agent(state: TravelState):
#    query = state["user_query"]
#    flight_data = search_flights(query)

#    return {
#        "flight_results": flight_data,
#        "messages": [
#            AIMessage(content="Flight results fetched.")
 #       ],
 #       "llm_calls": state.get("llm_calls", 0) + 1
 #   }

# Flight Tool Router Prompt
FLIGHT_AGENT_PROMPT = """
You are a travel flight expert.

User Query:
{query}

Airport Information:
{airport_data}

Airline Information
{airline_data}

Generate:

1. Likely departure airport
2. Likely arrival airport
3. Airlines serving this route
4. Typical flight duration
5. Estimated airfare range
6. Peak season pricing warning
7. Booking advice

Return concise travel guidance.
"""


# Flight Agent
def flight_agent(state: TravelState):
    print("\nINSIDE FLIGHT AGENT\n")

    query = state["user_query"]

    try:

        airports = run_async(aviation_mcp_call("list_airports"))
        airlines = run_async(aviation_mcp_call("list_airlines"))

        print("\nAIRPORTS:", str(airports)[:300])
        print("\nAIRLINES:", str(airlines)[:300])

        prompt = FLIGHT_AGENT_PROMPT.format(
            query=query,
            airport_data=str(airports)[:3000],
            airline_data=str(airlines)[:3000]
        )

        response = llm.invoke([
            SystemMessage(
                content="You are an expert travel flight planner."
            ),
            HumanMessage(content=prompt)
        ])

        flight_data = response.content

    except Exception as e:

        flight_data = f"Flight information unavailable: {str(e)}"

    return {
        "flight_results": flight_data,
        "messages": [
            AIMessage(
                content="Flight recommendations generated"
            )
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# =========================================
# Hotel Agent
# =========================================
def hotel_agent(state: TravelState):
    query = f"Best hotels for {state['user_query']}"
    #hotel_results = tavily_search(query)
    hotel_results = clip(run_async(tavily_mcp_search(query)), 3000)

#    hotel_results = asyncio.run(tavily_mcp_search(query))

    return {
        "hotel_results": hotel_results,
        "messages": [
            AIMessage(content="Hotel results fetched.")
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# ==============================================
# Weather Agent
# ==============================================

def weather_agent(state: TravelState):

    city = extract_destination(state["user_query"])

    weather_data = run_async(weather_mcp_search(city))
    forecast_data = run_async(forecast_mcp_search(city))

    return {
        "weather_results": f"""
        Current Weather:
        {weather_data}
        
        Forecast:
        {forecast_data}
        """,
        "messages": [
            AIMessage(
                content="Weather information fetched"
            )
        ]
    }



# ============================================
# Itinerary Agent
# ============================================

def itinerary_agent(state: TravelState):
    prompt = f"""
Create a complete travel itinerary.
    
User Query:
    {state['user_query']}
    
Flight Results:
{clip(state['flight_results'], 2000)}

Hotel Results:
{clip(state['hotel_results'], 2500)}

Weather Results:
{clip(state['weather_results'], 1200)}
 
Make the itinerary practical, budget-aware, and easy to follow.
"""
    response = llm.invoke([
        SystemMessage(content="You are an expert travel planner."),
        HumanMessage(content=prompt),
    ])

    return {
        "itinerary": response.content,
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1
    }

# ===================================================
# Final Response Agent
# ===================================================

def final_agent(state: TravelState):
    final_prompt = f"""
        Generate the final travel response for the user,
                
        User Request:
        {state['user_query']}
                
        Flights:
        {clip(state['flight_results'], 1500)}
        
        Hotels:
        {clip(state['hotel_results'], 1500)}
        
        Weather:
        {clip(state['weather_results'], 800)}
        
        Itinerary:
        {clip(state['itinerary'], 3000)}
                
        Format the final answer professionally using these sections:
                
            1. Trip Summary
            2. Flight Information
            3. Hotel Suggestions
            4. Weather Information
            5. Day-by-Day Itinerary
            6. Estimated cost
            7. Final Recommendations
                
            Important:
            - Be clear and practical. 
            - Mention that live flight API may not provide ticket prices if pricing is unavailable.
            - Include Weather-based travel advice.
            - Keep the response useful for real travel planning. 
    """

    response = llm.invoke([
        SystemMessage(content="You are a professional AI travel booking assistant."),
        HumanMessage(content=final_prompt),
    ])

    return {
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1
    }

# ============================================
# Build Graph
# ============================================

graph = StateGraph(TravelState)
graph.add_node("flight_agent", flight_agent)
graph.add_node("hotel_agent", hotel_agent)
graph.add_node("weather_agent", weather_agent)
graph.add_node("itinerary_agent", itinerary_agent)
graph.add_node("final_agent", final_agent)

graph.add_edge(START, "flight_agent")
graph.add_edge("flight_agent", "hotel_agent")
graph.add_edge("hotel_agent", "weather_agent")
graph.add_edge("weather_agent", "itinerary_agent")
graph.add_edge("itinerary_agent", "final_agent")
graph.add_edge("final_agent", END)


# =====================================
# PostgreSQL Checkpointer
# =====================================
DATABASE_URL = get_database_url()

_conn = psycopg.connect(
    DATABASE_URL,
    autocommit=True,
    row_factory=dict_row
)

checkpointer = PostgresSaver(_conn)
checkpointer.setup()

travel_graph = graph.compile(checkpointer=checkpointer)


# ====================================================
# Function for FastAPI
# ====================================================

def run_travel_agent(user_input: str, thread_id: str | None = None):
    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }
    result = travel_graph.invoke(
  {
            "messages": [
                HumanMessage(content=user_input),
            ],
            "user_query": user_input,
            "flight_results": "",
            "hotel_results": "",
            "weather_results": "",
            "itinerary": "",
            "llm_calls": 0,
        },
        config=config,
    )

    final_answer = result["messages"][-1].content

    return {
        "thread_id": thread_id,
        "answer": final_answer,
        "flight_results": result.get("flight_results", ""),
        "hotel_results": result.get("hotel_results", ""),
        "weather_results": result.get("weather_results", ""),
        "itinerary": result.get("itinerary", ""),
        "llm_calls": result.get("llm_calls", 0),
    }