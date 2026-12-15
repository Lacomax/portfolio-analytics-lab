#!/usr/bin/env python3
"""
Generate a PPTX presentation explaining the trading bot workflow step by step.

Usage:
    python scripts/generate_workflow_pptx.py
    # Output: docs/Trading_Bot_Workflow.pptx
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

# ── Colors ──────────────────────────────────────────────────────────────
BG_DARK = RGBColor(0x1A, 0x1A, 0x2E)  # Deep navy
BG_MEDIUM = RGBColor(0x16, 0x21, 0x3E)  # Slide body
BG_CARD = RGBColor(0x1F, 0x2B, 0x4D)  # Card/box bg
ACCENT_BLUE = RGBColor(0x00, 0x9E, 0xFF)  # Bright blue
ACCENT_GREEN = RGBColor(0x00, 0xE6, 0x76)  # Green
ACCENT_ORANGE = RGBColor(0xFF, 0x9F, 0x43)  # Orange
ACCENT_RED = RGBColor(0xFF, 0x47, 0x57)  # Red
ACCENT_PURPLE = RGBColor(0xA8, 0x5C, 0xFF)  # Purple
ACCENT_CYAN = RGBColor(0x00, 0xD2, 0xFF)  # Cyan
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_GRAY = RGBColor(0xB0, 0xB8, 0xC8)
MUTED_GRAY = RGBColor(0x7A, 0x82, 0x95)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def set_slide_bg(slide, color):
    """Set slide background to a solid color."""
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_shape_box(slide, left, top, width, height, fill_color, border_color=None):
    """Add a rounded-rectangle box."""
    shape = slide.shapes.add_shape(
        5,  # MSO_SHAPE.ROUNDED_RECTANGLE
        left,
        top,
        width,
        height,
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if border_color:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(1.5)
    else:
        shape.line.fill.background()
    return shape


def set_text(shape, text, size=14, color=WHITE, bold=False, align=PP_ALIGN.LEFT):
    """Set text on a shape's text frame."""
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(size)
    p.font.color.rgb = color
    p.font.bold = bold
    p.alignment = align
    return tf


def add_para(tf, text, size=14, color=WHITE, bold=False, space_before=Pt(4), level=0):
    """Add a paragraph to an existing text frame."""
    p = tf.add_paragraph()
    p.text = text
    p.font.size = Pt(size)
    p.font.color.rgb = color
    p.font.bold = bold
    p.space_before = space_before
    p.level = level
    return p


def add_title_bar(slide, title_text, subtitle_text=""):
    """Add a colored title bar at the top of a slide."""
    bar = add_shape_box(slide, Inches(0), Inches(0), SLIDE_W, Inches(1.2), BG_DARK)
    tf = bar.text_frame
    tf.margin_left = Inches(0.6)
    tf.margin_top = Inches(0.15)
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title_text
    p.font.size = Pt(28)
    p.font.color.rgb = WHITE
    p.font.bold = True
    if subtitle_text:
        p2 = tf.add_paragraph()
        p2.text = subtitle_text
        p2.font.size = Pt(14)
        p2.font.color.rgb = LIGHT_GRAY
        p2.space_before = Pt(2)


