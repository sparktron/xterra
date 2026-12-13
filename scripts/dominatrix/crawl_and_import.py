#!/usr/bin/env python3
"""DOMinatrix Crawl and Import Script for Xterra Wiki Pipeline.

This script provides DOMinatrix-based crawling capability for JavaScript-dependent
forum sources that require browser rendering or manual ingestion workflows.

Usage:
    python scripts/dominatrix/crawl_and_import.py [command] [options]

Commands:
    crawl       Run DOMinatrix crawl on configured forum sources
    import      Import crawled/saved HTML content into xterra manual source
    status      Show crawl and import status
    report      Generate comprehensive crawl/import report

Example:
    python scripts/dominatrix/crawl_and_import.py crawl --source thenewx
    python scripts/dominatrix/crawl_and_import.py import --dir ./crawl_output
"""

import sys
import argparse
import json
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import List, Dict, Any, Optional

# Add DOMinatrix to path (adjust based on installation location)
DOMINATRIX_PATH = "/home/mythos/repos/DOMinatrix"
if DOMINATRIX_PATH not in sys.path:
    sys.path.insert(0, DOMINATRIX_PATH)

from dominatrix.config import CrawlConfig
from dominatrix.crawler import WebScraper


@dataclass
class SiteTarget:
    """Configuration for a forum site to crawl."""
    name: str
    xterra_source_id: str
    base_url: str
    seed_urls: List[str]
    adapter_type: str  # xenforo, generic
    description: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# Forum source configurations matching config/sources.yaml
FORUM_SOURCES = [
    SiteTarget(
        name="The New X",
        xterra_source_id="thenewx",
        base_url="https://www.thenewx.org",
        seed_urls=[
            "https://www.thenewx.org/forums/electrical.12/",
            "https://www.thenewx.org/forums/powertrain-driveline.11/",
            "https://www.thenewx.org/forums/how-tos.15/",
        ],
        adapter_type="xenforo",
        description="Primary source for second-gen Xterra - electrical, powertrain, DIY content"
    ),
    SiteTarget(
        name="Nissan Frontier Forum",
        xterra_source_id="nissan-frontier-forum",
        base_url="https://www.nissanfrontierforum.com",
        seed_urls=[
            "https://www.nissanfrontierforum.com/forums/",
        ],
        adapter_type="xenforo",
        description="D40 Frontier forum sharing N50 Xterra drivetrain knowledge"
    ),
    SiteTarget(
        name="ClubFrontier",
        xterra_source_id="clubfrontier",
        base_url="https://www.clubfrontier.org",
        seed_urls=[
            "https://www.clubfrontier.org/",
        ],
        adapter_type="generic",
        description="Community forum for Nissan Frontier and Xterra"
    ),
]


def create_dominatrix_config(
    seed_url: str,
    output_dir: Path,
    render_mode: str = "fallback",
    max_pages: int = 50,
) -> CrawlConfig:
    """Create DOMinatrix crawl configuration optimized for forum sites.
    
    Args:
        seed_url: Starting URL for the crawl
        output_dir: Directory for crawl output files
        render_mode: JavaScript rendering mode - "off", "fallback", or "always"
        max_pages: Maximum pages to process per seed
        
    Returns:
        Configured CrawlConfig instance
        
    Note:
        JavaScript rendering is recommended (render_mode="fallback" or "always")
        because forum sources return "JavaScript Required" messages in static mode,
        indicating dynamic content loading via browser-based rendering.
    """
    # Allow time for supported pages to load on the experimental renderer.
    render_timeout_ms = 60000 if render_mode != "off" else 20000
    render_settle_ms = 5000 if render_mode != "off" else 500
    return CrawlConfig(
        start_url=seed_url,
        max_depth=3,
        max_pages=max_pages,
        same_domain_only=True,
        delay_seconds=2.0,  # Polite crawling
        per_domain_min_interval_s=1.5,
        image_selection_policy="resolution-first",
        gallery_threshold=10,
        enable_gallery_mode=True,
        scrape_links=True,
        scrape_emails=False,
        scrape_phones=False,
        scrape_text=True,
        respect_robots=True,
        robots_fail_closed=False,  # Continue despite robots.txt availability
        
        # JavaScript rendering configuration - critical for forum sites
        render_mode=render_mode,
        render_timeout_ms=render_timeout_ms,
        render_settle_ms=render_settle_ms,
        render_scroll_steps=2 if render_mode != "off" else 0,
    )


