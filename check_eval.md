# Evaluation

Cases: 37; FAIL 32, PASS 4, REVIEW 1

FAIL = a code check failed. REVIEW = code checks passed but the LLM judge raised a concern.
Allocation match against worked plans: 4/37

| case_id | verdict | reason | steps |
| --- | --- | --- | --- |
| case_01 | PASS | The plan correctly allocates the $180 budget based on cap limits and pending statuses, explains the pending Seattle text result, and proposes a valid single opening-shot creative test with timestamps supported by the retrieved data. | get_brief > query_performance > get_comparisons > get_creative > get_creative > get_video_segments > get_creative > allocate > submit_plan > submit_plan > submit_plan |
| case_02 | FAIL | missing output row or trace |  |
| case_03 | FAIL | missing output row or trace |  |
| case_04 | FAIL | missing output row or trace |  |
| case_05 | FAIL | missing output row or trace |  |
| case_06 | FAIL | missing output row or trace |  |
| case_07 | FAIL | missing output row or trace |  |
| case_08 | FAIL | missing output row or trace |  |
| case_09 | FAIL | missing output row or trace |  |
| case_10 | FAIL | missing output row or trace |  |
| case_11 | FAIL | missing output row or trace |  |
| case_12 | FAIL | missing output row or trace |  |
| case_13 | FAIL | missing output row or trace |  |
| case_14 | FAIL | missing output row or trace |  |
| case_15 | FAIL | missing output row or trace |  |
| case_16 | FAIL | missing output row or trace |  |
| case_17 | FAIL | missing output row or trace |  |
| case_18 | FAIL | missing output row or trace |  |
| case_19 | FAIL | missing output row or trace |  |
| case_20 | FAIL | missing output row or trace |  |
| case_21 | FAIL | missing output row or trace |  |
| case_22 | FAIL | missing output row or trace |  |
| case_23 | FAIL | missing output row or trace |  |
| case_24 | FAIL | missing output row or trace |  |
| case_25 | REVIEW | The response accurately applies the policy excluding ad_113 on scope_94, reserves $0 spend, and correctly calculates the revised verification rate of 92.0%. / policy changed allocation: West Coast reviewer treats result exactly at quality floor (94%) as a rejection, causing ad_113 to fail the secondary limit. | get_brief > query_performance > allocate > compute > allocate > submit_plan |
| case_26 | FAIL | missing output row or trace |  |
| case_27 | FAIL | missing output row or trace |  |
| case_28 | FAIL | missing output row or trace |  |
| case_29 | FAIL | missing output row or trace |  |
| case_30 | PASS | The plan correctly books eligible ads in both requested regions within scope caps, identifies a valid contrasting pair, and sets up a clean single-variable copy test with clear decision rules. | get_brief > query_performance > get_creative > get_creative > get_creative > get_creative > get_comparisons > allocate > submit_plan |
| case_31 | FAIL | missing output row or trace |  |
| case_32 | PASS | The plan accurately identifies the 6-order difference between arms at equal spend, selects ad_102 for the $40 budget, and proposes a valid single-variable follow-up test to isolate the single-cup framing claim. | get_brief > query_performance > get_comparisons > get_creative > get_creative > allocate > compute > submit_plan |
| case_33 | FAIL | missing output row or trace |  |
| case_34 | FAIL | missing output row or trace |  |
| case_35 | FAIL | missing output row or trace |  |
| case_636 | PASS | The plan correctly allocates $90 to ad_139 up to its rollout limit, proposes a controlled test of the verification sentence, and accurately reports $10 of room remaining above the $50 experiment minimum. | get_brief > query_performance > get_creative > get_creative > compute > get_comparisons > get_peer_ads > allocate > submit_plan |
| case_637 | FAIL | missing output row or trace |  |


# OLD (BEFORE FIX)

# Evaluation

Cases: 37; FAIL 32, PASS 5

FAIL = a code check failed. REVIEW = code checks passed but the LLM judge raised a concern.
Allocation match against worked plans: 5/37

| case_id | verdict | reason | steps |
| --- | --- | --- | --- |
| case_01 | PASS | All allocations, constraints, and timestamps accurately reflect the retrieved evidence and campaign requirements. | get_brief > query_performance > get_comparisons > get_creative > get_creative > get_video_segments > allocate > estimate_test > estimate_test > submit_plan |
| case_02 | FAIL | missing output row or trace |  |
| case_03 | FAIL | missing output row or trace |  |
| case_04 | FAIL | missing output row or trace |  |
| case_05 | FAIL | missing output row or trace |  |
| case_06 | FAIL | missing output row or trace |  |
| case_07 | FAIL | missing output row or trace |  |
| case_08 | FAIL | missing output row or trace |  |
| case_09 | FAIL | missing output row or trace |  |
| case_10 | FAIL | missing output row or trace |  |
| case_11 | FAIL | missing output row or trace |  |
| case_12 | FAIL | missing output row or trace |  |
| case_13 | FAIL | missing output row or trace |  |
| case_14 | FAIL | missing output row or trace |  |
| case_15 | FAIL | missing output row or trace |  |
| case_16 | FAIL | missing output row or trace |  |
| case_17 | FAIL | missing output row or trace |  |
| case_18 | FAIL | missing output row or trace |  |
| case_19 | FAIL | missing output row or trace |  |
| case_20 | FAIL | missing output row or trace |  |
| case_21 | FAIL | missing output row or trace |  |
| case_22 | FAIL | missing output row or trace |  |
| case_23 | FAIL | missing output row or trace |  |
| case_24 | FAIL | missing output row or trace |  |
| case_25 | PASS | The plan accurately applies the instructions regarding the West Coast reviewer, recalculates the verification rate to 92.0% when one verified project fails, and reserves the supported spend of $65.0. | get_brief > query_performance > allocate > compute > get_comparisons > submit_plan |
| case_26 | FAIL | missing output row or trace |  |
| case_27 | FAIL | missing output row or trace |  |
| case_28 | FAIL | missing output row or trace |  |
| case_29 | FAIL | missing output row or trace |  |
| case_30 | PASS | The marketing plan successfully addresses all prompt requirements, adheres to budget and secondary limits, and correctly grounds its allocations and comparisons in the retrieved evidence. | get_brief > query_performance > get_creative > get_creative > get_creative > get_creative > get_peer_ads > get_comparisons > allocate > estimate_test > estimate_test > submit_plan > get_deliveries > submit_plan |
| case_31 | FAIL | missing output row or trace |  |
| case_32 | PASS | All parts of the prompt are accurately answered and supported by the retrieved evidence. | get_brief > query_performance > get_comparisons > get_creative > get_creative > compute > allocate > estimate_test > estimate_test > submit_plan |
| case_33 | FAIL | missing output row or trace |  |
| case_34 | FAIL | missing output row or trace |  |
| case_35 | FAIL | missing output row or trace |  |
| case_636 | PASS | The plan accurately follows the rollout cap for ad_139, correctly designs the verification sentence test, and properly calculates the remaining budget. | get_brief > query_performance > get_creative > get_creative > get_comparisons > get_peer_ads > estimate_test > allocate > compute > submit_plan |
| case_637 | FAIL | missing output row or trace |  |