def add_step_number(slide, left, top, number, color=ACCENT_BLUE):
    """Add a circled step number."""
    circle = slide.shapes.add_shape(
        9,  # MSO_SHAPE.OVAL
        left,
        top,
        Inches(0.5),
        Inches(0.5),
    )
    circle.fill.solid()
    circle.fill.fore_color.rgb = color
    circle.line.fill.background()
    tf = circle.text_frame
    tf.margin_left = Emu(0)
    tf.margin_right = Emu(0)
    tf.margin_top = Emu(0)
    tf.margin_bottom = Emu(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.text = str(number)
    p.font.size = Pt(16)
    p.font.color.rgb = WHITE
    p.font.bold = True
    p.alignment = PP_ALIGN.CENTER


def make_arrow(slide, left, top, width=Inches(0.4), color=ACCENT_BLUE):
    """Add a right-pointing arrow."""
    arrow = slide.shapes.add_shape(
        34,  # MSO_SHAPE.RIGHT_ARROW
        left,
        top,
        width,
        Inches(0.3),
    )
    arrow.fill.solid()
    arrow.fill.fore_color.rgb = color
    arrow.line.fill.background()
    return arrow


# ════════════════════════════════════════════════════════════════════════
# SLIDE BUILDERS
# ════════════════════════════════════════════════════════════════════════


def slide_title(prs):
    """Slide 1: Title slide."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank
    set_slide_bg(slide, BG_DARK)

    # Main title
    box = add_shape_box(slide, Inches(1.5), Inches(1.8), Inches(10), Inches(2), BG_DARK)
    tf = set_text(box, "Trading Bot", size=48, bold=True, align=PP_ALIGN.CENTER)
    add_para(tf, "Workflow & Architecture", size=36, color=ACCENT_BLUE, bold=True)
    add_para(tf, "", size=12)
    add_para(
        tf,
        "Multi-Portfolio Paper Trading System with IB Live Execution",
        size=18,
        color=LIGHT_GRAY,
    )

    # Version info
    info_box = add_shape_box(
        slide, Inches(3.5), Inches(5.0), Inches(6), Inches(1.5), BG_CARD, ACCENT_BLUE
    )
    tf = set_text(info_box, "", size=14)
    add_para(
        tf,
        "v3.78.0  |  452 Symbols  |  5 Portfolios  |  3,410 Tests",
        size=16,
        color=ACCENT_CYAN,
        bold=True,
    )
    add_para(
        tf,
        "Python 3.11  |  IB TWS API  |  Telegram  |  Web Dashboard",
        size=14,
        color=LIGHT_GRAY,
    )

    # Date
    date_box = add_shape_box(slide, Inches(5), Inches(6.8), Inches(3), Inches(0.5), BG_DARK)
    set_text(date_box, "February 2026", size=14, color=MUTED_GRAY, align=PP_ALIGN.CENTER)


def slide_overview(prs):
    """Slide 2: System overview - what this bot does."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "System Overview", "What does the trading bot do?")

    # Left column - What
    box1 = add_shape_box(
        slide, Inches(0.4), Inches(1.5), Inches(6), Inches(5.5), BG_CARD, ACCENT_BLUE
    )
    tf = set_text(box1, "Core Functionality", size=20, color=ACCENT_BLUE, bold=True)
    items = [
        "Scans 444 symbols across 8 markets every 5 minutes",
        "Scores each symbol with a -100 to +100 signal score",
        "Applies portfolio-specific entry filters (quality, R:R, correlation)",
        "Manages entries with ATR-based position sizing",
        "Manages exits: trailing stops, breakeven, targets, time exits",
        "Runs 5 parallel portfolios with $10K virtual capital each",
        "Optionally executes live trades via Interactive Brokers",
        "Reports everything via Telegram bot + web dashboard",
    ]
    for item in items:
        add_para(tf, f"   {item}", size=13, color=LIGHT_GRAY, space_before=Pt(8))

    # Right column - Architecture
    box2 = add_shape_box(
        slide, Inches(6.8), Inches(1.5), Inches(6), Inches(5.5), BG_CARD, ACCENT_GREEN
    )
    tf = set_text(box2, "Architecture Layers", size=20, color=ACCENT_GREEN, bold=True)
    layers = [
        (
            "Pure Logic (src/core/)",
            "No I/O. Entry filters, exit engine, sizing, types.",
        ),
        ("Config (src/config/)", "78 typed dataclasses. Single source: config.yaml."),
        ("Market Data (src/market_data/)", "Yahoo Finance + IB TWS hybrid fetcher."),
        ("Signals (src/signals/)", "Signal scoring, macro scorer, indicator cache."),
        ("Daemons (root)", "paper_trader_v4.py, ib_live_v4.py, telegram_daemon.py"),
        ("Paper Trading (src/paper_trading/)", "Scanner, entry/exit pipelines, state."),
        ("IB Live (src/ib_live/)", "Order execution, stops, reconciliation."),
        ("Dashboard (scripts/)", "Static HTML + JS, JSON API server."),
    ]
    for name, desc in layers:
        add_para(tf, f"   {name}", size=13, color=ACCENT_CYAN, bold=True, space_before=Pt(6))
        add_para(tf, f"      {desc}", size=11, color=LIGHT_GRAY, space_before=Pt(1))


def slide_high_level_flow(prs):
    """Slide 3: High-level data flow diagram."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "High-Level Data Flow", "From market data to trade execution")

    # Flow boxes
    steps = [
        ("Yahoo / IB\nData Feed", ACCENT_CYAN, 0.3),
        ("Scanner\n444 Symbols", ACCENT_BLUE, 2.5),
        ("Signal\nScorer", ACCENT_PURPLE, 4.7),
        ("Entry\nFilters", ACCENT_GREEN, 6.9),
        ("Position\nSizer", ACCENT_ORANGE, 9.1),
        ("Portfolio\nState", ACCENT_RED, 11.3),
    ]

    for i, (label, color, left) in enumerate(steps):
        box = add_shape_box(
            slide, Inches(left), Inches(2.0), Inches(1.8), Inches(1.2), BG_CARD, color
        )
        set_text(box, label, size=13, color=color, bold=True, align=PP_ALIGN.CENTER)
        box.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE

        if i < len(steps) - 1:
            make_arrow(slide, Inches(left + 1.9), Inches(2.35), Inches(0.5), color)

    # Second row: Exit + monitoring
    exit_steps = [
        ("Exit Engine\nTrailing/Target/Time", ACCENT_RED, 0.3),
        ("Circuit\nBreakers", ACCENT_ORANGE, 2.9),
        ("Telegram\nNotifications", ACCENT_GREEN, 5.5),
        ("Web\nDashboard", ACCENT_CYAN, 8.1),
        ("IB Live\nExecution", ACCENT_PURPLE, 10.7),
    ]

    for label, color, left in exit_steps:
        box = add_shape_box(
            slide, Inches(left), Inches(4.2), Inches(2.2), Inches(1.0), BG_CARD, color
        )
        set_text(box, label, size=12, color=color, bold=True, align=PP_ALIGN.CENTER)
        box.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE

    # Labels
    label_box = add_shape_box(slide, Inches(0.4), Inches(5.8), Inches(12), Inches(1.2), BG_CARD)
    tf = set_text(
        label_box,
        "Cycle: Every 5 minutes",
        size=16,
        color=ACCENT_BLUE,
        bold=True,
    )
    add_para(
        tf,
        "1. Fetch OHLCV data (Yahoo primary, IB fallback)  "
        "2. Score all symbols  "
        "3. Filter entries per portfolio  "
        "4. Size positions  "
        "5. Execute entries  "
        "6. Check exits  "
        "7. Update state + notify",
        size=12,
        color=LIGHT_GRAY,
    )


def slide_startup(prs):
    """Slide 4: Boot sequence."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Step 1: Startup & Initialization", "paper_trader_v4.py main()")

    steps = [
        (
            "Load Configuration",
            (
                "config.yaml parsed into 78 typed dataclasses\n"
                "TradingConfig (frozen) + Config (loader) created\n"
                "Single source of truth for all parameters"
            ),
            ACCENT_BLUE,
        ),
        (
            "Initialize Components",
            (
                "HybridFetcher (Yahoo + IB data)\n"
                "Scanner (signal scoring engine)\n"
                "EntryPipeline + ExitPipeline\n"
                "MarketRegimeDetector + TradingCalendar"
            ),
            ACCENT_GREEN,
        ),
        (
            "Load State",
            (
                "StateManager reads data/paper_trading_v4.json\n"
                "5 Portfolio objects restored (positions, trades, equity)\n"
                "Validated watchlist loaded (444 active symbols)"
            ),
            ACCENT_ORANGE,
        ),
        (
            "Enter Main Loop",
            (
                "5-minute scan cycle begins\n"
                "Heartbeat file updated every 60s\n"
                "Kill switch (STOP_TRADING) checked each cycle"
            ),
            ACCENT_PURPLE,
        ),
    ]

    for i, (title, desc, color) in enumerate(steps):
        left = Inches(0.3 + i * 3.2)
        add_step_number(slide, left, Inches(1.6), i + 1, color)

        box = add_shape_box(slide, left, Inches(2.2), Inches(2.9), Inches(4.5), BG_CARD, color)
        tf = set_text(box, title, size=16, color=color, bold=True)
        for line in desc.split("\n"):
            add_para(tf, f"  {line}", size=11, color=LIGHT_GRAY, space_before=Pt(6))

        if i < len(steps) - 1:
            make_arrow(
                slide,
                Inches(0.3 + (i + 1) * 3.2 - 0.35),
                Inches(4.2),
                Inches(0.3),
                color,
            )


