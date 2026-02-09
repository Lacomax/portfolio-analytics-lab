# Documentation Index - Trading Bot

## Quick Navigation

**Start Here**:
- `README.md` - Project overview and quick start
- `CLAUDE.md` - Quick command reference for Claude Code
- `ROADMAP.md` - Project roadmap and strategic goals

---

## Core Guides (Must Read)

### Architecture & Design
- **`ARCHITECTURE.md`** - System architecture, 5-portfolio design (V4), component interaction
- **`docs/portfolios.md`** - Detailed portfolio strategies (CON, HYBRID, SMART, CARVER, MAX)
- **`docs/signal_scoring.md`** - Signal scoring algorithm (UnifiedScorer)

### Configuration
- **`docs/configuration.md`** - Complete config.yaml reference (39 sections)
- **`config.yaml`** - Single source of truth for all parameters

### State & Data
- **`docs/STATE_MANAGEMENT.md`** - JSON files, file locking, recovery procedures
- **`docs/data_sources.md`** - IBKR + Yahoo setup, symbol mapping, subscriptions

---

## Development Guides

### Testing
- **`docs/TESTING_GUIDE.md`** - Test organization (~1,159 active tests), running tests, TDD workflow

### Best Practices
- **`docs/CLAUDE_BEST_PRACTICES_2026-01-20.md`** - Claude Code collaboration tips (642 lines from Reddit research)
- **`docs/BUG_PREVENTION.md`** - 19 recurring bug patterns + PR checklist (moved from CLAUDE.md)
- **`docs/ERROR_HANDLING.md`** - Exception patterns, retry policies, logging conventions
- **`docs/HOW_TO.md`** - Practical guides (add portfolio, add indicator, etc.)

---

## Operations Guides

### Deployment
- **`docs/DEPLOYMENT.md`** - Production deployment (Windows, Linux VPS, Raspberry Pi, QuantConnect)
- **`docs/TROUBLESHOOTING.md`** - Common issues and solutions (20+ scenarios)
- **`docs/EXAMPLES.md`** - Real Telegram outputs, decision logs, backtest results

### Monitoring
- **`docs/analytics.md`** - Analytics modules (alpha_decay, trade_analytics)
- **`CHANGELOG.md`** - Complete version history with detailed changes

---

## Implementation Details

### Audit Reports
- **`findings/BUG_AUDIT_2026-02-05.md`** - 18-agent bug audit (A++ grade, all 44 issues fixed)
- **`findings/ARCHITECTURE_REVIEW_2026-02-05.md`** - 18-agent architecture review (B+ grade)

### Research Findings
- **`docs/reddit_research_2026-01-19.md`** - Round 1: Basic strategies (28 searches)
- **`docs/reddit_research_deep_dive_2026-01-19.md`** - Round 2: Advanced topics (50 searches)
- **`docs/reddit_research_round3_2026-01-19.md`** - Round 3: Hidden gems (60 searches)

### Technical Guides
- **`docs/SIGNAL_CACHING_GUIDE.md`** - Signal caching implementation
- **`docs/IMPLEMENTATION_2026-01-20.md`** - Reddit feature implementation details
- **`PERFORMANCE_REPORT_2026-01-20.md`** - Performance analysis and optimization

---

## Specialized Documentation

### Strategies (Individual Files)
- `strategies/supertrend.py` - SuperTrend strategy (docstring 30 lines)
- `strategies/rsi_bollinger.py` - RSI + Bollinger Bands (docstring 43 lines)
- `strategies/macd_triple.py` - Triple MACD strategy
- `strategies/ichimoku.py` - Ichimoku Cloud strategy
- (See `strategies/` directory for more)

### Indicators
- `src/indicators/opening_range.py` - ORB calculation
- `src/indicators/market_structure.py` - HH/HL/LH/LL detection
- `src/indicators/multi_timeframe.py` - Multi-TF confirmation
- `src/indicators/core.py` - 14+ technical indicators

---

## By Task

### I Want To...

**Get Started**:
- Install and run → `README.md` Quick Start
- Understand architecture → `ARCHITECTURE.md`
- Configure bot → `docs/configuration.md`

**Monitor Performance**:
- Telegram commands → `CLAUDE.md` Telegram section
- Understand outputs → `docs/EXAMPLES.md`
- Check for degradation → Run `/alpha` (see `docs/analytics.md`)

**Troubleshoot Issues**:
- Bot not entering → `docs/TROUBLESHOOTING.md` Issue #1
- IBKR connection → `docs/TROUBLESHOOTING.md` Issue #2
- State corruption → `docs/STATE_MANAGEMENT.md` Recovery

**Develop New Features**:
- Add portfolio → `docs/HOW_TO.md` "Add New Portfolio"
- Add indicator → `docs/HOW_TO.md` "Add New Indicator"
- Write tests → `docs/TESTING_GUIDE.md` "Adding New Tests"

