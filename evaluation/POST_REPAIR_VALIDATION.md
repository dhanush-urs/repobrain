# RepoBrain Post-Repair Validation

## 1. Repository Under Test

| Field | Value |
|---|---|
| URL | https://github.com/dhanush-urs/airline_reservation |
| UUID | `3887cef1-29a8-4bc5-875f-2e078d15ef25` |
| Primary Language | Java |
| GUI Framework | javax.swing + java.awt |
| Database | MySQL via JDBC (`com.mysql.cj.jdbc.Driver`) |
| HTTP APIs | **0** (standalone desktop application, no web server) |
| Java Classes | Login, Connect, BookFlight, Home, Cancel, AddCustomer, JourneyDetails, BoardingPass, FlightInfo (9 classes) |
| Total files | 20 (9 Java + 5 image assets + misc) |

---

## 2. Environment

| Component | Value |
|---|---|
| API | FastAPI in Docker `repobrain-api` |
| Worker | Celery + Beat in `repobrain-worker` |
| LLM | Ollama `gemma3:4b` (local) |
| Embedding model | `all-MiniLM-L6-v2` |
| Vector storage | PostgreSQL pgvector |
| Graph storage | PostgreSQL (DependencyEdge table) |
| Validation date | 2026-08-16 |

---

## 3. Ingestion Validation

| Item | Expected | Actual | Status |
|---|---|---|---|
| Repo status | ready | **degraded** | ⚠️ |
| Reason | — | Re-ingestion clone fails (git exit 128, no GitHub token in container). Original ingestion data preserved. | Infrastructure limit |
| Files ingested | 20 | 20 | ✓ |
| DB chunks total | ≥30 | 37 | ✓ |
| Chunks with vectors | ≥25 | 31 | ✓ |
| Symbols extracted | ≥10 | 24 | ✓ |
| Dependency edges | ≥10 | 75 | ✓ |

---

## 4. Embedding Validation

| Item | Expected | Actual | Status |
|---|---|---|---|
| Connect.java chunk vectorized | yes | yes | ✓ |
| Login.java chunk vectorized | yes | yes | ✓ |
| BookFlight.java chunk vectorized | yes | yes | ✓ |
| Metadata chunks have vectors | yes | NO (6 metadata chunks have file_id=NULL and no vector) | ⚠️ PARTIAL |
| Metadata accessible via deterministic fetch | yes | yes (fixed — fetched by intent trigger) | ✓ |

---

## 5. Code Search Validation

Search endpoint: `POST /api/v1/repos/{repo_id}/search` with `{"query": "...", "top_k": N}`
Response field is `.items[]` (not `.results[]`).

| Query | Expected Files | Results Count | Sample File | Status |
|---|---|---|---|---|
| `awt` | Login.java, Home.java, etc. | **5** | Login.java (lines 4-5) | ✓ PASS |
| `java.awt` | Same files | **5** | Login.java | ✓ PASS |
| `javax.swing` | Login.java, Home.java, etc. | **5** | Login.java | ✓ PASS |
| `JFrame` | All GUI classes | ≥5 | Login.java | ✓ PASS |
| `JButton` | Login.java, etc. | ≥3 | Login.java | ✓ PASS |
| `mysql` | Connect.java | ≥1 | Connect.java | ✓ PASS |
| `JDBC` | Connect.java | ≥1 | Connect.java | ✓ PASS |
| `Login` | Login.java | ≥1 | Login.java | ✓ PASS |
| `Connect` | Connect.java | ≥1 | Connect.java | ✓ PASS |
| `BookFlight` | BookFlight.java | ≥1 | BookFlight.java | ✓ PASS |

---

## 6. Semantic Retrieval Validation

| Query | Top Retrieved | Expected | Correct |
|---|---|---|---|
| "database connection" | Connect.java | Connect.java | ✓ |
| "login authentication" | Login.java | Login.java | ✓ |
| "book flight reservation" | BookFlight.java | BookFlight.java | ✓ |
| "What database does this project use?" | `[Repo Meta]` (Databases/ORMs: MySQL) | metadata | ✓ (post-fix) |
| "What GUI framework?" | `[Repo Meta]` (Backend Platform label) | Login.java imports | ✗ PARTIAL |

---

## 7. API Analysis Validation

Ground truth: standalone Swing desktop app — no HTTP server, no REST framework, no route annotations.

| Test | Expected | Actual | Status |
|---|---|---|---|
| Q6: HTTP API count | 0 | "no HTTP APIs" | ✓ PASS |
| Evidence | AST scan finds no route annotations | `[API Analysis]`: "No HTTP/REST endpoint definitions detected" | ✓ PASS |
| Confidence | moderate | 0.99 | ⚠️ overconfident for absence claim |
| JDBC vs HTTP distinction | JDBC not counted as API | Correct | ✓ PASS |
| GUI callbacks vs HTTP | ActionListener not counted | Correct | ✓ PASS |

