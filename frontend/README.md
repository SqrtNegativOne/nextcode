# NextCode Frontend

Minimal, information-dense, modular React + TypeScript + Vite + Tailwind UI for NextCode.

## Quick Start

```bash
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (default `http://localhost:5173`).
The app boots in **DEMO** mode backed by an interactive in-memory v2 simulation engine (`MockEngineAdapter`) so every slider, company weight, pattern click, pin, 1–4 review grade, note edit, and Anti-Trap toggle recomputes live immediately.

## Build & Typecheck

```bash
npm run typecheck   # npx tsc --noEmit
npm run build       # tsc --noEmit && vite build
npm run preview     # preview production build
```

## Connecting a Backend API

Click **`API`** in the top bar (or configure `VITE_API_URL`) to switch to `HttpEngineAdapter`:

```bash
# Optional — defaults to http://127.0.0.1:8765/api
VITE_API_URL=http://127.0.0.1:8765/api npm run dev
```

### Expected REST Endpoints (`HttpEngineAdapter`)
- `POST /queue` — body `{ config, filters }` -> `ProblemCandidate[]`
- `POST /patterns` — body `{ config }` -> `PatternState[]`
- `GET /sync/status` -> `SyncStatus`
- `POST /problems/:slug/review` — body `{ grade: 1|2|3|4, note? }`
- `POST /problems/:slug/pin`
- `GET /problems/:slug/note` -> `ProblemNote | null`
- `PUT /problems/:slug/note` — body `ProblemNote`
- `POST /sync` — body `{ authInput?, full?, catalogOnly? }` -> `SyncStatus`

## Architecture

### 1. Swapping the Scoring / Storage Engine (`EngineAdapter`)
All UI components are 100% decoupled from the scoring math and storage layer.
Score breakdowns use a dynamic `ScoreFactor[]` array (`{ key, label, value, detail, color? }`), so adding/removing/renaming factors requires **zero UI changes**.

To plug in a new engine (e.g., pure-browser `ts-fsrs` + IndexedDB or a custom algorithm):
1. Implement `EngineAdapter` from `src/services/engineAdapter.ts`.
2. Wire your implementation in `src/services/index.ts` (`getEngineAdapter`).

### 2. Adding a Workspace Module
Workspace panels are registered in `src/modules/registry.ts`:
1. Create a React component accepting `WorkspaceModuleProps` (`src/types/domain.ts`).
2. Add a `ModuleDefinition` entry (`id`, `title`, `shortTitle`, `defaultVisible`, `defaultOrder`, `defaultSpan`, `component`) to `MODULE_REGISTRY`.
3. Top-bar visibility toggles, drag-and-drop reordering, collapse/expand, and `localStorage` persistence pick it up automatically.

## Keyboard Shortcuts (Queue)
- `j` / `k` — move selection down / up
- `o` — open selected problem on LeetCode
- `1` / `2` / `3` / `4` — grade selected problem (`Again` / `Hard` / `Good` / `Easy`)
