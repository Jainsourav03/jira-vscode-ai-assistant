# Quick Viva & Presentation Guide: Jira VS Code Assistant

Use this cheat sheet to quickly review and confidently explain your project to your teacher or viva examiner.

---

## 1. The 30-Second Elevator Pitch
> *"Good morning / afternoon Sir/Ma'am,*  
> *My project is **Jira VS Code Assistant**, an integrated developer workflow and context management system.*  
> *Normally, developers constantly toggle between VS Code and browser Jira tabs to track tickets, losing 15–20 minutes of focus per interruption.*  
> *This project connects VS Code directly to an asynchronous **FastAPI backend** using **WebSockets**. It provides instant ticket notifications inside the IDE, lets developers capture their current coding context (active file and Git branch) with one click, and uses an **AI engine** to generate step-by-step implementation roadmaps and code fixes right inside the editor."*

---

## 2. Core Problem & Solution (Table)

| Problem in Industry | Our Solution in this Project |
| :--- | :--- |
| **High Context Switching:** Moving between browser Jira and IDE drains developer focus. | **Native Webview Panel:** View and manage tickets directly inside VS Code. |
| **Notification Lag:** Emails/chat alerts for critical bugs are delayed or missed. | **Real-Time WebSockets:** Sub-10ms instantaneous alert popups inside the editor. |
| **Lost Debugging Context:** Active file and Git branch rarely get logged back to Jira. | **In-Situ Context Capture:** 1-click submission of active file, repo path, and Git branch to SQLite. |
| **Ambiguous Bug Fixes:** Developers spend hours figuring out where to start on a ticket. | **AI Implementation Planner:** Generates root-cause analysis, action steps, and code snippets. |

---

## 3. High-Level Architecture

```
[ VS Code Extension (TypeScript) ]
       ▲                    │
       │ WebSocket (Events) │ HTTP POST (Context / AI)
       ▼                    ▼
[ FastAPI Backend (Python / Uvicorn) ]
       │                    │
       ▼                    ▼
[ SQLite Database (WAL) ]   [ Jira Cloud API & OpenAI LLM ]
```

---

## 4. Tech Stack Breakdown

- **Client / Extension:** TypeScript, Node.js, `vscode` Extension API, `ws` (WebSocket client).
- **In-Editor UI:** HTML5 / CSS3 with native VS Code theme variables (`vscode.WebviewPanel`).
- **Backend Service:** Python 3.10+, FastAPI, Uvicorn (ASGI server), Pydantic v2.
- **Database:** SQLite 3 configured with **WAL (Write-Ahead Logging)** mode and foreign keys.
- **External Integrations:** Atlassian Jira Cloud REST API v3, Webhooks, and OpenAI API (`gpt-4o-mini` / fallback).

---

## 5. Under-the-Hood Workflow (Step-by-Step)

1. **Activation & Handshake:** VS Code starts $\rightarrow$ generates a stable `clientId` $\rightarrow$ connects to `ws://localhost:8000/ws/client`.
2. **State Hydration:** Backend registers client email and immediately pushes the latest active ticket from SQLite.
3. **Notification & UI:** VS Code shows a toast popup and updates the status bar (`$(plug) Connected`). Clicking it opens the Webview panel.
4. **Context Harvesting:** Developer writes code $\rightarrow$ clicks "Submit Context" $\rightarrow$ extension grabs active file path + Git branch $\rightarrow$ sends HTTP POST to `/tickets/{key}/developer-context`.
5. **AI Reasoning:** Developer clicks "Generate AI Plan" $\rightarrow$ backend combines Jira ticket + submitted code context $\rightarrow$ calls LLM $\rightarrow$ renders markdown plan with code snippets inside the panel.

---

## 6. Top Viva Questions & Crisp Answers

### Q1: Why WebSockets instead of normal HTTP polling?
> **Answer:** *"HTTP polling repeatedly asks the server for updates, wasting bandwidth and adding latency. WebSockets create a single, bidirectional TCP connection (RFC 6455), letting the server push updates instantly (sub-10ms) without polling overhead."*

### Q2: What happens if the backend server crashes or disconnects?
> **Answer:** *"The extension has an automatic exponential backoff reconnection algorithm `[2s, 5s, 10s, 30s]`. The status bar turns to `Disconnected` or `Connecting`, and re-establishes the connection as soon as the server recovers."*

### Q3: Why choose SQLite over MySQL or PostgreSQL?
> **Answer:** *"For a local developer assistant, SQLite requires zero setup and runs embedded within the file system. With WAL mode enabled, it supports concurrent reads and fast writes with minimal memory usage."*

### Q4: How does the AI know which code to fix?
> **Answer:** *"We harvest specific local metadata—the active editor file path, current Git branch, and developer reproduction notes. We package this together with the Jira description into a structured prompt for the LLM."*

### Q5: What is the purpose of the backend landing page?
> **Answer:** *"Visiting `http://127.0.0.1:8000/` shows an interactive dashboard linking directly to the system health check (`/health`), active database tickets (`/tickets`), and the OpenAPI Swagger UI (`/docs`) for live testing."*

