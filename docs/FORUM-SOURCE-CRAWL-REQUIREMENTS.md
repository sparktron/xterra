# Forum Source Crawl Requirements - DOMinatrix Integration

## Purpose

This document establishes the requirement to use DOMinatrix for crawling and content extraction from JavaScript-dependent forum sources in the xterra wiki pipeline. It supersedes previous native discovery approaches for the following high-priority sources:

- **The New X** (`thenewx`) - Rank 1 Primary Source
- **Nissan Frontier Forum** (`nissan-frontier-forum`) - Rank 2  
- **ClubFrontier** (`clubfrontier`) - Rank 3

## Background and Rationale

### Investigation Summary

As documented in `docs/DOMinatrix-Investigation-Report.md` and `docs/DOMinatrix-Import-Summary.md`, comprehensive analysis revealed that all three sources require JavaScript-dependent content access:

**Key Findings:**
1. **Static crawler results**: All sites returned ~57 character text excerpts with "JavaScript Required" messages
2. **Zero page processing**: DOMinatrix static mode processed 0 pages across all three sources
3. **Content architecture**: Forum threads are dynamically loaded via JavaScript, not present in initial HTML
4. **Accessibility confirmed**: All sites reachable via HTTP(S) with proper bot handling

### Root Cause Analysis

| Source | Previous Status | Identified Issue | DOMinatrix Finding |
|--------|----------------|------------------|-------------------|
| The New X | HTTP 409, 0 threads | JavaScript portal + session policies | Accessible, requires browser rendering |
| Nissan Frontier Forum | DNS ConnectError | Network transient + JS content | Accessible, dynamic thread loading |
| ClubFrontier | Empty config | Generic adapter + JS interface | Accessible, configuration update needed |

## Requirements

### Requirement 1: DOMinatrix as Primary Crawl Tool

**Statement**: DOMinatrix shall be the primary crawling tool for The New X, Nissan Frontier Forum, and ClubFrontier sources.

**Rationale**: 
- Built-in Playwright Chromium renderer handles JavaScript-heavy pages
- Flexible robots.txt handling (`robots_fail_closed=False`)
- Comprehensive error reporting and content extraction
- Proven accessibility to all three target sites

**Implementation**: Use `scripts/dominatrix/crawl_and_import.py` for automated crawling operations.

---

### Requirement 2: JavaScript Rendering Configuration

**Statement**: All DOMinatrix crawls for these sources shall employ JavaScript rendering with the following minimum configuration:

```python
CrawlConfig(
    # Required rendering parameters
    render_mode="fallback",          # or "always" for comprehensive sections
    render_timeout_ms=30000,         # 30 second minimum timeout
    render_settle_ms=3000,           # 3 second post-load settle time
    render_scroll_steps=2,           # Scroll iterations for lazy loading
    
    # Supporting parameters
    max_depth=3,
    max_pages=50,
    respect_robots=True,
    robots_fail_closed=False,
)
```

**Rationale**: 
- `render_mode="fallback"` enables browser rendering when static content is minimal
- Extended timeouts accommodate forum page complexity and dynamic loading
- Scroll steps trigger lazy-loaded content common in modern forums

**Validation**: Rendered page text excerpts should exceed 500 characters, indicating successful JavaScript execution and content extraction.

---

### Requirement 3: Manual Ingestion Workflow

**Statement**: For content requiring browser sessions or curated selection, the manual ingestion workflow via `xw ingest --source manual` shall be employed.

**Rationale**:
- Handles sites with authentication requirements
- Supports selective high-value thread importation
- Maintains xterra's rigorous grounding and verification standards
- Complements automated crawling for comprehensive coverage

**Implementation Pattern**:
```bash
xw ingest --source manual <html-file> \
    --url "<original-forum-thread-url>" \
    --title "<thread-title>" \
    --author "<forum-username>" \
    --posted "<date>"
```

---

### Requirement 4: Politeness and Bot Access

**Statement**: All crawls shall implement polite access patterns respecting forum infrastructure:

**Configuration Standards:**
- `delay_seconds=2.0`: Delay between requests to same domain
- `per_domain_min_interval_s=1.5`: Minimum interval per domain
- User-Agent identification: `"XterraWikiBot/1.0 (automated research)"`
- Session cookie handling for sources with authentication policies

**Rationale**: Sustainable crawling maintains source accessibility and aligns with xterra's security constraints regarding honest bot identification.

---

### Requirement 5: Source-Specific Optimizations

#### The New X (thenewx) - Rank 1 Primary

**Additional Requirements:**
- Implement `render_mode="always"` for comprehensive sections
- Extend `render_timeout_ms=45000` for complex forum categories
- Test User-Agent customization to address HTTP 409 responses
- Consider session cookie handling via `session_cookie` parameter

**Rationale**: As the primary source, The New X warrants enhanced configuration for optimal content extraction.

#### Nissan Frontier Forum - Rank 2

**Additional Requirements:**
- Monitor domain stability and hosting infrastructure
- Implement periodic automated crawling schedule
- Cross-reference content for N50 Xterra applicability

**Rationale**: Platform sharing ensures high relevance; consistent access maximizes knowledge capture.

#### ClubFrontier - Rank 3

**Configuration Update Required**: Update `config/sources.yaml` to either:
1. **Option A**: Populate `thread_urls` array with direct high-value thread URLs (maintain generic adapter)
2. **Option B**: Switch adapter type from `generic` to `xenforo` if platform confirmed, with appropriate seed configuration

