# syntaxis_schemas (v0.2.3)

Pydantic v2 contracts shared by api / worker / web. Source of truth = `syntaxis_schemas/models.py`;
JSON Schemas in `jsonschema/` (regenerate: `python packages/schemas/scripts/export_jsonschema.py`).

Install: `pip install -e packages/schemas`. Check goldens: `python packages/schemas/scripts/validate_golden.py`.

## Additive-only rule
- Allowed: new optional fields (with defaults), new models, new enum members at consumers' risk-reviewed time, new routes.
- Forbidden without `cto-lead` approval: rename/remove fields, change types, change sort/filter semantics.
- Models set `extra="allow"`, so newer producers do not break older consumers.
- Every change: bump version below, regenerate JSON Schemas, flag `qa-smoke-agent`.

## Changelog
- 0.2.3: TikTokStatus public view is {configured, connected, auto_draft, paused, queue}; account/last_uploads/pause_reason/backoff_until only with a valid X-Admin-Token (absent otherwise; last_uploads now optional).
- 0.2.2: TikTokStatus.queue/paused/pause_reason/backoff_until, TikTokQueue, TikTokUploadOut.attempts (additive).
- 0.2.1: SubmissionCreate/SubmissionOut, SourceStage + SourceOut.stages (additive).
- 0.2.0: MomentAnalysis (+ Analysis* / Crowd* sub-models), ClipOut.analysis_url, TikTokStatus/TikTokUploadOut/TikTokDraftOut/TikTokAccount (all additive).
- 0.1.1: ClipOut.preview_url, ClipOut.signal_breakdown, OptimizerRunIn.include_demo (all optional).
- 0.1.0: initial (Moment, Variant(s), ClipManifest, ChatMessage/Slice, Transcript, Meta, API models).
