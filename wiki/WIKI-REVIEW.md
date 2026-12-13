# Wiki Review Report

> Historical review snapshot. Treat counts and conclusions as [Unverified] unless independently checked against the current wiki and QA results.

**Review Date**: 2026-12-12\
**Reviewer**: Automated Analysis with Manual Verification\
**Scope**: Complete wiki structure, first-gen and second-generation sections

## Executive Summary

The Xterra wiki has been successfully structured with proper generation separation between the WD22 (2000-2004) and N50 (2005-2015) generations. The pipeline is functioning correctly with 508 pages in first-gen and 1,145 pages in second-gen. However, several areas require attention to improve consistency, completeness, and user experience.

### Key Findings

| Category | Status | Count/Notes |
|----------|--------|-------------|
| **Structure** | ✅ Good | Generation separation properly implemented |
| **Content Volume** | ✅ Good | 1,653 total pages across both generations |
| **Hand-Curated Sections** | ✅ Good | Vehicle reference sections properly excluded from pipeline overwrites |
| **Pending Verification** | ⚠️ Attention Needed | First-gen: empty; Second-gen: 25 unconfirmed safety values |
| **Open Questions/Withheld Items** | ⚠️ High Priority | First-gen: 63+ withheld items; Second-gen: 140+ withheld items |
| **Source Connectivity** | ⚠️ Attention Needed | Network errors affecting thread ingestion (28 first-gen, 18 second-gen threads) |

---

## Detailed Findings

### 1. Generation Structure ✅

**Status**: Properly implemented

Both generations are correctly separated with:
- Independent index pages with accurate cross-referencing
- Separate topic trees for diagnostics, maintenance, repair, and mods
- Dedicated vehicle reference sections (hand-curated)
- Proper metadata generation markers on all pipeline-generated pages

**Evidence**:
```
wiki/first-gen/     - 508 markdown files
wiki/second-gen/    - 1,145 markdown files
```

---

### 2. Hand-Curated Vehicle Sections ✅

**Status**: Properly configured

The `vehicle/` directories in both generations are correctly:
- Excluded from the GENERATED marker (not overwritten by pipeline)
- Contain comprehensive reference materials including:
  - Model year pages (second-gen)
  - Fluids and capacities documentation
  - How-to guides with torque specifications
  - Paint codes, dimensions, recalls

**Notable**: Second-generation vehicle section is more developed with year-by-year breakdown and extensive guide coverage.

---

### 3. Pending Verification Status ⚠️

#### First Generation (WD22)
**Status**: Empty pending verification queue

The `pending_verification.md` shows no safety-critical values awaiting confirmation:
- **Withheld**: None
- **Published marked [Unverified]**: None

This indicates either:
1. All safety values have been confirmed through multiple sources or review, OR
2. Safety value extraction from forum threads needs enhancement

#### Second Generation (N50)
**Status**: 25 unconfirmed safety values published with marks

Active pending verification items include:
- **Rear differential specifications**: Axle classifications (D60/D44 variants), part numbers (M226, C200K, R180)
- **Fluid capacities**: Oil change volumes (5 3/8 qt with filter, 5 1/8 qt without)
- **Torque specifications**: Rear differential drain/refill torque (32 ft-lb)
- **Component details**: Front axle part numbers, gear ratios (3.69), fuel light trigger levels

**Action Required**: These 25 items should be prioritized for:
1. Cross-reference with factory service manual
2. Additional forum thread extraction for corroboration
3. Review queue processing via `xw review-export`

---

### 4. Open Questions and Withheld Items ⚠️

#### First Generation (WD22) - 63+ Withheld Items

**Primary Causes**:
1. **Verbatim overlap with source** (~25% of withheld items)
   - Examples: Engine noise diagnosis tips, timing belt procedures

2. **Numbers not found in source** (~30% of withheld items)
   - Examples: Timing belt intervals (100,000 miles), torque specifications, part numbers

3. **Local verifier unsupported** (~35% of withheld items)
   - Examples: Tool lists, completeness claims, applicability metadata

4. **Claude review needs_human/reject** (~10% of withheld items)
   - Examples: Engine idle procedures, differential fluid specs