def slide_scan_cycle(prs):
    """Slide 5: The scan cycle."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Step 2: Scan Cycle (Every 5 Minutes)", "scanner.py: scan_for_signals()")

    # Left: Data fetching
    box1 = add_shape_box(
        slide, Inches(0.3), Inches(1.5), Inches(4), Inches(5.5), BG_CARD, ACCENT_CYAN
    )
    tf = set_text(box1, "A. Fetch Market Data", size=18, color=ACCENT_CYAN, bold=True)
    items = [
        "HybridFetcher downloads 4H OHLCV bars",
        "Primary: Yahoo Finance (free, 15min delay)",
        "Fallback: IB TWS (real-time, rate-limited)",
        "Parquet cache with TTL avoids re-downloads",
        "ThreadPoolExecutor for parallel fetching",
        "444 symbols in ~2-3 minutes",
    ]
    for item in items:
        add_para(tf, f"   {item}", size=12, color=LIGHT_GRAY, space_before=Pt(8))

    # Market groups
    add_para(tf, "", size=8)
    add_para(
        tf,
        "Markets Scanned:",
        size=14,
        color=ACCENT_CYAN,
        bold=True,
        space_before=Pt(12),
    )
    markets = [
        "European (154): .L .MC .PA .MI .DE .AS .SW",
        "Asian (73): .T .SI .HK .NS .AX .TW .KS",
        "US Stocks (110): NYSE/NASDAQ",
        "Futures (44): CME/NYMEX/COMEX/CBOT",
        "Forex (39): Major/Cross/Exotic pairs",
        "CFD Indices (10): US/EU/Asia",
        "UCITS ETFs (11): .L .DE",
        "Emerging (3): .BA .JO",
    ]
    for m in markets:
        add_para(tf, f"     {m}", size=10, color=MUTED_GRAY, space_before=Pt(3))

    # Middle: Signal scoring
    box2 = add_shape_box(
        slide, Inches(4.6), Inches(1.5), Inches(4), Inches(5.5), BG_CARD, ACCENT_PURPLE
    )
    tf = set_text(box2, "B. Score Each Symbol", size=18, color=ACCENT_PURPLE, bold=True)
    scoring_items = [
        "UnifiedSignalScorer computes -100 to +100",
        "",
        "Technical Indicators:",
        "  EMA crossovers (9/21/50 default)",
        "  MACD histogram momentum",
        "  RSI (14) with dynamic zones",
        "  Bollinger Band breakouts",
        "",
        "Per-Market Overrides (NSGA-II):",
        "  Forex: EMA 14/31/35, RSI 12",
        "  US Stocks: EMA 12/22/38, RSI 26",
        "",
        "Score Interpretation:",
        "  >= 60 = EXCELLENT quality",
        "  >= 45 = GOOD (entry threshold)",
        "  >= 20 = FAIR (most portfolios skip)",
        "  < 20 = POOR (all skip)",
    ]
    for item in scoring_items:
        c = ACCENT_CYAN if item.endswith(":") else LIGHT_GRAY
        s = 12 if item.endswith(":") else 11
        add_para(tf, f"  {item}", size=s, color=c, space_before=Pt(3))

    # Right: Regime detection
    box3 = add_shape_box(
        slide, Inches(8.9), Inches(1.5), Inches(4), Inches(5.5), BG_CARD, ACCENT_ORANGE
    )
    tf = set_text(box3, "C. Detect Market Regime", size=18, color=ACCENT_ORANGE, bold=True)
    regime_items = [
        "MarketRegimeDetector:",
        "  VIX level (fear/greed)",
        "  S&P 500 trend direction",
        "  Market breadth (adv/dec)",
        "",
        "Regime States:",
        "  STRONG_BULL: Aggressive entries",
        "  BULL: Normal entries",
        "  NEUTRAL: Reduced sizing",
        "  BEAR: Defensive only",
        "  STRONG_BEAR: No new entries",
        "",
        "SectorRegimeDetector:",
        "  11 GICS sectors tracked",
        "  Sector momentum scores",
        "  Used by CARVER portfolio",
        "",
        "Macro Scorer:",
        "  AUDUSD-FX composite z-score",
        "  BHP + Copper + VIX signal",
        "  Adds +/-20 to affected symbols",
    ]
    for item in regime_items:
        c = ACCENT_CYAN if item.endswith(":") else LIGHT_GRAY
        s = 12 if item.endswith(":") else 11
        add_para(tf, f"  {item}", size=s, color=c, space_before=Pt(3))


def slide_entry_pipeline(prs):
    """Slide 6: Entry pipeline."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Step 3: Entry Pipeline", "entry_pipeline.py + src/core/entry_filters.py")

    # Filters cascade
    filters = [
        (
            "Pre-Checks (I/O Layer)",
            ACCENT_BLUE,
            [
                "Calendar: Market open?",
                "Kill switch: STOP_TRADING file?",
                "Circuit breakers: Daily -2% / Weekly -5%?",
                "VIX check: > 35 = no entries",
                "Portfolio heat: > 6% = no entries",
                "Cooling period: 3 losses > $3 = 30min pause",
                "EOD window: < 30min to close?",
            ],
        ),
        (
            "Common Entry Checks (Pure)",
            ACCENT_GREEN,
            [
                "Position limits (10 total, 9 stocks, 4 futures...)",
                "Daily entry limit (SMART/CARVER: 6/day)",
                "Excluded symbols list check",
                "Commission viability (< 1.5% of position)",
                "Auto-blacklist (4 consecutive losses = block)",
                "Correlation filter (0.70 stocks, 0.90 crypto)",
                "Cash available? (margin-aware for futures)",
            ],
        ),
        (
            "Per-Portfolio Filters",
            ACCENT_ORANGE,
            [
                "CON: EXCELLENT/GOOD, score > 45, all defenses",
                "HYBRID: CARVER(stocks) + SMART(crypto)",
                "SMART: CON + A1-A5 enhancements",
                "CARVER: ATR sizing + Half-Kelly + Regime",
                "MAX: CPCV-optimized, score >= 45, 22 symbols",
            ],
        ),
        (
            "Entry Execution",
            ACCENT_PURPLE,
            [
                "ATR-based position sizing",
                "Commission calculation",
                "Shares = min(equity %, $max per position)",
                "Create Position object (src/core/types.py)",
                "Write to portfolio state",
                "Log decision to v4_decisions.jsonl",
                "Queue Telegram notification",
            ],
        ),
    ]

    for i, (title, color, items) in enumerate(filters):
        left = Inches(0.2 + i * 3.25)
        add_step_number(slide, left, Inches(1.5), i + 1, color)

        box = add_shape_box(slide, left, Inches(2.1), Inches(3.05), Inches(5.0), BG_CARD, color)
        tf = set_text(box, title, size=14, color=color, bold=True)
        for item in items:
            add_para(tf, f"   {item}", size=10, color=LIGHT_GRAY, space_before=Pt(5))

        if i < len(filters) - 1:
            make_arrow(
                slide,
                Inches(0.2 + (i + 1) * 3.25 - 0.25),
                Inches(4.3),
                Inches(0.2),
                color,
            )


