# Travel-Planner-Multi-AI-Agent

[![Python](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![LangGraph](https://img.shields.io/badge/built%20with-LangGraph-7c3aed.svg)](https://langchain-ai.github.io/langgraph/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688.svg)](https://fastapi.tiangolo.com/)

**Travel Planner** is a multi-agent, AI-powered trip planning app. You describe a trip in plain English, and a team of LangGraph agents searches flights, finds hotels, drafts an itinerary and returns one structured travel plan. Conversations are saved in PostgreSQL, so follow-up requests keep their context.

> Example: *"Plan a complete 7 days Japan trip from USA including flights, hotels and sightseeing under 5K."*

## Features

- **Multi-agent workflow** built with LangGraph: Flight, Hotel, Itinerary and Final Response agents share one `TravelState`.
- **Natural-language routing**: the flight tool detects origin and destination from the request, with airport and country lookups. If only a destination is given, it uses a default origin airport (`IAD`, configurable).
- **Live web research** for hotels through Tavily.
- **Persistent memory**: LangGraph checkpoints are stored in PostgreSQL (for example, Render Postgres) and keyed by `thread_id`.
- **FastAPI backend and web UI**: a responsive light-theme front end with copy and PDF export.
- **Swappable LLM**: Groq (`openai/gpt-oss-120b`) by default, with an Anthropic Claude option in the code.

## Architecture

```mermaid
flowchart LR
    U[User / Browser] -->|POST /api/travel| API[FastAPI app.py]
    API --> G[LangGraph travel_graph]
    subgraph G[LangGraph workflow]
        direction LR
        F[flight_agent] --> H[hotel_agent] --> I[itinerary_agent] --> FR[final_agent]
    end
    F -. AviationStack .-> AV[(AviationStack API)]
    H -. search .-> TV[(Tavily)]
    I -. LLM .-> LLM[(Groq LLM)]
    FR -. LLM .-> LLM
    G <-->|checkpoints| PG[(PostgreSQL)]
```

The full diagram set, including planned MCP and supervisor designs, is in `Architecture/TripMate_AI_Architecture.excalidraw`. Open it at [excalidraw.com](https://excalidraw.com).

## Tech stack

| Layer | Technology |
|---|---|
| Agents / orchestration | LangGraph, LangChain |
| LLM | Groq `openai/gpt-oss-120b` (optional: Anthropic Claude via `langchain-anthropic`) |
| Tools / APIs | AviationStack (flights), Tavily (web search) |
| Memory | PostgreSQL via `langgraph-checkpoint-postgres` and `psycopg` |
| Backend | FastAPI, Uvicorn, Pydantic |
| Frontend | HTML, CSS, vanilla JavaScript (Jinja2 template) |

## Project structure

```
.
├── app.py                 # FastAPI app: routes, static files, templates
├── backend.py             # LangGraph agents, state, checkpointer, run_travel_agent()
├── tools/
│   ├── flight_tool.py     # AviationStack search + route parsing
│   └── tavily_tool.py     # Tavily web search wrapper
├── templates/index.html   # Web UI
├── static/                # style.css, script.js
├── test.py                # Command-line test of the full agent
├── requirements.txt
└── TripMate_AI_Architecture.excalidraw
```

## Getting started

### Prerequisites
- Python 3.11 (conda recommended)
- A PostgreSQL database (a free [Render](https://render.com) Postgres works)
- API keys: [Groq](https://console.groq.com), [Tavily](https://tavily.com), [AviationStack](https://aviationstack.com)

### Install

```bash
git clone https://github.com/imranr979-lab/Travel-Planner-Multi-AI-Agent.git
cd Travel-Planner-Multi-AI-Agent

conda create -n travel python=3.11 -y
conda activate travel
pip install -r requirements.txt
```

### Configure

Create a `.env` file in the project root. **Never commit it** (it is already in `.gitignore`).

```env
GROQ_API_KEY=your_groq_key
TAVILY_API_KEY=your_tavily_key
AVIATIONSTACK_API_KEY=your_aviationstack_key
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME
DEFAULT_ORIGIN_IATA=IAD
# Optional, only if you switch to Claude in backend.py
# ANTHROPIC_API_KEY=your_anthropic_key
```

Use your Render **External Database URL**. `sslmode=require` is added automatically if missing.

### Run

```bash
python app.py
```

Open <http://127.0.0.1:8000>. To test from the terminal without the UI:

```bash
python test.py
```

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Web UI |
| `GET` | `/health` | Health check |
| `POST` | `/api/travel` | Run the agent workflow |

`POST /api/travel` request:

```json
{ "message": "Plan a 4 day Dubai trip for next month", "thread_id": null }
```

Response:

```json
{
  "success": true,
  "thread_id": "user_3f9a...",
  "answer": "## Trip Summary ...",
  "flight_results": "...",
  "hotel_results": "...",
  "itinerary": "...",
  "llm_calls": 4
}
```

Send the returned `thread_id` with the next request to continue the same conversation. See the [wiki](../../wiki) for details.

## Known limitations

- The AviationStack free plan returns **live flight data**, not fares or future schedules, so the final answer notes that ticket prices may be unavailable.
- The free plan only supports HTTP, not HTTPS, on some account tiers.
- Groq's free tier has token-per-minute limits, which can cause retries on long requests.
- The agents currently run in a fixed order. Supervisor routing, guardrails and human-in-the-loop review are designed in the architecture file but not implemented yet.

## Roadmap

- [ ] MCP servers for flights, hotels and weather
- [ ] Weather and budget agents
- [ ] Supervisor agent with dynamic agent selection
- [ ] Input guardrails (relevance, safety, PII)
- [ ] Human-in-the-loop approval before the final plan
- [ ] Streaming progress to the UI

## Security

Keep API keys and `DATABASE_URL` only in `.env` or your host's secret store. If a key is ever committed or pasted publicly, revoke and rotate it right away.

## License

Released under the [MIT License](LICENSE).
