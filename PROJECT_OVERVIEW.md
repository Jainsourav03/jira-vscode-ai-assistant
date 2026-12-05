# Jira VS Code Assistant: System Architecture & Technical Deep-Dive

An integrated real-time developer workflow and context management system bridging Atlassian Jira and Visual Studio Code, powered by FastAPI, WebSockets, SQLite, and an LLM-based technical analysis engine.

---

## 1. What the Project Does

### 1.1 The Problem It Solves
Modern software engineers constantly switch between browser-based issue trackers (Atlassian Jira) and their code editor (VS Code). Studies indicate this context switching incurs a 15–23 minute cognitive penalty per interruption. Furthermore:
- **Notification Blind Spots:** Email/browser alerts for urgent tickets or assignments are frequently delayed or ignored.
- **Lost Developer Context:** Local debugging insights, active code files, Git branches, and reproduction notes rarely get recorded in Jira due to the friction of opening web forms.
- **Implementation Ambiguity:** Developers often lack structured technical roadmaps when tackling unfamiliar bugs or user stories.

### 1.2 The Solution
**Jira VS Code Assistant** eliminates browser context switching by bringing Jira issue tracking directly into the developer's primary workspace:
1. **Zero-Latency In-Editor Notifications:** Instant toast popups and status bar updates when tickets are assigned or modified.
2. **Interactive Native Webview Panel:** Full ticket view (keys, titles, priorities, descriptions, comments, and web links) rendered natively in VS Code without opening a browser.
3. **One-Click In-Situ Context Capture:** Extracts the developer's active workspace file, Git branch, workspace directory path, and personal debugging notes, submitting them straight to the server and database.
4. **AI-Powered Technical Implementation Engine:** Combines the Jira issue metadata with the developer’s active workspace context to generate actionable architectural analysis, root-cause identification, step-by-step implementation roadmaps, and code snippets.
5. **Persistent History & Quick Navigation:** QuickPick palette switcher enabling seamless switching between recent tickets and past AI analyses.

---

## 2. Tech Stack Overview

| Layer | Technologies | Purpose |
| :--- | :--- | :--- |
| **VS Code Client (Frontend)** | TypeScript, VS Code Extension API (`vscode`), Node.js | Native IDE extension lifecycle, status bar, notifications, QuickPick menu, and settings. |
| **In-Editor UI** | HTML5, CSS3 (VS Code Theme CSS Variables), JavaScript | Webview panel rendering tickets, context submission forms, and markdown AI plans. |
| **Real-Time Client Network** | `ws` (Node.js WebSocket client) | Full-duplex persistent socket connection with client ID registration and reconnect backoff. |
| **Backend Service** | Python 3.10+, FastAPI, Uvicorn (ASGI) | Asynchronous REST endpoints, WebSocket broker, lifecycle management, and routing. |
| **Issue Ingestion & Webhooks** | Atlassian Jira Cloud REST API v3, `httpx` (async HTTP) | Direct Jira API ticket fetching and real-time webhook ingestion for issue events. |
| **Database & Persistence** | SQLite 3 (WAL mode, foreign keys, row factory) | Storage for synced Jira tickets, developer context logs, and cached AI analyses. |
| **AI / LLM Analysis Engine** | OpenAI API (`gpt-4o-mini`) / Free Pollinations OpenAI endpoint | Automated ticket breakdown, root cause analysis, and code generation. |
| **Data Validation** | Pydantic v2 | Strict schema validation for WebSocket payloads, API requests, and response models. |

---

## 3. High-Level System Architecture

The architecture consists of three core components: the **VS Code Extension Client**, the **FastAPI Asynchronous Gateway**, and the **External Services (Jira Cloud & LLM API)**.

