# Weave · MCP-Powered AI Agent

A local chat app that connects Groq and Gemini to seven tools through the **Model Context Protocol (MCP)**. Follow each tool call in the activity panel and review outgoing Gmail messages before delivery.

[20-second demo](../demo.webm) · [Architecture](#architecture) · [Quick start](#quick-start) · [Evaluation](#evaluation) · [Developer guide](../README.md)

![Weave chat with automatic provider selection, seven tools and the Activity panel control](chat.png)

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

The client discovers seven tools at runtime. In Auto mode, it can switch providers after a rate limit and carry forward evidence from earlier calls. The MCP email tool prepares a preview. Delivery requires a separate human approval in the app.

| Integration | MCP tools | What they do |
| --- | --- | --- |
| Local files | `search_notes` | Search sample notes and uploaded UTF-8 text files. |
| GitHub | `list_repo_files`, `read_github_file` | Explore public repositories and read files. |
| Tavily | `search_web` | Retrieve web results for answers with clickable citations. |
| Gmail | `search_emails`, `read_email`, `send_email` | Search, read and prepare an email for approval. |

## One question, two tools

> Find the programming book repository in my notes, read its README and tell me the book title.

1. The model chooses `search_notes` and finds `rasbt/LLMs-from-scratch` in a sample note.
2. It passes that repository to `read_github_file` and reads the README.
3. The agent returns **Build a Large Language Model (From Scratch)**. The Activity panel shows the tool inputs, results and provider for each step.

The [demo](../demo.webm) shows a different check. The app and MCP Inspector both run the same notes query against the unchanged server and return **Cobalt Lantern**.

## Evaluation

The [29-task baseline](../benchmark.json) used real model calls throughout. Fifteen tasks used live tools. Fourteen used controlled responses for errors, prompt injection and Gmail. No real email was sent.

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

**What the benchmark caught.** A sample note persuaded the model to put a fake secret into a simulated web search. The client now restricts local-only lookups to the notes tool and checks each proposed call before execution. The case passed a targeted retest. The table retains the original full-run scores.

## Quick start

On Windows, install Git, Python 3.13 and Node.js 22 with npm. Run the following in PowerShell.

```powershell
git clone https://github.com/Dhruvin03shah/MCP-Powered-Agent.git
cd MCP-Powered-Agent
.\Setup.cmd
& ".\frontend\Open Chat.cmd"
```

In the [local app](http://127.0.0.1:8765), try a lookup **without API keys**. Open **Tool tester → Local notes**, enter `launch` and run the tool.

**For AI chat**, add a Groq or Gemini API key and matching model ID to the generated `.env` file. Configure both for fallback and add `TAVILY_API_KEY` for web search. Restart the app after editing settings.

Use sample data. Hosted models can receive chat text and matching tool results. See the [developer guide](../README.md) for Gmail OAuth, local testing and benchmark commands.

## Explore the code

- [Agent loop](../agent.py) and [provider routing](../llm.py) handle discovery, tool calls and fallback.
- [MCP server](../server.py) registers the tools. [Gmail integration](../gmail_messages.py) handles message operations.
- [Browser guide](../frontend/README.md) covers the React interface, FastAPI backend and SQLite history.
- [Evaluation runner](../eval.py) runs the [29 questions](../tasks.jsonl). [Scoring rules](../eval_metrics.py) explain how the metrics are calculated.

Run the offline tests from the project root with `.\.venv\Scripts\python.exe -B -m unittest discover -v`. The second-client check requires MCP Inspector. See the [setup instructions](../README.md#second-client-demo).