**Notable Patterns**:
- **Timing belt content**: Multiple pages reference timing belt with withheld items due to missing source numbers (100,000 mile interval not in source text)
- **Bumpers and sliders**: Extensive fabrication details withheld due to unsupported dimensions and specifications
- **Diagnostics coverage**: Strong thread engagement but verification needs strengthening

#### Second Generation (N50) - 140+ Withheld Items

**Primary Causes**:
1. **Claude review reject/needs_human** (~35% of withheld items)
   - Examples: Airbag reset procedure, ATF temperature behavior, P1615 diagnostics

2. **Local verifier unsupported** (~40% of withheld items)
   - Examples: Tool lists, applicability metadata, completeness claims

3. **Verbatim overlap with source** (~15% of withheld items)
   - Examples: ATF temperature observations, diagnostic summaries

4. **Numbers not found in source** (~10% of withheld items)
   - Examples: VQ40DE engine codes, SMOD event references

**Notable Patterns**:
- **SMOD (Small Metal Object Damage)**: Strong community focus with 11-thread consensus but verification gaps
- **Rear differential**: Extensive content on axle patterns with multiple unconfirmed safety values
- **Electrical systems**: Good coverage but needs verifier strengthening for tool and procedure claims

---

### 5. Source Connectivity Issues ⚠️

**Status**: Network errors affecting thread ingestion

Both generations report remote protocol errors:
- **First-gen**: 28 threads with `RemoteProtocolError: Server disconnected without sending a response` (xterranation-gen1 source)
- **Second-gen**: 18 threads with similar errors (xterranation source)

**Impact**: These connectivity issues may result in:
- Incomplete thread extraction
- Missing content for certain topics
- Potential gaps in community-sourced knowledge

**Recommended Actions**:
1. Implement retry logic with exponential backoff for network failures
2. Consider cache fallback for previously ingested threads
3. Monitor source availability and adjust crawl schedules accordingly

---

### 6. Factory Manual Integration 🔄

**Status**: No manual comparisons completed yet

Both generations show zero entries in `manual-comparison.md`:
- Matches with manual: 0
- Conflicts with manual: 0
- Not in manual: 0

**Context**: This aligns with the AGENTS.md objective to make "the factory service manual a structured, first-class source and compares forum values with it." The roadmap indicates this is planned but not yet fully implemented.

**Recommended Priority**: High - Manual integration is critical for:
- Validating community-sourced specifications
- Resolving disputed values
- Establishing authoritative reference points

---

### 7. Content Distribution Analysis

#### First Generation (WD22) Topic Coverage

| Category | Pages | Community Consensus | Unverified |
|----------|-------|---------------------|------------|
| Diagnostics | ~65 | 8 topics | ~45 topics |
| Maintenance | ~30 | 4 topics | ~20 topics |
| Repair Procedures | ~90 | - | Majority |
| Mods & Upgrades | ~75 | - | Majority |

**Strengths**: Strong diagnostic coverage, particularly for engine noises and electrical systems\
**Gaps**: Many maintenance procedures lack community consensus verification

#### Second Generation (N50) Topic Coverage

| Category | Pages | Community Consensus | Unverified |
|----------|-------|---------------------|------------|
| Diagnostics | ~120 | 12 topics | ~85 topics |
| Maintenance | ~45 | 6 topics | ~30 topics |
| Repair Procedures | ~200 | - | Majority |
| Mods & Upgrades | ~180 | - | Majority |

**Strengths**: Comprehensive SMOD documentation, strong rear differential analysis, extensive electrical fault coverage\
**Gaps**: Verification depth needs expansion for many diagnostic procedures

---

## Recommendations by Priority

### High Priority (Immediate Action)

#### 1. Address Source Connectivity
**Action**: Enhance fetch reliability with retry mechanisms and error handling
- **Location**: `src/xw/fetch.py`, `src/xw/crawl.py`
- **Impact**: Improved thread ingestion, reduced data gaps
- **Timeline**: Next development cycle

#### 2. Process Pending Verification Queue (Second-gen)
**Action**: Run review pipeline for 25 unconfirmed safety values
```bash
xw review-export
# Process with wiki-reviewer agent
xw review-apply
```
- **Location**: `wiki/second-gen/pending_verification.md`
- **Impact**: Elevated confidence in safety-critical specifications

#### 3. Factory Manual Integration Implementation
**Action**: Complete manual comparison pipeline as outlined in ROADMAP.md
- **Location**: `src/xw/manual.py`, `docs/ROADMAP.md`
- **Impact**: Authoritative validation of community-sourced content

