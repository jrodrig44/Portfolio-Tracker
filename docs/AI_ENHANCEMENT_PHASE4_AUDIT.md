# AI enhancement Phase 4 audit

Reviewed enhancement Phases 1, 1A, 2 and 3 completion/contract documentation before implementation. Version remains 2.3.0 under development. Phase 3 changes already present in the workspace are preserved.

| Area | Finding | Focused improvement |
| --- | --- | --- |
| NiceGUI AI tab | One long Markdown report, no holding filters or fifteen-section navigation. | Reuse cards, expansion, tables and ECharts; executive open first; other details lazy. |
| Manual execution | Global toolbar, worker orchestration and duplicate locks already present. | Preserve admission and single request; show elapsed stage and safe categorized failure. |
| Snapshot context | Enhanced evidence captures numerical tables, inventory and profile. Full Phase 2 detail remains local during capture but is not persisted for rich historical presentation. | Persist an allowlisted display-only sidecar; never add it to prompts. Older records use captured bundle only. |
| Tab evidence | Analysis/Insights/Health independently revalidate. | Keep their semantics and original financial scores; present interpretations separately. |
| History | Latest saved snapshot plus immutable history table; read-time source checks already implemented. | Add read-only history selection; no migration or historical rewrites. |
| Markdown download | Regenerates saved evidence-safe content but generic filename and little metadata. | Shared snapshot export with title, timestamps, profile, methods, numerical tables and safe escaping. |
| Comprehensive reports | Existing JSON/Markdown include detailed Phase 2 data and cached enrichment; Holdings CSV separate. | Preserve data contracts and exclude AI display sidecars from context construction. |
| Diagnostics | Daily per-process structured logs, stages and request-size estimates; estimates visible outside disclosure. | Allowlist diagnostic fields, precise timings, persistence/export outcomes, hidden technical panel. Preserve rotation. |
| Desktop/mobile | Shared responsive classes and bounded rich output; AI report lacks progressive disclosure. | Bounded tables, responsive charts, wrapping controls, persistent expansion/filter choices and isolated synthetic viewport checks. |
| Safety | Model fields sanitized by Phase 3; old Markdown and model-supplied URLs require conservative display/export treatment. | Disable active links/HTML, sanitize export metadata, preserve untrusted-content boundary and final prompt redaction. |

No financial formula, selected provider/model, request limit, research flag, market worker, launcher or Task Scheduler change is needed. Only synthetic isolated instances on separate ports will be used for browser checks; production and port 8773 are excluded.
