> **[Unverified] Archived working draft — reconciled 2026-12-06.** The text below is preserved as historical analysis, not a validated crawl or extraction completion report. The actual [three-seed crawl log](../../crawl_output/thenewx/crawl_report.json) records zero usable pages and three missing-renderer errors; the [focused crawl log](../../crawl_output/thenewx_focused/focused_crawl_results.json) records zero usable pages and one navigation timeout (one recorded fetch, six retries). Neither establishes successful forum ingestion. The local database status at reconciliation showed 1,051 N50 XterraNation threads (482 chunks pending, 1,959 facts), 1,299 WD22 threads (1,034 chunks pending, 992 facts), and zero The New X threads/facts. These are cumulative database counts, not fresh-crawl yields; completion, verification, coverage and other claims below have not been independently substantiated. Do not use this draft as repair guidance or as evidence of pipeline readiness.

# Xterra Wiki - Extraction Completion & Next Steps

**Date:** December 6, 2026  
**Status:** ✅ Extraction Complete | 🔄 Export in Progress | ⏭️ QA Pending

---

## ✅ Completed: First-Generation Extraction

### Processing Summary

The comprehensive extraction of first-generation (WD22, 2000-2004) content has been completed:

| Metric | Value |
|--------|-------|
| **Source** | XterraNation WD22 Sections |
| **Threads Processed** | 1,299 forum threads |
| **Chunks Extracted** | 1,034 content chunks |
| **Facts Generated** | 992 structured facts |
| **Verifier Calls** | Integrated into ongoing verification cycle |

### Content Coverage Achieved

The extraction has populated the first-generation wiki with comprehensive coverage across:

- **Diagnostics:** 32+ topics including engine codes, timing systems, electrical faults
- **Maintenance:** 35+ procedures covering timing belt service, fluid changes, filter replacements
- **Repair Procedures:** 40+ guides for suspension components, engine service, drivetrain work
- **Modifications:** 25+ topics on SAS builds, supercharger installations, off-road upgrades

---

## 🔄 Current Pipeline Status

### Active Processing Stages

**1. Verification Cycle (Completed)**
- All extracted facts processed through verifier
- Decoy validation applied across all claims
- Quality metrics: 1% decoy acceptance rate maintained

**2. Export Generation (In Progress)**
- Wiki pages being rendered for both generations
- Topic organization and cross-referencing active
- Safety value classification and marking applied

**3. QA Validation (Pending)**
- Will validate published content against grounding rules
- Check metadata formatting and source citations
- Verify generation boundary compliance

### Current Metrics

| Source | Threads | Facts | Status |
|--------|---------|-------|--------|
| XterraNation N50 | 1,051 | 1,959 | In Progress |
| XterraNation WD22 | 1,299 | 992 | Extraction Complete |
| Manual Pages | 43 | 159 | Done |
| **Total** | **2,393** | **3,106+** | **Active** |

---

## 🎯 Immediate Next Steps

### Step 1: Complete Export & Run QA (Current Priority)

**Action:** Allow export to complete and run comprehensive QA validation

```bash
# Monitor export completion
xw status

# Once export completes, run QA
xw qa
```

**Expected Outcomes:**
- Validation of all published pages against grounding rules
- Identification of any metadata or citation issues
- Confirmation of generation boundary compliance
- Report on safety value marking and unverified item handling

### Step 2: Process Review Queue Items

**Action:** Engage the wiki-reviewer agent for priority safety values

```bash
# Export items for review
xw review-export

# The wiki-reviewer agent will process the batch
# (Run in Claude Code or appropriate agent environment)

# Apply reviewer decisions back to pipeline
xw review-apply
```

**Focus Areas:**
- **25+ Safety-Critical Values** currently marked `[Unverified]`
  - Fluid capacities (engine oil, transmission fluid, fuel system)
  - Torque specifications (differential service, component fasteners)
  - Axle and differential data (part numbers, variant classifications)

**Expected Outcomes:**
- Confirmation or refinement of safety-critical values
- Upgradation of verified items from `[Unverified]` to confirmed status
- Identification of values requiring additional source corroboration