```mermaid
flowchart TB
    subgraph VSCode["VS Code Editor (TypeScript / Node.js)"]
        direction TB
        SB["Status Bar Controller"]
        WP["Interactive Webview Panel"]
        CM["Developer Context Harvester<br/>(Git Branch, Active File, Notes)"]
        WSClient["WebSocket Client (ws)"]
        QP["QuickPick Ticket Switcher"]
    end

    subgraph Backend["FastAPI Backend (Python / ASGI)"]
        direction TB
        WSEndpoint["WebSocket Hub (/ws/client)"]
        RestAPI["REST API Router (/tickets, /context, /jira)"]
        DBEngine["SQLite Database Layer (WAL Mode)"]
        AIService["AI Analysis Service"]
        JiraService["Jira Cloud Integration Service"]
    end

    subgraph External["External Services & Datastores"]
        JiraCloud["Atlassian Jira Cloud<br/>(REST API v3 / Webhooks)"]
        OpenAI["LLM Provider<br/>(OpenAI GPT-4o / Pollinations)"]
        SQLiteFile["jira_assistant.db<br/>(Disk File)"]
    end

    %% Client <-> Backend connections
    WSClient <== "Bidirectional Socket Event Stream" ==> WSEndpoint
    CM -- "HTTP POST Context" --> RestAPI
    WP -- "HTTP POST AI Trigger" --> RestAPI

    %% Backend <-> External
    RestAPI <--> DBEngine
    DBEngine <--> SQLiteFile
    AIService <--> OpenAI
    JiraService <--> JiraCloud
    WSEndpoint -. "Dispatches Live Events" .-> WSClient
```

---

## 4. How Everything Works Under the Hood

### 4.1 Client Identification & Persistent WebSocket Channel

1. **Client ID Generation:**
   - On extension activation, the extension inspects `context.globalState` for a stored `clientId`.
   - If missing, it generates a unique persistent identifier: `vscode-client-${Date.now()}` and caches it.
2. **Handshake & Registration:**
   - The extension initiates a WebSocket handshake to `ws://localhost:8000/ws/client`.
   - Upon connection, the extension immediately sends a JSON registration frame:
     ```json
     {
       "type": "register_client",
       "userEmail": "developer@example.com",
       "clientId": "vscode-client-1730248200000"
     }
     ```
   - The backend validates the payload using Pydantic's `ClientRegistrationRequest`, maps the socket into a memory pool (`clients_by_email[userEmail]`), and returns a confirmation frame.
3. **Latest State Hydration:**
   - Immediately following registration, the backend retrieves the most recently active ticket from SQLite and pushes a `ticket_assigned` event over the socket to hydrate the developer's IDE immediately without waiting for a new event.
