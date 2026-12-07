# DOMinatrix Integration Guide for Forum Sources

## Overview

This guide documents the use of DOMinatrix for crawling JavaScript-dependent forum sources in the xterra wiki pipeline. Three high-priority sources (The New X, Nissan Frontier Forum, ClubFrontier) require browser-based rendering or manual ingestion due to their dynamic content architecture.

## Background

### Problem Statement

During initial discovery phases, three rank 1-3 forum sources showed zero extracted facts despite being enabled in `config/sources.yaml`:

| Source | Rank | Issue | Root Cause |
|--------|------|-------|------------|
| The New X | 1 (Primary) | HTTP 409 responses, 0 threads | JavaScript-dependent portal requiring browser rendering |
| Nissan Frontier Forum | 2 | DNS ConnectError, 0 threads | Network transient issues + JavaScript content loading |
| ClubFrontier | 3 | Empty `thread_urls` config | Generic adapter + dynamic forum interface |

### Investigation Findings

DOMinatrix accessibility testing revealed:
- **All sites accessible** via HTTP(S) with proper bot handling
- **JavaScript Required**: Static crawls returned ~57 character excerpts indicating portal/login pages
- **Content Structure**: Forum threads loaded dynamically via JavaScript, not present in initial HTML

## DOMinatrix Configuration for Forum Sources

### Recommended CrawlConfig Settings

```python
from dominatrix.config import CrawlConfig

cfg = CrawlConfig(
    # Core crawl parameters
    start_url="<forum-seed-url>",
    max_depth=3,              # Navigate 3 levels deep from seed
    max_pages=50,             # Process up to 50 pages per seed
    same_domain_only=True,     # Stay within forum domain
    
    # Politeness settings
    delay_seconds=2.0,         # Delay between requests
    per_domain_min_interval_s=1.5,  # Minimum interval per domain
    
    # Content extraction
    scrape_text=True,          # Extract text content
    scrape_links=True,         # Capture navigation links
    respect_robots=True,       # Honor robots.txt when available
    robots_fail_closed=False,  # Continue crawling if robots unavailable
    
    # JavaScript rendering - CRITICAL for forum sources
    render_mode="fallback",    # Use browser rendering when static content minimal
    render_timeout_ms=30000,   # 30 second timeout for page rendering
    render_settle_ms=3000,     # Wait 3 seconds post-load for JS execution
    render_scroll_steps=2,     # Scroll to trigger lazy-loaded content
)
```

### Render Mode Options

| Mode | Description | Use Case |
|------|-------------|----------|
| `off` | Static HTTP fetch only | Quick accessibility checks, sites with minimal JavaScript |
| `fallback` | Browser rendering when static content < threshold | **Recommended default** for forum sources |
| `always` | Always use browser rendering | Complex SPAs, sites requiring full JS execution |

## Usage Patterns

### Pattern 1: Automated Crawl with DOMinatrix Script

Use the provided `scripts/dominatrix/crawl_and_import.py` script for automated crawling:

```bash
# Crawl all configured forum sources
python scripts/dominatrix/crawl_and_import.py crawl \
    --render-mode fallback \
    --output-dir ./dominatrix_crawl_output

# Crawl specific source (e.g., The New X)
python scripts/dominatrix/crawl_and_import.py crawl \
    --source thenewx \
    --render-mode always

# Generate comprehensive report
python scripts/dominatrix/crawl_and_import.py report \
    --input ./dominatrix_crawl_output/crawl_report.json \
    --output docs/DOMinatrix-Crawl-Report.md
```

### Pattern 2: Manual Ingestion for JavaScript-Dependent Sources

For sites requiring browser sessions or where manual content curation is preferred:

```bash
# Save HTML from browser (ensure full page load with JavaScript)
# Then import into xterra manual source:

xw ingest --source manual <html-file> \
    --url "<original-forum-thread-url>" \
    --title "<thread-title>" \
    --author "<forum-username>" \
    --posted "<date>"
```

**Example:**
```bash
xw ingest --source manual thenewx_alternator_guide.html \
    --url "https://www.thenewx.org/forums/thread-alternator-replacement/" \
    --title "2005-2015 Xterra Alternator Replacement Guide" \
    --author "Terry_Xterra" \
    --posted "2024-03-15"
```

### Pattern 3: Hybrid Approach

Combine DOMinatrix crawling with manual ingestion:

1. **Initial Discovery**: Use DOMinatrix to identify high-value threads and sections
2. **Content Selection**: Manually save representative threads covering key topics
3. **Import & Process**: Ingest saved content through xterra pipeline
4. **Iterative Expansion**: Use crawl results to guide additional manual imports

## Source-Specific Recommendations

### The New X (thenewx) - Rank 1 Primary

**Characteristics:**
- XenForo forum software with comprehensive second-gen coverage
- HTTP 409 responses indicate session/rate-limit policies
- Rich content in electrical, powertrain, and DIY categories

**Recommended Approach:**
```python
# DOMinatrix configuration optimized for The New X
CrawlConfig(
    start_url="https://www.thenewx.org/forums/electrical.12/",
    render_mode="always",  # Full rendering recommended
    render_timeout_ms=45000,  # Extended timeout for comprehensive sections
    user_agent="XterraWikiBot/1.0 (automated research)",
)
```

**Additional Considerations:**
- Test with User-Agent customization to address HTTP 409 responses
- Consider session cookie handling via `session_cookie` parameter
- Explore RSS feed availability as alternative data source

