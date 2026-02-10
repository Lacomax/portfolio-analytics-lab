"""
Real-Time Trading Dashboard (Phase 2)

Features:
- Overview: Portfolio comparison, positions, equity curves
- Trades: Trade history with filters and export
- Signals: Real-time signal monitoring (CHSKM flags)
- Risk: Risk metrics and analytics

Usage:
    streamlit run dashboard_app.py
"""

from datetime import datetime

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from src.dashboard.data_loader import (
    get_all_positions,
    get_all_trades,
    get_equity_curves,
    get_pnl_by_region,
    get_pnl_by_symbol,
    get_portfolio_summary,
    get_portfolio_trade_metrics,
    get_win_rate_by_portfolio_region,
    load_portfolio_state,
    load_signals,
)

# =============================================================================
# PAGE CONFIG
# =============================================================================

st.set_page_config(
    page_title="Trading Bot Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Auto-refresh every 60 seconds
count = st_autorefresh(interval=60000, limit=None, key="data_refresh")

# =============================================================================
# CUSTOM CSS - REMOVE TOP PADDING
# =============================================================================

st.markdown(
    """
<style>
    /* Reduce top padding */
    .block-container {
        padding-top: 1rem !important;
        padding-bottom: 0rem !important;
    }

    /* Hide Streamlit header */
    header {
        visibility: hidden;
        height: 0;
    }

    /* Reduce space between elements */
    .element-container {
        margin-bottom: 0.5rem !important;
    }

    /* Make tabs more compact */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }

    .stTabs [data-baseweb="tab"] {
        height: 40px;
        padding: 8px 16px;
    }
</style>
""",
    unsafe_allow_html=True,
)


# =============================================================================
# ULTRA-COMPACT HEADER
# =============================================================================

# Single line header with timestamp
col1, col2, col3 = st.columns([2, 2, 1])
with col1:
    st.markdown("## 📈 Trading Dashboard")
with col2:
    st.markdown("**CON | HYB | SMT | CVR | MAX**")
with col3:
    last_update = datetime.now().strftime("%H:%M:%S")
    st.caption(f"🔄 {last_update}")


# =============================================================================
# LOAD DATA
# =============================================================================

state = load_portfolio_state()

if not state:
    st.error("❌ No portfolio data found. Make sure `paper_trader_v4.py` is running.")
    st.stop()

signals = load_signals()


# =============================================================================
# TABS
# =============================================================================

tab_overview, tab_positions, tab_trades, tab_signals, tab_risk, tab_analytics = st.tabs(
    ["📊 Overview", "📋 Positions", "📜 Trades", "🎯 Signals", "⚠️ Risk", "📈 Analytics"]
)


# =============================================================================
# TAB 1: OVERVIEW
# =============================================================================

with tab_overview:
    # Compact header with metrics inline
    col_header, col_metric = st.columns([2, 1])
    with col_header:
        st.subheader("🏆 Portfolio Comparison")
    with col_metric:
        if not get_portfolio_summary(state).empty:
            leader_idx = get_portfolio_summary(state)["Equity"].idxmax()
            leader = get_portfolio_summary(state).loc[leader_idx, "Portfolio"]
            st.success(f"🏆 Leader: {leader}")

    summary_df = get_portfolio_summary(state)

    if summary_df.empty:
        st.warning("No portfolio data available.")
    else:
        # Compact metrics in 5 columns (2026-02-04: added MAX portfolio)
        cols = st.columns(5)

        for idx, row in summary_df.iterrows():
            with cols[idx]:
                portfolio_name = row["Portfolio"]

                # Main metric - more compact
                st.metric(
                    label=portfolio_name,
                    value=f"${row['Equity']:,.0f}",
                    delta=f"{row['P&L %']:.1f}%",
                )

                # Compact stats - single line each
                st.caption(
                    f"💰 P&L: ${row['Total P&L']:,.0f} | 📊 Pos: {int(row['Open Positions'])}"
                )
                st.caption(
                    f"📈 WR: {row['Win Rate']:.0f}% | ⚡ Sharpe: {row['Sharpe']:.1f}"
                )
                st.caption(f"📉 MaxDD: {row['Max DD']:.1f}%")

    # Equity Curves
    st.header("📈 Equity Curves")

    equity_df = get_equity_curves(state)

    if equity_df.empty:
        st.warning("No trade history available for equity curves.")
    else:
        # Create line chart with Plotly
        fig = px.line(
            equity_df,
            x="Date",
            y="Equity",
            color="Portfolio",
            title="Portfolio Equity Over Time",
            labels={"Equity": "Equity ($)", "Date": "Date"},
            color_discrete_map={
                "CONSERVATIVE": "#2E86AB",  # Blue
                "HYBRID": "#A23B72",  # Purple
                "SMART": "#F18F01",  # Orange
                "CARVER": "#C73E1D",  # Red
                "MAX": "#2ECC71",  # Green
            },
        )

        # Update layout
        fig.update_layout(
            hovermode="x unified",
            legend={
                "orientation": "h",
                "yanchor": "bottom",
                "y": 1.02,
                "xanchor": "right",
                "x": 1,
            },
            height=350,
        )

        # Add horizontal line at $10K (initial capital)
        fig.add_hline(
            y=10000,
            line_dash="dash",
            line_color="gray",
            annotation_text="Initial Capital ($10K)",
            annotation_position="right",
        )

        st.plotly_chart(fig, use_container_width=True)


# =============================================================================
# TAB 2: POSITIONS
# =============================================================================

with tab_positions:
    st.subheader("📋 Open Positions")

    positions_df = get_all_positions(state)

    if positions_df.empty:
        st.info("No open positions.")
    else:
        # Parse Entry Time and sort by most recent first
        try:
            positions_df["Entry Time"] = pd.to_datetime(positions_df["Entry Time"])
            positions_df = positions_df.sort_values("Entry Time", ascending=False)
        except (ValueError, TypeError, KeyError):
            pass  # If parsing fails, keep original order

        # Display count
        col1, col2 = st.columns([3, 1])
        with col1:
            total_positions = len(positions_df)
            total_pnl = positions_df["P&L"].sum()
            st.markdown(
                f"**Total:** {total_positions} positions | **Net P&L:** ${total_pnl:,.2f}"
            )
        with col2:
            st.caption("Sorted: Newest → Oldest")

        # Display table with Entry Time
        display_df = positions_df.copy()

        # Format Entry Time for display
        if "Entry Time" in display_df.columns and pd.api.types.is_datetime64_any_dtype(
            display_df["Entry Time"]
        ):
            display_df["Entry Time"] = display_df["Entry Time"].dt.strftime(
                "%Y-%m-%d %H:%M"
            )

        st.dataframe(
            display_df[
                [
                    "Entry Time",
                    "Portfolio",
                    "Symbol",
                    "Direction",
                    "Entry",
                    "Current",
                    "P&L",
                    "P&L %",
                    "Stop Loss",
                    "At Breakeven",
                    "Quality",
                    "Score",
                ]
            ],
            use_container_width=True,
            hide_index=True,
            height=400,
            column_config={
                "Entry Time": st.column_config.TextColumn("Entry Time", width="medium"),
                "Entry": st.column_config.NumberColumn(format="$%.4f"),
                "Current": st.column_config.NumberColumn(format="$%.4f"),
                "P&L": st.column_config.NumberColumn(format="$%.2f"),
                "P&L %": st.column_config.NumberColumn(format="%.2f%%"),
                "Stop Loss": st.column_config.NumberColumn(format="$%.4f"),
                "Score": st.column_config.NumberColumn(format="%.1f"),
            },
        )


# =============================================================================
# TAB 3: TRADES
# =============================================================================

with tab_trades:
    st.header("📜 Trade History")

    trades_df = get_all_trades(state)

    if trades_df.empty:
        st.info("No completed trades yet.")
    else:
        # Add region column (vectorized for performance)
        symbols = trades_df["Symbol"]
        eu_suffixes = (".L", ".MC", ".PA", ".MI", ".DE", ".AS", ".SW")
        asia_suffixes = (".T", ".HK", ".SI", ".NS", ".KS", ".JO")
        conditions = [
            symbols.str.endswith("-USD"),
            symbols.str.endswith(eu_suffixes),
            symbols.str.endswith(asia_suffixes),
        ]
        choices = ["CRYPTO", "EU", "ASIA"]
        trades_df["Region"] = np.select(conditions, choices, default="US")

        # Show last trade info
        if "Exit Time" in trades_df.columns and not trades_df["Exit Time"].empty:
            try:
                # Convert to datetime and get the latest
                trades_df["Exit Time"] = pd.to_datetime(
                    trades_df["Exit Time"], errors="coerce"
                )
                last_trade_time = trades_df["Exit Time"].max()
                if pd.notna(last_trade_time):
                    st.caption(
                        f"Last trade closed: {last_trade_time.strftime('%Y-%m-%d %H:%M:%S')}"
                    )
            except (ValueError, TypeError, KeyError):
                pass

        # -----------------------------------------------------------------
        # Advanced Metrics per Portfolio (using shared trade_stats logic)
        # -----------------------------------------------------------------
        st.subheader("Portfolio Metrics")
        st.caption(
            "Win rate groups partial exits by position_id (same as Telegram /metrics)"
        )

        metrics = get_portfolio_trade_metrics(state)

        if metrics:
            # Row 1: Core performance (5 columns, one per portfolio)
            metric_cols = st.columns(len(metrics))
            for idx, (pf_name, m) in enumerate(metrics.items()):
                with metric_cols[idx]:
                    st.markdown(f"**{pf_name}**")

                    # Win Rate (proper, grouped by position_id)
                    wr_delta = None
                    if m["wins"] + m["losses"] > 0:
                        wr_delta = f"{m['wins']}W / {m['losses']}L"
                    st.metric(
                        label="Win Rate",
                        value=f"{m['win_rate']:.1f}%",
                        delta=wr_delta,
                        delta_color="off",
                    )
                    st.metric("P&L", f"${m['total_pnl']:,.0f}")

            # Row 2: Advanced metrics in a comparison table
            st.markdown("---")

            # Build comparison DataFrame
            metric_rows = []

            def _fmt_dollar(v: float) -> str:
                return f"${v:+,.0f}" if v else "--"

            def _fmt_ratio(v: float) -> str:
                return f"{v:.2f}" if v and v > 0 else "--"

            def _fmt_pct(v: float) -> str:
                return f"{v:.1f}%" if v else "--"

            def _fmt_streak(wins: int, losses: int) -> str:
                return f"{wins}W / {losses}L"

            for label, key, formatter in [
                ("Profit Factor", "profit_factor", _fmt_ratio),
                ("Expectancy", "expectancy", _fmt_dollar),
                ("Kelly %", "kelly", _fmt_pct),
                ("Sortino", "sortino", _fmt_ratio),
                ("Payoff Ratio", "payoff", _fmt_ratio),
                ("Best Trade", "best_trade", _fmt_dollar),
                ("Worst Trade", "worst_trade", _fmt_dollar),
            ]:
                row = {"Metric": label}
                for pf_name, m in metrics.items():
                    row[pf_name] = formatter(m[key])
                metric_rows.append(row)

            # Streaks row (special formatting)
            streak_row = {"Metric": "Max Streak"}
            for pf_name, m in metrics.items():
                streak_row[pf_name] = _fmt_streak(
                    m["max_win_streak"], m["max_loss_streak"]
                )
            metric_rows.append(streak_row)

            # Avg Win/Loss row
            avg_wl_row = {"Metric": "Avg Win / Loss"}
            for pf_name, m in metrics.items():
                w = m["avg_win"]
                lo = m["avg_loss"]
                if w > 0 or lo < 0:
                    avg_wl_row[pf_name] = f"${w:+,.0f} / ${lo:,.0f}"
                else:
                    avg_wl_row[pf_name] = "--"
            metric_rows.append(avg_wl_row)

            metrics_df = pd.DataFrame(metric_rows)
            st.dataframe(
                metrics_df,
                use_container_width=True,
                hide_index=True,
                height=360,
            )

        st.markdown("---")

        # -----------------------------------------------------------------
        # Filters
        # -----------------------------------------------------------------
        st.subheader("Trade Log")
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            portfolio_filter = st.multiselect(
                "Portfolio",
                options=trades_df["Portfolio"].unique().tolist(),
                default=trades_df["Portfolio"].unique().tolist(),
            )

        with col2:
            region_filter = st.multiselect(
                "Region",
                options=sorted(trades_df["Region"].unique().tolist()),
                default=sorted(trades_df["Region"].unique().tolist()),
            )

        with col3:
            direction_filter = st.multiselect(
                "Direction",
                options=trades_df["Direction"].unique().tolist(),
                default=trades_df["Direction"].unique().tolist(),
            )

        with col4:
            limit = st.number_input(
                "Show last N trades", min_value=10, max_value=500, value=100, step=10
            )

        # Apply filters
        filtered_df = trades_df[
            trades_df["Portfolio"].isin(portfolio_filter)
            & trades_df["Region"].isin(region_filter)
            & trades_df["Direction"].isin(direction_filter)
        ].tail(limit)

        # Filtered summary (compact)
        total_trades = len(filtered_df)
        total_pnl = filtered_df["P&L"].sum()
        st.caption(f"Showing {total_trades} trades | Net P&L: ${total_pnl:,.2f}")

        # Display trades table
        st.dataframe(
            filtered_df[
                [
                    "Portfolio",
                    "Symbol",
                    "Region",
                    "Direction",
                    "Entry",
                    "Exit",
                    "P&L",
                    "P&L %",
                    "Duration Hours",
                    "Exit Reason",
                ]
            ],
            use_container_width=True,
            hide_index=True,
            height=350,
            column_config={
                "Entry": st.column_config.NumberColumn(format="$%.4f"),
                "Exit": st.column_config.NumberColumn(format="$%.4f"),
                "P&L": st.column_config.NumberColumn(format="$%.2f"),
                "P&L %": st.column_config.NumberColumn(format="%.2f%%"),
                "Duration Hours": st.column_config.NumberColumn(format="%.1f"),
            },
        )

        # CSV Export
        st.markdown("---")
        csv = filtered_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download as CSV",
            data=csv,
            file_name=f"trades_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )


# =============================================================================
# TAB 4: SIGNALS
# =============================================================================

with tab_signals:
    st.subheader("🎯 Real-Time Signals")

    # Reload signals to get fresh timestamp
    signals_fresh = load_signals()

    if not signals_fresh or "signals" not in signals_fresh:
        st.info("No signals available. Waiting for next scan...")
    else:
        signal_list = signals_fresh.get("signals", [])
        # Fix: field is 'timestamp', not 'last_scan'
        timestamp = signals_fresh.get("timestamp", "")

        # Format timestamp if available
        if timestamp:
            try:
                ts = pd.to_datetime(timestamp)
                last_scan = ts.strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                last_scan = str(timestamp)
        else:
            last_scan = "Unknown"

        # Show scan info - compact with markdown
        col1, col2, col3 = st.columns(3)
        with col1:
            st.markdown(f"**⏰ Last Scan:** {last_scan}")
        with col2:
            st.markdown(f"**📊 Total:** {len(signal_list)}")
        with col3:
            regime = signals_fresh.get("regime", "N/A")
            st.markdown(f"**📈 Regime:** {regime}")

        st.markdown("---")

        # Convert to DataFrame
        signal_rows = []
        for sig in signal_list[:20]:  # Top 20 signals (using fresh data)
            # Determine flags (CHSKM)
            flags = ""
            flags += "C" if sig.get("con_ok", False) else "-"
            flags += "H" if sig.get("hybrid_ok", False) else "-"
            flags += "S" if sig.get("smart_ok", False) else "-"
            flags += "K" if sig.get("carver_ok", False) else "-"
            flags += "M" if sig.get("max_ok", False) else "-"

            signal_rows.append(
                {
                    "Symbol": sig.get("symbol", ""),
                    "Score": sig.get("score", 0),
                    "Direction": sig.get("direction", ""),
                    "Quality": sig.get("quality", ""),
                    "R:R": sig.get("risk_reward", 0),
                    "Flags": flags,
                    "Regime OK": "✅" if sig.get("regime_ok", True) else "❌",
                }
            )

        signal_df = pd.DataFrame(signal_rows)

        if not signal_df.empty:
            # Color code quality using dict lookup
            quality_colors = {
                "EXCELLENT": "background-color: #90EE90",  # Light green
                "GOOD": "background-color: #FFD700",  # Gold
                "FAIR": "background-color: #D3D3D3",  # Light gray
            }

            def color_quality(val):
                return quality_colors.get(val, "")

            st.dataframe(
                signal_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Score": st.column_config.NumberColumn(format="%.1f"),
                    "R:R": st.column_config.NumberColumn(format="%.2f"),
                },
            )

            # Legend
            st.caption(
                "**Flags Legend:** C=CON, H=HYB, S=SMART, K=CARVER, M=MAX | UPPERCASE=can enter, dash=blocked"
            )
        else:
            st.info("No signals above threshold.")


