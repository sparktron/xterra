> **[Unverified] Archived working draft — reconciled 2026-12-06.** The text below is preserved as historical analysis, not a validated crawl or extraction completion report. The actual [three-seed crawl log](../../crawl_output/thenewx/crawl_report.json) records zero usable pages and three missing-renderer errors; the [focused crawl log](../../crawl_output/thenewx_focused/focused_crawl_results.json) records zero usable pages and one navigation timeout (one recorded fetch, six retries). Neither establishes successful forum ingestion. The local database status at reconciliation showed 1,051 N50 XterraNation threads (482 chunks pending, 1,959 facts), 1,299 WD22 threads (1,034 chunks pending, 992 facts), and zero The New X threads/facts. These are cumulative database counts, not fresh-crawl yields; completion, verification, coverage and other claims below have not been independently substantiated. Do not use this draft as repair guidance or as evidence of pipeline readiness.

# Xterra Wiki Crawl Status Report
**Date:** 2026-12-06  
**Report Type:** Fresh Run Summary

---

## Executive Summary

The Xterra wiki pipeline has successfully processed content from multiple forum sources, generating comprehensive documentation for both First Generation (WD22, 2000-2004) and Second Generation (N50, 2005-2015) Xterra vehicles. The current run shows strong coverage across diagnostics, maintenance, repair procedures, modifications, and reference materials.

---

## Source Processing Status

### Active Sources

| Source | Generation | Fetched Pages | Threads | Facts Extracted | Status |
|--------|------------|---------------|---------|-----------------|--------|
| The New X (thenewx.org) | Second-gen | 3 | 0 | 0 | Done |
| Nissan Frontier Forum | Second-gen | 0 | 0 | 0 | Done |
| ClubFrontier | Second-gen | 0 | 0 | 0 | Done |
| XterraNation (N50) | Second-gen | 1,136 | 1,051 | 1,959 | In Progress |
| XterraNation (WD22) | First-gen | 1,424 | 1,299 | 988 | Queued |
| Manual Pages | Both | 0 | 43 | 159 | Done |

### Processing Metrics

- **Total Threads Discovered:** 2,393 threads across all sources
- **Facts Extracted:** 3,106 structured facts from forum discussions
- **Verifier Decoy Acceptance Rate:** 1% (84/7,603 accepted over 6,743 calls)
- **Discarded Verifier Calls:** 84 calls with decoy failures

---

## Wiki Coverage by Generation

### Second Generation (N50, 2005-2015)

#### Diagnostics & Troubleshooting Topics: 90+ published pages

**High-Coverage Areas (Community Consensus - Multiple Threads):**
- Engine trouble codes (VQ40DE) - 20 threads
- Electrical faults, grounds and battery drain - 19 threads  
- Heater core and A/C problems - 10 threads
- Driveline and wheel bearing noises - 15 threads
- SMOD radiator transmission cooler failure - 11 threads
- Engine noise diagnosis - 9 threads

**Key Unverified Topics (Single Source):**
- EVAP system faults and diagnostics
- Timing chain and guide wear
- ABS and VDC light troubleshooting
- Airbag warning light reset procedures
- ARB air locker leaks and cycling
- Frame rust and leaf spring bracket issues

#### Maintenance Topics: 30+ published pages

**Well-Docummented:**
- Automatic transmission fluid change
- Engine oil and filter change  
- Power steering fluid service
- Differential fluid changes (front and rear)
- Brake service procedures
- Spark plug replacement

#### Repair Procedures: 40+ published pages

**Key Areas Covered:**
- Control arms and bushings
- Timing chain replacement
- Sensor replacements (cam, crank, O2, MAF)
- Fuel pump and sending unit
- CV axles and U-joints
- Differential rebuild procedures

#### Modifications & Off-Road: 35+ published pages

**Featured Topics:**
- Lift kits and suspension modifications
- Titan VK56 engine swap
- Titan axle and brake swaps
- Lighting and auxiliary power systems
- Winches and recovery gear
- Roof racks and storage solutions

### First Generation (WD22, 2000-2004)

#### Diagnostics & Troubleshooting: 60+ published pages

**Strong Coverage:**
- Engine trouble codes (KA24DE and VG33E) - 13 threads
- Driveline and wheel bearing noises - 2 threads with consensus
- Electrical faults and battery drain - 2 threads with consensus
- Heater core and A/C problems - 3 threads with consensus

**Notable Topics:**
- ABS system faults and codes
- EVAP system diagnostics
- Timing adjustment procedures after distributor swap
- Front locker steering feel issues
- Factory clutch bypass switch behavior

#### Maintenance: 35+ published pages

**Key Procedures:**
- Automatic transmission fluid change (including failsafe mode)
- Cam seal replacement during timing service
- Clutch hydraulic system service
- Fuel filter change and tank drain procedure
- Power steering fluid service
- Spark plugs and wires
- Timing belt procedures (multiple aspects covered)

#### Repair & Modifications: 40+ published pages

**Featured Areas:**
- Control arms, bushings, ball joints
- Torsion bars and front ride height adjustments
- Solid axle swap (SAS) builds
- Supercharger installations
- Winches and recovery equipment