def slide_exit_pipeline(prs):
    """Slide 7: Exit pipeline."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Step 4: Exit Pipeline", "exit_pipeline.py + src/core/exit_engine.py")

    # Exit types
    exit_types = [
        (
            "Stop Loss",
            ACCENT_RED,
            (
                "ATR-based stop placement\n"
                "1.5x-2.5x ATR from entry\n"
                "Volatility-adaptive distance\n"
                "Immediate exit if breached"
            ),
        ),
        (
            "Breakeven Move",
            ACCENT_ORANGE,
            (
                "Triggered at +1.0% profit\n"
                "Stop moves to entry price\n"
                "Eliminates downside risk\n"
                "After this: only profit or flat"
            ),
        ),
        (
            "Trailing Stop",
            ACCENT_GREEN,
            (
                "2.0x ATR (stocks/crypto)\n"
                "3.0x ATR (leveraged ETFs)\n"
                "Tier 1: +2.0% profit -> 1.0x ATR\n"
                "Tier 2: +4.0% profit -> 0.75x ATR"
            ),
        ),
        (
            "Target / Time",
            ACCENT_BLUE,
            (
                "Target: 3x ATR from entry\n"
                "Time: Crypto 96h, Stocks 720h\n"
                "Signal-aware (HYBRID/SMART):\n"
                "  Re-evaluates before exiting"
            ),
        ),
    ]

    for i, (title, color, desc) in enumerate(exit_types):
        left = Inches(0.3 + i * 3.2)
        box = add_shape_box(slide, left, Inches(1.5), Inches(3.0), Inches(2.5), BG_CARD, color)
        tf = set_text(box, title, size=18, color=color, bold=True)
        for line in desc.split("\n"):
            add_para(tf, f"  {line}", size=12, color=LIGHT_GRAY, space_before=Pt(5))

    # Safety mechanisms
    safety_box = add_shape_box(
        slide, Inches(0.3), Inches(4.3), Inches(12.5), Inches(2.8), BG_CARD, ACCENT_RED
    )
    tf = set_text(safety_box, "Safety Mechanisms", size=20, color=ACCENT_RED, bold=True)

    safety_items = [
        (
            "Circuit Breakers:",
            (
                "Daily loss -2%, Weekly loss -5%, Max drawdown -10% -> halt all entries. "
                "Portfolio heat > 6% -> no new positions."
            ),
        ),
        (
            "Smart Cooldown:",
            (
                "3 consecutive losses totaling > $3 -> 30-minute pause. "
                "Prevents revenge trading after losing streaks."
            ),
        ),
        (
            "EOD Overnight Hold:",
            (
                "Skip same-day close for international stocks Mon-Thu "
                "if loss < 2% and VIX < 30. Always close Fridays."
            ),
        ),
        (
            "Partial Exits:",
            (
                "MAX portfolio: Take 50% profit at 2.0% gain (crypto). "
                "CARVER: 50% at 3.5%. Locks in gains while keeping exposure."
            ),
        ),
    ]
    for label, desc in safety_items:
        add_para(
            tf,
            f"  {label}",
            size=12,
            color=ACCENT_ORANGE,
            bold=True,
            space_before=Pt(6),
        )
        add_para(tf, f"     {desc}", size=11, color=LIGHT_GRAY, space_before=Pt(2))


def slide_portfolios(prs):
    """Slide 8: Five portfolio strategies."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(
        slide,
        "The 5 Portfolio Strategies",
        "Each runs independently with $10K virtual capital",
    )

    portfolios = [
        (
            "CONSERVATIVE",
            "CON",
            ACCENT_BLUE,
            "Defensive, low risk",
            [
                "Score > 45 (GOOD+)",
                "All defensive filters ON",
                "No quantum indicators",
                "Lowest drawdown",
                "Suitable for preservation",
            ],
        ),
        (
            "HYBRID",
            "HYB",
            ACCENT_GREEN,
            "Best of both worlds",
            [
                "CARVER filters for stocks",
                "SMART logic for crypto",
                "Dynamic R:R thresholds",
                "100% CPCV consistency",
                "Best IS/OOS ratio (1.35)",
            ],
        ),
        (
            "SMART",
            "SMT",
            ACCENT_CYAN,
            "Enhanced conservative",
            [
                "CON + A1-A5 enhancements",
                "Efficiency ratio filter",
                "Score > 45 (GOOD+)",
                "48h time exit (stocks)",
                "Moderate aggression",
            ],
        ),
        (
            "CARVER",
            "CVR",
            ACCENT_ORANGE,
            "Volatility-adaptive",
            [
                "ATR-based dynamic sizing",
                "Half-Kelly criterion",
                "Regime-aware entries",
                "Sector momentum filter",
                "Breakeven at 0.5%",
            ],
        ),
        (
            "MAX",
            "MAX",
            ACCENT_RED,
            "Aggressive, CPCV-tuned",
            [
                "Score >= 45 (GOOD+)",
                "22-symbol focus list",
                "24h time exit (crypto)",
                "Partial exit at 2.0%",
                "Highest OOS Sharpe (0.30)",
            ],
        ),
    ]

    for i, (name, _abbr, color, subtitle, features) in enumerate(portfolios):
        left = Inches(0.2 + i * 2.55)
        box = add_shape_box(slide, left, Inches(1.5), Inches(2.4), Inches(5.5), BG_CARD, color)
        tf = set_text(box, name, size=16, color=color, bold=True, align=PP_ALIGN.CENTER)
        add_para(tf, subtitle, size=11, color=MUTED_GRAY, space_before=Pt(2))
        add_para(tf, "", size=6)
        for feat in features:
            add_para(tf, f"   {feat}", size=11, color=LIGHT_GRAY, space_before=Pt(6))


