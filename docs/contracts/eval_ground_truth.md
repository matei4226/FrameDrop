# Evaluation against ground_truth.json (signal-ingest-agent, 2026-12-12)

Tool: `python -m signals.eval_gt --source src1|src2 --moments <file> [--write-sets <file>]` (run from `services/worker`).
"v1" = current `moments.json` (unchanged). "v2" = `moments_v2.json` (new logic, new files only; swap needs CTO approval).

## h:mm assumption check (src1)
Consistent with h:mm, not mm:ss. Stream is 36904 s (10 h 15 m) and the last set ends at 34800 s = 9:40, matching the note "~9:40". Independent evidence: mean chat rate in the 5 min before vs after each set start rises at 9 of 10 starts (e.g. Vanilla 0.80 -> 1.33 msg/s, ApolloRed1 0.81 -> 1.65, Alex Velea 0.57 -> 1.74, Albert NBN 3.12 -> 5.84; only Minelli dips 0.67 -> 0.63) and falls after 7 of 10 ends (e.g. Xaviersobased 3.85 -> 0.72, ApolloRed1 1.60 -> 0.65; Alex Velea and Albert NBN rise, Nemzzz is flat). Audio loudness shifts are weaker (music is loud everywhere). Chat also chants the artist name at set starts (e.g. "VANILLAAAAA", "W XAVIERRRRRR").

## src1 (20 moments each, peak_sec used for membership)
| metric | v1 | v2 |
|---|---|---|
| moments with peak inside a listed set | 15 / 20 (75%) | 12 / 20 (60%) |
| outside a set but within 300 s of one | 2 | 2 |
| sets covered (>=1 moment) | 5 / 10 | 7 / 10 |
| max moments in one set | 7 (Xaviersobased) | 3 |
| context_summary "top chat" uninformative (e.g. WWWWW, single-letter, GOATED) | 13 / 20 | 0 / 20 |

Per set (v1 -> v2): Vanilla 2 -> 2, ApolloRed1 0 -> 0, Prettifun 0 -> 1, Erika Isac 0 -> 0, Minelli 0 -> 1, Alex Velea 0 -> 0, Xaviersobased 7 -> 3, Nemzzz 2 -> 3, Albert NBN / Beto 2 -> 1, IDK 2 -> 1.
Uncovered in v2: ApolloRed1, Erika Isac, Alex Velea. The listed sets cover 62.8% of the stream, so ~12.6 of 20 moments would fall in a set by chance; v1's 15 was only mildly above chance, v2's 12 is at chance but spread over 7 sets instead of 5.

Caveat on "inside" precision: the reference list looks incomplete. v2 moments outside every set cluster at 26225 s and 26516 s (7:17-7:22, in the 5.9-7.5 h gap) and 36279 s and 36497 s (10:04-10:08, after the last listed set; chat: "Do yall know when cart performs?", "A MAI FOST CARTI?", "BA CANTA IN ALTI ZI CARTI WOW"), plus 14659 s / 14792 s which are 19 s and 152 s after Alex Velea's listed end (announcer speech, crowd). These are probably unlisted performances or set-boundary applause, so in-set precision is a lower bound. The first moment (25 s) is the pre-show chant "VANILLAAAAA" before the listed 600 s start.
The `set` field lives only in `storage/ingest/src1/moments_v2_sets.json` (`[{moment_id, set}]`, null if outside every set); `moments*.json` keep the frozen contract.

## src2 (reference attention window 60-90 s)
| | v1 | v2 |
|---|---|---|
| moments | 1 | 2 |
| src2_m001 | peak 153.5 s (window 135.9-164.0): 63.5 s from the window, 0 s overlap | peak 57.5 s (window 39.2-79.5): 2.5 s from the window, 19.5 s overlap |
| src2_m002 | - | peak 153.5 s (same as v1), hype_score 0.90 vs 0.66 for m001 |

So v2 finds the reference window but still ranks the final stinger higher by hype_score (0.90 vs 0.66); with `max_moments` kept, consumers sorting by hype_score will still see the ending first. I did not tune further to avoid overfitting a single 164 s clip.

