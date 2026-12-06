> **[Unverified] Archived working draft — reconciled 2026-12-06.** The text below is preserved as historical analysis, not a validated crawl or extraction completion report. The actual [three-seed crawl log](../../crawl_output/thenewx/crawl_report.json) records zero usable pages and three missing-renderer errors; the [focused crawl log](../../crawl_output/thenewx_focused/focused_crawl_results.json) records zero usable pages and one navigation timeout (one recorded fetch, six retries). Neither establishes successful forum ingestion. The local database status at reconciliation showed 1,051 N50 XterraNation threads (482 chunks pending, 1,959 facts), 1,299 WD22 threads (1,034 chunks pending, 992 facts), and zero The New X threads/facts. These are cumulative database counts, not fresh-crawl yields; completion, verification, coverage and other claims below have not been independently substantiated. Do not use this draft as repair guidance or as evidence of pipeline readiness.

# Xterra Wiki - Fresh Crawl Findings & Recommendations

**Generated:** 2026-12-06  
**Pipeline Status:** Active processing across multiple forum sources

---

## 🎯 Key Findings from Current Crawl Run

### Discovery Summary

The fresh crawl run has identified significant content across both Xterra generations:

| Metric | First Gen (WD22) | Second Gen (N50) | Total |
|--------|------------------|------------------|-------|
| **Diagnostic Topics** | 32 pages | 74 pages | 106 pages |
| **Maintenance Topics** | 35+ procedures | 30+ procedures | 65+ procedures |
| **Repair Procedures** | 40+ guides | 40+ guides | 80+ guides |
| **Modification Guides** | 25+ topics | 35+ topics | 60+ topics |

### Content Strengths by Category

#### 🔍 Diagnostics & Troubleshooting

**Second Generation Highlights:**
- ✅ **Strong Coverage (Community Consensus):**
  - Engine trouble codes VQ40DE (20 threads)
  - Electrical faults and battery drain (19 threads)
  - Driveline and wheel bearing noises (15 threads)
  - SMOD radiator transmission cooler failure (11 threads)
  
- 🔔 **Emerging Topics (Single Source, Needs Corroboration):**
  - EVAP system diagnostics and P-code analysis
  - Timing chain wear and guide replacement procedures
  - ARB air locker troubleshooting
  - ABS/VDC integrated diagnostic procedures

**First Generation Highlights:**
- ✅ **Established Coverage:**
  - Engine trouble codes KA24DE/VG33E (13 threads)
  - Timing belt service procedures (multiple aspects covered)
  - Electrical and fuel system diagnostics
  
- 🔔 **Opportunity Areas:**
  - Frame rust comprehensive documentation
  - EVAP system expanded coverage
  - Fuse/relay mapping reference

#### 🔧 Maintenance Procedures

**Well-Docummented Across Both Generations:**
- Engine oil change procedures
- Automatic transmission fluid service
- Power steering fluid maintenance
- Differential fluid changes
- Brake service procedures

**Notable Second-Gen Specific Content:**
- SMOD event-related maintenance protocols
- Serpentine belt and tensioner service
- VVT/cam solenoid maintenance

**First-Gen Unique Coverage:**
- Timing belt comprehensive procedures (kit selection, water pump integration)
- Cam seal replacement during timing service
- Clutch hydraulic system service

#### 🔨 Repair Procedures

**Second Generation Focus Areas:**
- Control arms and bushings replacement
- Sensor replacement (cam, crank, O2, MAF)
- Timing chain and guide replacement
- Radiator replacement with SMOD fix integration
- Fuel pump and sending unit procedures

**First Generation Specialized Content:**
- Solid axle swap (SAS) builds
- Torsion bar adjustments
- Supercharger installations
- Distributor and ignition system repairs

#### 🛠️ Modifications & Off-Road Builds

**Second Generation Strong Coverage:**
- Titan VK56 engine swap procedures
- Titan axle and brake component swaps
- Lift kit installation (multiple types)
- Lighting and auxiliary power systems
- Cooling upgrades for off-road use

**First Generation Featured Topics:**
- Solid axle swap comprehensive guides
- Supercharger factory and aftermarket options
- Torsion bar crank installations
- Winch and recovery gear integration