def slide_ib_live(prs):
    """Slide 9: IB Live trading."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(
        slide,
        "IB Live V4: Real Money Execution",
        "ib_live_v4.py + src/ib_live/ (11 modules)",
    )

    # Left: Architecture
    box1 = add_shape_box(
        slide,
        Inches(0.3),
        Inches(1.5),
        Inches(6.2),
        Inches(5.5),
        BG_CARD,
        ACCENT_PURPLE,
    )
    tf = set_text(box1, "Architecture", size=20, color=ACCENT_PURPLE, bold=True)
    arch_items = [
        ("IBLiveTraderV4", "Main orchestrator (1,155 LOC after decomposition)"),
        ("entry_executor.py", "Order placement + bracket orders (stocks/futures)"),
        ("exit_executor.py", "Exit logic + software stops (crypto)"),
        ("position_monitor.py", "Real-time P&L tracking + stop modifications"),
        ("reconciliation.py", "IB positions vs state file sync"),
        ("state_manager.py", "JSON state persistence with FileLock"),
        ("contract_mapper.py", "Symbol -> IB Contract resolution"),
        ("order_monitor.py", "Fill confirmation + error handling"),
        ("connection.py", "TWS/Gateway connection + reconnect"),
        ("data_source.py", "Real-time ticks for exit decisions"),
        ("constants.py", "IB-specific thresholds + client_id=10"),
    ]
    for name, desc in arch_items:
        add_para(tf, f"  {name}", size=12, color=ACCENT_CYAN, bold=True, space_before=Pt(5))
        add_para(tf, f"     {desc}", size=10, color=LIGHT_GRAY, space_before=Pt(1))

    # Right: 3-layer stop protection
    box2 = add_shape_box(
        slide, Inches(6.8), Inches(1.5), Inches(6), Inches(2.8), BG_CARD, ACCENT_RED
    )
    tf = set_text(
        box2,
        "3-Layer Stop Protection (Stocks/Futures)",
        size=16,
        color=ACCENT_RED,
        bold=True,
    )
    layers = [
        (
            "Layer 1 - Bracket Order:",
            "IB native STP order attached at entry. Hardware stop.",
        ),
        (
            "Layer 2 - OrderMonitor:",
            "Watches for modify failures. Re-places if rejected.",
        ),
        (
            "Layer 3 - Error Handler:",
            "Catches IB errors (201, 10292). Emergency MKT exit.",
        ),
    ]
    for name, desc in layers:
        add_para(tf, f"  {name}", size=12, color=ACCENT_ORANGE, bold=True, space_before=Pt(6))
        add_para(tf, f"     {desc}", size=11, color=LIGHT_GRAY, space_before=Pt(2))

    # Right bottom: Crypto
    box3 = add_shape_box(
        slide, Inches(6.8), Inches(4.6), Inches(6), Inches(2.4), BG_CARD, ACCENT_ORANGE
    )
    tf = set_text(box3, "Special Handling", size=16, color=ACCENT_ORANGE, bold=True)
    special = [
        "Crypto: Software-managed stops (no IB brackets, Error 10292)",
        "Crypto: cashQty for BUY, IOC TIF, 11 supported symbols",
        "Futures: Margin-based sizing, auto-roll (4 expiry rules)",
        "CFD Indices: Spread-based commission, region mapping",
        "Fill confirmation: ALWAYS wait_for_fill() before state write",
        "Reconciliation: Sync IB positions vs state on every cycle",
    ]
    for item in special:
        add_para(tf, f"   {item}", size=11, color=LIGHT_GRAY, space_before=Pt(5))


def slide_monitoring(prs):
    """Slide 10: Telegram + Dashboard."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Monitoring & Control", "telegram_daemon.py + serve_dashboard.py")

    # Left: Telegram
    box1 = add_shape_box(
        slide, Inches(0.3), Inches(1.5), Inches(6.2), Inches(5.5), BG_CARD, ACCENT_GREEN
    )
    tf = set_text(box1, "Telegram Bot", size=20, color=ACCENT_GREEN, bold=True)
    add_para(
        tf,
        "Real-time notifications + interactive commands",
        size=12,
        color=LIGHT_GRAY,
        space_before=Pt(4),
    )
    commands = [
        ("/status", "6-portfolio comparison (incl. IB Live)"),
        ("/positions", "Open positions with unrealized P&L"),
        ("/trades", "Trade history with win rate"),
        ("/signals", "Live signals with flag codes (chskm)"),
        ("/regime", "Market regime + VIX + sector momentum"),
        ("/metrics", "Unified metrics table + alpha decay"),
        ("/daily [N]", "Daily P&L breakdown"),
        ("/close SYM", "Close position (paper + IB)"),
        ("/pause", "Kill switch (halt all entries)"),
        ("/resume", "Resume trading"),
    ]
    for cmd, desc in commands:
        add_para(tf, f"  {cmd}", size=13, color=ACCENT_CYAN, bold=True, space_before=Pt(5))
        add_para(tf, f"     {desc}", size=11, color=LIGHT_GRAY, space_before=Pt(1))

    # Right: Dashboard
    box2 = add_shape_box(
        slide, Inches(6.8), Inches(1.5), Inches(6), Inches(5.5), BG_CARD, ACCENT_CYAN
    )
    tf = set_text(box2, "Web Dashboard", size=20, color=ACCENT_CYAN, bold=True)
    add_para(tf, "http://localhost:8050", size=12, color=MUTED_GRAY, space_before=Pt(4))
    dash_features = [
        "Static HTML shell + client-side JS rendering",
        "JSON API endpoint (/api/data) refreshes every 60s",
        "",
        "Charts:",
        "  Equity curves (5 portfolios + IB)",
        "  Cumulative P&L with drawdown overlay",
        "  Win rate donut (by market group)",
        "  Portfolio heat heatmap",
        "",
        "Tables (paginated, 50 rows/page):",
        "  Open positions with live P&L",
        "  Trade history (sortable, filterable)",
        "  Signal scanner output",
        "",
        "Security:",
        "  CSP headers (nonce-based)",
        "  localhost-only binding",
        "  Path traversal protection",
        "  ETag + 304 caching, gzip compression",
    ]
    for item in dash_features:
        c = ACCENT_ORANGE if item.endswith(":") else LIGHT_GRAY
        s = 12 if item.endswith(":") else 11
        add_para(tf, f"  {item}", size=s, color=c, space_before=Pt(3))