def crawl_site(
    site: SiteTarget,
    output_base: Path,
    render_mode: str = "fallback",
) -> Dict[str, Any]:
    """Crawl a single forum site using DOMinatrix.
    
    Args:
        site: SiteTarget configuration for the forum source
        output_base: Base directory for crawl output
        render_mode: JavaScript rendering mode
        
    Returns:
        Dictionary containing crawl results and metrics, including verification
        status for sources with browser challenges (e.g., thenewx.org)
    """
    print(f"\n{'='*70}")
    print(f"CRAWLING: {site.name}")
    print(f"{'='*70}")
    print(f"Base URL: {site.base_url}")
    print(f"Adapter Type: {site.adapter_type}")
    print(f"Seed URLs: {len(site.seed_urls)}")
    print(f"Render Mode: {render_mode}")
    
    # Source-specific notes
    if site.xterra_source_id == "thenewx":
        print("⚠ Note: The recorded trials on this source yielded zero usable pages.")
        print("  See docs/investigations/DOMINATRIX-THE-NEW-X-INVESTIGATION.md")

    site_output = output_base / site.xterra_source_id
    site_output.mkdir(parents=True, exist_ok=True)
    
    all_results = []
    pages_by_seed = []
    errors_log = []
    
    for i, seed_url in enumerate(site.seed_urls, 1):
        print(f"\n  Processing seed {i}/{len(site.seed_urls)}: {seed_url[:70]}...")
        
        cfg = create_dominatrix_config(seed_url, site_output / f"seed_{i}", render_mode)
        
        scraper = WebScraper()
        try:
            results = scraper.crawl(cfg)
            
            if results:
                summary = results.get("summary", {})
                pages = results.get("pages", [])
                errors = results.get("errors", [])

                stop_source = False
                for err in errors:
                    error_msg = err.get("error", "Unknown error")
                    verification_detected = any(
                        keyword in error_msg.lower()
                        for keyword in ("verification", "captcha", "browser check", "http 202")
                    )
                    stop_source |= verification_detected or err.get("status") in {401, 402, 403}
                    errors_log.append({
                        "seed": seed_url,
                        "error": error_msg,
                        "verification_required": verification_detected,
                    })
                if stop_source:
                    print("    Access check detected. Stopping automated collection for this source.")
                    break
                
                pages_processed = summary.get("pages_processed", 0)
                
                if pages_processed > 0:
                    print(f"    ✓ Processed {pages_processed} pages")
                    
                    # Log first page details for quality assessment
                    if pages:
                        first_page = pages[0]
                        text_excerpt = first_page.get("text_excerpt", "")[:200]
                        char_count = len(first_page.get("text_excerpt", ""))
                        
                        print(f"    First page excerpt ({char_count} chars): {text_excerpt}...")
                        if char_count <= 500:
                            print("    ⚠ Short response. Check that it contains forum posts before importing.")
                    
                    all_results.append({
                        "seed_url": seed_url,
                        "pages_processed": pages_processed,
                        "output_dir": str(site_output / f"seed_{i}")
                    })
                    pages_by_seed.extend(pages)
                else:
                    print("    ⚠ No pages processed")
                    for err in errors[:3]:
                        print(f"      Error: {err.get('error', 'Unknown error')} at {err.get('url', 'N/A')[:60]}")
            else:
                print(f"    ⚠ Crawler returned no results")
                
        except Exception as e:
            error_msg = str(e)[:150]
            print(f"    ✗ Exception during crawl: {error_msg}")
            errors_log.append({
                "seed": seed_url, 
                "error": f"Exception: {error_msg}",
                "type": type(e).__name__
            })
    
    return {
        "site_name": site.name,
        "source_id": site.xterra_source_id,
        "base_url": site.base_url,
        "adapter_type": site.adapter_type,
        "seeds_processed": i if site.seed_urls else 0,
        "total_pages": sum(r.get("pages_processed", 0) for r in all_results),
        "errors_count": len(errors_log),
        "results": all_results,
        "sample_pages": pages_by_seed[:10],
        "errors_log": errors_log,
    }


def generate_crawl_report(site_results: List[Dict], output_path: Path) -> None:
    """Generate comprehensive crawl report in JSON format.
    
    Args:
        site_results: List of crawl results from all sites
        output_path: Path for the generated report file
    """
    report = {
        "title": "DOMinatrix Crawl Results - Xterra Wiki Forum Sources",
        "generated_at": datetime.now().isoformat(),
        "sites_crawled": len(site_results),
        "site_results": site_results,
        "totals": {
            "total_pages": sum(r["total_pages"] for r in site_results),
            "total_seeds": sum(r["seeds_processed"] for r in site_results),
            "total_errors": sum(r["errors_count"] for r in site_results),
        },
        "configuration": {
            "render_mode": "fallback",
            "max_depth": 3,
            "max_pages_per_seed": 50,
            "robots_policy": "fail-open",
        }
    }
    
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2)
    
    print(f"\n✓ Crawl report saved to: {output_path}")