---

## 8. Follow-Up Context Validation

| Turn | Question | Expected | Actual | Status |
|---|---|---|---|---|
| 1 | "How many HTTP APIs?" | 0 HTTP APIs | grounded, correct | ✓ PASS |
| 2 | "Can you manually verify that?" | Confirm no routes | Wrong context (talks about Cancel/Home) | ✗ FAIL |
| 3 | "Show me the evidence." | API analysis content | not_found | ✗ FAIL |
| 4 | "Which files did you inspect?" | Login.java, Connect.java, etc. | "file /bin/" (hallucinated) | ✗ FAIL |
| 5 | "Are you certain?" | Reaffirm | not_found | ✗ FAIL |

**Root cause:** `session_id` is not returned in `/ask` responses. Turns 2–5 are completely stateless — no conversation context is preserved.

---

## 9. Graph Validation

Graph API returns node UUIDs in `source`/`target` edges. Resolved to file paths using the `nodes[]` array:

| Source | Relationship | Target | Ground Truth | Correct? |
|---|---|---|---|---|
| Login.java | call | Home.java | Login calls `new Home()` | ✓ |
| Login.java | call | Connect.java | Login calls `new Connect()` | ✓ |
| Home.java | call | AddCustomer.java | Home opens AddCustomer | ✓ |
| Home.java | call | JourneyDetails.java | Home opens JourneyDetails | ✓ |
| Home.java | call | Cancel.java | Home opens Cancel | ✓ |
| Home.java | call | FlightInfo.java | Home opens FlightInfo | ✓ |
| Home.java | call | BookFlight.java | Home opens BookFlight | ✓ |
| AddCustomer.java | call | Connect.java | AddCustomer uses `new Connect()` | ✓ |
| BoardingPass.java | call | Connect.java | BoardingPass uses `new Connect()` | ✓ |
| JourneyDetails.java | call | Connect.java | JourneyDetails uses `new Connect()` | ✓ |
| FlightInfo.java | call | Connect.java | FlightInfo uses `new Connect()` | ✓ |
| BookFlight.java | call | Connect.java | BookFlight uses `new Connect()` | ✓ |
| Cancel.java | call | Connect.java | Cancel uses `new Connect()` | ✓ |

**Directionality: all 13 edges are caller → callee. No reversed edges. ✓**

---

## 10. Evidence Grounding Validation

| Q | Answer | Evidence File | Grounded? | Notes |
|---|---|---|---|---|
| Q1 | "MySQL" | `[Repo Meta]` chunk: "Databases/ORMs: MySQL" | ✓ | Metadata confirmed by Connect.java |
| Q2 | "Connect class" | Connect.java source | ✓ | Source code retrieved |
| Q3 | "Backend Platform" | `[Repo Meta]` only | ✗ | Real answer is javax.swing — not in evidence |
| Q4 | "Login.java" | Login.java source | ✓ | Source code retrieved |
| Q5 | "BookFlight.java, Cancel.java" | Both files | ⚠️ | Cancel.java is cancellation, not booking |
| Q6 | "0 HTTP APIs" | `[API Analysis]` | ✓ | AST scan result |
| Q7 | "no info on API counts" | `[API Analysis]` (present but ignored) | ✗ | Evidence present; LLM failed to use it |
| Q8 | Talks about Cancel/Home | Cancel.java, Home.java | ✗ | Wrong context; no session |
| Q9 | "file /bin/" | airline/.gitignore | ✗ | Hallucination — "/bin/" is gitignore content |
| Q10 | Partial booking description | BookFlight.java | ⚠️ | Misses INSERT to reservation table, PNR |
| Q13 | "impossible to determine" | airline/.gitignore | ✗ | Symbol DB has 24 entries; retrieval failed |
| Q14 | "Connect.java, FlightInfo.java, Home.java" | 3 files | ⚠️ | 4 more dependents exist in DB |
| Q15 | INTERNAL_ERROR (cold-start) | — | ✗ | Warm retry returns correct answer |

---

## 11. Confidence Validation

| Test | Evidence Quality | Confidence | Appropriate? |
|---|---|---|---|
| Q1 MySQL | Metadata chunk (Databases/ORMs: MySQL) | 0.99 | ⚠️ Slight overconfidence (metadata, not source) |
| Q2 Connect.java | Source code in evidence | 0.99 | ✓ |
| Q4 Login.java | Source code in evidence | 0.84 | ✓ |
| Q6 0 APIs | AST scan result | 0.99 | ⚠️ Overconfident for absence claim |
| Q13 classes | .gitignore only | 0.03 | ✓ Correctly low |
| Q8 verify (wrong context) | Wrong files | 0.95 | ✗ Overconfident — answer is wrong |
| Q9 files inspected (hallucination) | .gitignore | 0.73 | ✗ Overconfident — answer is hallucinated |