def slide_daemon_management(prs):
    """Slide 11: Daemon management."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(
        slide,
        "Daemon Management & IPC",
        "daemon_watchdog.py — Process orchestration",
    )

    # Daemon topology
    daemons = [
        (
            "daemon_watchdog.py",
            ACCENT_RED,
            Inches(4.5),
            Inches(1.5),
            "Process manager\nAuto-restart on crash\nZombie detection\nHealth monitoring",
        ),
        (
            "paper_trader_v4.py",
            ACCENT_BLUE,
            Inches(0.5),
            Inches(3.5),
            "5-min scan cycle\nAll 5 portfolios\nState: paper_trading_v4.json\nHeartbeat: heartbeat_v4.json",
        ),
        (
            "telegram_daemon.py",
            ACCENT_GREEN,
            Inches(4.5),
            Inches(3.5),
            "Telegram bot polling\nCommand handlers\nScheduled notifications\nReads state files (read-only)",
        ),
        (
            "ib_live_v4.py",
            ACCENT_PURPLE,
            Inches(8.5),
            Inches(3.5),
            "IB TWS connection\n1 portfolio at a time\nState: ib_live_v4.json\nFill confirmation loop",
        ),
    ]

    for name, color, left, top, desc in daemons:
        box = add_shape_box(slide, left, top, Inches(3.5), Inches(2.5), BG_CARD, color)
        tf = set_text(box, name, size=15, color=color, bold=True)
        for line in desc.split("\n"):
            add_para(tf, f"  {line}", size=11, color=LIGHT_GRAY, space_before=Pt(4))

    # IPC section
    ipc_box = add_shape_box(
        slide,
        Inches(0.3),
        Inches(6.3),
        Inches(12.5),
        Inches(0.9),
        BG_CARD,
        ACCENT_ORANGE,
    )
    tf = set_text(
        ipc_box,
        "Inter-Process Communication (IPC): File-based only",
        size=14,
        color=ACCENT_ORANGE,
        bold=True,
    )
    add_para(
        tf,
        "close_requests.json (Telegram -> Paper Trader)  |  "
        "ib_close_requests.json (Telegram -> IB Live)  |  "
        "v4_signals.json (Paper Trader -> Telegram/Dashboard)  |  "
        "telegram_queue.json (Paper Trader -> Telegram)  |  "
        "All with FileLock for concurrent access safety",
        size=10,
        color=LIGHT_GRAY,
    )


def slide_config_system(prs):
    """Slide 12: Configuration system."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Configuration System", "config.yaml -> 4-file sync pattern")

    # The 4 files
    files = [
        (
            "config.yaml",
            ACCENT_BLUE,
            "Single source of truth\n~400 parameters\nAll portfolios, limits, indicators\nRead by Config loader at startup",
        ),
        (
            "src/config/dataclasses.py",
            ACCENT_GREEN,
            "78 typed dataclasses\nField defaults = config.yaml defaults\nType safety at parse time\nIncl: AutoBlacklistConfig, CfdConfig",
        ),
        (
            "src/config/loader.py",
            ACCENT_ORANGE,
            "Config class (reads YAML)\n.get() fallback defaults\nProperty accessors\nOften forgotten 4th sync point!",
        ),
        (
            "src/core/trading_config.py",
            ACCENT_PURPLE,
            "TradingConfig (frozen dataclass)\n_from_raw_dict() factory\nUsed by src/core/ pure logic\nImmutable after creation",
        ),
    ]

    for i, (name, color, desc) in enumerate(files):
        left = Inches(0.2 + i * 3.25)
        add_step_number(slide, left, Inches(1.5), i + 1, color)
        box = add_shape_box(slide, left, Inches(2.1), Inches(3.05), Inches(2.8), BG_CARD, color)
        tf = set_text(box, name, size=14, color=color, bold=True)
        for line in desc.split("\n"):
            add_para(tf, f"  {line}", size=11, color=LIGHT_GRAY, space_before=Pt(5))

    # Symbol Registry
    reg_box = add_shape_box(
        slide, Inches(0.3), Inches(5.2), Inches(6), Inches(2.0), BG_CARD, ACCENT_CYAN
    )
    tf = set_text(reg_box, "Symbol Registry", size=16, color=ACCENT_CYAN, bold=True)
    add_para(
        tf,
        "data/symbol_registry.json (452 symbols)\n"
        "src/core/symbol_registry.py (~790 LOC)\n"
        "Replaces 7 old modules (classifier, currency, futures_registry...)\n"
        "Fields: type, region, exchange, margin, commission, yahoo ticker, etc.",
        size=11,
        color=LIGHT_GRAY,
    )

    # CPCV
    cpcv_box = add_shape_box(
        slide, Inches(6.6), Inches(5.2), Inches(6.2), Inches(2.0), BG_CARD, ACCENT_RED
    )
    tf = set_text(cpcv_box, "CPCV Optimization", size=16, color=ACCENT_RED, bold=True)
    add_para(
        tf,
        "Combinatorial Purged Cross-Validation (5-fold)\n"
        "80,514 combinations, ~40 min runtime\n"
        "NSGA-II indicator optimizer (3 objectives per market)\n"
        "All 5 portfolios validated as ROBUST\n"
        "Quarterly re-run recommended (next: May 2026)",
        size=11,
        color=LIGHT_GRAY,
    )


