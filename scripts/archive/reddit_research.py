#!/usr/bin/env python3
"""
Reddit Research Script - Manual Investigation Tool
===================================================
Improved CLI tool for manual Reddit trading strategy research.

Features:
- Predefined search templates
- Markdown + JSON output
- URL deduplication tracking
- Organized findings structure

Usage:
    # Interactive mode
    python scripts/reddit_research.py

    # Quick search
    python scripts/reddit_research.py --search "scalping strategy" --min-score 500

    # Review previous findings
    python scripts/reddit_research.py --review

    # Export findings
    python scripts/reddit_research.py --export findings/reddit_$(date +%Y-%m-%d).md

Note: This is a MANUAL tool - you run searches and analyze results yourself.
      NO automation, NO PRAW, NO scheduling.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set

# Add project root

# Predefined search templates for common research tasks
SEARCH_TEMPLATES = {
    "profitable_strategies": {
        "queries": [
            'site:reddit.com/r/Daytrading "profitable" "strategy" "backtest"',
            'site:reddit.com/r/algotrading "consistent" "edge" "win rate"',
            'site:reddit.com/r/options "strategy" "successful" "year"',
        ],
        "description": "Find strategies with proven profitability",
    },
    "technical_setups": {
        "queries": [
            'site:reddit.com/r/Daytrading "setup" "win rate" "reliable"',
            'site:reddit.com/r/stocks "pattern" "consistently profitable"',
            'site:reddit.com/r/Forex "price action" "strategy" "works"',
        ],
        "description": "Technical analysis setups and patterns",
    },
    "risk_management": {
        "queries": [
            'site:reddit.com/r/Daytrading "risk management" "position sizing"',
            'site:reddit.com/r/options "risk" "management" "strategy"',
            'site:reddit.com/r/algotrading "money management" "Kelly"',
        ],
        "description": "Risk and money management techniques",
    },
    "indicators": {
        "queries": [
            'site:reddit.com/r/Daytrading "indicator" "reliable" "strategy"',
            'site:reddit.com/r/algotrading "indicator" "edge" "backtest"',
            'site:reddit.com/r/technicalanalysis "best indicators"',
        ],
        "description": "Indicator combinations and usage",
    },
    "market_structure": {
        "queries": [
            'site:reddit.com/r/Daytrading "market structure" "higher high" "lower low"',
            'site:reddit.com/r/Forex "price action" "structure" "trading"',
            'site:reddit.com/r/Daytrading "support resistance" "structure"',
        ],
        "description": "Market structure and price action",
    },
    "entry_exit": {
        "queries": [
            'site:reddit.com/r/Daytrading "entry" "exit" "strategy" "profitable"',
            'site:reddit.com/r/algotrading "entry rules" "exit rules"',
            'site:reddit.com/r/options "when to exit" "take profit"',
        ],
        "description": "Entry and exit timing strategies",
    },
}

# Tracking file for URLs already reviewed
URLS_TRACKED_FILE = Path("data/reddit_urls_reviewed.json")
FINDINGS_DIR = Path("findings")


def load_reviewed_urls() -> Set[str]:
    """Load set of URLs already reviewed."""
    if not URLS_TRACKED_FILE.exists():
        return set()

    try:
        with open(URLS_TRACKED_FILE) as f:
            data = json.load(f)
            return set(data.get("urls", []))
    except Exception as e:
        print(f"[WARN] Could not load reviewed URLs: {e}")
        return set()


def save_reviewed_url(url: str):
    """Add URL to reviewed list."""
    reviewed = load_reviewed_urls()
    reviewed.add(url)

    URLS_TRACKED_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(URLS_TRACKED_FILE, "w") as f:
        json.dump(
            {"urls": list(reviewed), "last_updated": datetime.now().isoformat()},
            f,
            indent=2,
        )


def print_menu():
    """Print interactive menu."""
    print("\n" + "=" * 60)
    print("  REDDIT TRADING RESEARCH TOOL")
    print("=" * 60)
    print("\n Options:")
    print("  1. Search with predefined template")
    print("  2. Custom search")
    print("  3. Review findings")
    print("  4. Export findings to Markdown")
    print("  5. Show search templates")
    print("  6. Exit")
    print()


def show_templates():
    """Show available search templates."""
    print("\n" + "=" * 60)
    print("  AVAILABLE SEARCH TEMPLATES")
    print("=" * 60)

    for i, (name, template) in enumerate(SEARCH_TEMPLATES.items(), 1):
        print(f"\n{i}. {name}")
        print(f"   {template['description']}")
        print(f"   Queries: {len(template['queries'])}")


def get_search_queries(template_name: str) -> List[str]:
    """Get search queries for a template."""
    if template_name in SEARCH_TEMPLATES:
        return SEARCH_TEMPLATES[template_name]["queries"]
    return []


def save_finding(finding: Dict):
    """Save a research finding."""
    FINDINGS_DIR.mkdir(exist_ok=True)

    # Append to findings log
    findings_log = FINDINGS_DIR / "research_log.jsonl"

    with open(findings_log, "a", encoding="utf-8") as f:
        f.write(json.dumps(finding) + "\n")

    print(f"[OK] Finding saved to {findings_log}")


def export_findings_to_markdown(output_path: Optional[Path] = None):
    """Export findings to Markdown report."""
    if output_path is None:
        output_path = (
            FINDINGS_DIR / f"reddit_research_{datetime.now().strftime('%Y-%m-%d')}.md"
        )

    findings_log = FINDINGS_DIR / "research_log.jsonl"

    if not findings_log.exists():
        print("[WARN] No findings log found")
        return

    # Read all findings
    findings = []
    with open(findings_log, encoding="utf-8") as f:
        for line in f:
            findings.append(json.loads(line))

    # Group by category
    by_category = {}
    for finding in findings:
        category = finding.get("category", "Uncategorized")
        if category not in by_category:
            by_category[category] = []
        by_category[category].append(finding)

    # Generate Markdown
    output_path.parent.mkdir(exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# Reddit Trading Research\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**Total Findings:** {len(findings)}\n\n")

        f.write("---\n\n")

        for category, cat_findings in sorted(by_category.items()):
            f.write(f"## {category}\n\n")

            for finding in cat_findings:
                f.write(f"### {finding.get('technique_name', 'Unnamed')}\n\n")

                if "url" in finding:
                    f.write(f"**Source:** {finding['url']}\n\n")

                if "upvotes" in finding:
                    f.write(f"**Upvotes:** {finding['upvotes']}\n\n")

                if "summary" in finding:
                    f.write(f"{finding['summary']}\n\n")

                if "indicators" in finding:
                    f.write(f"**Indicators:** {', '.join(finding['indicators'])}\n\n")

                if "win_rate_claimed" in finding:
                    f.write(f"**Win Rate:** {finding['win_rate_claimed']:.1f}%\n\n")

                if "notes" in finding:
                    f.write(f"**Notes:** {finding['notes']}\n\n")

                f.write("---\n\n")

    print(f"[OK] Exported to: {output_path}")


def interactive_mode():
    """Run in interactive mode."""
    while True:
        print_menu()

        choice = input("Select option (1-6): ").strip()

        if choice == "1":
            # Template search
            show_templates()
            template_choice = input("\nSelect template (1-6): ").strip()

            template_names = list(SEARCH_TEMPLATES.keys())
            try:
                idx = int(template_choice) - 1
                if 0 <= idx < len(template_names):
                    template_name = template_names[idx]
                    queries = get_search_queries(template_name)

                    print(f"\n[INFO] Template: {template_name}")
                    print("[INFO] Queries to run:")
                    for i, query in enumerate(queries, 1):
                        print(f"  {i}. {query}")

                    print(
                        "\n[INFO] Copy these queries and paste into Google/search engine"
                    )
                    print("[INFO] Review results manually")
                    print("[INFO] When you find interesting posts, record them below")

                    # Let user record findings
                    url = input("\nEnter post URL (or press Enter to skip): ").strip()
                    if url:
                        save_reviewed_url(url)

                        # Collect finding details
                        technique = input("Technique name: ").strip()
                        summary = input("Summary: ").strip()
                        upvotes = input("Upvotes (optional): ").strip()

                        finding = {
                            "timestamp": datetime.now().isoformat(),
                            "url": url,
                            "category": template_name,
                            "technique_name": technique,
                            "summary": summary,
                        }

                        if upvotes:
                            finding["upvotes"] = int(upvotes)

                        save_finding(finding)

                else:
                    print("[ERR] Invalid choice")
            except ValueError:
                print("[ERR] Invalid input")

        elif choice == "2":
            # Custom search
            query = input("Enter custom search query: ").strip()
            if query:
                full_query = f"site:reddit.com {query}"
                print(f"\n[INFO] Search query: {full_query}")
                print("[INFO] Copy this and paste into Google")

        elif choice == "3":
            # Review findings
            findings_log = FINDINGS_DIR / "research_log.jsonl"
            if findings_log.exists():
                with open(findings_log, encoding="utf-8") as f:
                    findings = [json.loads(line) for line in f]

                print(f"\n[INFO] Total findings: {len(findings)}")
                for i, f in enumerate(findings[-10:], 1):  # Last 10
                    print(f"\n{i}. {f.get('technique_name', 'Unnamed')}")
                    print(f"   Category: {f.get('category', 'Unknown')}")
                    print(f"   URL: {f.get('url', 'N/A')}")
            else:
                print("[INFO] No findings yet")

        elif choice == "4":
            # Export
            export_findings_to_markdown()

        elif choice == "5":
            # Show templates
            show_templates()

        elif choice == "6":
            print("\nExiting...")
            break

        else:
            print("[ERR] Invalid choice. Please select 1-6.")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Reddit Trading Research Tool")
    parser.add_argument("--search", help="Quick search query")
    parser.add_argument("--min-score", type=int, help="Minimum Reddit score (upvotes)")
    parser.add_argument("--review", action="store_true", help="Review findings")
    parser.add_argument("--export", help="Export findings to Markdown file")
    parser.add_argument(
        "--templates", action="store_true", help="Show search templates"
    )

    args = parser.parse_args()

    # Create directories
    FINDINGS_DIR.mkdir(exist_ok=True)
    URLS_TRACKED_FILE.parent.mkdir(parents=True, exist_ok=True)

    if args.templates:
        show_templates()

    elif args.review:
        findings_log = FINDINGS_DIR / "research_log.jsonl"
        if findings_log.exists():
            with open(findings_log, encoding="utf-8") as f:
                findings = [json.loads(line) for line in f]

            print(f"\nTotal findings: {len(findings)}")
            for i, f in enumerate(findings, 1):
                print(f"\n{i}. {f.get('technique_name', 'Unnamed')}")
                print(f"   Category: {f.get('category', 'Unknown')}")
                print(f"   Date: {f.get('timestamp', 'Unknown')[:10]}")
        else:
            print("No findings yet")

    elif args.export:
        export_findings_to_markdown(Path(args.export))

    elif args.search:
        query = f"site:reddit.com {args.search}"
        if args.min_score:
            query += f" score:>{args.min_score}"

        print(f"\nSearch query: {query}")
        print("Copy this query and paste into Google")
        print("\nManual steps:")
        print("  1. Open Google and paste the query")
        print("  2. Review results")
        print("  3. For interesting posts, run this script again to record findings")

    else:
        # Interactive mode
        interactive_mode()


if __name__ == "__main__":
    main()
