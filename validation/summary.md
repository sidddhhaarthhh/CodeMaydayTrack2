# Validation Summary

| Metric | Value |
| --- | --- |
| Plans generated | 20 |
| Plans accepted | 20 |
| Plans rejected | 0 |
| Determinism check (JSON + PNG SHA-256) | PASS |
| Mutation check (rule sensitivity) | PASS |
| Negative controls (4/4 corrupted plans rejected) | PASS |

## Rejection Reasons

No rejections in normal generation — 100% of generated plans passed all validation gates.

## Negative Controls

Each negative control starts from a valid compliant plan, applies a deliberate corruption without updating stored ground truth or intended violations, and verifies that the validator rejects it:

| Plan ID | Corruption | Expected Violation | Status | Rejection Reasons |
| --- | --- | --- | --- | --- |
| `neg_01_door_swing` | Flipped exit door D_EX1 swing inward against egress | `DOOR_SWING_OBSTRUCTION` | REJECTED | `truth_mismatch, injection_mismatch(intended=[],detected=['DOOR_SWING_OBSTRUCTION'])` |
| `neg_02_corridor_width` | Shortened corridor C1 clear width to 24 in (< 44 in) | `CLEARANCE_WIDTH` | REJECTED | `truth_mismatch, injection_mismatch(intended=[],detected=['CLEARANCE_WIDTH'])` |
| `neg_03_remove_second_exit` | Removed second exit door D_R1_2 from Room R1 (requires_two_exits=True) | `DEAD_END` | REJECTED | `truth_mismatch, injection_mismatch(intended=[],detected=['DEAD_END'])` |
| `neg_04_travel_distance` | Moved exit door D_EX1 past max_travel_distance_ft (200 ft) | `TRAVEL_DISTANCE` | REJECTED | `truth_mismatch, injection_mismatch(intended=[],detected=['TRAVEL_DISTANCE'])` |
