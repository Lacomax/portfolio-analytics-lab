# Claude Best Practices - From Community Research

**Research Date:** 2026-01-20
**Sources:** r/ClaudeAI, r/ClaudeCode, r/ClaudeCoder, official Anthropic docs, community blogs, GitHub
**Total Searches:** 20+ across multiple keywords and topics

---

## Table of Contents
1. [Communication Strategies](#1-communication-strategies)
2. [Development Workflows](#2-development-workflows)
3. [Claude Code Features](#3-claude-code-features)
4. [Project Management](#4-project-management)
5. [Common Mistakes to Avoid](#5-common-mistakes-to-avoid)
6. [Advanced Techniques](#6-advanced-techniques)
7. [Trading Bot Applications](#7-trading-bot-applications)
8. [Top 20 Consolidated Tips](#8-top-20-consolidated-tips)

---

## 1. Communication Strategies

### 1.1 Prompting Fundamentals

**Start Simple, Add Complexity**
> "The best prompt isn't the longest or most complex - it's the one that achieves your goals reliably with the minimum necessary structure."
> - Anthropic Official Docs

**Structure Your Prompts with XML Tags**
Claude is specifically trained to pay attention to XML tag structure. Use tags like:
- `<instructions>` - Main task directives
- `<context>` - Background information
- `<example>` - Sample inputs/outputs
- `<thinking>` / `<answer>` - Chain of thought prompts

**Example:**
```xml
<context>
You are reviewing a Python trading bot codebase.
</context>

<instructions>
Analyze the position sizing logic and identify any bugs.
Focus on edge cases with zero or negative values.
</instructions>

<output_format>
List findings as: [SEVERITY] Description - File:Line
</output_format>
```

### 1.2 Four Modes of Communication

Based on community experience, avoid "mode mixing" in prompts:

| Mode | Purpose | Example |
|------|---------|---------|
| **Build** | Create new code/features | "Implement trailing stop logic" |
| **Learn** | Understand existing code | "Explain how the CARVER portfolio sizes positions" |
| **Critique** | Review and find issues | "Review this function for edge cases" |
| **Explore** | Research/investigate | "What patterns exist in this codebase?" |

**Tip:** Separating modes into smaller turns produces stronger output than combining them.

### 1.3 The First Prompt Matters Most

> "The first prompt is the most important to be precise on - within a chat thread, Claude uses the first conversation as the anchor for the rest."
> - Reddit Community

**Best Practice:** Don't share everything upfront. Start with core requirements, then iterate.

### 1.4 Data First, Instructions Last

Place your data/context at the TOP of the prompt and instructions at the BOTTOM. Studies show this improves response quality by ~30%.

### 1.5 Use "AMA" Meta-Hooks

Adding triggers like "AMA" (Ask Me Anything) forces Claude to pause and ask clarifying questions before producing output, preventing wasted answers when prompts are vague.

### 1.6 Extended Thinking Triggers

Use specific phrases to allocate more thinking budget:
- `"think"` - Standard extended thinking
- `"think hard"` - More reasoning budget
- `"think harder"` - Even more budget
- `"ultrathink"` - Maximum reasoning (~32K tokens)

**Note:** These only work in Claude Code CLI, not in the web interface.

---

## 2. Development Workflows

### 2.1 Four-Phase Workflow Structure

The recommended workflow from power users:

```
Research -> Plan -> Implement -> Validate
```

**Key Rules:**
- Never exceed 60% context usage
- Clear context between each phase
- Save progress to external files (e.g., `thoughts/` directory)

### 2.2 Parallel Agent Workflow

Boris Cherny (Claude Code creator at Anthropic) runs **5 local instances + 5-10 web instances** simultaneously, each on its own git checkout to avoid conflicts.

**Multi-Agent Setup:**
| Agent | Role | Git Branch |
|-------|------|------------|
| Architect | Research, planning, design docs | feature/design |
| Builder | Write code based on plans | feature/impl |
| Validator | Testing, debugging, QA | feature/test |
| Scribe | Documentation | feature/docs |

**Coordination:** Shared `MULTI_AGENT_PLAN.md` file with task assignments, status, dependencies.

### 2.3 Test-Driven Development Flow

1. **Understand** - Study existing patterns
2. **Test** - Write tests first (red)
3. **Implement** - Minimal code to pass (green)
4. **Refactor** - Clean up with tests passing
5. **Commit** - Clear message linking to plan

**Critical:** When stuck after 3 attempts, STOP and document what failed.

### 2.4 Document & Clear Method

For large tasks:
1. Have Claude dump plan/progress to a `.md` file
2. `/clear` the session
3. Start fresh: "Read `progress.md` and continue"

This creates durable external "memory" for complex tasks.

### 2.5 One Task Per Session

> "Do one task per session (use /clear or restart Claude Code) to avoid wasting tokens by sending context from previous task to the next."

### 2.6 ROADMAP.md for Project Planning

Maintain a `ROADMAP.md` as the single entry point for planning features, adjusting priorities, and tracking tasks. Reference it in your CLAUDE.md.

---

## 3. Claude Code Features

### 3.1 Essential Slash Commands

| Command | Purpose | When to Use |
|---------|---------|-------------|
| `/clear` | Reset context, keep CLAUDE.md | Between tasks |
| `/compact` | Summarize and compress context | At checkpoints, before 60% context |
| `/resume` | Return to previous conversation | Next day work |
| `/tasks` | See running background sessions | Monitor parallel work |
| `/context` | View context window usage | Mid-session check |
| `/cost` | Check token usage and costs | Every 30-45 min |
| `/doctor` | Run diagnostics | Troubleshooting |
| `/init` | Generate CLAUDE.md from codebase | New project setup |

### 3.2 Interactive Shortcuts

| Shortcut | Action |
|----------|--------|
| `!command` | Run shell command directly (no model processing) |
| `&prompt` | Send to background worker (Claude Code on Web) |
| `Escape` | Stop Claude (not Ctrl+C) |
| `Escape` x2 | Show previous messages to jump back |
| `Ctrl+V` | Paste images (not Cmd+V on Mac) |

### 3.3 CLAUDE.md Best Practices

**Purpose:** Permanent, project-specific memory loaded every session.

**What to Include:**
- Build/test commands
- Core file locations
- Architectural principles
- Coding standards
- Common patterns (with file examples)

**What NOT to Include:**
- Lengthy code (store in repo)
- Personal info
- Negative-only constraints (always provide alternatives)

**Structure Example:**
```markdown
# Project: Trading Bot

## Commands
- `python paper_trader_v3.py --status` - Check portfolios
- `pytest tests/` - Run all tests

## Architecture
- Entry: `paper_trader_v3.py`
- Core logic: `src/scoring/unified_scorer.py`
- Config: `config.yaml` (single source of truth)

## Patterns
- See `src/portfolios/smart_portfolio.py` for portfolio implementation pattern
- All config values in `config.yaml`, loaded via `src/config.py`

## Rules
- NEVER hardcode values - use config.yaml
- ALWAYS run tests before committing
```

### 3.4 Custom Slash Commands

Create files in `.claude/commands/`:
```markdown
# .claude/commands/review.md
Review the changes in the current git diff for:
1. Security vulnerabilities
2. Performance issues
3. Code style violations
Use $ARGUMENTS as focus area if provided.
```

Usage: `/review security`

### 3.5 Skills vs Commands

| Feature | Skills | Commands |
|---------|--------|----------|
| Invocation | Natural language | Slash command |
| Loading | On-demand (token efficient) | Every session |
| Location | `.claude/skills/` | `.claude/commands/` |
| Best for | Complex specialized tasks | Quick repeated actions |

### 3.6 Hooks for Automation

Hooks run shell commands automatically after specific events:

**Key Events:**
- `PreToolUse` - Before a tool runs
- `PostToolUse` - After tool completes
- `UserPromptSubmit` - Before prompt sent
- `Stop` - When agent finishes
- `Notification` - When alert sent

**Example: Block Commits Without Tests**
```json
// ~/.claude/settings.json
{
  "hooks": {
    "PreToolUse": [{
      "matcher": "Bash(git commit)",
      "command": "test -f /tmp/tests-passed || (echo 'Run tests first!' && exit 1)"
    }]
  }
}
```

### 3.7 Subagents for Parallel Work

**Creating Subagents:**
```markdown
# .claude/agents/security-reviewer.md
name: SecurityReviewer
description: Analyzes code for security vulnerabilities
tools: [Read, Grep, Glob]
prompt: |
  You are a security expert. Analyze code for:
  - SQL injection
  - XSS vulnerabilities
  - Hardcoded credentials
```

**Usage:** "Use the SecurityReviewer subagent to check src/"

**Background Tasks:** Subagents can run async in background, great for:
- Monitoring logs
- Waiting for builds
- Long-running analysis

---

## 4. Project Management

### 4.1 Context Window Management

**Claude Code Context:** 200K tokens (500K for Enterprise Sonnet 4)

**Monitoring:**
```bash
# Check usage mid-session
/context

# Check costs
/cost
```

**Rules:**
- `/compact` at 50K+ tokens proactively
- `/clear` when < 50% of context is relevant
- Don't trust auto-compact - control it yourself

### 4.2 Memory Management

**Three Types of Memory:**

| Type | Scope | How to Set |
|------|-------|------------|
| **Personal** | All conversations | Settings > Capabilities > Memory |
| **Project** | Single project | Project settings |
| **Session** | Current chat | Conversational context |

**Updating Memory:**
Just tell Claude: "Remember that I prefer TypeScript over JavaScript"

### 4.3 MCP (Model Context Protocol) Integration

MCP connects Claude to external tools/data:

**Pre-built Servers:**
- GitHub, Google Drive, Slack
- Postgres, Puppeteer
- Reddit (via community MCP)

**Configuration:**
```json
// ~/.claude/settings.json
{
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@anthropic/mcp-server-github"]
    }
  }
}
```

**Note:** MCP tools consume context space. Disable unused servers to free tokens.

### 4.4 Large Codebase Strategies

1. **Don't load everything** - Claude reads on-demand
2. **Use CLAUDE.md** as navigation guide
3. **Explore, Plan, Code** framework
4. **Subagents** for parallel exploration
5. **File-scoped rules** for specific conventions

**For Very Large Repos:**
- Break into logical modules
- Use grep/glob to find relevant files
- Provide architectural overview in CLAUDE.md

### 4.5 Code Review Workflow

**Local Review Before PR:**
```bash
# Run review before pushing
/review

# Or use custom command
git diff | claude -p "Review these changes for bugs"
```

**PR Review GitHub Action:**
Anthropic provides `claude-code-security-review` action for automated PR reviews.

---

## 5. Common Mistakes to Avoid

### 5.1 Prompting Mistakes

| Mistake | Problem | Solution |
|---------|---------|----------|
| Being too vague | Generic responses | Be specific about context, audience, goals |
| Treating as search engine | One-shot answers | Iterate and collaborate |
| Sharing everything upfront | Noise, wrong focus | Start minimal, add as needed |
| Accepting first response | Suboptimal output | Iterate, ask for alternatives |
| Asking for final output | Surface-level work | Ask for process/reasoning first |

### 5.2 Claude Code Mistakes

| Mistake | Risk | Solution |
|---------|------|----------|
| Trusting auto-accept for complex tasks | Breaking core functionality | Review manually for important work |
| Long sessions without compacting | Slow, expensive, context rot | `/compact` every 30-45 min |
| Not using version control | Lost work, no rollback | Commit frequently, use branches |
| Skipping planning phase | Rework and wrong implementations | Always plan first |
| Diving in without structure | Chaos | Break into phases |

### 5.3 Technical Pitfalls

| Pitfall | Solution |
|---------|----------|
| File permission errors | Check and fix directory permissions |
| 503 errors | Check status.anthropic.com, retry |
| Hallucinated code | Cross-check with docs, run tests |
| Inconsistent security reviews | Run multiple scans, verify manually |
| Context rot | Clear and restart at breakpoints |

### 5.4 Safety Mistakes

**Critical:** Configure safety guards immediately!

```json
// ~/.claude/settings.json
{
  "permissions": {
    "deny": ["rm -rf", "DROP TABLE", "DELETE FROM"],
    "ask": ["git push", "npm publish"]
  }
}
```

---

## 6. Advanced Techniques

### 6.1 Extended Thinking for Hard Problems

| Problem Type | Trigger | Budget |
|--------------|---------|--------|
| Quick fix | None | Default |
| Routine refactor | "think" | Standard |
| Architecture design | "ultrathink" + plan | Maximum |
| Debugging loop | "ultrathink" | Maximum |

### 6.2 Throw-Away First Draft

For complex features:
1. Let Claude write feature end-to-end (first attempt)
2. Compare against your mental model
3. Identify where it diverged
4. Create new branch with sharper prompts informed by learnings
5. Run again with improved context

### 6.3 Todo List Technique

From Manus AI research:
> "By constantly rewriting the todo list, you're reciting objectives into the end of the context, which pushes the global plan into the model's recent attention span."

**Implementation:**
Maintain `todo.md` and have Claude update it step-by-step during complex tasks.

### 6.4 Visual Inputs

Embedding screenshots and architecture diagrams cuts iteration cycles by ~30%. Claude can:
- Read error screenshots
- Understand UI mockups
- Parse architecture diagrams

### 6.5 Container Isolation

For `--dangerously-skip-permissions` sessions:
1. Set up Docker container with Claude Code
2. Use tmux as control layer
3. Run experimental tasks in sandbox
4. Main Claude controls containerized worker

### 6.6 Gemini CLI as Fallback

Claude Code's WebFetch can't access certain sites (like Reddit). Create a skill that uses Gemini CLI as fallback for web access.

### 6.7 Custom Status Line

Customize the bottom status bar to show:
- Current model
- Git branch
- Uncommitted file count
- Token usage progress bar

---

## 7. Trading Bot Applications

### 7.1 Claude for Financial Analysis

Claude has demonstrated strong capabilities on financial benchmarks:
- 44.5% accuracy on complex financial analyst tasks (QuantEval)
- Multi-step SEC filing analysis
- Strategy backtesting and validation

**Anthropic Classification:** Financial applications are HIGH RISK, requiring human review before acting.

### 7.2 Trading Bot Development Workflow

Based on community experience:

**Research Phase:**
- Use Claude for strategy research
- Analyze Reddit sentiment (with caveats)
- Generate Pine Script / Python strategies

**Implementation Phase:**
- Code generation with yfinance, Alpaca APIs
- Backtesting framework development
- Risk management logic

**Validation Phase:**
- ALWAYS verify outputs (hallucinations happen)
- Cross-check with reliable data sources
- Human oversight required for live trading

### 7.3 Applying Best Practices to Our Trading Bot

**CLAUDE.md Already Implements:**
- Comprehensive command reference
- Architecture documentation
- Coding standards (config.yaml single source of truth)
- Key file locations

**Improvements to Consider:**

1. **Add Architectural Patterns Section:**
```markdown
## Patterns
- Portfolio implementation: see `src/portfolios/smart_portfolio.py`
- Indicator creation: see `src/indicators/opening_range.py`
- Config loading: `_cfg = get_config(); _raw = _cfg._raw.get('section', {})`
```

2. **Create Custom Commands:**
```markdown
# .claude/commands/validate.md
Run validation for symbol(s):
python validation/walk_forward_validate.py $ARGUMENTS
```

3. **Add Safety Hooks:**
```json
{
  "hooks": {
    "PreToolUse": [{
      "matcher": "Bash(python paper_trader)",
      "command": "test -f STOP_TRADING && echo 'Kill switch active!' && exit 1"
    }]
  }
}
```

4. **Create Subagents:**
```markdown
# .claude/agents/backtest-analyzer.md
name: BacktestAnalyzer
description: Analyzes backtest results for overfitting and statistical validity
tools: [Read, Grep, Bash]
```

5. **Use Multi-Agent for Major Refactors:**
- Agent 1: Research existing patterns
- Agent 2: Implement changes
- Agent 3: Write/update tests
- Agent 4: Update documentation

### 7.4 Code Review Integration

For trading bot code reviews:

1. **Security Focus:**
   - API key handling
   - Rate limit protection
   - Data validation

2. **Financial Logic:**
   - Position sizing edge cases
   - Division by zero in P&L calculations
   - Currency conversion accuracy

3. **Risk Management:**
   - Circuit breaker logic
   - Stop loss calculations
   - Correlation thresholds

---

## 8. Top 20 Consolidated Tips

### Communication (1-5)

1. **Use XML tags** to structure prompts - Claude is trained to recognize them
2. **Data first, instructions last** - improves response quality by ~30%
3. **One mode per prompt** - don't mix Build/Learn/Critique/Explore
4. **First prompt is anchor** - be most precise on your opening message
5. **Use "AMA" triggers** - force Claude to ask clarifying questions before acting

### Workflow (6-10)

6. **Four-phase workflow**: Research -> Plan -> Implement -> Validate
7. **One task per session** - use `/clear` between distinct tasks
8. **Commit after every significant change** - easy rollback if needed
9. **Plan before code** - few minutes planning saves hours of rework
10. **Document & Clear** for long tasks - external `.md` files as memory

### Context Management (11-15)

11. **Manual `/compact` at checkpoints** - don't trust auto-compact timing
12. **Never exceed 60% context** - quality degrades beyond this
13. **Check `/context` mid-session** - understand your token budget
14. **Disable unused MCP servers** - they consume context space
15. **Clear context when <50% is relevant** - fresh start is often better

### Advanced (16-20)

16. **Use "ultrathink" for hard problems** - architecture, debugging loops
17. **Subagents for parallel exploration** - each gets own context window
18. **Hooks for deterministic rules** - complement CLAUDE.md "should-do" with "must-do"
19. **Throw-away first draft** - learn from Claude's first attempt, then improve prompt
20. **Visual inputs save iteration** - screenshots and diagrams cut cycles by ~30%

---

## Sources

### Official Documentation
- [Anthropic Claude Code Best Practices](https://www.anthropic.com/engineering/claude-code-best-practices)
- [Claude Docs - Prompting Best Practices](https://docs.claude.com/en/docs/build-with-claude/prompt-engineering/claude-4-best-practices)
- [Claude Code Docs - Memory](https://code.claude.com/docs/en/memory)
- [Claude Code Docs - Hooks Guide](https://code.claude.com/docs/en/hooks-guide)
- [Claude Code Docs - Subagents](https://code.claude.com/docs/en/sub-agents)

### Community Resources
- [GitHub: ykdojo/claude-code-tips](https://github.com/ykdojo/claude-code-tips) - 40+ tips
- [ClaudeLog](https://claudelog.com/) - Community docs and tutorials
- [GitHub: hesreallyhim/awesome-claude-code](https://github.com/hesreallyhim/awesome-claude-code) - Curated resources
- [DEV: 24 Claude Code Tips](https://dev.to/oikon/24-claude-code-tips-claudecodeadventcalendar-52b5)

### Blogs & Articles
- [Claude Code in Production: 40% Productivity Increase](https://dev.to/dzianiskarviha/integrating-claude-code-into-production-workflows-lbn)
- [How I Use Every Claude Code Feature](https://blog.sshh.io/p/how-i-use-every-claude-code-feature)
- [30 Days of Claude Code Reflections](https://prassanna.io/blog/reflections-claude-code/)
- [Why Most People Fail With Claude Code](https://generativeai.pub/why-most-people-fail-with-claude-code-and-how-to-avoid-it-673da0164f91)

### Trading/Finance
- [Claude 4.1 for Trading Guide](https://blog.pickmytrade.trade/claude-4-1-for-trading-guide/)
- [Claude for Financial Services](https://www.anthropic.com/news/claude-for-financial-services)
- [Financial Analysis Workflows with Claude](https://support.claude.com/en/articles/12220298-financial-analysis-workflows-with-claude)

---

*Document generated from exhaustive community research across r/ClaudeAI, r/ClaudeCode, r/ClaudeCoder, official Anthropic documentation, GitHub repositories, and developer blogs.*