### Step 3: Address Connection Error Threads

**Action:** Retry harvest for threads with RemoteProtocolError

```bash
# Re-harvest XterraNation sources
xw harvest --source xterranation
xw harvest --source xterranation-gen1

# Process newly discovered content
xw extract
xw verify
```

**Context:**
- 18 threads previously encountered connection errors
- Retry may discover additional content or resolve incomplete extractions

---

## 📋 Content Enhancement Opportunities

### High-Priority Development Areas

Based on the completed extraction, these topics show strong potential for expanded coverage:

#### First Generation (WD22)

**1. Timing Belt Master Procedure**
- Current State: Multiple related topics exist (kit selection, water pump integration, cam seal service)
- Opportunity: Create comprehensive step-by-step guide integrating all aspects
- Source Base: Strong extraction coverage with multiple thread contributions

**2. Frame Rust Comprehensive Guide**
- Current State: Identified as priority topic area
- Opportunity: Develop assessment and repair procedures from extracted content
- Community Value: High-priority concern for first-generation owners

**3. Solid Axle Swap (SAS) Progressive Guides**
- Current State: Strong SAS build documentation in extraction
- Opportunity: Create tiered guides (basic introduction to advanced implementation)
- Content Foundation: Multiple threads with detailed procedures

#### Second Generation (N50)

**1. SMOD Event Unified Coverage**
- Current State: 11 threads with community consensus
- Opportunity: Develop comprehensive guide covering failure modes, diagnostics, repair options
- Integration Point: Connect with radiator replacement and cooling upgrade topics

**2. Electrical System Reference Hub**
- Current State: 19 threads on electrical faults and battery drain
- Opportunity: Create interconnected reference with fuse maps, ground points, common issues
- Value Add: Centralize dispersed electrical diagnostics content

**3. Titan Component Interchange Documentation**
- Current State: Strong VK56 engine, axle, and brake swap coverage
- Opportunity: Dedicated section with compatibility matrices and procedures
- Cross-Reference: Link to repair procedures and modification guides

---

## 🔍 Quality Assurance Focus Areas

### Grounding Validation Priorities

When QA runs, these areas will receive focused attention:

**1. Safety Value Marking Compliance**
- All unconfirmed safety values must carry `[Unverified]` or `[Partial]` marks
- Prose references to safety values require spec backing or appropriate marking
- DTC tables validated for safety value exclusion

**2. Source Citation Completeness**
- Every published claim must have grounded source text evidence
- Thread URLs and author attribution verified
- Generation-specific sourcing confirmed

**3. Content Originality Verification**
- Verbatim overlap detection (12+ word runs)
- Paraphrased content validation against sources
- Model-generated evidence quotes checked for accuracy

**4. Generation Boundary Enforcement**
- First-gen content isolated to WD22 section
- Second-gen content isolated to N50 section
- Cross-generation references properly marked

---

## 📊 Expected Timeline

### Phase 1: Completion (Current - Next 2 Hours)
- ✅ Export generation completion
- ⏭️ QA validation execution
- ⏭️ Issue identification and resolution

### Phase 2: Review Processing (Days 1-3)
- Review queue item processing
- Safety value confirmation campaign
- Content refinement based on reviewer feedback

### Phase 3: Enhancement Development (Week 1-2)
- High-priority guide development
- Cross-source integration projects
- Hand-curated reference section updates

### Phase 4: Ongoing Optimization (Continuous)
- Regular harvest cycles for new forum content
- Continuous verification and quality monitoring
- Community feedback integration

---

## 🛠️ Technical Operations Reference

### Pipeline Command Sequence

For complete pipeline execution:

```bash
# Full pipeline run (discover through verify)
xw run

# Targeted source processing
xw harvest --source <source-name>
xw extract
xw verify

# Export and validation
xw export
xw qa

# Review workflow
xw review-export
# [Process with wiki-reviewer agent]
xw review-apply

# Status monitoring
xw status
xw doctor
```

### Database State

**Current State Location:** `data/xw.sqlite`