def slide_testing(prs):
    """Slide 13: Testing & CI/CD."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Testing & Quality", "3,410 tests | ruff + mypy + pyright = 0 errors")

    # Test stats
    box1 = add_shape_box(
        slide, Inches(0.3), Inches(1.5), Inches(4), Inches(3.0), BG_CARD, ACCENT_GREEN
    )
    tf = set_text(box1, "Test Suite", size=20, color=ACCENT_GREEN, bold=True)
    stats = [
        "3,410 tests (3,402 dev loop, 8 slow)",
        "Dev loop: ~57s (pytest, skips @slow)",
        "Full suite: ~60s (pytest -m '')",
        "Parallel: pytest -m '' -n auto (xdist)",
        "Coverage: ~78% (25 fully-tested modules)",
        "TDD workflow for all new features",
    ]
    for s in stats:
        add_para(tf, f"   {s}", size=12, color=LIGHT_GRAY, space_before=Pt(6))

    # Type checking
    box2 = add_shape_box(
        slide, Inches(4.6), Inches(1.5), Inches(4), Inches(3.0), BG_CARD, ACCENT_BLUE
    )
    tf = set_text(box2, "Static Analysis", size=20, color=ACCENT_BLUE, bold=True)
    tools = [
        "ruff: 0 errors (linting + formatting)",
        "mypy --strict: 0 errors (project-wide)",
        "pyright: 0 errors (61 fixed in v3.77.0)",
        "Pre-commit hooks: ruff check + ruff format",
        "All tools run on every commit",
    ]
    for t in tools:
        add_para(tf, f"   {t}", size=12, color=LIGHT_GRAY, space_before=Pt(6))

    # CI/CD
    box3 = add_shape_box(
        slide, Inches(8.9), Inches(1.5), Inches(4), Inches(3.0), BG_CARD, ACCENT_PURPLE
    )
    tf = set_text(box3, "CI/CD Pipeline", size=20, color=ACCENT_PURPLE, bold=True)
    ci_items = [
        "GitHub Actions on push + PR",
        "Jobs: lint, typecheck, test, coverage",
        "ruff check + ruff format --check",
        "mypy --strict src/",
        "pyright src/",
        "pytest --cov-fail-under=75",
    ]
    for c in ci_items:
        add_para(tf, f"   {c}", size=12, color=LIGHT_GRAY, space_before=Pt(6))

    # Audit history
    audit_box = add_shape_box(
        slide,
        Inches(0.3),
        Inches(4.8),
        Inches(12.5),
        Inches(2.4),
        BG_CARD,
        ACCENT_ORANGE,
    )
    tf = set_text(
        audit_box,
        "Deep Audit History (6 rounds)",
        size=18,
        color=ACCENT_ORANGE,
        bold=True,
    )
    audits = [
        "v6 (Feb 21): 10-agent parallel | 5 CRITs + 18 HIGHs + 29 MEDs + 22 LOWs | 13 files deleted",
        "v5 (Feb 14): 14-agent parallel | 0 CRITs | Dashboard + IB + config fixes",
        "v4 (Feb 10): CRITICAL partial exit fill, position limits, serialization, crypto ER",
        "A++ Push (Feb 14): +165 tests | IB executors 97 + telegram 52 + hybrid fetcher 15",
        "Bug Prevention: 80 documented recurring patterns in docs/BUG_PREVENTION.md",
    ]
    for a in audits:
        add_para(tf, f"   {a}", size=11, color=LIGHT_GRAY, space_before=Pt(5))


def slide_file_structure(prs):
    """Slide 14: File structure."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_MEDIUM)
    add_title_bar(slide, "Project Structure", "~73MB, 60+ Python modules")

    # Three-column layout
    cols = [
        (
            "Root (Daemons)",
            ACCENT_BLUE,
            [
                "paper_trader_v4.py  - Main daemon",
                "ib_live_v4.py       - IB Live daemon",
                "telegram_daemon.py  - Telegram bot",
                "daemon_watchdog.py  - Process manager",
                "config.yaml         - All configuration",
                "pyproject.toml      - Dependencies",
                ".github/workflows/  - CI/CD",
            ],
        ),
        (
            "src/ (Core Logic)",
            ACCENT_GREEN,
            [
                "src/core/           - Pure logic (no I/O)",
                "  types.py          - Position, Trade, etc.",
                "  entry_filters.py  - All entry checks",
                "  exit_engine.py    - Exit logic",
                "  position_sizer.py - ATR/Kelly sizing",
                "  symbol_registry.py- 452 symbol metadata",
                "  trading_config.py - Frozen config",
                "  constants.py      - Shared constants",
                "src/config/         - 78 dataclasses",
                "src/signals/        - Signal scorer",
                "src/market_data/    - HybridFetcher",
                "src/paper_trading/  - Scanner, pipelines",
                "src/ib_live/        - 11 IB modules",
                "src/telegram/       - Command handlers",
                "src/regime/         - Market regime",
                "src/risk/           - VaR/CVaR",
                "src/analytics/      - TCA slippage",
                "src/calendar/       - Trading calendar",
                "src/indicators/     - Technical indicators",
            ],
        ),
        (
            "Data & Scripts",
            ACCENT_ORANGE,
            [
                "data/",
                "  paper_trading_v4.json  - Portfolio state",
                "  ib_live_v4.json        - IB state",
                "  v4_signals.json        - Live signals",
                "  validated_watchlist.json- 444 symbols",
                "  symbol_registry.json   - Full metadata",
                "",
                "scripts/",
                "  serve_dashboard.py     - HTTP server",
                "  dashboard_static/      - HTML+JS+CSS",
                "  generate_symbol_registry.py",
                "  weekly_symbol_validator.py",
                "",
                "backtests/",
                "  cpcv_multi_portfolio.py- CPCV engine",
                "  unified_engine.py      - Backtest core",
                "  indicator_optimizer.py - NSGA-II",
                "",
                "tests/ - 3,410 tests",
                "docs/  - 6 markdown files",
            ],
        ),
    ]

    for i, (title, color, items) in enumerate(cols):
        left = Inches(0.2 + i * 4.3)
        box = add_shape_box(slide, left, Inches(1.4), Inches(4.1), Inches(5.8), BG_CARD, color)
        tf = set_text(box, title, size=16, color=color, bold=True)
        for item in items:
            add_para(tf, f"  {item}", size=10, color=LIGHT_GRAY, space_before=Pt(3))


