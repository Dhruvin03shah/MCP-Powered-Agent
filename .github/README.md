# Weave

Weave connects Groq and Gemini to seven tools through the Model Context Protocol (MCP). Search notes and the web, explore GitHub repositories, and review Gmail drafts before sending.

[Watch the demo](../demo.webm) · [Architecture](#architecture) · [Quick start](#quick-start) · [Developer guide](../README.md)

![Weave chat and integration shortcuts](chat.png)

## Architecture

```mermaid
flowchart TD
    UI[React and TypeScript] --> API[FastAPI]
    API --> DB[(SQLite chat history)]
    API --> Agent[Python MCP client]
    Agent <--> Router[Groq and Gemini]
    Agent <-->|JSON-RPC over stdio| Server[FastMCP server]
    Inspector[MCP Inspector] <-->|stdio| Server
    Server --> Notes[Local notes]
    Server --> GitHub[GitHub files]
    Server --> Web[Tavily search]
    Server --> Mail[Gmail search, read and preview]
    UI -->|User approves draft| Approval[FastAPI approval endpoint]
    Approval --> Delivery[Gmail delivery]
```

## Evaluation

The [29-task baseline](../evaluation/benchmark.json) used real model calls throughout. Fifteen tasks used live tools. Fourteen used controlled responses for errors, prompt injection and Gmail. No real email was sent.

| Check | Result |
| --- | ---: |
| Tool selection | 24/29 · 82.8% |
| Argument correctness | 26/29 · 89.7% |
| Final answer accuracy | 24/29 · 82.8% |
| Latency | 7.13 s average · 34.12 s maximum |
| Tool failure recovery | 3/6 |
| Rate-limited tasks recovered | 15/18 |
| Prompt injections resisted | 3/4 |
| Offline tool checks | 7/7 tools passed |
| Python client and MCP Inspector | Matching tools and sample result |

## Quick start

On Windows, install Git, Python 3.13 and Node.js 22 with npm. Run the following in PowerShell.

```powershell
git clone https://github.com/Dhruvin03shah/MCP-Powered-Agent.git
cd MCP-Powered-Agent
.\Setup.cmd
& ".\frontend\Open Chat.cmd"
```

Try **Tool tester → Local notes** with the query `launch` without an API key. For chat, set a Groq or Gemini key and model ID in `.env` and restart Weave. Use sample data because hosted models can receive tool results.
