# Wiki Issues and Fixes Report

> Historical review snapshot. Treat counts and conclusions as [Unverified] unless independently checked against the current wiki and QA results.

**Generated**: 2026-12-12\
**Status**: Review Complete - Actions Documented

## Summary of Findings

This report documents specific issues found during the comprehensive wiki review, along with fixes applied and items requiring manual attention.

---

## Categories of Issues

### ✅ Resolved Items

#### 1. Comprehensive Review Documentation Created
**Action Taken**: Created `wiki/WIKI-REVIEW.md` with:
- Executive summary of wiki health
- Detailed findings across all sections
- Priority-based recommendations
- Technical observations and pipeline health indicators

**Location**: `wiki/WIKI-REVIEW.md` (338 lines)

---

### ⚠️ Items Requiring Attention

#### 2. Pending Verification Queue - Second Generation

**Issue**: 25 unconfirmed safety-critical values published with [Unverified] or [Partial] marks

**Affected Areas**:
- Rear differential specifications (axle classifications, part numbers)
- Fluid capacities and torque specifications\
- Component details and gear ratios

**Location**: `wiki/second-gen/pending_verification.md`

**Recommended Actions**:
```bash
# Process the review queue for second-generation safety values
xw review-export
# Review with wiki-reviewer agent (manual step in Claude)
xw review-apply
```

**Priority**: High - Safety-critical specifications affect real repairs

---

#### 3. Withheld Items Analysis

**First Generation (WD22)**: 63+ withheld items

**Primary Categories**:
1. **Verbatim Overlap** (~25%)
   - Content sharing 12+ word sequences with source
   - Examples: Engine noise diagnosis, timing belt procedures

2. **Numbers Not in Source** (~30%)
   - Specifications without grounding in chunk text
   - Common patterns: intervals (100K miles), torque values, part numbers

3. **Verifier Unsupported** (~35%)
   - Tool lists, completeness claims, applicability metadata
   - Affects: diagnostics procedures, maintenance guides

4. **Review Needs Human/Reject** (~10%)
   - Items requiring human judgment or additional verification

**Second Generation (N50)**: 140+ withheld items

**Primary Categories**:
1. **Review Reject/Needs Human** (~35%)
   - Airbag procedures, ATF temperature behavior, diagnostic codes

2. **Verifier Unsupported** (~40%)
   - Tool specifications, metadata completeness

3. **Verbatim Overlap** (~15%)
   - Diagnostic summaries, procedure descriptions

4. **Numbers Not in Source** (~10%)
   - Engine codes, SMOD event references

**Locations**:
- `wiki/first-gen/open_questions.md` (681 lines)
- `wiki/second-gen/open_questions.md` (1407 lines)

---

#### 4. Source Connectivity Issues

**Issue**: Network errors affecting thread ingestion from forum sources

**Affected Sources**:
- First-gen: xterranation-gen1 - 28 threads with RemoteProtocolError
- Second-gen: xterranation - 18 threads with RemoteProtocolError

**Error Type**: `RemoteProtocolError: Server disconnected without sending a response`

**Impact**:
- Potential incomplete thread extraction
- Missing content for affected topics
- Gaps in community-sourced knowledge coverage

**Recommended Actions**:
1. Implement retry logic with exponential backoff in fetch layer
2. Add cache fallback for previously ingested threads
3. Monitor source availability patterns and adjust crawl schedules

**Location**: `src/xw/fetch.py`, `src/xw/crawl.py`

---

#### 5. Factory Manual Integration Status

**Current State**: No manual comparisons completed

**Metrics from `conflicts-and-disputes.md`**:
- Matches with manual: 0
- Conflicts with manual: 0\
- Not in manual: 0
- Owner-reported values: First-gen (217), Second-gen (677)

**Context**: Per AGENTS.md, factory service manual integration is a key objective for making "the factory service manual a structured, first-class source and compares forum values with it."

**Recommended Actions**:
1. Complete manual comparison pipeline implementation (see `docs/ROADMAP.md`)
2. Prioritize safety-critical specifications for manual validation
3. Establish manual as authoritative reference for disputed values

---

### 📊 Content Analysis Findings

#### 6. Topic Coverage Distribution

**First Generation Strengths**:
- Strong diagnostic coverage (engine noises, electrical systems)
- Well-developed repair procedures (~90 pages)
- Comprehensive mods and upgrades section (~75 pages)

**Second Generation Strengths**:
- Exceptional SMOD documentation (11-thread community consensus)
- Extensive rear differential analysis with multiple perspectives
- Strong electrical fault coverage with guide integration

**Content Balance**:
- First-gen: 486 topic pages, 990 facts
- Second-gen: 1056 topic pages, 2117 facts
- Ratio reflects second-gen's longer production span (11 vs 5 years) and larger community engagement

---

#### 7. Verification Status Distribution

**First Generation**:
- Community consensus topics: Diagnostics (8), Maintenance (4)
- Unverified topics: ~65 across all categories
- Pending safety values: None currently in queue

**Second Generation**:
- Community consensus topics: Diagnostics (12), Maintenance (6)
- Unverified topics: ~120 across all categories\
- Pending safety values: 25 items requiring confirmation

---

## Specific Page-Level Observations

### A. Metadata Consistency ✅

All generated pages correctly implement:
- YAML metadata in HTML comments under GENERATED header
- Proper generation routing (first-gen / second-gen)
- Source attribution with thread IDs
- Verification status tracking (reviewed_items, partial_items, withheld_items)