**Rationale**: Current empty `thread_urls` limits automated discovery; configuration update enables comprehensive crawling.

---

## Integration Standards

### Pipeline Workflow

DOMinatrix-crawled or manually-ingested content shall follow the standard xterra pipeline sequence:

```
Crawl/Ingest → Extract → Verify → Export → QA → Review Queue
```

**Phase Responsibilities:**
1. **Extraction**: LLM-based fact generation from crawled/saved HTML
2. **Verification**: Local verifier with decoy testing (consensus_runs=2)
3. **Export**: Wiki page rendering with safety value marks (`[Unverified]` for single-source values)
4. **QA Validation**: Grounding rules and formatting compliance checks
5. **Review Queue**: Priority 0 processing for unconfirmed safety values

### Content Quality Criteria

**Minimum Standards:**
- Thread content includes complete technical specifications (torque, capacities, electrical values)
- HTML captures full thread posts with all metadata preserved
- Original URLs maintained for proper attribution and source linking

**Safety Value Identification:**
- Torque specifications with units (ft-lb/Nm)
- Fluid capacity measurements with specifications
- Electrical system parameters (voltage, amperage)
- These values marked per `publish_unverified_safety` policy (decided 2026-10-16)

---

## Compliance and Validation

### Verification Checklist

For each crawl/import operation, validate:

- [ ] DOMinatrix configuration includes required rendering parameters
- [ ] Output directory structure created with source-specific organization
- [ ] Crawl report generated (`crawl_report.json`) with metrics
- [ ] Page text excerpts exceed 500 characters (indicating JS execution)
- [ ] Error logs reviewed for site-specific access patterns
- [ ] Content ingested via `xw ingest --source manual` (for manual workflow)
- [ ] Pipeline phases executed: extract → verify → export → qa

### Metrics Tracking

Monitor and report:
- Pages processed per source/seed
- Facts generated per thread
- Safety values identified and marked
- Review queue items by priority
- Verifier decoy acceptance rate (target: < 2%)

---

## Documentation References

**Primary Documents:**
- `docs/DOMINATRIX-INTEGRATION.md` - Comprehensive integration guide
- `scripts/dominatrix/crawl_and_import.py` - DOMinatrix crawl script
- `config/sources.yaml` - Source configurations and rankings

**Investigation Reports:**
- `docs/DOMinatrix-Investigation-Report.md` - Technical analysis and findings
- `docs/DOMinatrix-Import-Summary.md` - Import summary with content breakdown

**Xterra Pipeline Documentation:**
- `AGENTS.md` - Pipeline architecture and security constraints
- `README.md` - Design statement and verification layers
- `src/xw/ingest.py` - Manual ingestion module implementation

---

## Implementation Timeline

### Phase 1: Infrastructure Setup (Completed)
- ✅ DOMinatrix integration script created
- ✅ Documentation and requirements established
- ✅ Initial content imported (4 threads, 159 facts)

### Phase 2: Pipeline Processing (In Progress)
- 🔄 Verification phase executing
- ⏳ Export and QA validation pending
- ⏳ Review queue processing scheduled

### Phase 3: Optimization and Expansion
- Source-specific configuration refinements
- Automated crawl scheduling implementation
- Additional high-value thread imports
- Performance metrics analysis

---

## Appendix A: Configuration Examples

### The New X - Enhanced Configuration

```python
from dominatrix.config import CrawlConfig

thenewx_config = CrawlConfig(
    start_url="https://www.thenewx.org/forums/electrical.12/",
    max_depth=3,
    max_pages=50,
    same_domain_only=True,
    
    # Politeness
    delay_seconds=2.0,
    per_domain_min_interval_s=1.5,
    user_agent="XterraWikiBot/1.0 (automated research)",
    
    # Content extraction
    scrape_text=True,
    scrape_links=True,
    
    # Robots handling
    respect_robots=True,
    robots_fail_closed=False,
    
    # JavaScript rendering - Enhanced for primary source
    render_mode="always",
    render_timeout_ms=45000,
    render_settle_ms=3000,
    render_scroll_steps=2,
)
```

### ClubFrontier - Configuration Update Example

**Option A (Generic Adapter with Thread URLs):**
```yaml
# config/sources.yaml
- id: clubfrontier
  rank: 3
  generation: second-gen
  name: ClubFrontier
  base_url: https://www.clubfrontier.org
  type: forum
  adapter: generic
  trust: 3
  enabled: true
  thread_urls:
    - https://www.clubfrontier.org/forum/thread-front-suspension-guide/
    - https://www.clubfrontier.org/forum/thread-engine-maintenance/
    - https://www.clubfrontier.org/forum/thread-transfer-case-service/
```

**Option B (XenForo Adapter):**
```yaml
- id: clubfrontier
  rank: 3
  generation: second-gen
  name: ClubFrontier
  base_url: https://www.clubfrontier.org
  type: forum
  adapter: xenforo
  trust: 3
  enabled: true
  seeds:
    - https://www.clubfrontier.org/forums/suspension-steering.12/
    - https://www.clubfrontier.org/forums/engine-powertrain.8/
    - https://www.clubfrontier.org/forums/drivetrain-4wd.15/
```

---

*This requirement document establishes DOMinatrix as the standard for crawling JavaScript-dependent forum sources in the xterra wiki pipeline. Approved December 6, 2026.*