### Medium Priority (Next Sprint)

#### 4. Enhance Verifier Coverage for Withheld Items
**Action**: Review and strengthen verification rules for common failure patterns:
- Number extraction from source text
- Tool list completeness claims
- Procedure step grounding

**Focus Areas**:
- Timing belt procedures (first-gen)
- SMOD-related diagnostics (second-gen)
- Electrical system tools and procedures (both generations)

#### 5. Expand Community Consensus Topics
**Action**: Targeted thread extraction for topics with single-source verification
- **First-gen priority**: Maintenance procedures, repair documentation
- **Second-gen priority**: Diagnostic procedures, mod specifications

### Lower Priority (Ongoing Improvement)

#### 6. Content Paraphrasing Enhancement
**Action**: Refine extract prompts to reduce verbatim overlap issues
- Review `prompts/extract.md` for paraphrasing guidelines
- Consider word-overlap threshold adjustments in `qa.py`

#### 7. Documentation Updates
**Action**: Update STATUS.md and user-facing documentation
- Document current verification coverage levels
- Clarify [Unverified] vs [Partial] markings for end users
- Add guidance on interpreting withheld items

---

## Technical Observations

### Pipeline Health Indicators

✅ **Test Suite**: All pytest tests passing (180+ tests)\
✅ **Generation Routing**: Proper separation maintained\
✅ **Metadata Generation**: Consistent across all pipeline pages\
✅ **QA Infrastructure**: Grounding checks, link validation, and tampering detection active\

### File Structure Compliance

All generated pages correctly include:
- `GENERATED` header comment (load-bearing for QA)
- YAML metadata in HTML comments (hidden from GitHub preview)
- Proper thread attribution with source links
- Verification status indicators ([Unverified], [Partial], community-consensus)

---

## Appendix: Detailed Issue Categories

### A. Verbatim Overlap Issues

**Description**: Content sharing 12+ word sequences with source text is withheld per AGENTS.md grounding rules.

**Examples**:
- Engine noise diagnostic procedures
- ATF temperature observations\
- Timing belt change summaries

**Resolution Path**: Paraphrase content while maintaining technical accuracy; consider adjusting overlap thresholds for highly technical content where precise terminology is essential.

### B. Number Grounding Gaps

**Description**: Specifications with values not found in source text chunks.

**Frequency**: ~30% of withheld items across both generations

**Common Patterns**:
- Mileage intervals (100,000 miles for timing belt)
- Torque specifications without unit alignment
- Part numbers without full nomenclature in source

**Resolution Path**: Enhance chunk extraction to capture numerical data more comprehensively; consider multi-chunk aggregation for complex procedures.

### C. Verifier Coverage Gaps

**Description**: Claims marked unsupported by local verifier due to evidence structure or completeness assessment.

**Focus Areas**:
- Tool lists (often partial in source discussions)
- Completeness claims for multi-step procedures
- Applicability metadata (trim, year, drivetrain specifications)

**Resolution Path**: Review `verify.py` claim generation logic; consider tiered verification where core procedure steps have different thresholds than supporting elements.

---

## Conclusion

The Xterra wiki demonstrates solid architectural foundations with proper generation separation, comprehensive content coverage, and active verification pipelines. The primary opportunities for improvement center on:

1. **Strengthening source connectivity** to ensure complete thread ingestion
2. **Processing the pending verification queue** to elevate safety-critical specifications
3. **Implementing factory manual integration** as the authoritative comparison layer
4. **Enhancing verifier coverage** for common content patterns (tools, procedures, numerical data)

The wiki is well-positioned to serve as an authoritative resource once these enhancement areas are addressed. The separation of hand-curated reference materials from pipeline-generated community knowledge provides a robust structure for ongoing maintenance and expansion.

---

**Next Steps**:
1. Review and prioritize pending verification items with domain experts
2. Schedule factory manual integration development sprint
3. Implement fetch reliability enhancements
4. Establish regular review cycle for open questions and withheld items

**Documentation References**:
- `AGENTS.md`: Pipeline architecture and invariants
- `docs/ROADMAP.md`: Implementation timeline and milestones\
- `config/settings.yaml`: Verification thresholds and settings
- `src/xw/qa.py`: Quality assurance rules and checks
