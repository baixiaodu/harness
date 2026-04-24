# Efficiency Optimization

## Prompt Caching Strategy

**Cacheable content** (rarely changes, expensive to re-send):

| Content | Size | Cache Strategy |
|---------|------|----------------|
| System prompt | ~2K tokens | Static cache, TTL=session |
| Tool schemas | ~3K tokens | Static cache, TTL=session |
| Project conventions | ~500 tokens | Warm cache on project switch |
| Memory files | ~1K tokens | Invalidate on file mtime change |

**Non-cacheable content** (changes every turn):
- User messages
- Tool results
- Conversation history (last N turns)

### Brainstorming Mode Context Rules

When Phase 0 (Brainstorming) is active:

| Content | Rule |
|---------|------|
| Requirements Memo | **NEVER compress or archive** — it is the primary input to Step 1 |
| Active question + last 2 answers | Keep intact — needed for coherent Q&A flow |
| Prior Q&A turns (>4 turns ago) | Summarize to `Q{N}: {synthesis}` format |
| If brainstorming exceeds 8 turns | Summarize earliest turns, preserve memo only |

## Tool Call Batching

**Batching rules:**

1. **Independent reads batch together:**
   ```
   Read file A + Read file B + Glob pattern C → Single batch
   ```

2. **Mutating operations NEVER batch** (serial execution only):
   ```
   Edit file X → wait → Edit file Y → wait
   ```

3. **Read-before-write dependency prevents batching:**
   ```
   Read file X (to check content) → Edit file X → Cannot batch read+write
   ```

4. **Parallel agent dispatch:**
   ```
   Agent A + Agent B + Agent C → Single batch (if truly independent)
   ```

**Batching benefit estimate:**
- 3 parallel reads: ~1.5x faster than sequential
- 5 parallel reads: ~2.5x faster
- Diminishing returns after 5 parallel operations

## Model Routing (Cost Optimization)

**Routing rules for /implement phase:**

| Task Type | Model | Why |
|-----------|-------|-----|
| Simple refactor (<20 lines) | Haiku | Fast, cheap, sufficient |
| Standard implementation | Sonnet | Balance of speed and quality |
| Complex algorithm / security-critical | Opus | Maximum reasoning capability |
| Visual QA / pixel comparison | Sonnet | Good at pattern matching |
| Documentation / comments | Haiku | Straightforward generation |
| Test generation | Sonnet | Needs to understand edge cases |

**Auto-downgrade rule:**
If 3 consecutive turns use <50% of model capacity (no complex reasoning), suggest switching to cheaper model.

## Token Budget per Phase

```
Phase token budget = 120000 tokens (80% of 150K context)
├── Planning overhead: ~5K tokens
├── Per-iteration work: ~3-5K tokens
├── Tool results: ~1-3K tokens per call
└── Effective iterations per phase: ~20-30

If phase exceeds budget:
1. Summarize completed work (retain acceptance criteria)
2. Archive detailed tool outputs
3. Continue with compressed context
4. If still exceeding: Pause, require manual continuation
```