**Deploy to Production**:
- Windows setup → `docs/DEPLOYMENT.md` Scenario A
- Linux VPS → `docs/DEPLOYMENT.md` Scenario B
- QuantConnect → `docs/DEPLOYMENT.md` Scenario D

**Analyze Performance**:
- Trade patterns → `scripts/analyze_trade_patterns.py` (see `CLAUDE.md`)
- Alpha decay → `/alpha` command
- Backtest → `python backtests/backtest_production_v2.py`

---

## By Audience

### For Users (Non-Technical)
1. `README.md` - What is this?
2. `ROADMAP.md` - What's next?
3. `docs/EXAMPLES.md` - What do outputs mean?
4. Telegram commands - Just use `/help`

### For Developers
1. `ARCHITECTURE.md` - How does it work?
2. `docs/portfolios.md` - How do strategies work?
3. `docs/signal_scoring.md` - How are signals scored?
4. `docs/TESTING_GUIDE.md` - How to test?
5. `docs/HOW_TO.md` - How to add features?

### For DevOps/SRE
1. `docs/DEPLOYMENT.md` - How to deploy?
2. `docs/STATE_MANAGEMENT.md` - How are states managed?
3. `docs/TROUBLESHOOTING.md` - How to debug?
4. `docs/ERROR_HANDLING.md` - How are errors handled?

### For Auditors
1. `docs/DOCUMENTATION_AUDIT_2026-01-20.md` - Documentation audit
2. `findings/AUDIT_2026-01-20.md` - Code audit (61+ issues)
3. `docs/TESTING_GUIDE.md` - Test coverage (3,560 tests)
4. `CHANGELOG.md` - Version history

---

## Statistics

### Documentation Coverage

| Category | Files | Lines | Status |
|----------|-------|-------|--------|
| **Core Guides** | 12 | ~8,500 | ✅ Complete |
| **How-To Guides** | 5 | ~3,200 | ✅ Complete |
| **Examples** | 3 | ~1,500 | ✅ Complete |
| **Audit Reports** | 4 | ~7,500 | ✅ Complete |
| **Research** | 5 | ~5,500 | ✅ Complete |
| **Total** | 29 | **~26,200** | ✅ Comprehensive |

### Code Statistics

| Metric | Count | Notes |
|--------|-------|-------|
| **Python Files** | 269+ | Across all modules |
| **Total Tests** | 3,560 | 100% pass rate |
| **Test Files** | 65 | Organized by module |
| **Config Sections** | 39 | In config.yaml |
| **Validated Symbols** | 58 | Across 5 markets |
| **Portfolios** | 4 | CON/HYB/SMART/CARVER |

---

## Version History

| Version | Date | Major Changes |
|---------|------|---------------|
| **3.9.0** | 2026-01-20 | Documentation audit (105 gaps fixed) |
| **3.8.0** | 2026-01-20 | 10-agent code audit (61+ issues fixed) |
| **3.7.0** | 2026-01-19 | Reddit research, alpha decay, REDDIT portfolio |
| 3.6.0 | 2026-01-18 | Opening Range Breakout, Market Structure |
| 3.5.0 | 2026-01-16 | Signal-aware trailing stops |
| 3.0.0 | 2026-01-15 | Code reviews, tiered trailing, circuit breakers |

**Full history**: See `CHANGELOG.md`

---

## External Resources

### Reddit Research Sources
- r/Daytrading - ORB, SMA10+MACD strategies
- r/algotrading - Alpha decay, backtesting
- r/options - Advanced strategies
- r/ClaudeAI - Collaboration best practices

### QuantConnect Resources
- QuantConnect docs: https://www.quantconnect.com/docs
- Lean Algorithm Framework: https://github.com/QuantConnect/Lean
- IBKR integration: https://www.quantconnect.com/docs/v2/writing-algorithms/live-trading/brokerages/interactive-brokers

---

## Contributing

Before contributing:
1. Read `docs/TESTING_GUIDE.md` - Test requirements
2. Read `docs/HOW_TO.md` - Development patterns
3. Read `docs/ERROR_HANDLING.md` - Exception conventions
4. Run `pytest` before committing
5. Follow commit message format (see git log)

---

## Getting Help

**Documentation Issues**:
- File issue: https://github.com/Lacomax/tradebot/issues
- Include: Which doc, what's missing/wrong

**Bot Issues**:
- Check `docs/TROUBLESHOOTING.md` first
- Then file issue with:
  - Symptoms
  - Error messages from logs
  - Steps to reproduce

**Feature Requests**:
- Check `ROADMAP.md` - might already be planned
- File issue with use case and rationale

---

**Last Updated**: 2026-01-20
**Documentation Version**: 3.9.0