# =============================================================================
# TAB 5: RISK
# =============================================================================

with tab_risk:
    st.header("⚠️ Risk Metrics")

    summary_df = get_portfolio_summary(state)

    if summary_df.empty:
        st.warning("No data available for risk metrics.")
    else:
        # Risk metrics cards (2026-02-04: 5 columns for MAX portfolio)
        cols = st.columns(5)

        for idx, row in summary_df.iterrows():
            with cols[idx % 5]:
                st.subheader(row["Portfolio"])

                # Sharpe Ratio
                sharpe = row["Sharpe"]
                sharpe_status = "🟢" if sharpe > 1.0 else "🟡" if sharpe > 0 else "🔴"
                st.metric(f"{sharpe_status} Sharpe Ratio", f"{sharpe:.1f}")

                # Max Drawdown
                max_dd = row["Max DD"]
                dd_status = "🟢" if max_dd < 10 else "🟡" if max_dd < 20 else "🔴"
                st.metric(f"{dd_status} Max Drawdown", f"{max_dd:.2f}%")

                # Win Rate
                wr = row["Win Rate"]
                wr_status = "🟢" if wr > 50 else "🟡" if wr > 40 else "🔴"
                st.metric(f"{wr_status} Win Rate", f"{wr:.1f}%")

                # Open Positions
                st.metric("Open Positions", int(row["Open Positions"]))

        st.markdown("---")

        # Additional risk info
        st.subheader("Portfolio Heat")
        st.markdown("**Heat**: Total risk if all stops are hit")

        portfolio_data = state.get("portfolios", state)
        for _idx, row in summary_df.iterrows():
            portfolio_name = row["Portfolio"]
            # Calculate heat from positions
            portfolio_state = None
            for name in ["conservative", "hybrid", "smart", "carver", "max"]:
                if name.upper() == portfolio_name:
                    portfolio_state = portfolio_data.get(name, {})
                    break

            if portfolio_state:
                equity = row["Equity"]
                positions = portfolio_state.get("position_details", [])

                total_risk = 0.0
                for pos in positions:
                    entry = pos["entry_price"]
                    stop = pos["stop_loss"]
                    shares = pos["shares"]
                    multiplier = pos.get("multiplier", 1.0)

                    if pos["direction"] == "long":
                        risk_per_share = max(0, entry - stop)
                    else:
                        risk_per_share = max(0, stop - entry)

                    total_risk += risk_per_share * shares * multiplier

                heat_pct = (total_risk / equity * 100) if equity > 0 else 0

                # Display with color coding
                heat_status = "🟢" if heat_pct < 4 else "🟡" if heat_pct < 6 else "🔴"
                st.metric(f"{heat_status} {portfolio_name} Heat", f"{heat_pct:.2f}%")


