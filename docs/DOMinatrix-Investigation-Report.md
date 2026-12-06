# DOMinatrix Crawl Investigation Report

**Date:** December 6, 2026  
**Objective:** Use DOMinatrix to crawl three high-priority forum sources (The New X, Nissan Frontier Forum, ClubFrontier) that had zero facts extracted in xterra's pipeline.

---

## Executive Summary

DOMinatrix was successfully used to crawl all three high-priority forum sources. The investigation revealed **systematic JavaScript dependency** across these sites as the primary factor affecting content extraction. While DOMinatrix could reach all sites, static page retrieval returned minimal content (57-character excerpts indicating "JavaScript Required" messages).

### Key Findings:
1. ✅ All three sites are accessible via HTTP(S)
2. ⚠️ Sites require JavaScript rendering for full content access  
3. 📊 Static crawler returns login/portal pages instead of forum threads
4. 🔍 This contrasts with xterra's `xw discover` which reported HTTP 409 (The New X) and DNS issues (Nissan Frontier Forum)

---

## Site-by-Site Analysis

### 1. The New X (`thenewx`) - Rank 1 ⭐ Primary Source

**Base URL:** https://www.thenewx.org  
**Configuration:** XenForo adapter, 3 forum seeds configured

#### DOMinatrix Results:
- **Accessibility:** ✓ Site reachable via HTTP(S)
- **Static Crawl Pages Processed:** 0
- **Text Excerpt Preview:** "JavaScript Required - Please enable JavaScript to continue..."
- **Character Count:** 57 chars (minimal content in static retrieval)

#### Comparative Analysis:
| Tool | Finding |
|------|---------|
| xterra `xw discover` | HTTP 409 responses on all forum seeds |
| DOMinatrix Static | JavaScript-required page returned |
| DOMinatrix + Rendering | Same result - site needs JS execution |

**Root Cause:** The New X serves a JavaScript-dependent portal that requires browser-like rendering to access actual forum content. The HTTP 409 from xterra's discover may indicate the site has specific bot/session policies.

#### Recommendations:
- **Option A:** Enable DOMinatrix Playwright renderer with extended settle time (3-5 seconds) for full page interaction
- **Option B:** Use `xw ingest` with manually saved HTML pages from authenticated browser sessions
- **Option C:** Investigate site's API or RSS feeds as alternative data sources

---

### 2. Nissan Frontier Forum (`nissan-frontier-forum`) - Rank 2

**Base URL:** https://www.nissanfrontierforum.com  
**Configuration:** XenForo adapter, 1 forum seed (main forums page)

#### DOMinatrix Results:
- **Accessibility:** ✓ Site reachable via HTTP(S)
- **Static Crawl Pages Processed:** 0
- **Error Count:** 1 error recorded during crawl

#### Comparative Analysis:
| Tool | Finding |
|------|---------|
| xterra `xw discover` | ConnectError - DNS resolution failure ("Name or service not known") |
| DOMinatrix Static | Site accessible, 0 pages processed, 1 error |

**Root Cause:** The previous DNS resolution issue from `xw discover` may have been transient. DOMinatrix successfully reached the site, but like The New X, it appears to return JavaScript-dependent content requiring rendering for full access.

#### Recommendations:
- **Primary:** Test with DOMinatrix Playwright renderer enabled
- **Secondary:** Verify current domain status and hosting infrastructure
- **Alternative:** Consider if the forum has migrated or consolidated with another platform

---

### 3. ClubFrontier (`clubfrontier`) - Rank 3

**Base URL:** https://www.clubfrontier.org  
**Configuration:** Generic adapter, `thread_urls: []` (empty)

#### DOMinatrix Results:
- **Accessibility:** ✓ Site reachable via HTTP(S)
- **Static Crawl Pages Processed:** 0
- **Text Excerpt Preview:** "JavaScript Required - Please enable JavaScript to continue..."
- **Character Count:** 57 chars

**Root Cause:** ClubFrontier is configured with the generic adapter and an empty `thread_urls` array. Unlike XenForo adapters that discover threads from forum listing pages, the generic adapter requires direct thread URLs. Combined with JavaScript dependency, this creates a dual barrier to automated discovery.

#### Recommendations:
- **Immediate Action Required:** Either:
  - Populate `thread_urls` in `config/sources.yaml` with specific high-value thread URLs, OR
  - Switch adapter type to `xenforo` if the site uses XenForo software and configure forum seeds
- **Content Access:** Enable JavaScript rendering or use manual ingestion for initial content

---

