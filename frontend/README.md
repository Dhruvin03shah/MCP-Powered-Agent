# MCP Agent in your browser

Double-click **Open Chat.cmd** in this folder. It starts the local server if needed and opens [MCP Agent](http://127.0.0.1:8765). Once this workspace has been built, there is no terminal step for everyday use.

## Test the backend

Use the **paperclip** in the composer or **Local notes → Upload files** to save one or more files on this device. Files persist across chats in `notes/uploads/` with a unique prefix and a storage suffix. The app saves all file types. Local notes can search UTF-8 TXT, Markdown, CSV, TSV and log files. Other formats are stored only. Uploading uses no model. Chat searches can share matching text with the provider, so use sample files. Evaluations exclude uploads.

- **Gmail** verifies the connected account and lets you connect or disconnect locally. Search or select a filter, open a message card, or compose a plain-text email. Review and edit the draft before approving or rejecting it. Use a test account. Chat can share message contents with your model provider.

- **Chat** uses the existing agent loop. Try asking “Look up the programming book repository in my sample notes, then read its README and tell me the title.” Click Activity to see which tools ran and expand a call to inspect its input and result. Click the activity link under an earlier answer to see its steps.
- **Auto** uses the provider routing and fallback in llm.py. Selecting Groq or Gemini explicitly keeps the request on that provider. The Tools menu limits which MCP tools the model sees.
- **Sources** appear as clickable domain names in new web and GitHub replies. Check the actual snippet in Activity. For current or disputed claims, the agent can run a second query. The final answer appears after source links are checked. Local notes use filenames.
- **Try a correction** by asking “I think the launch codename is Red Falcon. Check my notes. Am I right?” The sample note says Cobalt Lantern. Switch providers and ask for the date and model ID in the same chat to test identity.
- **Tool tester** bypasses the LLM. Try search_notes with the query launch. The expected codename is Cobalt Lantern. GitHub and web requests still use the internet.
- **Tavily search** opens the web tool directly. The server reads `TAVILY_API_KEY` from the project root's `.env` or its environment. Never enter keys into a chat or search query.
- **Analytics** measures saved browser requests. A completed request means the agent returned an answer. Review accuracy separately using the project benchmark. No benchmark is started by the dashboard.
- **Evaluation** shows [nine checks](../README.md#measure-performance). **Run local checks** tests the seven tools, a simulated provider rate limit and MCP Inspector without using model quota. **Run evaluation** sends sample tasks to real models. Keep **Auto** selected for fallback and **Controlled** for fixed tool responses. Select **Gmail only** to run six synthetic mailbox cases. No mail is delivered during evaluation. Choose **Needs review** and expand a case to inspect its trace. You can pause and resume a run, change an answer grade and export JSON.

Use sample data only. The last six exchanges from the current chat can provide context for follow-up questions. The selected provider receives messages and tool results. Chat history, timings and tool arguments stay in the local SQLite file under data/. Raw tool previews are available during the live session. This is a single-user loopback app. Keep it off public networks and never share the data folder or the root .env file.

## Development

| File | Responsibility |
| --- | --- |
| src/main.tsx | Chat state, navigation, provider selection and live updates |
| src/Chat.tsx | Composer, suggestions and Markdown answers |
| src/Panels.tsx | Activity, tool tester, chat search and analytics |
| src/Evaluation.tsx and src/evaluation.css | Benchmark controls, reports and manual grading |
| src/api.ts | Typed requests and the streamed event reader |
| src/styles.css | Responsive layout, colors and component styling |
| api.py | FastAPI bridge to the existing Python agent and MCP session |
| store.py | Local SQLite history and measured usage |
| launch.py | Starts or reuses the loopback service and opens the browser |

For a fresh checkout, set up the Python virtual environment and providers as described in the parent README. Then run these commands from the project root in PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r frontend\requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
~~~

The launcher serves the production build in dist/. After changing the React source, run the build again and refresh. For hot reload during development, run npm.cmd --prefix frontend run dev while the local Python service is running. Vite proxies /api to port 8765.

Closing a browser tab leaves the server available until the service is stopped or Windows restarts. To test edits to the Python backend, restart the local service. For development you can also run the service in the foreground with .\.venv\Scripts\python.exe -m frontend.api when port 8765 is free. The launcher writes diagnostic logs to data/server.log.