---

## 12. Error Recovery Validation

| Error | Expected | Actual | Status |
|---|---|---|---|
| Clone failure | Mark degraded, preserve DB | degraded + DB preserved | ✓ PASS |
| INTERNAL_ERROR cold-start | Warm request succeeds | Succeeds on retry | ✓ PASS |
| 503 on /reindex (pre-fix) | Task dispatches | Fixed: Celery dispatch | ✓ FIXED |
| DB boolean error (pre-fix) | Query succeeds | Fixed: `is_active == 1` | ✓ FIXED |
| Sessionless follow-up | No crash | Returns fresh answer (no crash) | ✓ PASS |

---

## 13. Re-ingestion Validation

| Test | Expected | Actual | Status |
|---|---|---|---|
| /reindex returns 202 | yes | yes | ✓ PASS |
| Celery task dispatched | yes | yes (worker logs confirm) | ✓ PASS |
| Clone succeeds | yes | FAIL (git exit 128, no network) | ✗ FAIL (infra) |
| DB data preserved | yes | yes (20 files, 75 edges intact) | ✓ PASS |
| Duplicate detection | no duplicates | not tested (clone blocked) | N/A |

---

## 14. Complete Test Results

| ID | Question/Test | Expected | Actual | Evidence | Correct | Grounded | Status |
|---|---|---|---|---|---|---|---|
| Q1 | What database? | MySQL | "The project uses MySQL." | `[Repo Meta]` metadata chunk | ✓ | ✓ | **PASS** |
| Q2 | Where is DB connection? | Connect.java | "Connect class in airline package" | Connect.java source | ✓ | ✓ | **PASS** |
| Q3 | What GUI framework? | javax.swing / java.awt | "Backend Platform" | `[Repo Meta]` only | ✗ | ✗ | **FAIL** |
| Q4 | Where is login? | Login.java | "airline/src/airline/Login.java" | Login.java source | ✓ | ✓ | **PASS** |
| Q5 | Where is flight booking? | BookFlight.java | "BookFlight.java and Cancel.java" | Both files | ⚠️ | ⚠️ | **PARTIAL** |
| Q6 | How many HTTP APIs? | 0 | "no HTTP APIs" | `[API Analysis]` | ✓ | ✓ | **PASS** |
| Q7 | Show API evidence | AST scan summary | "repo has no info on API counts" | Evidence present but unused | ✗ | ✗ | **FAIL** |
| Q8 | Manually verify that? | Confirms no HTTP routes | Talks about Cancel/Home.java | Wrong context | ✗ | ✗ | **FAIL** |
| Q9 | Which files inspected? | Login.java, Connect.java, etc. | "file /bin/" | .gitignore only | ✗ | ✗ | **FAIL (hallucination)** |
| Q10 | What happens when user books? | INSERT reservation, PNR | Partial — mentions button, not DB write | BookFlight.java | ⚠️ | ⚠️ | **PARTIAL** |
| Q11 | Search: awt | Login.java, Home.java, etc. | 5 results, correct files | Token match | ✓ | ✓ | **PASS** |
| Q12 | Search: javax.swing | Same files | 5 results, correct files | Token match | ✓ | ✓ | **PASS** |
| Q13 | What classes exist? | 9 Java classes | "impossible to determine from .gitignore" | .gitignore only | ✗ | ✗ | **FAIL** |
| Q14 | What files depend on Connect.java? | 7 files | "Connect.java, FlightInfo.java, Home.java" (3 only) | 3 from vector search | ⚠️ | ✓ | **PARTIAL** |
| Q15 | What calls from Login.java? | new Connect(), SQL, new Home() | INTERNAL_ERROR (cold-start race) | — | ✗ | — | **FAIL*** |
| S1–S10 | All code searches | Correct files | All return correct files (5+ each) | Token match | ✓ | ✓ | **PASS (10/10)** |
| G1–G13 | All graph edges | Caller → callee | All 13 edges correct direction | DB edges | ✓ | ✓ | **PASS (13/13)** |
| F1 | Follow-up Turn 1 | 0 HTTP APIs | grounded, correct | API Analysis | ✓ | ✓ | **PASS** |
| F2–F5 | Follow-up Turns 2–5 | Context preserved | Context LOST (no session_id returned) | — | ✗ | ✗ | **FAIL (4/4)** |
| R1 | Re-index dispatch | 202 + Celery task | 202 + task dispatched | Celery logs | ✓ | — | **PASS** |
| R2 | Clone on re-ingest | Succeeds | git exit 128 (infra) | Worker logs | ✗ | — | **FAIL (infra)** |