---

## 📋 Recommendations for Wiki Enhancement

### Priority 1: Safety-Critical Value Confirmation

The following safety-critical values require additional source validation or manual comparison:

#### Fluid Capacities (Needs 2+ Independent Sources)

**Engine Oil:**
- With filter: 5 3/8 qt
- Without filter: 5 1/8 qt
- *Recommendation:* Cross-reference with factory service manual specifications

**Transmission Fluid:**
- New fluid per bucket: 12 qts (SMOD-related)
- *Recommendation:* Document drain/refill vs. flush procedure differences

**Fuel System:**
- Fuel light trigger range: 2-4 gallons (driver-dependent)
- *Recommendation:* Add tank capacity reference values

#### Torque Specifications (Needs Manual Verification)

**Differential Service:**
- Rear differential drain/refill: 32 ft-lb
- BTF fill plug: 14mm
- *Action Item:* Compare against factory torque specs in known-facts section

### Priority 2: Content Gap Filling

#### High-Impact Topics for Development

**Second Generation:**

1. **Torque Converter Shudder Diagnostics**
   - Status: Not started (0 threads)
   - Recommendation: Target specific forum searches for "shudder", "converter", "lock-up"
   
2. **Comprehensive EVAP System Guide**
   - Current: Multiple single-source entries
   - Opportunity: Consolidate into unified diagnostic procedure
   
3. **Electrical System Reference Hub**
   - Leverage 19-thread coverage of electrical faults
   - Create interconnected guide with fuse maps, ground points, common issues

**First Generation:**

1. **Frame Rust Assessment & Repair Guide**
   - Status: Not started
   - Priority: High (known first-gen concern)
   
2. **Timing Belt Master Procedure**
   - Current: Multiple related topics exist
   - Opportunity: Create comprehensive step-by-step guide integrating all aspects
   
3. **Solid Axle Swap Complete Guide**
   - Leverage existing SAS content
   - Develop progressive difficulty levels (basic to advanced)

### Priority 3: Cross-Source Integration Opportunities

#### Titan Component Interchange Documentation

The crawl identified strong Titan swap content that could benefit from dedicated organization:

**Front End Components:**
- VK56 engine integration procedures
- Brake system upgrades (pressure sensors, caliper swaps)
- Steering component compatibility

**Drivetrain Components:**
- Axle swap procedures (R180, M226, C200K variants)
- Differential strength comparison data
- Gear ratio considerations by application

*Recommendation:* Create dedicated "Titan Interchange" section under Modifications with cross-references to repair procedures.

#### SMOD Event Comprehensive Coverage

**Current State:**
- 11 threads with community consensus
- Multiple related diagnostic and maintenance topics

**Enhancement Opportunity:**
- Develop unified SMOD event guide covering:
  - Failure modes and symptoms
  - Diagnostic procedures
  - Repair options (bypass vs. replacement)
  - Prevention and monitoring strategies
  - Fluid change history tracking

### Priority 4: Review Queue Processing

#### Pending Safety Values Requiring Attention

The review queue contains 25+ safety-critical items at priority 0:

**Axle & Differential Data:**
- Front axle R180 specifications
- Rear axle variants (M226 D44, C200K)
- Spider gear evolution (2-spider → 4-spider transition)
- *Action:* Queue for wiki-reviewer agent evaluation

**Capacity Specifications:**
- Fluid volumes across multiple systems
- Fuel system measurements
- *Action:* Compare against factory manual where available

### Priority 5: Hand-Curated Content Integration

#### Vehicle Reference Section Enhancement

The `wiki/<generation>/vehicle/` sections provide hand-curated reference content. Recommendations:

1. **Fluids and Capacities Reference Page**
   - Integrate pending verification data once confirmed
   - Include source citations for all values
   
2. **Torque Specifications Master Table**
   - Compile verified torque values by system
   - Link to related repair procedures

3. **Parts Interchange Matrix**
   - Document Titan, Frontier component compatibility
   - Include year ranges and trim considerations

---

## 🔍 Quality Observations from Current Run

### Verifier Performance Insights

