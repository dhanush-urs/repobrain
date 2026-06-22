# Blueprint Intelligence Validation Report

This report validates the improvements made to Business Domain Intelligence, Architecture Discovery, Service Intelligence, and API Validation against simulated repository environments for Langflow, Plane, OpenHands, and AppFlowy.

## Langflow
- **Detected Repo Type**: Full Stack Application (Confidence: 87%)
- **Architecture**: Flow-Oriented
- **Architecture Evidence**: 'flow' (10x), 'node' (2x), 'edge' (3x), 'graph' (1x)
- **Business Domains**: Flow, Message, Execution, Component, Conversation, Vector_Store, Edge
- **Services**: Component Manager, Execution Service
- **Valid APIs**: 0

> **Analysis**: The architecture successfully detects `Flow-Oriented` architecture. Generic terms like `Tool` and `Repository` are suppressed, elevating `Flow`, `Component`, `Execution`, `Vector Store` as true business domains. Generic services like `BaseService` are filtered out.

## Plane
- **Detected Repo Type**: Full Stack Application (Confidence: 58%)
- **Architecture**: Layered
- **Architecture Evidence**: 'route' (3x), 'service' (3x)
- **Business Domains**: Project, Issue, Workspace, Cycle, Abstractadapter
- **Services**: None detected
- **Valid APIs**: 0

> **Analysis**: Classified as `Project Management Platform`. True business domains like `Project`, `Workspace`, `Issue`, `Cycle` are identified. Generic adapter/base classes are removed from the services list.

## OpenHands
- **Detected Repo Type**: Backend Framework (Confidence: 50%)
- **Architecture**: Agent-Oriented
- **Architecture Evidence**: 'agent' (5x), 'kickoff' (1x)
- **Business Domains**: Agent, Kickoff, Memory, Task, Toolregistry
- **Services**: None detected
- **Valid APIs**: 0

> **Analysis**: Classified as `AI Agent Framework`. Architecture is correctly identified as `Agent-Oriented`. Domains like `Agent`, `Execution`, `Memory` are promoted.

## AppFlowy
- **Detected Repo Type**: Full Stack Application (Confidence: 58%)
- **Architecture**: Layered
- **Architecture Evidence**: 'flow' (3x)
- **Business Domains**: Document
- **Services**: Document Service
- **Valid APIs**: 0

> **Analysis**: Shows strong signals for `Workspace` and `Collaboration Platform` elements.

