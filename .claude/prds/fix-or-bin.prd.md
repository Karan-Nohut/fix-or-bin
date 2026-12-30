# Fix or Bin

Describe a broken household item and see how often similar items were really repaired, why some repairs failed, and where to go next.

## Problem
When a small appliance or gadget breaks, Londoners have to choose between repairing and replacing it. Guides explain how to repair things, but rarely how likely a repair is to work. Items that could have been repaired get replaced, which costs money and creates waste.

## Evidence

**Supported**
- Londoners say they spent an average of £464 each in a year replacing items they believe could have been repaired ([ReLondon, 1,048 Londoners, January 2025](https://relondon.gov.uk/latest/londoners-spent-3-24-billion-in-2024-on-replacing-repairable-items-new-survey-reveals)). This is self-reported and covers all items, not just electricals.
- 64% of people say they spend around £277 a year this way ([ReLondon, 2026](https://www.letsrecycle.com/news/material-focus-repair-gap-costs-uk-15bn-each-year/)). The same limits apply.
- Half of 1,416 homeowners whose large appliance broke did not attempt a repair ([Which?, 2024 survey](https://www.which.co.uk/news/article/state-of-disrepair-are-our-right-to-repair-laws-broken-alpGt1I7sZL8)). This covers large appliances, not the small items in this project.
- [Open Repair Alliance data](https://github.com/openrepair/data) has 243,291 electrical repair records with a usable description and a known outcome, 76,058 of them from the UK (own analysis, December 2026).
- Outcomes depend on the fault. In labelled vacuum records, 84% of blockages were fixed, compared with 28% of power or battery faults (own analysis).

**Evidence against**
- Cost and spare parts are the barriers named most clearly in the surveys found. Among homeowners who tried a repair and failed, almost half named its cost compared with replacement (Which?).
- No source found measures whether people are unsure if an item can be fixed.

**Not yet proven**
- People are unsure whether items are fixable, and this affects their choice: Assumption - needs validation via short interviews.
- Seeing the odds changes or firms up decisions: Assumption - needs validation via before-and-after questions.
- Results from community repair events apply to ordinary owners: Assumption - needs validation via outcomes collected from owners.
- No similar tool exists: Assumption - needs validation via trying existing repair tools on 10 faults.

## Users
- **Primary**: A Londoner with a broken small appliance or gadget who is not a repair expert. The need starts when the item breaks and they must choose whether to repair or replace it.
- **Not for**: Professional repairers, people whose item is still under warranty, or anyone dealing with gas, microwaves, house wiring or opened battery packs.

## Hypothesis
We believe **showing what happened in similar real repairs, including why some failed,** will **make it easier to choose between repairing and replacing** for **Londoners with a broken small household item**.
We'll know we're right when **predictions on faults described by owners before inspection have less error than the product's average success rate, and people shown the odds change their decision or feel surer about it**.

## Success Metrics
| Metric | Baseline | Target | How measured |
|---|---|---|---|
| Prediction error (primary) | The product's average success rate | Lower than baseline; size TBD after a pilot | Predicted chance compared with the real outcome. First on newer, held-out repair records with outcome clues removed, then on owner descriptions. |
| Right fault in the top 5 results | Keyword search on the same questions | Better than baseline; size TBD | Held-out records with volunteer fault labels. Only vacuums and laptops have labels, so lamps, toasters and kettles need a small hand-labelled set. |
| Helps people decide | Their choice and confidence before seeing the odds | TBD after about 10 people | The same questions asked before and after |
| Bad advice caught (agent milestone only) | A single AI call using the same local model | Better than baseline; size TBD | Share of deliberately planted errors caught, and share of good advice wrongly rejected |

Results from repair records and results from real owners must always be reported separately.

## Scope
**MVP** (milestones 1 and 2) - For lamps, vacuums, laptops, toasters and kettles, a person describes a fault and sees:
- how often similar items were fixed, left repairable or written off
- the recorded reasons repairs failed
- how many similar repairs this is based on, or "not enough data"
- links to a repair guide and an existing London repair map

The MVP uses no agents. It is worth showing by itself because it gives real odds that repair guides rarely include.

**Out of scope**
- Repair shop map by type - planned for later, once there is shop data that allows reuse
- Areas outside London - testing and local links start in London, then expand if it works
- Repair prices - the dataset has none
- Step-by-step repair instructions - safety risk, and good guides already exist
- Gas, microwaves, house wiring and opened battery packs - too dangerous
- Clothes and furniture - data not checked
- Photo diagnosis, user accounts and live chat - not needed to test the hypothesis
- Browser agent - links and existing data do the job

**Constraints for /plan**
- **Purpose:** personal learning and CV project, not a commercial product.
- **Time:** one person, 1-2 hours a day for two weeks (about 14-28 hours). Coding agents may work overnight against pass/fail checks agreed beforehand.
- **AI cost:** all AI in the project runs locally, with no paid AI calls in the app or in its agent pipeline.
- **Agents:** run offline only. Their saved output must work without them.
- **Hardware:** 16 GB RAM and a 4 GB GPU.
- **Cloud:** at most 200 USD of AWS spending in total, with no costly always-on services.
- **Honest testing:** success is measured against known outcomes, not only an AI's opinion. Final test data stays hidden from the coding agents.
- **Data terms:** credit the Open Repair Alliance and share adapted data under the same licence (CC BY-SA 4.0). Do not train AI on iFixit content; link to it instead. Link to the London repair map rather than copying it.
- **Keep it simple:** semantic search must beat keyword search, and the agent pipeline must beat a single AI call. Otherwise use the simpler option.
- **Preferences:** LangGraph for the multi-agent pipeline. Docker, Kubernetes, Terraform, AWS, Redis, Postgres and GitHub Actions only where they fit.

## Delivery Milestones
<!-- Business outcomes, not engineering tasks. /plan turns each into a plan. -->
<!-- Status: pending | in-progress | complete -->

| # | Milestone | Outcome | Status | Plan |
|---|---|---|---|---|
| 1 | See the real odds | Someone picks one of five items and sees how often it was fixed and why repairs failed | pending | - |
| 2 | Describe it in your own words | Someone types a fault and sees odds from similar repairs, or "not enough data" (**MVP complete**) | pending | - |
| 3 | Advice you can trust | Someone sees what usually worked, backed by real records. Advice that fails its checks is never shown. **Agents start here.** | pending | - |
| 4 | Open to everyone | Anyone can use it online and see how accurate it is, including which agent mistakes were caught | pending | - |
| 5 | Tested with real owners | Users see whether the odds hold up for ordinary owners | pending | - |
| 6 | Find help nearby | Someone finds suitable London repair shops by type | pending | - |
| 7 | Beyond London | People across the UK get relevant results and local links | pending | - |

Milestones 1-4 are the two-week goal. If time runs short, finish 1, 2 and 4 before 3. Milestones 5-7 come afterwards, and 6 and 7 go ahead only if the earlier results support them.

## Open Questions
- [ ] Do people care about the odds, or only the price? If only the price, rethink the project. Check first by asking 15-20 people about the last thing they had break.
- [ ] Can outcome clues be removed from old repair notes well enough for fair training and testing?
- [ ] Does semantic search beat keyword search on these faults?
- [ ] Do records from other countries improve results for UK items?
- [ ] How many owner descriptions are needed to detect a real improvement?
- [ ] Is a small local model good and fast enough to write and check advice on this PC?
- [ ] Should "repairable but not fixed" count as a success? Current plan: show it separately.
- [ ] Which source of repair shop data allows reuse?

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Repair notes reveal the outcome, making results look better than they are | High (already seen: notes containing "resoldered" were 97% fixed) | High - false accuracy claims | Remove outcome clues, test on newer records, and report owner results separately |
| People care about price, not odds | Medium | High - weak reason to use it | Ask 15-20 people early and stop or rethink if the odds don't matter |
| Community repair results don't match ordinary owners' results | Medium | High - misleading odds | Say where the odds come from, then check with real owners |
| **Agent failure:** the writer invents a fix that isn't in the records | High | High - users get false advice | Every claim must point to real records. Unsupported advice is rejected and only the odds are shown. |
| **Agent failure:** unsafe advice is approved, such as opening a mains-powered item | Medium | Very high - injury | Fixed safety rules block risky topics whatever the agents decide. A person reviews advice before release. |
| **Agent failure:** the checker approves the writer's mistakes, or both get stuck retrying | Medium | Medium - bad advice or no output | Plant known errors to measure what gets through, limit retries, and fall back to showing only the odds |
| The small local model is too weak or slow | Medium | Medium - little usable advice | Start with a small batch. The app still works without advice. |
| Two weeks is not enough | Medium | Medium - unfinished project | Complete the MVP first and drop the agent milestone before the public launch |

---
*Status: DRAFT - requirements only. Implementation planning pending via /plan.*