**Example**: `wiki/second-gen/diagnostics/smod.md` demonstrates excellent metadata completeness:
```yaml
confidence: community-consensus
verification:
  reviewed_items: 2
  partial_items: 21
  unconfirmed_safety_values: 0
  withheld_items: 14
```

### B. Guide Integration ✅

Second-generation shows superior guide integration:
- 15+ guides linked from topic pages
- Hand-curated guides under `vehicle/guides/` properly excluded from pipeline overwrites
- Clear distinction between generated content and curated reference materials

**Notable**: First-gen has fewer guides (9 total) - opportunity for expansion

### C. Safety Value Marking ✅

Both generations correctly implement safety value marking:
- [Unverified] for single-source safety values
- [Partial] for partially verified items
- Proper queuing in review/pending_verification pages

---

## Action Items by Stakeholder

### For Development Team

1. **Enhance Fetch Reliability** (High Priority)
   - File: `src/xw/fetch.py`
   - Add retry logic with exponential backoff
   - Implement cache fallback mechanism
   - Add monitoring for source availability patterns

2. **Strengthen Verifier Coverage** (Medium Priority)
   - File: `src/xw/verify.py`
   - Review claim generation for tool lists and completeness
   - Enhance number extraction from source chunks
   - Consider tiered verification thresholds

3. **Complete Manual Integration** (High Priority)
   - Files: `src/xw/manual.py`, `src/xw/spec_compare.py`
   - Implement factory manual comparison pipeline
   - Establish authoritative validation layer
   - See `docs/ROADMAP.md` for implementation timeline

### For Content Team

1. **Process Pending Verification Queue** (High Priority)
   - Focus: Second-generation 25 safety values
   - Run review pipeline with wiki-reviewer agent
   - Cross-reference with factory service manual

2. **Expand First-Gen Guides** (Medium Priority)
   - Target maintenance and repair procedures
   - Leverage strong diagnostic coverage
   - Align with second-gen guide structure

3. **Address Withheld Items** (Ongoing)
   - Prioritize by category and impact
   - Enhance source extraction for common failure patterns
   - Consider paraphrasing improvements for verbatim overlap cases

### For QA Team

1. **Monitor Verification Metrics** (Ongoing)
   - Track pending verification queue size
   - Monitor withheld item trends by category
   - Report on source connectivity health

2. **Validate Manual Integration** (When Implemented)
   - Verify manual comparison accuracy
   - Validate conflict detection and resolution
   - Ensure proper dispute marking in published pages

---

## Technical Recommendations

### 1. Grounding Enhancement

**Observation**: ~30% of withheld items due to numbers not found in source text

**Recommendations**:
- Review chunk extraction parameters in `src/xw/extract.py`
- Consider multi-chunk aggregation for complex procedures
- Enhance number tokenization in `src/xw/grounding.py`

### 2. Verifier Logic Refinement

**Observation**: ~35-40% of withheld items marked verifier unsupported

**Recommendations**:
- Review `verify.claims_for_fact()` coverage for all exported fields
- Consider differentiated thresholds for core vs supporting claims
- Enhance decoy generation for better false positive detection

### 3. Paraphrasing Optimization

**Observation**: ~15-25% of withheld items due to verbatim overlap

**Recommendations**:
- Review `prompts/extract.md` paraphrasing guidelines
- Consider context-aware overlap thresholds (higher for technical content)
- Enhance `qa.has_long_overlap()` with domain-specific exceptions

---

## Appendix: File Inventory

### Key Files Reviewed

**Index and Navigation**:
- `wiki/index.md` - Root index with generation links
- `wiki/first-gen/index.md` - First-gen section (486 topics)
- `wiki/second-gen/index.md` - Second-gen section (1056 topics)

**Verification and Status**:
- `wiki/first-gen/pending_verification.md` - Empty queue
- `wiki/second-gen/pending_verification.md` - 25 pending items
- `wiki/first-gen/open_questions.md` - 63+ withheld items
- `wiki/second-gen/open_questions.md` - 140+ withheld items

**Reference Materials**:
- `wiki/first-gen/vehicle/index.md` - Hand-curated reference hub
- `wiki/second-gen/vehicle/index.md` - Comprehensive year-by-year reference
- Both generations: guides, dimensions, recalls, fluids documentation

**Comparative Analysis**:
- `wiki/first-gen/conflicts-and-disputes.md` - 217 owner-reported values
- `wiki/second-gen/conflicts-and-disputes.md` - 677 owner-reported values

### Generated Review Documentation

- `wiki/WIKI-REVIEW.md` - Comprehensive review report (338 lines)
- `wiki/WIKI-ISSUES-FIXES.md` - This document with actionable items

---

## Conclusion

The Xterra wiki demonstrates robust architecture and comprehensive content coverage. The primary focus areas for improvement are:

1. **Source reliability** - Enhanced fetch mechanisms to reduce connectivity gaps
2. **Verification depth** - Processing pending queue and strengthening verifier coverage\
3. **Manual integration** - Implementing factory service manual as authoritative layer
4. **Content refinement** - Addressing withheld items through targeted improvements

The wiki's separation of hand-curated reference materials from pipeline-generated community knowledge provides an excellent foundation for ongoing maintenance and expansion. With the recommended enhancements, the wiki will serve as an increasingly authoritative resource for Xterra owners and technicians.

---

**Review Methodology**:
- Automated analysis of page structure and metadata
- Content volume and distribution assessment
- Verification status evaluation across both generations
- Source connectivity health check
- Comparison against AGENTS.md requirements and invariants

**Next Review Cycle**: Recommended quarterly, or following major pipeline updates
