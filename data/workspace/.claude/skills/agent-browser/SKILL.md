---
name: agent-browser
description: |
  Navigate, interact with, and screenshot the running app using agent-browser CLI.
  TRIGGER when: verifying UI changes, QA-ing a feature, taking screenshots, or
  debugging frontend issues in the browser.
---

# Agent Browser

Automate browser interactions and capture screenshots for QA verification.

## Instructions

1. Ensure the dev server is running (`npm run dev` in the project directory)
2. Open the target URL
3. Perform the requested interaction or verification
4. Save screenshots to `screenshots/` (project root — always relative to the project root, never `.claude/screenshots/`)

## Commands

```bash
# Open a page
agent-browser open "http://localhost:5173"

# Navigation & interaction
agent-browser click "<selector>"
agent-browser type "<selector>" "<text>"
agent-browser fill "<selector>" "<text>"
agent-browser press "Enter"
agent-browser scroll down
agent-browser wait <selector|ms>

# Inspection
agent-browser snapshot                          # accessibility tree (for AI)
agent-browser eval '<js expression>'            # run JS in page context

# Screenshots — always save to screenshots/
agent-browser screenshot screenshots/<name>.png

# Cleanup: keep only latest 2 screenshots (run after saving)
for ext in "png" "jpg" "jpeg"; do ls -1t screenshots/*."$ext" 2>/dev/null | tail -n +3 | xargs rm -f; done
```

## Screenshot Management

- **Directory**: `screenshots/` in the project root (e.g., `projects/nestjs-vue/screenshots/`)
- **Retention**: Keep only the latest 2 screenshot files (`.png`, `.jpg`, `.jpeg`)
- **Auto-cleanup**: After saving a screenshot, run:
  ```bash
  for ext in "png" "jpg" "jpeg"; do ls -1t screenshots/*."$ext" 2>/dev/null | tail -n +3 | xargs rm -f; done
  ```

## Screenshot Naming

Use descriptive names with context:

```
screenshots/<feature>-<state>.png
```

Examples: `dashboard-empty.png`, `login-error.png`, `settings-dark-mode.png`

## Workflow

1. `agent-browser open <url>`
2. `agent-browser snapshot` -- read the page structure
3. Interact as needed (`click`, `type`, `fill`, etc.)
4. `agent-browser screenshot screenshots/<name>.png`
5. Run cleanup (see Screenshot Management)
6. `agent-browser close`
