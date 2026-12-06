# EPISTEME AI — seven-slide hackathon submission outline

**Status:** Content and evidence references drafted. Not a final visual deck: live app screenshots could not be recaptured in this environment. The only checked-in image, [`screen.png`](../stitch_episteme_ai_researchgraph/screen.png), is the Stitch design reference and must be labeled as such if used.

## Slide 1 — Research that keeps its evidence attached

- **Story:** EPISTEME AI turns scattered papers, questions, and experiments into a reviewable research graph.
- **Visual:** Capture the current workspace shell with one demo research question, paper, and dataset visible.
- **Evidence:** [UI audit](../docs/ui-audit.md), [architecture](../architecture.md).

## Slide 2 — Start with a question, map the connections

- **Story:** Researchers add typed nodes and explainable relationships; the graph, list, positions, and saved views persist per workspace.
- **Visual:** Capture the actual Graph canvas plus the selected-node inspector. Use the Stitch image only as a design reference.
- **Evidence:** `test_graph_positions_typed_edges_workspace_scope_and_cleanup` in `backend/tests/test_auth_workspaces.py`.

## Slide 3 — Evidence stays locatable

- **Story:** A source upload becomes page-numbered passages; search can open the exact excerpt, while dataset versions retain fingerprints.
- **Visual:** Capture a real uploaded PDF passage with its page number and a CSV version inspector.
- **Evidence:** `test_source_upload_extraction_search_retry_csv_fingerprint_and_scope` in `backend/tests/test_auth_workspaces.py`; [Phase 03 workflow](../README.md).

## Slide 4 — Suggestions remain proposals

- **Story:** The demo research agent cites stored excerpts and proposes links for a researcher to accept, edit, or dismiss. Fixture-based AI outputs are explicitly labeled.
- **Visual:** Capture Activity with a cited proposal and its human decision controls.
- **Evidence:** `test_agent_review_citations_proposal_decisions_and_failure_states` in `backend/tests/test_auth_workspaces.py`; [provider boundary](../architecture.md).

## Slide 5 — Approval before CPU experiments

- **Story:** The experiment card freezes the question, dataset version, fingerprint, and configuration before an owner/editor approves execution.
- **Visual:** Capture the exact proposal review, then a succeeded result with metric card and plot.
- **Measured demo result:** 120 deterministic synthetic rows, K-means k=3, seed 17; silhouette **0.8162**, Calinski–Harabasz **1062.9277**, Davies–Bouldin **0.2497**. These scores describe the synthetic fixture only.
- **Evidence:** `test_approved_run_executes_real_metrics_plot_and_recovers_expired_worker` and local `execute_clustering` run; [experiment execution](../backend/app/experiment_execution.py).

## Slide 6 — Decisions and outputs form a trail

- **Story:** Search, Activity, saved views, report snapshots, and revocable sharing keep review decisions linked to exact workspace objects.
- **Visual:** Capture an Activity run trace and the generated Markdown export preview (omit account emails and private excerpts).
- **Evidence:** `test_search_saved_views_and_activity_object_links`; `test_report_snapshots_preserve_selected_data_and_revoke_public_access`; [Phase 09](../README.md).

## Slide 7 — What is verified, and what is next

- **Story:** 18 frontend tests and 12 backend integration tests pass; the release frontend build and Compose configuration parse. Live PostgreSQL, Docker image/runtime, deployed browser journey, and a screenshot-backed presentation remain blocked by this environment's unavailable Docker engine/browser runtime. The deliverable is a browser app; no native desktop package exists.
- **Visual:** Use a verified-test summary beside the release architecture diagram. Label all SQLite and synthetic-fixture results.
- **Evidence:** [Release matrix and blockers](../progress.md); [release architecture](../architecture.md).

## Capture checklist before presenting

Capture current-app screenshots for Slides 1–6 after the release stack is running. Use the explicit demo workspace and synthetic dataset; crop or redact emails, session details, and private passages. Confirm run state is `succeeded` before capturing metrics. Replace this outline with the seven-slide visual deck only after those screenshots are present and checked against the saved results.