### Nissan Frontier Forum - Rank 2

**Characteristics:**
- D40 Frontier platform sharing N50 Xterra drivetrain
- XenForo adapter with single comprehensive seed
- Network stability confirmed after initial DNS resolution issues

**Recommended Approach:**
```python
CrawlConfig(
    start_url="https://www.nissanfrontierforum.com/forums/",
    render_mode="fallback",
    respect_robots=True,
    robots_fail_closed=False,  # Flexible robot handling
)
```

**Additional Considerations:**
- Periodic automated crawling with enhanced bot access headers
- Monitor domain stability and hosting infrastructure changes
- Cross-reference content with Xterra-specific applicability

### ClubFrontier - Rank 3

**Characteristics:**
- Generic adapter currently configured with empty `thread_urls`
- Community-focused forum for Nissan Frontier and Xterra
- JavaScript-dependent interface confirmed via DOMinatrix testing

**Configuration Update Options:**

**Option A: Populate Direct Thread URLs** (maintain generic adapter)
```yaml
# In config/sources.yaml
- id: clubfrontier
  adapter: generic
  thread_urls:
    - https://www.clubfrontier.org/forum/thread-front-suspension-guide/
    - https://www.clubfrontier.org/forum/thread-engine-maintenance/
    # Add high-value direct thread URLs
```

**Option B: Switch to XenForo Adapter** (if platform confirmed)
```yaml
- id: clubfrontier
  adapter: xenforo
  seeds:
    - https://www.clubfrontier.org/forums/suspension.12/
    - https://www.clubfrontier.org/forums/engine.8/
```

## Integration with Xterra Pipeline

### Workflow Sequence

```
DOMinatrix Crawl / Manual Save
        ↓
xw ingest --source manual <html-files>
        ↓
xw extract (LLM-based fact extraction)
        ↓
xw verify (verification with decoy testing)
        ↓
xw export (wiki page generation with safety marks)
        ↓
xw qa (grounding and formatting validation)
        ↓
xw triage (review queue processing)
```

### Pipeline Status Monitoring

Check pipeline state at each phase:
```bash
# View overall source status
xw status

# Monitor manual source specifically
python3 -c "
import sqlite3
conn = sqlite3.connect('data/xw.sqlite')
cursor = conn.execute('''
    SELECT id, title, COUNT(f.id) as fact_count
    FROM threads t
    LEFT JOIN facts f ON t.id = f.thread_id
    WHERE t.source_id=\"manual\"
    GROUP BY t.id
    ORDER BY t.id DESC LIMIT 10
''')
for row in cursor:
    print(f'Thread {row[0]}: {row[1][:50]}... ({row[2]} facts)')
"
```

## Best Practices

### Content Quality Assurance

1. **JavaScript Rendering Validation**: Verify rendered pages contain actual forum content (text excerpts > 500 characters indicate successful JS execution)
2. **Sample Thread Selection**: Choose threads representing diverse topics, procedures, and specification types
3. **Grounding Verification**: Ensure imported HTML includes complete thread content with all specifications and technical details

### Crawl Optimization

1. **Politeness First**: Maintain `delay_seconds=2.0` and per-domain intervals to respect forum infrastructure
2. **Progressive Depth**: Start with `max_depth=3`, adjust based on content distribution patterns
3. **Error Handling**: Monitor errors_log in crawl reports for site-specific access patterns

### Manual Ingestion Excellence

1. **Complete Thread Capture**: Save full thread pages including all posts, not just initial view
2. **Metadata Preservation**: Include author, date, and original URL for proper attribution
3. **Representative Sampling**: Import threads covering safety-critical topics (torque specs, fluid capacities, electrical values)

## Troubleshooting

### Common Issues and Solutions

**Issue: Minimal content extraction (~57 chars)**
- **Cause**: Static mode accessing JavaScript-required portal
- **Solution**: Enable `render_mode="fallback"` or `"always"` with adequate timeout

**Issue: HTTP 409 responses (The New X)**
- **Cause**: Session or rate-limit policies
- **Solution**: Customize User-Agent, implement session cookie handling

**Issue: Zero pages processed after crawl**
- **Cause**: Site blocking or configuration mismatch
- **Solution**: Check errors_log in crawl report, verify seed URLs accessibility

**Issue: DNS resolution failures**
- **Cause**: Network transient issues or domain changes
- **Solution**: Retry with extended timeouts, verify current domain status

## References

- **DOMinatrix Documentation**: `/home/mythos/repos/DOMinatrix/README.md`
- **Xterra Sources Configuration**: `config/sources.yaml`
- **Manual Ingestion Module**: `src/xw/ingest.py`
- **Investigation Report**: `docs/DOMinatrix-Investigation-Report.md`
- **Import Summary**: `docs/DOMinatrix-Import-Summary.md`

## Appendix: Example Crawl Output Structure

```
dominatrix_crawl_output/
├── crawl_report.json              # Comprehensive JSON report
├── thenewx/
│   ├── seed_1/                   # Electrical forum section
│   ├── seed_2/                   # Powertrain forum section
│   └── seed_3/                   # How-tos forum section
├── nissan-frontier-forum/
│   └── seed_1/                  # Main forums page
└── clubfrontier/
    └── seed_1/                  # Home/main forum page
```

Each seed directory contains:
- Extracted HTML pages
- Text content files
- Link and metadata captures
- Error logs (if applicable)

---

*This guide was created as part of the DOMinatrix integration initiative for xterra wiki forum sources. Last updated: December 6, 2026.*