## Why src2 peaked at 153.5 s (diagnosis) and what changed (all generic, no ground-truth constants)
Cause, from the per-10 s signal table: the trailer's last ~20 s (title stinger, 140-163 s) is the loudest and bassiest part, so rms/bass/crowd z-scores reach 0.7-0.8 together, giving audio_text ~0.59, while social stayed <= 0.30 because (a) `boost` was identically zero but still consumed 15% of the chat weight, (b) the 55 comment timestamp refs (clustered at 57-58 s x12, 76-83 s x9, 100 s) only had 15% weight inside social, and (c) the continuous voice-over made `asr_density` high for 36% of the clip (texture, not an event). Not saturation of the clamp: normalization was fine, music was simply the dominant modality.
Changes in `signals/scoring.py` / `detect.py`:
1. Dead components (max < 0.05, e.g. boost with no super-chats) are dropped and weights renormalized instead of diluting the channel.
2. Sustained signals are down-weighted by `eventness` (weight x 0.2..1 depending on the fraction of seconds above 0.5; > 36% -> 0.2): continuous music/speech is texture.
3. Comment timestamp refs get a larger nominal weight (0.40 of social) scaled by evidence `min(1, n_refs/30)`: src2 (55 refs) full weight, src1 (12 refs) 0.4.
4. Per-source channel normalization: social and audio_text are each scaled by their own p99 (floor 0.2) before the 0.5/0.5 mix.
5. Peak threshold percentile relaxes for short sources (`min(95, 100 - 3000/n)`): 164 s clip uses p82 instead of p95 so more than one contiguous second can pass.
6. Temporal spread for long sources (> 1 h): at most 2 moments per 30 min bin (`spread_bin_sec`, `spread_cap`), applied inside NMS.
7. context_summary / chat_slice: spam score (repeated characters, <= 3 chars, single repeated token), near-duplicate collapse (one message per normalized text), top message = best-ranked informative message (>= 2 words or >= 10 chars) with fallback.

## Status: v2 promoted to canonical (CTO decision, 2026-12-12)
The v2 files below were copied over the canonical names after backing up the old ones as `*_v1.json` (`moments_v1.json`, `transcript_v1.json`, `signals_v1.json`, `chat_slice_<id>_v1.json`). Promotion was verified byte-identical (SHA-256) before the `_v2` duplicates were deleted. `moments_v2_sets.json` was renamed to `moments_sets.json` (src1 only). Moment ids changed meaning; `storage/ingest/<src>/id_map_v1_to_v2.json` maps each v1 id to the v2 moment with the largest time overlap (null = no overlap, 9 of 20 for src1; src2: v1 m001 -> v2 m002). `asr_stats_transcript_v2.json` (src1) is kept as a stats record, not a duplicate. Everywhere below, "v2" file names refer to the state before this rename: read them as the canonical names.
Also added: comment `ts_refs` values that are non-numeric/NaN/inf are skipped in `comment_buckets` and sanitized in `detect_moments` (unit test `test_bad_comment_ts_refs_skipped`; 15 tests pass).

Transcript fix (QA, 20:27): `transcript.json` for src1 had segment starts going backwards (overlapping ASR chunk caches merged without ownership). `asr.merge_chunks` now assigns each segment to the covering chunk with the nearest centre, rescues words only a non-owner chunk produced, sorts by start, drops residual duplicate leading words and splits segments > 30 s at word gaps; `asr.rebuild_transcript` re-merges `asr_chunks/` without running ASR. Old file kept as `transcript_presort.json`. `moments.json` was not touched (sha unchanged) and `signals.json` still reflects the pre-fix transcript (asr_density/key_line counted duplicated words in overlap regions; re-run detect to refresh if wanted).

## Files (as created before promotion)
`storage/ingest/src1/{moments_v2.json, moments_v2_sets.json, signals_v2.json, transcript_v2.json, chat_slice_<id>_v2.json x20, asr_stats_transcript_v2.json}` and `storage/ingest/src2/{moments_v2.json, signals_v2.json, transcript_v2.json, chat_slice_src2_m00{1,2}_v2.json}`. Canonical files (`moments.json`, `transcript.json`, `signals.json`, `chat_slice_<id>.json`) were not modified.
Note: `transcript_v2.json` for src1 covers the union of cached ASR chunks (v1 windows + any new), so it is a superset of `transcript.json`. v2 reused the v1 ASR windows (candidates come from the non-ASR score), so no new ASR was needed beyond the first v2 run (RTF 0.051, 24 new chunks, 2833 s).
Reproduce: `python -m signals detect --source src1 --suffix _v2` (with `ASR_MODE=candidates`), `... --source src2 --suffix _v2` (`ASR_MODE=full`).