*Q15 cold-start INTERNAL_ERROR: warm retry returns grounded correct answer.

---

## 15. Failed Tests

| ID | Test | Root Cause |
|---|---|---|
| Q3 | GUI framework → "Backend Platform" | Ingestion framework classifier stores high-level category. Semantic search does not map "GUI framework" to Java import statements. |
| Q7 | Show API evidence → not_found | Single-turn stateless request; LLM cannot use `[API Analysis]` meta-text alone to synthesize evidence summary. |
| Q8 | Manual verify → wrong context | No `session_id` propagated. Fresh retrieval returns Call graph edges for `Cancel`, unrelated to the API count. |
| Q9 | Which files → "/bin/" hallucination | No `session_id`. Retrieval returns `.gitignore` as top result. LLM extracts `/bin/` from gitignore content and presents it as an inspected file. |
| Q13 | What classes → not_found | Query does not trigger ARCHITECTURE or symbol-lookup intent. No Symbol retrieval fired. |
| Q15 | Login.java calls → INTERNAL_ERROR | SentenceTransformer reloads during API restart. First request during reload fails. |
| F2–F5 | Follow-up turns | `session_id` not returned in `/ask` response JSON. All turns are independent stateless queries. |
| R2 | Clone on re-ingest | Docker container has no GITHUB_TOKEN and no outbound git access. |

---

## 16. Remaining Issues

### Blocking (must fix before research evaluation)

1. **Session context broken** — `session_id` not returned in `/ask` responses. Multi-turn conversations are impossible.
2. **Q9 hallucination** — "/bin/" fabricated from gitignore content when no relevant evidence exists.
3. **Q13 retrieval failure** — "What classes" query doesn't trigger symbol lookup.
4. **Q15 cold-start crash** — INTERNAL_ERROR on first post-restart request during SentenceTransformer reload.
5. **Q3 wrong framework answer** — "Backend Platform" is not a GUI framework name.

### Non-Critical

6. **Q14 incomplete** — 3 of 7 Connect.java dependents returned (top-k vector limit).
7. **Confidence overstatement** — Q6, Q8, Q9 report high confidence for unverifiable or wrong answers.
8. **Re-ingestion requires network** — `/reindex` fails in air-gapped containers.

---

## 17. Known Limitations

1. No session persistence — `session_id` accepted as input but never returned.
2. 6 metadata EmbeddingChunks have no embedding vector — accessible only via deterministic intent lookup.
3. SentenceTransformer cold-start latency causes INTERNAL_ERRORs after container restart.
4. Single-hop semantic retrieval — dependency queries rely on vector similarity, not graph traversal.
5. Framework classification stores high-level labels, not library names.

---

## 18. Final Verdict

### Test Summary

| Category | Pass | Partial | Fail |
|---|---|---|---|
| Single-turn Q&A (Q1–Q15) | 6 | 3 | 6 |
| Code Search (10 queries) | 10 | 0 | 0 |
| Graph Edges (13 edges) | 13 | 0 | 0 |
| Follow-Up Context (5 turns) | 1 | 0 | 4 |
| Re-ingestion (2 tests) | 1 | 0 | 1 |
| **TOTAL** | **31** | **3** | **11** |

**Pass rate: 31/45 = 69%** (full weight); **67% excluding infrastructure failures**

---

## **NOT READY FOR RESEARCH EVALUATION**

The system passes all code search and graph edge tests. Core localization queries (Q1, Q2, Q4, Q6) are correct and evidence-grounded. However:

1. **Multi-turn conversation is non-functional** — session context is never preserved. A research evaluation that asks follow-up questions will receive completely uncorrelated answers.

2. **Q9 produces a hallucinated file path** — `/bin/` is presented as an inspected file. Hallucinated evidence is unacceptable in research evaluation.

3. **Q13 fails for a basic structural query** — "What classes are present?" returning "impossible to determine" is a fundamental capability gap.

4. **Q15 has a reproducible cold-start crash** — INTERNAL_ERROR on the first post-restart request.

5. **Q3 gives the wrong answer** — "Backend Platform" is not the name of the GUI framework used by the project.

**Required fixes before research evaluation:**
1. Return `session_id` in `/ask` responses and look up conversation history on follow-up requests
2. Add `classes`, `types`, `methods`, `functions` to ARCHITECTURE intent keywords
3. Cache/persist SentenceTransformer across requests (do not reload on each worker restart)
4. For "which files did you inspect?" and "show evidence" follow-ups — surface the evidence list from the prior turn's context

---

*Validation run: 2026-08-16. Ground truth verified by direct source inspection of airline_reservation repository source files.*