---

## Pending Verification Items

### Safety-Critical Values Requiring Confirmation

The following safety-critical values have been published with `[Unverified]` or `[Partial]` marks, awaiting additional source corroboration or review:

**Fluid Capacities:**
- Oil capacity with filter: 5 3/8 qt (single report)
- Oil capacity without filter: 5 1/8 qt (single report)
- New ATF fluid per bucket: 12 qts (partial, single report)
- Fuel light trigger range: 2-4 gallons depending on driving style

**Torque Specifications:**
- Rear differential drain/refill torque: 32 ft-lb
- BTF fill plug size: 14mm

**Axle and Differential Data:**
- Front axle part number: R180
- Rear axle variants: M226 (D44), C200K
- 2-spider e-locker years: 2005-2007
- 4-spider gear implementation: 2008+

**Titan Swap Components:**
- Front brake assembly pressure sensors: 2
- Rear suspension spring load capacity: +800 lbs

---

## Open Questions and Gaps

### Threads with Processing Issues

**XterraNation Connection Errors:**
- 18 threads encountered RemoteProtocolError during fetch
- These threads are queued for retry on next harvest run

### Topics Awaiting Forum Contributions

**Second Generation - Not Started:**
- Torque converter shudder diagnostics

**First Generation - Not Started:**
- Door, window and lock electrical faults (forum-derived)
- Frame and spring hanger rust (comprehensive coverage needed)
- EVAP system faults (expanded coverage)
- Fuse and relay maps
- Brake fluid flush procedures
- Coolant drain and refill
- Drive belts and tensioners
- Manual transmission fluid change
- Maintenance schedule documentation
- Transfer case fluid change

---

## Quality Assurance Highlights

### Verifier Performance

The local LLM verifier demonstrates strong quality control:
- **Decoy Detection:** 1% acceptance rate of false claims indicates robust verification
- **Evidence Grounding:** All published facts include source text grounding
- **Verbatim Copy Prevention:** Long text overlaps (12+ word runs) are flagged and excluded

### Published Content Quality Markers

**Community Consensus Topics** (2+ independent threads):
- Marked with `community-consensus` status
- Include cross-referenced procedures from multiple sources
- Represent the highest confidence level for forum-derived content

**Unverified Topics** (single source):
- Clearly marked with `[Unverified]` designation
- Queued for review and additional source discovery
- Available for immediate use with appropriate caveats noted

---

## Recommendations for Next Steps

### Immediate Actions

1. **Complete First-Gen Extraction:** The xterranation-gen1 source has 1,035 chunks pending extraction
2. **Review Pending Safety Values:** Priority 0 items in the review queue require attention
3. **Address Connection Errors:** Retry the 18 XterraNation threads with RemoteProtocolError

### Content Expansion Opportunities

1. **Titan Swap Documentation:** Leverage the strong Titan swap content for dedicated guide pages
2. **SMOD Event Coverage:** Expand on the comprehensive SMOD radiator cooler failure documentation
3. **Electrical System Deep-Dive:** The electrical faults topics show high thread engagement
4. **Differential and Driveline Analysis:** Multiple threads suggest detailed comparison articles

### Verification Priorities

1. **Safety-Critical Values:** Focus review efforts on torque specifications, fluid capacities, and pressure values
2. **Cross-Source Corroboration:** Identify opportunities to match forum findings with factory manual data
3. **Model Year Specificity:** Ensure clear generation boundaries in all published content

---

## Technical Notes

### Pipeline Configuration

- **Extraction Model:** huihui-qwen3.5-9b-abliterated (local LLM server)
- **GPU Resources:** NVIDIA GeForce RTX 3090, 24GB VRAM available
- **Database:** SQLite with migration support for schema evolution
- **Export Format:** Markdown pages with HTML comment metadata

### Data Integrity Features

- **Grounded Facts:** All published claims include source text evidence
- **Generation Separation:** First and Second generation content maintained in isolated sections
- **Review Queue Integration:** Pending items automatically queued for human review
- **Conflict Tracking:** Disputes and factory comparisons tracked separately

---

## Appendix: Source URLs

### Primary Forum Sources

**Second Generation (N50):**
- The New X: https://www.thenewx.org
- Nissan Frontier Forum: https://www.nissanfrontierforum.com
- ClubFrontier: https://www.clubfrontier.org
- XterraNation N50 sections: https://www.xterranation.org

**First Generation (WD22):**
- XterraNation WD22 sections: https://www.xterranation.org

### Wiki Navigation

**Second Generation:**
- Main Index: `wiki/second-gen/index.md`
- Pending Verification: `wiki/second-gen/pending_verification.md`
- Open Questions: `wiki/second-gen/open_questions.md`
- Conflicts & Disputes: `wiki/second-gen/conflicts-and-disputes.md`

**First Generation:**
- Main Index: `wiki/first-gen/index.md`
- Pending Verification: `wiki/first-gen/pending_verification.md`
- Open Questions: `wiki/first-gen/open_questions.md`

---

*Report generated by xterra wiki pipeline analysis*
*For detailed topic listings, refer to the generation index files in the wiki directory*