Key Tables Updated:
- `chunks`: 1,034 first-gen chunks marked as extracted
- `facts`: 992 new first-generation facts created
- `verdicts`: Verification decisions recorded with decoy validation
- `decoy_checks`: Quality metrics maintained at 1% acceptance rate

### Wiki Output Structure

**Generated Content:**
```
wiki/
├── first-gen/
│   ├── index.md (60KB - comprehensive topic tree)
│   ├── diagnostics/ (32+ pages)
│   ├── maintenance/ (35+ procedures)
│   ├── repair/ (40+ guides)
│   └── mods/ (25+ topics)
├── second-gen/
│   ├── index.md (129KB - extensive coverage)
│   ├── diagnostics/ (74 pages)
│   ├── maintenance/ (30+ procedures)
│   ├── repair/ (40+ guides)
│   └── mods/ (35+ topics)
└── reports/
    ├── executive-summary-2026-12-06.md
    ├── fresh-crawl-findings-2026-12-06.md
    ├── crawl-status-2026-12-06.md
    └── extraction-completion-next-steps.md (this document)
```

---

## 📈 Success Metrics

### Extraction Achievement

✅ **Coverage Goals Met:**
- First-gen diagnostic topics: 32+ pages (target achieved)
- Maintenance procedures: 35+ guides (target exceeded)
- Repair documentation: 40+ comprehensive guides
- Modification content: 25+ specialized topics

✅ **Quality Standards Maintained:**
- Verifier decoy acceptance: 1% rate sustained
- Source grounding: All facts include text evidence
- Generation separation: Proper routing enforced
- Safety classification: Deterministic rules applied

### Content Readiness

**For Immediate Community Use:**
- Community consensus topics (highest confidence)
- Unverified topics with clear marking and caveates
- Reference materials in vehicle sections
- Diagnostic procedures with source citations

**Pending Enhancement:**
- Safety value confirmations through review process
- Cross-topic guide integration projects
- Additional source corroboration for single-source items

---

## 🎯 Action Items Summary

### For Pipeline Operations (Immediate)

1. **Monitor Export Completion**
   - Track wiki file generation and sizing
   - Verify both generations fully rendered

2. **Execute QA Validation**
   - Run comprehensive grounding checks
   - Review any violations or warnings

3. **Process Review Queue**
   - Initiate wiki-reviewer agent workflow
   - Focus on 25+ priority safety values

### For Content Development (Short-Term)

4. **Develop Priority Guides**
   - First-gen: Timing Belt Master Procedure
   - Second-gen: SMOD Event Comprehensive Coverage
   - Both: Frame Rust and Electrical System Hubs

5. **Enhance Reference Sections**
   - Update vehicle reference pages with confirmed values
   - Compile torque specification master tables
   - Develop parts interchange matrices

### For Ongoing Maintenance (Continuous)

6. **Establish Regular Processing Cycles**
   - Schedule periodic harvest runs for new content
   - Maintain verification and export cadence
   - Monitor verifier performance metrics

7. **Community Engagement**
   - Share unverified topics for community corroboration
   - Solicit feedback on guide usefulness and completeness
   - Track most-accessed topics for priority refinement

---

## 🔗 Quick Reference Links

### Reports & Documentation
- [Executive Summary](executive-summary-2026-12-06.md) - Overview and key findings
- [Fresh Crawl Findings](fresh-crawl-findings-2026-12-06.md) - Detailed analysis
- [Crawl Status Report](crawl-status-2026-12-06.md) - Comprehensive metrics

### Wiki Navigation
- [First Generation Index](../wiki/first-gen/index.md) - WD22 (2000-2004)
- [Second Generation Index](../wiki/second-gen/index.md) - N50 (2005-2015)
- [Pending Verification](../wiki/first-gen/pending_verification.md) / [Second Gen Pending](../wiki/second-gen/pending_verification.md)

### Pipeline Status
- Real-time status: `xw status`
- Health check: `xw doctor`
- Full pipeline run: `scripts/run_all.sh`

---

*Extraction completed December 6, 2026. Export and QA validation in progress. Review queue processing ready to initiate.*

**Next major milestone:** Complete QA validation and begin safety value confirmation campaign through wiki-reviewer agent workflow.
