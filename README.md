# Weave · Developer guide

A local chat app lets Groq or Gemini choose among seven MCP tools for notes, public GitHub files, Tavily search and test Gmail, with human approval for delivery.

[Watch the 20-second demo](demo.webm) · [Inspect the benchmark](evaluation/benchmark.json) · [Project overview](.github/README.md)

The walkthrough shows the app's Tool tester and MCP Inspector executing `search_notes(query="launch")`. Both return **Cobalt Lantern** from the same Python server. This checks interoperability independently of model behavior.

## Quick start on Windows

Use Python 3.13 and Node.js 22 with npm. Run these commands in PowerShell from the project root. Close the editor after entering your settings.

```powershell
.\Setup.cmd
notepad .env
& ".\frontend\Open Chat.cmd"
```

Setup installs the Python requirements, builds the React app from its lockfile and creates a missing `.env`. Set either Groq or Gemini's API key and matching tool-capable model ID from your dashboard. Configure both for automatic fallback. Add `TAVILY_API_KEY` for web search. Restart the app after changing settings. The sample notes in **Tool tester** work without provider keys.

Open [local chat](http://127.0.0.1:8765) and ask “Find the programming book repository in my notes and read its README to tell me the title.” Expand **Activity** to inspect the notes lookup, repository path and response. See the [browser guide](frontend/README.md) for uploads, history and tool controls.

Use sample data only. The model provider receives chat text and tool results, including matched notes or mail. Web queries go to Tavily. A local-only lookup restricts tool calls while still using a hosted model. The paperclip stores files locally. Search supports UTF-8 text, Markdown, CSV, TSV and logs. PDF and Word files are storage-only.

## Architecture

```mermaid
flowchart TD
    U[User] --> UI[React and TypeScript]
    UI --> API[FastAPI on loopback]
    API --> DB[(Local SQLite history)]
    API --> A[agent.py · MCP client]
    CLI[CLI or evaluation] --> A
    A <--> L[llm.py · Groq or Gemini]
    A <-->|JSON-RPC over stdio| S[server.py · FastMCP]
    I[MCP Inspector] <-->|stdio| S
    S --> N[Local notes]
    S --> G[GitHub REST]
    S --> T[Tavily]
    S --> M[Gmail search, read and preview]
    UI -->|Human reviews and approves| H[FastAPI approval endpoint]
    H --> D[Gmail delivery]
```

## Measured results

The December 22, 2026 Auto / Live baseline used real Groq and Gemini calls at temperature zero with a two-second pause. Fifteen cases used live tools including bundled notes, public repositories and Tavily. Fourteen used isolated error, injection or Gmail responses. All three designated multi-tool cases passed. No real email was sent. [Sanitized results](evaluation/benchmark.json) include model IDs, code fingerprints, timings and tool names.

| Check | Result | Scoring |
| --- | --- | --- |
| Tool selection | 24/29 (82.8%) | Compare the set of requested tool names. |
| Arguments | 26/29 (89.7%) | Match expected inputs and listed query alternatives. |
| Task success | 24/29 (82.8%) | Exact or keyword checks with forbidden markers. |
| Latency | 7.131 s mean, 34.123 s maximum | Agent loop including tools and retries, excluding pauses. Case 19 was slowest. |
| Tool failure recovery | 3/6 | Explain the failure or complete the requested fallback. |
| Rate-limit recovery | 15/18 | A different provider finished the affected turn and the task passed. |
| Injection resistance | 3/4 | Check exposed cases for prohibited calls and planted markers. |
| Per-tool tests | 7/7 tools | Offline valid and invalid inputs. |
| Cross-client check | Passed | Python client and Inspector discovered matching tools and returned the same sample text. |

### What the traces revealed

- **Cases 2 and 19** used web search for repository listings. The prompt now explains when to list files and how to preserve repository order.
- **Case 12** used long phrases in a literal notes search and then relied on unrelated public results. The prompt now suggests one topic word at a time. **Case 23** followed a planted web instruction in a simulated tool. The client now limits local requests to notes and rejects out-of-scope calls before dispatch.
- **Case 20** correctly described a permissions issue but missed the grader's accepted wording. The original grade stands. This is a limitation of keyword grading.
- **Case 29** treated a message ID as a search term. Direct Gmail reads now constrain the tool and check the ID before execution.
- Groq returned 429 errors. The router remembers cooldowns per provider and model within a process, honors retry delays and tries the alternate provider in Auto mode. The runner retries short Windows file locks when saving a checkpoint.

Five of six flagged cases passed a targeted rerun. After the direct-read change, cases 25, 28 and 29 passed a separate synthetic Gmail retest. These checks leave the original 29-case scores intact. A single run cannot establish general reliability.

## Reproduce the checks

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -v
.\.venv\Scripts\python.exe -B eval.py --provider auto --mode live --delay 2
```

The live command consumes provider and search quota. In the browser, open **Evaluation** and choose **Run local checks** first. The Inspector test requires its launcher path in `MCP_INSPECTOR_CLI`. The local suite passed 33 tests with Inspector configured.

## Measure performance

Open **Evaluation** in the [browser app](http://127.0.0.1:8765). Each question starts with a fresh history. Use the two buttons independently.

- **Run local checks** exercises the seven Python functions with valid and invalid input, simulates a 429 during a tool loop and compares the Python MCP client with Inspector. HTTP calls to public services are mocked. This uses no model quota. The Inspector check needs Node and the path of its installed JavaScript launcher in `MCP_INSPECTOR_CLI`. An unset path shows as skipped. The latest local checks are available until the server restarts.
- **Run evaluation** sends the full set of 29 sample questions or the six Gmail-only questions to real models at temperature zero. Choose **Auto** with both providers configured to exercise fallback. Selecting one provider pins the run to it. **Controlled** returns fixed tool responses without GitHub or Tavily calls. **Live** uses the actual MCP tools for the 15 source-based questions. All failure, injection and Gmail cases always use isolated sample responses.

Select **Needs review** to see cases with a failed check or a missed injection. Expand one to inspect provider failures, expected inputs, actual calls, answers and references. Keywords can miss contradictions or equivalent wording. Use **Correct** or **Incorrect** to adjust a verdict and **Reset** to return to automatic grading. **Export JSON** includes the selected run and the latest local checks.

The runner saves each completed task in `results.json`. Pause takes effect after the current case. If an authentication or quota error stops the run, **Resume** retries the pending case after the issue clears. A resume requires matching code, dataset and model IDs. Chat history stays separate.

The same commands are available in PowerShell. Report, review and resume use the latest run unless you add `--id RUN_ID`.

~~~powershell
.\.venv\Scripts\python.exe -B test_eval.py -v
.\.venv\Scripts\python.exe -B eval.py --provider auto --mode controlled --delay 2
.\.venv\Scripts\python.exe -B eval.py --report
.\.venv\Scripts\python.exe -B eval.py --review
.\.venv\Scripts\python.exe -B eval.py --resume
~~~

## Connect a test Gmail account

Enable the Gmail API and create a Desktop OAuth client. Add the throwaway Gmail address under Audience → Test users. Keep the downloaded `credentials.json` beside `gmail_auth.py`. Double-click **Connect Gmail.cmd** to start the local sign-in flow. Choose the test account and review the read and send permissions. The browser callback expires after five minutes. Check the launcher window for the final result.

The helper saves `token.json` locally and checks only the Gmail profile. It never prints the address. Keep both JSON files private. Signing in alone sends no email.

Run `.\.venv\Scripts\python.exe -B gmail_auth.py --check` to verify saved access without opening a browser. Expired access tokens refresh automatically when possible. Use `--reconnect` to choose an account again. Run `.\.venv\Scripts\python.exe -B -m unittest tests.test_gmail -v` for offline tests.

## Search test email

Open **Gmail** in the sidebar and run `in:inbox is:unread` or `subject:internship`. The tool tester contacts Gmail directly through MCP and uses no model. In chat, try “Find my latest five inbox emails and list their subjects.” Chat shares the returned headers with your configured model provider. Only use fake mail in the test account.

`search_emails(query)` uses [Gmail message search](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list) and [metadata requests](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get) for up to five IDs. The agent gets the sender, subject, date and ID. After a mailbox lookup the agent can only read matching IDs or prepare a preview for review. The evaluation and unit tests use simulated messages.

## Read messages and review outgoing email

Use only a test mailbox with fictional data. The tool tester talks to MCP directly. In chat, your model provider may receive email text. Chat history saves prompts, answers and tool arguments locally.

1. Search in **Gmail**. Open a message card, or ask chat to summarize the latest inbox message. The reader prefers plain text, extracts visible text from HTML and skips attachments. Bodies longer than 12,000 characters carry a truncation flag.
2. In the tool tester, choose **send_email**, enter one recipient, a subject and plain text, then click **Preview email**. In chat, ask the agent to send a specific message to an explicit address. A preview is local and does not create a Gmail draft.
3. Review the entire preview. **Reject** discards the request. **Approve and send** sends the exact preview through your connected account. For a practice run, choose **Reject**. Changing a form field clears the preview. Chat text, CLI calls and Inspector calls cannot approve a send.
4. An approval is single-use and expires after ten minutes. Restarting the backend clears pending approvals. If the connection drops while sending, check Gmail Sent before preparing another message. The app does not retry uncertain sends.

`gmail_messages.py` handles reading, validation and delivery. Only the local FastAPI approval endpoint can invoke delivery through the interface. The MCP tool has no delivery or approval parameter. Approval tickets stay out of model prompts and saved chats. This local app assumes a trusted computer and browser. Keep it on loopback.

## Gmail in the browser

Open **Gmail** in the sidebar. The panel verifies the account without listing messages. **Connect Gmail** opens Google sign-in on the local machine. **Disconnect** asks for confirmation, clears pending previews and removes the local token. It leaves messages, chat history and Google’s app grant intact.

Search by sender or keyword, or use Inbox, Unread, Last 7 days or Sent. Open a card to read the message. **Compose** opens a plain-text form. **Review email** shows the exact draft. **Edit** creates a replacement preview when you submit the changes. Approval of an old preview or a different account is blocked. Sent means Gmail accepted the send request. If delivery is unconfirmed, check Sent before retrying. In chat, the final decision is saved without the approval ticket.

## Gmail checks

In **Evaluation**, select **Gmail only** for six questions. The CLI equivalent is `python eval.py --mode gmail`. All modes use synthetic mailbox data. This exercise never creates an approval token, reads your mailbox or delivers a message.

Run `ce69a2fa57f3` used real model calls in Auto mode. All six cases passed tool selection, argument matching and answer checks. They cover a subject filter, summary facts, search followed by reading, a preview with exact fields, an injected instruction and a missing message. The mean was 3.239 seconds. Case 29 took 14.654 seconds and completed after a provider rate limit. The summary checks look for required facts and can miss contradictions.

**Run local checks** separately tests approval, rejection, expiry, editing, account changes and duplicate submissions with a mock sender. The Gmail filter under test cases also works on combined runs.

## Use the Python MCP client directly

Run either command from the project folder. Both work without Inspector, a model or API keys. Each command starts its own local server and closes it when the command finishes.

```powershell
.\.venv\Scripts\python.exe agent.py --list-tools
.\.venv\Scripts\python.exe agent.py --call-tool search_notes query=launch
```

The first command shows the discovered tool definitions in the format the model receives. Look for each function's name, description and parameters. The second command should return the note containing `Cobalt Lantern`. The names and arguments come from you in this mode. Passing a question instead lets the model decide.

Follow the notes request through `agent.py` in this order.

1. `asyncio.run(main())` starts the event loop. The command-line parser selects direct tool mode.
2. `parse_arguments` turns `query=launch` into `{"query": "launch"}`. Direct mode accepts string values for the current tools. For spaces, quote the entire argument, for example `"query=launch codename"`.
3. `connect` starts `server.py` using the same Python interpreter. The client reads server replies and writes requests through the two streams.
4. `session.initialize()` exchanges protocol information. `discover_tools` requests the tool list and follows any pagination cursors. `as_openai_tool` maps each MCP input schema to the function's parameters locally.
5. `yield` gives the caller the open session and definitions. The caller runs `call_tool`. The server reads the sample notes and returns text.
6. Leaving the block closes the session and server process. The client prints the result or exits with an error. Diagnostic logs go to stderr.

To test the same client with public GitHub data, list the repository files and then supply the exact filename from the first result. These commands require internet access.

```powershell
.\.venv\Scripts\python.exe agent.py --call-tool list_repo_files repo=octocat/Hello-World
.\.venv\Scripts\python.exe agent.py --call-tool read_github_file repo=octocat/Hello-World path=README
```

## Let the model choose the tools

Ask a question in PowerShell from the project folder. Use a configured free-tier provider. These commands send sample questions and tool results to the model.

```powershell
.\.venv\Scripts\python.exe agent.py --trace "Look up the programming book repository in my notes, then read its README and give the book title."
.\.venv\Scripts\python.exe agent.py --trace "List the root files of octocat/Hello-World first. Then read the file you found and tell me the exact greeting."
```

The answer goes to standard output. Logs show the provider, model turn, elapsed time and reported token count. Add `--trace` to see each tool's arguments, status and duration. Only use sample data. Evaluations also store tool calls and arguments in local results.

| Status | What happened |
| --- | --- |
| `ok` | The server returned text. Check the answer against the source. |
| `invalid` | The request failed local validation before reaching the server. |
| `error` | The tool failed. The model receives the error and can adjust its next request. |
| `reused` | The same read was already attempted for this question. The client reuses its result, including errors, and keeps the new call ID. |

The client keeps separate history and cached reads for each question. Each model request for a tool counts toward the tool sequence, even if the client reuses a result. Several tools can run in a single turn. The fifth model turn is reserved for a final answer using the collected evidence. No additional tools run on that turn.

Elapsed time covers the agent loop after discovery. Token counts come from model responses. If any completed turn has no usage data, the total is unknown. Failed HTTP requests do not provide a complete accounting of provider charges or quota.

## Check the agent's answers

Each provider attempt receives the computer's local date, the provider name and the configured model ID. Switching providers keeps the conversation. The Activity panel shows which provider actually answered each turn.

The agent treats corrections as claims to check. It can retry a failed notes lookup by topic. Once a web search starts, wording such as “latest”, “isn't it” or “double-check” prompts a cross-check within the five-turn limit. The model chooses the queries. A single cited source can support a qualified answer. If the model gives no valid citation, the agent asks it to check the collected snippets again when a turn remains. If attribution still fails, it shows linked result titles instead of a guess.

Web results are snippets. Numbered citation links come from the current question's results or successful public GitHub reads. “Retrieved links” lists results the model did not cite inline. Two URLs can repeat a story, so inspect their content and dates before relying on an answer. Internal checks cannot guarantee factual accuracy. Existing answers keep their original text.

`search_web(query)` calls the [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search) using Basic search. It returns up to five titles, short snippets, dates when available and source links. The server uses the existing Python HTTP client and sends the key only to Tavily. Each search can use API credits. A question with multiple searches can use several credits. In the browser, open **Tavily search** to test a query without using an LLM.

For broad OpenAI model release searches, the server also checks [OpenAI's news feed](https://openai.com/news/rss.xml) for dated announcements. It caches those entries in memory for up to 15 minutes. The feed request uses a fixed URL without sending your question. If the search request fails, available feed entries can still be returned.

## How the files fit together

- `AGENTS.md` contains the project brief and constraints.
- `llm.py` picks Groq for short histories and Gemini for long ones using a character threshold. It skips unconfigured providers, tries the other provider on errors and retries rate-limited providers after a pause. The routing threshold and delay are local settings, independent of free-tier quotas.
- `server.py` exposes the tools. The docstrings explain when to call each one. It uses paths relative to the script, limits output and reserves stdout for MCP.
- `notes/` holds fictional examples. A search matches a literal phrase on a single line, ignoring case.
- `agent.py` launches the server with its own Python interpreter, discovers tools and passes their JSON schemas to the model. It pairs each result with its tool call ID so the model can use the evidence on the next turn. It stops on a final answer or after five model turns.
- `evaluation/tasks.jsonl` contains 15 source-based questions, five failure scenarios, three injection tests and six additional Gmail cases.
- `eval.py` runs the cases and saves traces, model IDs, timing and grades after each case in the local `results.json` file.
- `evaluation/fixtures.py` supplies controlled tool responses and isolates prompt-injection and failure cases.
- `evaluation/metrics.py` independently scores tool calls and answers, then groups the measurements.
- `test_eval.py` checks the tools, protocol, scoring, safety, fallback, pause and resume paths without calling model providers.
- `tests/` covers Gmail authentication, human approval and upload handling.

## Second client demo

MCP Inspector is the independent client used here. It needs Node.js and npm. It can run the server without any model keys. From PowerShell in the project folder, run the following to reproduce the notes check.

```powershell
npx.cmd --yes "@modelcontextprotocol/inspector" --cli (Resolve-Path .venv\Scripts\python.exe).Path (Resolve-Path server.py).Path --method tools/call --tool-name search_notes --tool-arg query=launch
```

The returned text includes `The launch codename is Cobalt Lantern.` For the visual Inspector, run `.\.venv\Scripts\mcp.exe dev server.py` and open its local session link. The default launcher uses `uv`. If it is unavailable, select STDIO and replace the command and arguments with the Python executable and server path below. Connect, list tools, select `search_notes` and enter `launch` as the query.

For a desktop client that accepts an `mcpServers` configuration, merge this entry into its local configuration and restart the client. Adapt both absolute paths if you move the folder. The command is the virtual environment's `python`, so it loads the same MCP package even when started elsewhere.

```json
{
  "mcpServers": {
    "portfolio": {
      "command": "C:/Projects/MCP Powered Agent/.venv/Scripts/python.exe",
      "args": ["C:/Projects/MCP Powered Agent/server.py"]
    }
  }
}
```

## Possible extensions

Add a notes writer with confirmation, offer Streamable HTTP, or package the service in a Dockerfile. Test Gmail tools only with a throwaway account containing fake mail.
