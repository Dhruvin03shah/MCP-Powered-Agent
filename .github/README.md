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

## Quick start

On Windows, install Git, Python 3.13 and Node.js 22 with npm. Run the following in PowerShell.

```powershell
git clone https://github.com/Dhruvin03shah/MCP-Powered-Agent.git
cd MCP-Powered-Agent
.\Setup.cmd
& ".\frontend\Open Chat.cmd"
```

Try **Tool tester → Local notes** with the query `launch` without an API key. For chat, set a Groq or Gemini key and model ID in `.env` and restart Weave. Use sample data because hosted models can receive tool results.

## Evaluation

Weave answered **24 of 29 tasks correctly** and recovered **15 of 18 rate-limited tasks**. The [benchmark](../benchmark.json) used real models with 15 live tasks and 14 simulated scenarios.