def slide_summary(prs):
    """Slide 15: Summary / closing."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, BG_DARK)

    # Title
    title_box = add_shape_box(slide, Inches(2), Inches(0.8), Inches(9), Inches(1.2), BG_DARK)
    set_text(
        title_box,
        "Trading Bot v3.78.0 — Summary",
        size=36,
        color=WHITE,
        bold=True,
        align=PP_ALIGN.CENTER,
    )

    # Stats grid
    stat_items = [
        ("444", "Active Symbols", ACCENT_CYAN),
        ("5", "Portfolio Strategies", ACCENT_GREEN),
        ("3,410", "Passing Tests", ACCENT_BLUE),
        ("78", "Typed Config Classes", ACCENT_PURPLE),
        ("0", "Lint/Type Errors", ACCENT_GREEN),
        ("452", "Registry Entries", ACCENT_ORANGE),
    ]

    for i, (num, label, color) in enumerate(stat_items):
        col = i % 3
        row = i // 3
        left = Inches(1.5 + col * 3.5)
        top = Inches(2.3 + row * 1.8)
        box = add_shape_box(slide, left, top, Inches(3.0), Inches(1.4), BG_CARD, color)
        tf = set_text(box, num, size=36, color=color, bold=True, align=PP_ALIGN.CENTER)
        add_para(tf, label, size=14, color=LIGHT_GRAY, space_before=Pt(2))
        tf.paragraphs[-1].alignment = PP_ALIGN.CENTER

    # Bottom
    bottom_box = add_shape_box(slide, Inches(1.5), Inches(6.0), Inches(10), Inches(1.0), BG_CARD)
    tf = set_text(
        bottom_box,
        "Next: Data Collection Phase (March-April 2026)",
        size=18,
        color=ACCENT_BLUE,
        bold=True,
        align=PP_ALIGN.CENTER,
    )
    add_para(
        tf,
        "IB Live stability monitoring  |  Paper vs IB parity  |  CPCV re-run ~May 15",
        size=13,
        color=LIGHT_GRAY,
    )
    tf.paragraphs[-1].alignment = PP_ALIGN.CENTER


# ════════════════════════════════════════════════════════════════════════
# MAIN
# ════════════════════════════════════════════════════════════════════════


def main():
    prs = Presentation()
    # Set 16:9 widescreen
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    # Build all slides
    slide_title(prs)  # 1. Title
    slide_overview(prs)  # 2. System overview
    slide_high_level_flow(prs)  # 3. Data flow
    slide_startup(prs)  # 4. Startup
    slide_scan_cycle(prs)  # 5. Scan cycle
    slide_entry_pipeline(prs)  # 6. Entry pipeline
    slide_exit_pipeline(prs)  # 7. Exit pipeline
    slide_portfolios(prs)  # 8. 5 portfolios
    slide_ib_live(prs)  # 9. IB Live
    slide_monitoring(prs)  # 10. Telegram + Dashboard
    slide_daemon_management(prs)  # 11. Daemons + IPC
    slide_config_system(prs)  # 12. Config + Registry
    slide_testing(prs)  # 13. Testing & CI/CD
    slide_file_structure(prs)  # 14. File structure
    slide_summary(prs)  # 15. Summary

    output_path = Path(__file__).parent.parent / "docs" / "Trading_Bot_Workflow.pptx"
    output_path.parent.mkdir(exist_ok=True)
    prs.save(str(output_path))
    print(f"Generated: {output_path}")
    print(f"  Slides: {len(prs.slides)}")
    print(f"  Size: {output_path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