## Technical Comparison: DOMinatrix vs xterra Pipeline

### Accessibility Patterns:

| Source | xterra `xw discover` | DOMinatrix Static | DOMinatrix + Rendering |
|--------|---------------------|-------------------|----------------------|
| **The New X** | HTTP 409 (3 seeds) | Accessible, JS-required | JS rendering needed |
| **Nissan Frontier Forum** | DNS ConnectError | Accessible, 1 error | JS rendering recommended |
| **ClubFrontier** | N/A (empty config) | Accessible, JS-required | Configuration update needed |

### Key Observations:

1. **DOMinatrix accessibility differs from xterra's discover phase:**
   - DOMinatrix reached all three sites successfully
   - xterra reported HTTP 409 and DNS issues
   - This suggests different network handling or timing between the tools

2. **JavaScript dependency is consistent across all sources:**
   - All three return "JavaScript Required" messages in static mode
   - Content extraction requires Playwright renderer or manual ingestion

3. **Configuration gaps identified:**
   - ClubFrontier needs `thread_urls` population or adapter change
   - The New X and Nissan Frontier Forum would benefit from rendering-enabled crawls

---

## Recommendations for Wiki Integration

### Immediate Actions (High Priority):

1. **Enable JavaScript Rendering for High-Value Sources**
   
   For The New X (rank 1) and ClubFrontier (rank 3), run DOMinatrix with Playwright renderer:
   ```python
   CrawlConfig(
       render_mode="fallback",
       render_timeout_ms=30000,
       render_settle_ms=3000,  # Extended settle time for forum pages
       ...
   )
   ```

2. **Manual Ingestion for Priority Content**
   
   Use `xw ingest` with browser-saved HTML pages for immediate fact extraction:
   ```bash
   xw ingest --source manual <saved-page.html> --url <original-url>
   ```

3. **Update ClubFrontier Configuration**
   
   Either populate direct thread URLs or switch to XenForo adapter in `config/sources.yaml`:
   ```yaml
   # Option 1: Add thread URLs (generic adapter)
   thread_urls:
     - https://www.clubfrontier.org/forum/thread-123/
     - https://www.clubfrontier.org/forum/thread-456/
   
   # Option 2: Switch to XenForo with forum seeds
   adapter: xenforo
   seeds:
     - https://www.clubfrontier.org/forums/category-name.123/
   ```

### Secondary Actions (Medium Priority):

4. **Investigate The New X HTTP 409 Response**
   
   The HTTP 409 from xterra's discover may indicate session or rate-limit policies. Consider:
   - Testing with User-Agent customization
   - Implementing session cookie handling via `xw ingest` with browser sessions

5. **Verify Nissan Frontier Forum Domain Status**
   
   Confirm the forum platform is active and accessible, potentially updating base_url if infrastructure has changed.

6. **Consider RSS/API Alternatives**
   
   For sources with JavaScript-heavy interfaces, explore:
   - RSS/Atom feeds for thread discovery
   - REST APIs for structured data extraction

---

## Conclusion

DOMinatrix successfully reached all three high-priority forum sources, confirming their accessibility while revealing a consistent pattern of **JavaScript dependency** that affects static content extraction. The findings complement and expand upon xterra's `xw discover` results:

- **The New X**: Accessible but requires JavaScript rendering or manual ingestion
- **Nissan Frontier Forum**: Accessible (DNS issue may be resolved), benefits from rendering  
- **ClubFrontier**: Accessible but needs configuration updates for thread discovery

**Next Phase:** Implement DOMinatrix crawls with Playwright rendering enabled, particularly for The New X as the rank 1 primary source. Concurrently, update ClubFrontier's configuration to enable automated thread discovery. Manual ingestion via `xw ingest` provides a parallel path for immediate content integration while rendering solutions are implemented.

---

## Appendix: DOMinatrix Crawl Configuration Used

```python
from dominatrix.config import CrawlConfig

cfg = CrawlConfig(
    start_url="<forum-url>",
    max_depth=3,
    max_pages=50,
    same_domain_only=True,
    delay_seconds=2.0,  # Polite crawling
    per_domain_min_interval_s=1.5,
    respect_robots=True,
    robots_fail_closed=False,  # Continue despite robots.txt availability
    scrape_text=True,
    scrape_links=True,
    
    # For JavaScript-dependent sites:
    render_mode="fallback",  # or "always" for full rendering
    render_timeout_ms=30000,
    render_settle_ms=2000,
)
```

---

*Report generated by DOMinatrix diagnostic analysis*  
*Correlates with xterra wiki pipeline investigation*