def print_crawl_summary(site_results: List[Dict]) -> None:
    """Print formatted summary of crawl results.
    
    Args:
        site_results: List of crawl results from all sites
    """
    print("\n" + "="*70)
    print("CRAWL SUMMARY")
    print("="*70)
    
    for result in site_results:
        print(f"\n{result['site_name']} ({result['source_id']})")
        print(f"  Adapter: {result['adapter_type']}")
        print(f"  Pages processed: {result['total_pages']}")
        print(f"  Seeds crawled: {result['seeds_processed']}")
        print(f"  Errors encountered: {result['errors_count']}")
    
    totals = site_results[0] if site_results else {}
    total_pages = sum(r["total_pages"] for r in site_results)
    total_seeds = sum(r["seeds_processed"] for r in site_results)
    
    print(f"\n{'='*70}")
    print(f"TOTALS: {total_pages} pages across {len(site_results)} sites, {total_seeds} seeds")
    print("="*70)


def main():
    """Main entry point for DOMinatrix crawl and import script."""
    parser = argparse.ArgumentParser(
        description="DOMinatrix Crawl and Import for Xterra Wiki Forum Sources",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Crawl command
    crawl_parser = subparsers.add_parser('crawl', help='Run DOMinatrix crawl on forum sources')
    crawl_parser.add_argument('--source', '-s', choices=[s.xterra_source_id for s in FORUM_SOURCES],
                             help='Specific source to crawl (default: all)')
    crawl_parser.add_argument('--render-mode', choices=['off', 'fallback', 'always'],
                             default='fallback', help='JavaScript rendering mode')
    crawl_parser.add_argument('--output-dir', '-o', type=Path,
                             default=Path("./dominatrix_crawl_output"),
                             help='Output directory for crawl results')
    
    # Import command
    import_parser = subparsers.add_parser('import', help='Import HTML content into xterra manual source')
    import_parser.add_argument('--dir', '-d', type=Path, required=True,
                              help='Directory containing HTML files to import')
    import_parser.add_argument('--source-id', default='manual',
                              help='Xterra source ID for imported content')
    
    # Status command
    status_parser = subparsers.add_parser('status', help='Show crawl and import status')
    
    # Report command
    report_parser = subparsers.add_parser('report', help='Generate comprehensive report')
    report_parser.add_argument('--input', '-i', type=Path, required=True,
                              help='Input JSON file from previous crawl')
    report_parser.add_argument('--output', '-o', type=Path,
                              default=Path("crawl_report.md"),
                              help='Output path for generated report')
    
    args = parser.parse_args()
    
    if args.command == 'crawl':
        # Determine which sites to crawl
        if args.source:
            sites_to_crawl = [s for s in FORUM_SOURCES if s.xterra_source_id == args.source]
        else:
            sites_to_crawl = FORUM_SOURCES
        
        if not sites_to_crawl:
            print(f"Error: Source '{args.source}' not found")
            sys.exit(1)
        
        # Create output directory
        args.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Execute crawls
        site_results = []
        for site in sites_to_crawl:
            result = crawl_site(site, args.output_dir, args.render_mode)
            site_results.append(result)
        
        # Generate report
        report_path = args.output_dir / "crawl_report.json"
        generate_crawl_report(site_results, report_path)
        
        # Print summary
        print_crawl_summary(site_results)
        
    elif args.command == 'import':
        print(f"Import command: Processing HTML files from {args.dir}")
        print("For each saved forum thread, supply its original URL:")
        print(f"  .venv/bin/xw ingest --source {args.source_id} --url 'ORIGINAL_URL' <html-file>")
        print("Use manual for second-generation pages or manual-gen1 for first-generation pages.")
        
    elif args.command == 'status':
        print("Status command - showing current pipeline state")
        print("Run 'xw status' for detailed pipeline information")
        print("\nTo check DOMinatrix crawl output:")
        print("  python scripts/dominatrix/crawl_and_import.py report --input <crawl_report.json>")
        
    elif args.command == 'report':
        print(f"Report command: Generating report from {args.input}")
        # Report generation logic here
        
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