4. **Resilient Reconnection Loop:**
   - If the connection drops or the backend restarts, the extension uses an exponential backoff sequence: `[2s, 5s, 10s, 30s]`.
   - The status bar item dynamically updates between `$(plug) Connected`, `$(sync~spin) Connecting`, and `$(circle-slash) Disconnected`.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer (VS Code)
    participant EXT as Extension (Client)
    participant WS as FastAPI WS Hub (/ws/client)
    participant DB as SQLite Database

    Dev->>EXT: Open VS Code Workspace
    EXT->>EXT: Retrieve or generate stable clientId
    EXT->>WS: Connect WebSocket (ws://.../ws/client)
    WS-->>EXT: Accept Handshake
    EXT->>WS: Send {"type": "register_client", "userEmail": "...", "clientId": "..."}
    WS->>WS: Register client in active clients registry
    WS->>DB: Query latest active ticket
    DB-->>WS: Return latest ticket
    WS-->>EXT: Send {"event_type": "ticket_assigned", ...}
    EXT->>Dev: Show Status Bar: Connected & Display Ticket Toast
```

---

### 4.2 Real Jira Cloud Integration & Webhook Ingestion

The backend interacts with Atlassian Jira Cloud through two mechanisms:

1. **Jira REST API v3 Client (`apps/backend/app/jira_service.py`):**
   - Configured via environment variables (`JIRA_BASE_URL`, `JIRA_USER_EMAIL`, `JIRA_API_TOKEN`).
   - Uses basic authentication with base64-encoded `userEmail:apiToken`.
   - Normalizes Atlassian's complex document format (ADF) descriptions and nested comment structures into clean markdown strings.
2. **Live Webhook Receiver (`/api/jira/webhook`):**
   - Jira projects can be configured to fire webhooks to this endpoint on `jira:issue_created` and `jira:issue_updated`.
   - The incoming issue payload is parsed, upserted into SQLite, and dispatched across active WebSocket connections matching the assignee's email (falling back to broadcast if no specific email client is connected).

```mermaid
flowchart LR
    Jira["Atlassian Jira Cloud"] -- "Webhook (POST /api/jira/webhook)" --> BH["FastAPI Webhook Handler"]
    BH --> Parse["jira_service.parse_jira_issue_payload()"]
    Parse --> Upsert["database.upsert_ticket()"]
    Upsert --> SQLite[(SQLite DB)]
    Upsert --> Dispatch["main.send_ticket_to_clients()"]
    Dispatch -- "WS Broadcast" --> VSC["VS Code Extension"]
```

---

### 4.3 In-Editor Developer Context Extraction

When a developer reviews an assigned ticket inside the VS Code Webview panel, they can submit their local working context directly back to the system:

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Panel as Webview UI Panel
    participant Ext as Extension Backend (extension.ts)
    participant API as FastAPI (/tickets/{key}/developer-context)
    participant DB as SQLite

    Dev->>Panel: Types notes & clicks "Submit Context"
    Panel->>Ext: postMessage({ command: 'submitContext', additionalContext, notes })
    Ext->>Ext: Inspect vscode.window.activeTextEditor (Extract active file path)
    Ext->>Ext: Execute Git query (Extract current workspace branch)
    Ext->>Ext: Read workspace folders (Extract repo root path)
    Ext->>API: HTTP POST /tickets/{key}/developer-context with unified payload
    API->>DB: INSERT INTO developer_contexts(...)
    DB-->>API: Row saved (id, timestamp)
    API-->>Ext: { success: true, submittedAt: "..." }
    Ext->>Panel: postMessage({ command: 'contextSubmitted' })
    Panel->>Dev: Update UI with green confirmation badge
```

**Captured Telemetry Fields:**
- `ticketKey`: Associated Jira issue ID (e.g. `PROJ-101`).
- `userEmail`: Signed-in developer identity.
- `repoPath`: Absolute workspace directory path.
- `activeFile`: Relative path of the file open in the active editor tab.
- `branchName`: Active Git branch (e.g. `feature/auth-refresh-fix`).
- `additionalContext` & `notes`: Developer's reproduction observations, stack traces, or manual notes.

---

### 4.4 AI Analysis Engine: Combining Jira Metadata with Workspace Context

The assistant features an AI reasoning pipeline (`apps/backend/app/ai_service.py`):

1. **Context Augmentation:**
   When triggered (via the Webview button or command palette), the backend queries SQLite for:
   - The Jira ticket description, priority, and discussions.
   - The latest submitted developer context (active file, branch, developer observations).
   - Any custom developer prompt or targeted question.
2. **System & Prompt Engineering:**
   The backend synthesizes this data into a structured prompt presented to an elite software architect persona:
   - **Executive Summary:** Overview and core technical objective.
   - **Root Cause & Architectural Impact:** Failure modes in the context of the active files.
   - **Step-by-Step Implementation Guide:** Sequenced technical action items.
   - **Code Implementation & Proposed Changes:** Drop-in code snippets tailored to the developer's file.
   - **Testing Strategy & Edge Cases:** Verification checklists and regression risks.
3. **Multi-Provider Fallback:**
   - **Standard Mode:** If `OPENAI_API_KEY` is present, routes requests to `https://api.openai.com/v1` (or custom `OPENAI_BASE_URL` with `gpt-4o-mini`).
   - **Zero-Setup Mode:** If no API key is configured, transparently routes to a free OpenAI-compatible API endpoint (`https://text.pollinations.ai/openai/chat/completions`), allowing the AI assistant to function out-of-the-box without paid credentials.
4. **Persistence:**
   Every generated AI analysis is stored in the `ai_analyses` table and linked to the ticket, enabling historical review without re-querying the LLM.

---

### 4.5 Database Schema & Persistence Layer

All state is persisted in a local SQLite database (`jira_assistant.db`) configured with **Write-Ahead Logging (WAL)** mode for concurrent read/write performance.

```mermaid
erDiagram
    TICKETS ||--o{ DEVELOPER_CONTEXTS : "has many"
    TICKETS ||--o{ AI_ANALYSES : "has many"

    TICKETS {
        string key PK "e.g. PROJ-101"
        string title "Ticket Summary"
        string description "Markdown description"
        string status "To Do | In Progress | Done"
        string priority "Low | Medium | High | Blocker"
        string url "Atlassian web URL"
        string assignee_email "developer@example.com"
        string assignee_name "Dev Name"
        string project_key "PROJ"
        string comments_json "JSON array of comments"
        string raw_data_json "Complete upstream payload"
        string created_at "ISO-8601 Timestamp"
        string updated_at "ISO-8601 Timestamp"
    }

    DEVELOPER_CONTEXTS {
        integer id PK "Auto Increment"
        string ticket_key FK "References TICKETS(key)"
        string user_email "Submitting developer email"
        string additional_context "Technical findings & observations"
        string repo_path "Workspace root path"
        string active_file "Path of editor file during work"
        string branch_name "Active Git branch"
        string notes "Optional developer notes"
        string submitted_at "ISO-8601 Timestamp"
    }

    AI_ANALYSES {
        integer id PK "Auto Increment"
        string ticket_key FK "References TICKETS(key)"
        string prompt "Custom developer prompt"
        string analysis_result "Markdown implementation plan"
        string provider "openai | free_openai_pollinations"
        string model "Model identifier"
        string created_at "ISO-8601 Timestamp"
    }
```

---

## 5. End-to-End User Experience Workflow

```mermaid
flowchart TD
    A["1. Jira Issue Assigned or Fetched via API"] --> B["2. FastAPI persists ticket in SQLite"]
    B --> C["3. WebSocket broadcasts event to connected VS Code client"]
    C --> D["4. VS Code displays notification toast: 'Jira Ticket Assigned: PROJ-101'"]
    D --> E["5. Developer clicks 'View Ticket' or uses Status Bar item"]
    E --> F["6. Native Webview Panel opens with details, priority, and comments"]
    F --> G["7. Developer writes code & clicks 'Submit Current Workspace Context'"]
    G --> H["8. Active file path & Git branch sent to SQLite context store"]
    H --> I["9. Developer clicks 'Generate AI Implementation Plan'"]
    I --> J["10. AI analyzes ticket + local context and streams plan directly into Webview"]
```

---

## 6. Project Directory Map

```text
jira-vscode-ai-assistant/
├── .gitignore                          # Root ignore rules (venv, node_modules, DB, .env)
├── README.md                           # Quickstart guide and local run instructions
├── PROJECT_OVERVIEW.md                 # This architecture & deep-dive technical specification
├── SEMINAR_REPORT.md                   # Full academic / technical seminar report
│
├── apps/
│   ├── backend/
│   │   ├── app/
│   │   │   ├── __init__.py
│   │   │   ├── main.py                 # FastAPI application, WebSockets & REST endpoints
│   │   │   ├── models.py               # Pydantic request models & event schemas
│   │   │   ├── response_models.py      # Pydantic response models
│   │   │   ├── database.py             # SQLite schema, queries, WAL mode & seeding
│   │   │   ├── jira_service.py         # Atlassian Cloud REST API v3 client & parser
│   │   │   └── ai_service.py           # LLM integration (OpenAI & Free Pollinations API)
│   │   ├── test_backend_e2e.py         # Automated End-to-End backend test suite
│   │   ├── test_client.py              # CLI test client for socket verification
│   │   ├── requirements.txt            # Python dependencies (fastapi, uvicorn, httpx, etc.)
│   │   └── .env.example                # Example backend environment variables
│   │
│   └── vscode-extension/
│       ├── src/
│       │   ├── extension.ts            # Extension activation, status bar, webview HTML, socket
│       │   └── types.ts                # TypeScript interfaces for tickets, events & messages
│       ├── package.json                # VS Code extension manifest, commands, settings
│       ├── tsconfig.json               # TypeScript compiler configuration
│       └── .gitignore                  # Extension-specific ignore rules (out/, node_modules/)
```

---

## 7. Configuration & Environment Variables

### Backend Configuration (`apps/backend/.env`)

```ini
# Server Port & Host
HOST=0.0.0.0
PORT=8000

# SQLite Persistence Path (Optional, defaults to apps/backend/jira_assistant.db)
DATABASE_PATH=jira_assistant.db

# Atlassian Jira Cloud Credentials (Optional for mock/demo mode)
JIRA_BASE_URL=https://yourcompany.atlassian.net
JIRA_USER_EMAIL=developer@yourcompany.com
JIRA_API_TOKEN=your_atlassian_api_token

# AI Provider Configuration (Optional: uses free provider if empty)
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=https://api.openai.com/v1
```

### VS Code Extension Configuration (`settings.json`)

```json
{
  "jiraAssistant.backendUrl": "http://localhost:8000",
  "jiraAssistant.websocketUrl": "ws://localhost:8000/ws/client",
  "jiraAssistant.autoConnect": true,
  "jiraAssistant.showNotifications": true,
  "jiraAssistant.userEmail": "developer@example.com"
}
```

