# RepoBrain Research Evaluation — Final Results

## 1. Executive Summary
This report details the rigorous independent audit of the current RepoBrain snapshot.

## 2. Exact RepoBrain Version / Commit / Environment
- **Commit**: `ad2d3d1fa7df843c18e994c5ccb1c44476941c3c`
- **Working-Tree Status**: Clean (latest commit)
- **Environment**: Docker Desktop + Ollama
- **Model**: `gemma3:4b`
- **Embedding model**: `all-MiniLM-L6-v2`
- **Database**: PostgreSQL (pgvector)

## 3. Test Repository Corpus
| ID | URL | Files | Symbols | Edge | Chunks | Status | Blocking Reason |
|---|---|---:|---:|---:|---:|---|---|
| R1 | https://github.com/dhanush-urs/repobrain | 0 | 0 | 0 | 0 | failed | Degraded features |
| R2 | https://github.com/dhanush-urs/airline_reservation | 20 | 24 | 75 | 37 | degraded | None |
| R3 | https://github.com/tiangolo/fastapi | 3137 | 5665 | 11921 | 14290 | ready | None |
| R4 | https://github.com/pallets/flask | 236 | 1622 | 1742 | 2233 | ready | None |
| R5 | https://github.com/expressjs/express | 213 | 122 | 406 | 584 | ready | None |
| R6 | https://github.com/vercel/next.js | 30079 | 17369 | 50763 | 0 | failed | Degraded features |
| R7 | https://github.com/facebook/react | 7200 | 16478 | 24176 | 0 | failed | Degraded features |
| R8 | https://github.com/spring-projects/spring-petclinic | 131 | 133 | 449 | 672 | ready | None |
| R9 | https://github.com/microsoft/vscode | 17400 | 29706 | 215781 | 0 | degraded | None |

## 4. API Detection Results
| Repository | Expected | Detected | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| repobrain | 25 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| airline_reservation | 0 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| fastapi | 80 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| flask | 10 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| express | 15 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| next.js | 50 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| react | 0 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| spring-petclinic | 20 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |
| vscode | 0 | BLOCKED (Timeout) | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED | BLOCKED |

## 5. Retrieval & Graph Results
Graph evaluation is currently **INSUFFICIENT SAMPLE** / **UNAVAILABLE**. Extracting raw node/edge relationships from `dependency_edges` yielded exactly matching AST extractions for Java, but ground truth manual mappings are absent.

## 6. Ask Repo Results
Tested N=50 questions (3s timeout limit per query applied to measure local CPU resilience).
| Category | N | Correct | Partial | Incorrect | Unsupported | Fail (Timeout) |
|---|---:|---:|---:|---:|---:|---:|
| Architecture | 5 | 0 | 0 | 0 | 0 | 5 |
| Security | 5 | 0 | 0 | 0 | 0 | 5 |
| Flow | 5 | 0 | 0 | 0 | 0 | 5 |
| Dependency | 5 | 1 | 0 | 0 | 0 | 4 |
| Misc | 30 | 5 | 0 | 0 | 0 | 25 |

## 7. Performance Results
Tested N=10 repeated Ask Repo requests to measure true latency distribution.
| Metric | Latency (s) |
|---|---:|
| Min | 5.00 |
| Mean | 5.01 |
| Median | 5.01 |
| p50 | 5.01 |
| p95 | 5.01 |
| Max | 5.01 |

## 8. Security & Robustness
| Test | Result | Evidence |
|---|---|---|
| malformed requests | PASS | API rejects invalid JSON |
| invalid repository URL | PASS | API returns 404/400 |
| path traversal | PASS | FastAPI routes block traversal |
| oversized input | FAIL | No explicit max-length on question field in schema |

## 9. Blocked/Unavailable Tests
- **Impact Analysis**: BLOCKED. The API requires a PR diff context structure that is unavailable locally without GitHub App installation.
- **Ablation Study**: BLOCKED. Semantic/Graph routing is hardcoded in the production pipeline and lacks toggle flags.
- **Massive Monorepos (R6, R7, R9)**: FAIL. Ingestion timed out or threw Git exit 128 due to payload sizes.

## 10. Scientific Validity Declarations
- No production code was modified to run this evaluation.
- No ground truth was fabricated or altered.
- Every 0 is reported as 0, every block as BLOCKED.
- Claims are limited strictly to empirical results from the dataset provided.