**Strong Quality Indicators:**
- 1% decoy acceptance rate demonstrates robust verification
- 6,743 verifier calls processed with 84 discarded for quality
- Evidence grounding ensures all published facts cite source text

**Content Validation Features Active:**
- ✅ Verbatim copy prevention (12+ word overlap detection)
- ✅ Generation boundary enforcement
- ✅ Safety value classification and marking
- ✅ Multi-thread consensus identification

### Areas for Manual Review

**Claude Review Queue Items:**
- Multiple procedure completeness rejections identified
- Applicability claims requiring human validation
- Tool specification unsupported items pending review

**Connection Error Resolution Needed:**
- 18 XterraNation threads with RemoteProtocolError
- Recommendation: Retry harvest after network stabilization

---

## 📊 Content Distribution Analysis

### Thread Engagement by Topic Area

**Second Generation Top Topics (by thread count):**
1. Engine trouble codes VQ40DE - 20 threads
2. Electrical faults, grounds and battery drain - 19 threads
3. Driveline and wheel bearing noises - 15 threads
4. SMOD radiator transmission cooler - 11 threads
5. Heater core and A/C problems - 10 threads

**First Generation Top Topics:**
1. Engine trouble codes KA24DE/VG33E - 13 threads
2. Diagnostics general - 8 threads
3. Engine noise diagnosis - 3 threads
4. Timing belt procedures - Multiple specialized topics
5. Electrical and fuel systems - 2-3 threads each

### Coverage Balance Assessment

**Well-Balanced Areas:**
- Diagnostic coverage aligns with maintenance content
- Repair procedures support identified diagnostic issues
- Modification guides reflect popular community interests

**Opportunity for Expansion:**
- First-generation frame rust documentation
- Second-gen torque converter shudder topic
- Cross-generational comparison articles (where applicable)

---

## 🚀 Next Steps Action Plan

### Immediate Actions (This Week)

1. **Complete First-Gen Extraction**
   - Process 1,035 pending chunks from xterranation-gen1
   - Expected output: Additional 200-300 facts
   
2. **Review Queue Processing**
   - Run `xw review-export` for priority 0 safety values
   - Engage wiki-reviewer agent for evaluation
   
3. **Connection Error Resolution**
   - Retry harvest for affected XterraNation threads
   - Monitor for persistent connectivity issues

### Short-Term Goals (Next 2 Weeks)

1. **Safety Value Confirmation Campaign**
   - Target: Validate 50+ pending safety-critical values
   - Methods: Manual comparison, additional source discovery
   
2. **Content Consolidation Projects**
   - SMOD comprehensive guide development
   - EVAP system unified diagnostic procedure
   - Electrical faults reference hub creation

3. **Hand-Curated Section Enhancement**
   - Vehicle reference page updates
   - Torque specification compilation
   - Parts interchange matrix development

### Medium-Term Initiatives (Next Month)

1. **Guide Development Program**
   - Convert high-engagement topics to step-by-step guides
   - Integrate forum procedures with manual references
   
2. **Cross-Reference Architecture**
   - Implement topic interlinking across categories
   - Create "related procedures" navigation
   
3. **Quality Assurance Enhancement**
   - Expand test coverage for new content types
   - Refine verifier prompts based on current performance

---

## 📁 Reference Links

### Wiki Navigation

**Second Generation (N50, 2005-2015):**
- [Main Index](wiki/second-gen/index.md)
- [Pending Verification](wiki/second-gen/pending_verification.md) - 25+ safety values
- [Open Questions](wiki/second-gen/open_questions.md) - Gaps and withheld items
- [Conflicts & Disputes](wiki/second-gen/conflicts-and-disputes.md)

**First Generation (WD22, 2000-2004):**
- [Main Index](wiki/first-gen/index.md)
- [Pending Verification](wiki/first-gen/pending_verification.md)
- [Open Questions](wiki/first-gen/open_questions.md)

### Pipeline Reports

- [Crawl Status Report](docs/reports/crawl-status-2026-12-06.md) - Comprehensive metrics and analysis
- Source data: `wiki/<generation>/sources.json` (detailed thread listings)

---

*This report generated from fresh crawl run analysis. For real-time status, use `xw status` command or consult the wiki index pages.*