# =============================================================================
# TAB 6: ANALYTICS
# =============================================================================

with tab_analytics:
    st.header("📈 Advanced Analytics")

    # Win Rate Heatmap
    st.subheader("🔥 Win Rate Heatmap (Portfolio × Region)")

    wr_df = get_win_rate_by_portfolio_region(state)

    if wr_df.empty:
        st.info("No trade data available for heatmap.")
    else:
        # Pivot for heatmap
        heatmap_data = wr_df.pivot(
            index="Portfolio", columns="Region", values="Win Rate"
        )

        # Create heatmap with Plotly
        fig_heatmap = go.Figure(
            data=go.Heatmap(
                z=heatmap_data.values,
                x=heatmap_data.columns,
                y=heatmap_data.index,
                colorscale="RdYlGn",  # Red (low) to Green (high)
                text=heatmap_data.values,
                texttemplate="%{text:.1f}%",
                textfont={"size": 14},
                colorbar={"title": "Win Rate %"},
            )
        )

        fig_heatmap.update_layout(
            title="Win Rate by Portfolio and Region",
            xaxis_title="Region",
            yaxis_title="Portfolio",
            height=350,
        )

        st.plotly_chart(fig_heatmap, use_container_width=True)

        # Show trade counts
        st.caption("**Trade Counts:**")
        trades_heatmap = wr_df.pivot(
            index="Portfolio", columns="Region", values="Trades"
        )
        st.dataframe(trades_heatmap, use_container_width=True)

    st.markdown("---")

    # Region Breakdown
    st.subheader("🌍 P&L by Region")

    region_df = get_pnl_by_region(state)

    if region_df.empty:
        st.info("No trade data available for region breakdown.")
    else:
        # Bar chart
        fig_region = px.bar(
            region_df,
            x="Region",
            y="P&L",
            color="P&L",
            color_continuous_scale="RdYlGn",
            text="P&L",
            title="Total P&L by Region",
        )

        fig_region.update_traces(texttemplate="$%{text:,.0f}", textposition="outside")
        fig_region.update_layout(height=350, showlegend=False)

        st.plotly_chart(fig_region, use_container_width=True)

        # Stats table
        st.dataframe(
            region_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "P&L": st.column_config.NumberColumn(format="$%.2f"),
                "Win Rate": st.column_config.NumberColumn(format="%.1f%%"),
            },
        )

    st.markdown("---")

    # Symbol Breakdown
    st.subheader("💰 Top/Worst Performing Symbols")

    top_winners, top_losers = get_pnl_by_symbol(state, top_n=10)

    if not top_winners.empty or not top_losers.empty:
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**🏆 Top 10 Winners**")
            if not top_winners.empty:
                fig_winners = px.bar(
                    top_winners,
                    x="Symbol",
                    y="P&L",
                    text="P&L",
                    color="P&L",
                    color_continuous_scale="Greens",
                    title="Top Winning Symbols",
                )
                fig_winners.update_traces(
                    texttemplate="$%{text:,.0f}", textposition="outside"
                )
                fig_winners.update_layout(height=350, showlegend=False)
                st.plotly_chart(fig_winners, use_container_width=True)

                st.dataframe(
                    top_winners[["Symbol", "P&L", "Trades", "Avg P&L"]],
                    hide_index=True,
                    column_config={
                        "P&L": st.column_config.NumberColumn(format="$%.2f"),
                        "Avg P&L": st.column_config.NumberColumn(format="$%.2f"),
                    },
                )
            else:
                st.info("No winning symbols yet.")

        with col2:
            st.markdown("**💔 Top 10 Losers**")
            if not top_losers.empty:
                fig_losers = px.bar(
                    top_losers,
                    x="Symbol",
                    y="P&L",
                    text="P&L",
                    color="P&L",
                    color_continuous_scale="Reds",
                    title="Top Losing Symbols",
                )
                fig_losers.update_traces(
                    texttemplate="$%{text:,.0f}", textposition="outside"
                )
                fig_losers.update_layout(height=350, showlegend=False)
                st.plotly_chart(fig_losers, use_container_width=True)

                st.dataframe(
                    top_losers[["Symbol", "P&L", "Trades", "Avg P&L"]],
                    hide_index=True,
                    column_config={
                        "P&L": st.column_config.NumberColumn(format="$%.2f"),
                        "Avg P&L": st.column_config.NumberColumn(format="$%.2f"),
                    },
                )
            else:
                st.info("No losing symbols yet.")
    else:
        st.info("No trade data available for symbol breakdown.")

    st.markdown("---")

    # Performance Matrix
    st.subheader("📊 Performance Comparison Matrix")

    summary_df = get_portfolio_summary(state)

    if not summary_df.empty:
        # Create comparison matrix
        matrix_data = summary_df[
            [
                "Portfolio",
                "Equity",
                "Total P&L",
                "P&L %",
                "Win Rate",
                "Sharpe",
                "Max DD",
                "Total Trades",
            ]
        ].copy()

        # Transpose for better readability
        matrix_transposed = matrix_data.set_index("Portfolio").T

        # Style with highlighting (best value in each row)
        def highlight_best(row):
            # For most metrics, higher is better
            if row.name in ["Max DD"]:  # Lower is better for Max DD
                min_val = row.min()
                return [
                    "background-color: lightgreen" if v == min_val else "" for v in row
                ]
            else:  # Higher is better
                max_val = row.max()
                return [
                    "background-color: lightgreen" if v == max_val else "" for v in row
                ]

        styled_matrix = matrix_transposed.style.apply(highlight_best, axis=1)

        st.dataframe(
            styled_matrix,
            use_container_width=True,
            column_config={
                "CONSERVATIVE": st.column_config.NumberColumn(format="%.2f"),
                "HYBRID": st.column_config.NumberColumn(format="%.2f"),
                "SMART": st.column_config.NumberColumn(format="%.2f"),
                "CARVER": st.column_config.NumberColumn(format="%.2f"),
            },
        )

        st.caption("🟢 **Green**: Best value in each row")
    else:
        st.info("No data available for performance matrix.")


# =============================================================================
# FOOTER
# =============================================================================

st.markdown("---")
st.caption("🔄 Auto-refreshes every 60 seconds")
st.caption("Built with ❤️ using Streamlit | Phase 3")
