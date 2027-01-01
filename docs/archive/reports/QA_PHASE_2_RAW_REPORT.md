# Phase 2 Deep Ask Repo QA - RAW Baseline Report

## Overview
- **Total Tests Executed:** 230
- **PASS:** 123
- **FAIL:** 107
- **Overall Accuracy:** 53.48% (Wait for fixes)

## Performance
- **Average Latency:** 33.98s
- **P95 Latency:** 83.67s

## Repository Breakdown
### tiangolo/fastapi
- Total: 23 | PASS: 12 | FAIL: 11
### pallets/flask
- Total: 23 | PASS: 14 | FAIL: 9
### expressjs/express
- Total: 23 | PASS: 11 | FAIL: 12
### remix-run/react-router
- Total: 23 | PASS: 12 | FAIL: 11
### spring-projects/spring-petclinic
- Total: 23 | PASS: 13 | FAIL: 10
### gin-gonic/gin
- Total: 23 | PASS: 14 | FAIL: 9
### tokio-rs/axum
- Total: 23 | PASS: 13 | FAIL: 10
### pallets/click
- Total: 23 | PASS: 13 | FAIL: 10
### scikit-learn/scikit-learn
- Total: 23 | PASS: 11 | FAIL: 12
### calcom/cal.com
- Total: 23 | PASS: 10 | FAIL: 13

## Category Breakdown
### A. REPOSITORY UNDERSTANDING
- Total: 50 | PASS: 40 | FAIL: 10
### B. STRUCTURAL QUESTIONS
- Total: 50 | PASS: 24 | FAIL: 26
### F. HALLUCINATION TESTING
- Total: 50 | PASS: 3 | FAIL: 47
### E. MULTI-TURN CONVERSATION
- Total: 80 | PASS: 56 | FAIL: 24

## Top Failure Patterns
- **Other Logic/Prompt Errors:** 77 failures
- **Failed Hallucination Guard:** 21 failures
- **Missing Citations:** 9 failures
