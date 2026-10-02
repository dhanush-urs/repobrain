"""
workflow_extractor.py — Workflow Extraction system for execution paths.

Automatically detects execution paths through the codebase:
- Request lifecycles
- Authentication flows
- Payment flows
- Notification flows
- Background workers
- Queues
- Events
- WebSockets
- Cron jobs

Stores workflows as graph paths for traversal and visualization.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple, Any
from enum import Enum
from collections import deque

from app.graph.symbol_graph import SymbolGraph, SymbolType, EdgeType

logger = __import__("logging").getLogger(__name__)


class WorkflowType(Enum):
    """Types of workflows."""
    REQUEST_LIFECYCLE = "request_lifecycle"
    AUTHENTICATION = "authentication"
    PAYMENT = "payment"
    NOTIFICATION = "notification"
    BACKGROUND_WORKER = "background_worker"
    QUEUE = "queue"
    EVENT = "event"
    WEBSOCKET = "websocket"
    CRON_JOB = "cron_job"
    DATA_PIPELINE = "data_pipeline"


@dataclass
class WorkflowStep:
    """A single step in a workflow."""
    symbol_id: str
    symbol_name: str
    symbol_type: SymbolType
    file_path: str
    line_number: int
    step_type: str  # "entry", "processing", "exit", "error", "async"
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol_id": self.symbol_id,
            "symbol_name": self.symbol_name,
            "symbol_type": self.symbol_type.value,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "step_type": self.step_type,
            "metadata": self.metadata,
        }


@dataclass
class Workflow:
    """A complete workflow with execution path."""
    id: str
    repository_id: str
    name: str
    workflow_type: WorkflowType
    description: str
    steps: List[WorkflowStep]
    entry_point: str
    exit_points: List[str]
    confidence: float
    evidence: List[str]
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "repository_id": self.repository_id,
            "name": self.name,
            "workflow_type": self.workflow_type.value,
            "description": self.description,
            "steps": [step.to_dict() for step in self.steps],
            "entry_point": self.entry_point,
            "exit_points": self.exit_points,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "metadata": self.metadata,
        }


class WorkflowExtractor:
    """
    Extracts workflows from Symbol Graph.
    
    Detects execution paths by:
    - Following call chains from entry points
    - Identifying common patterns (Controller → Service → Repository)
    - Detecting async operations and queues
    - Tracing event flows
    """
    
    def __init__(self, repository_id: str, symbol_graph: SymbolGraph):
        self.repository_id = repository_id
        self.symbol_graph = symbol_graph
        self.workflows: List[Workflow] = []
        self.evidence: List[str] = []
    
    def extract_all(self) -> List[Workflow]:
        """Extract all workflows from the symbol graph."""
        self.workflows = []
        self.evidence = []
        
        # Extract different workflow types
        self._extract_request_lifecycles()
        self._extract_authentication_flows()
        self._extract_payment_flows()
        self._extract_notification_flows()
        self._extract_background_workers()
        self._extract_queue_workflows()
        self._extract_event_workflows()
        self._extract_cron_jobs()
        
        return self.workflows
    
    def _extract_request_lifecycles(self) -> None:
        """Extract HTTP request lifecycles."""
        # Find route/controller symbols
        controllers = self.symbol_graph.get_nodes_by_type(SymbolType.CONTROLLER)
        routes = self.symbol_graph.get_nodes_by_type(SymbolType.ROUTE)
        
        entry_points = controllers + routes
        
        for entry_point in entry_points[:20]:  # Limit to 20 workflows
            workflow = self._trace_request_flow(entry_point)
            if workflow and len(workflow.steps) > 1:
                self.workflows.append(workflow)
    
    def _trace_request_flow(self, entry_point) -> Optional[Workflow]:
        """Trace a request flow from entry point through the call chain."""
        steps = []
        visited = {entry_point.id}
        queue = deque([(entry_point.id, 0)])
        max_depth = 10
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            # Determine step type
            step_type = "entry" if depth == 0 else "processing"
            if depth == max_depth - 1:
                step_type = "exit"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:request:{entry_point.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Request: {entry_point.name}",
            workflow_type=WorkflowType.REQUEST_LIFECYCLE,
            description=f"HTTP request flow for {entry_point.name}",
            steps=steps,
            entry_point=entry_point.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.85,
            evidence=[f"Traced {len(steps)} steps from {entry_point.name}"],
        )
    
    def _extract_authentication_flows(self) -> None:
        """Extract authentication workflows."""
        # Look for auth-related symbols
        auth_keywords = ["login", "auth", "authenticate", "signin", "token"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in auth_keywords):
                workflow = self._trace_auth_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_auth_flow(self, auth_node) -> Optional[Workflow]:
        """Trace authentication flow."""
        steps = []
        visited = {auth_node.id}
        queue = deque([(auth_node.id, 0)])
        max_depth = 8
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            if "jwt" in node.name.lower() or "token" in node.name.lower():
                step_type = "exit"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS and DEPENDS_ON edges
            for edge_type in [EdgeType.CALLS, EdgeType.DEPENDS_ON]:
                neighbors = self.symbol_graph.get_neighbors(current_id, edge_type)
                for neighbor_id, _ in neighbors:
                    if neighbor_id not in visited:
                        visited.add(neighbor_id)
                        queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:auth:{auth_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Authentication: {auth_node.name}",
            workflow_type=WorkflowType.AUTHENTICATION,
            description=f"Authentication flow for {auth_node.name}",
            steps=steps,
            entry_point=auth_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.80,
            evidence=[f"Traced {len(steps)} steps from {auth_node.name}"],
        )
    
    def _extract_payment_flows(self) -> None:
        """Extract payment processing workflows."""
        payment_keywords = ["payment", "checkout", "order", "purchase", "transaction"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in payment_keywords):
                workflow = self._trace_payment_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_payment_flow(self, payment_node) -> Optional[Workflow]:
        """Trace payment flow."""
        steps = []
        visited = {payment_node.id}
        queue = deque([(payment_node.id, 0)])
        max_depth = 10
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            if "database" in node.name.lower() or "save" in node.name.lower():
                step_type = "exit"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:payment:{payment_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Payment: {payment_node.name}",
            workflow_type=WorkflowType.PAYMENT,
            description=f"Payment processing flow for {payment_node.name}",
            steps=steps,
            entry_point=payment_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.75,
            evidence=[f"Traced {len(steps)} steps from {payment_node.name}"],
        )
    
    def _extract_notification_flows(self) -> None:
        """Extract notification workflows."""
        notification_keywords = ["notification", "email", "sms", "alert", "message"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in notification_keywords):
                workflow = self._trace_notification_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_notification_flow(self, notification_node) -> Optional[Workflow]:
        """Trace notification flow."""
        steps = []
        visited = {notification_node.id}
        queue = deque([(notification_node.id, 0)])
        max_depth = 6
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            if "send" in node.name.lower() or "deliver" in node.name.lower():
                step_type = "exit"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:notification:{notification_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Notification: {notification_node.name}",
            workflow_type=WorkflowType.NOTIFICATION,
            description=f"Notification flow for {notification_node.name}",
            steps=steps,
            entry_point=notification_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.75,
            evidence=[f"Traced {len(steps)} steps from {notification_node.name}"],
        )
    
    def _extract_background_workers(self) -> None:
        """Extract background worker workflows."""
        worker_keywords = ["worker", "job", "task", "processor", "consumer"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in worker_keywords):
                workflow = self._trace_worker_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_worker_flow(self, worker_node) -> Optional[Workflow]:
        """Trace background worker flow."""
        steps = []
        visited = {worker_node.id}
        queue = deque([(worker_node.id, 0)])
        max_depth = 8
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            if "async" in node.name.lower():
                step_type = "async"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:worker:{worker_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Worker: {worker_node.name}",
            workflow_type=WorkflowType.BACKGROUND_WORKER,
            description=f"Background worker flow for {worker_node.name}",
            steps=steps,
            entry_point=worker_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.70,
            evidence=[f"Traced {len(steps)} steps from {worker_node.name}"],
        )
    
    def _extract_queue_workflows(self) -> None:
        """Extract queue-based workflows."""
        queue_keywords = ["queue", "rabbitmq", "redis", "kafka", "sqs"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in queue_keywords):
                workflow = self._trace_queue_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_queue_flow(self, queue_node) -> Optional[Workflow]:
        """Trace queue-based flow."""
        steps = []
        visited = {queue_node.id}
        queue = deque([(queue_node.id, 0)])
        max_depth = 6
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:queue:{queue_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Queue: {queue_node.name}",
            workflow_type=WorkflowType.QUEUE,
            description=f"Queue-based flow for {queue_node.name}",
            steps=steps,
            entry_point=queue_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.70,
            evidence=[f"Traced {len(steps)} steps from {queue_node.name}"],
        )
    
    def _extract_event_workflows(self) -> None:
        """Extract event-driven workflows."""
        event_keywords = ["event", "emit", "publish", "subscribe", "listener"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in event_keywords):
                workflow = self._trace_event_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_event_flow(self, event_node) -> Optional[Workflow]:
        """Trace event-driven flow."""
        steps = []
        visited = {event_node.id}
        queue = deque([(event_node.id, 0)])
        max_depth = 6
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:event:{event_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Event: {event_node.name}",
            workflow_type=WorkflowType.EVENT,
            description=f"Event-driven flow for {event_node.name}",
            steps=steps,
            entry_point=event_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.70,
            evidence=[f"Traced {len(steps)} steps from {event_node.name}"],
        )
    
    def _extract_cron_jobs(self) -> None:
        """Extract cron job workflows."""
        cron_keywords = ["cron", "schedule", "periodic", "daily", "hourly"]
        
        for node in self.symbol_graph.nodes.values():
            if any(keyword in node.name.lower() for keyword in cron_keywords):
                workflow = self._trace_cron_flow(node)
                if workflow and len(workflow.steps) > 1:
                    self.workflows.append(workflow)
    
    def _trace_cron_flow(self, cron_node) -> Optional[Workflow]:
        """Trace cron job flow."""
        steps = []
        visited = {cron_node.id}
        queue = deque([(cron_node.id, 0)])
        max_depth = 6
        
        while queue and len(steps) < max_depth:
            current_id, depth = queue.popleft()
            
            if depth > max_depth:
                continue
            
            node = self.symbol_graph.get_node(current_id)
            if not node:
                continue
            
            step_type = "entry" if depth == 0 else "processing"
            
            step = WorkflowStep(
                symbol_id=node.id,
                symbol_name=node.name,
                symbol_type=node.type,
                file_path=node.file_path,
                line_number=node.line_start,
                step_type=step_type,
            )
            steps.append(step)
            
            # Follow CALLS edges
            neighbors = self.symbol_graph.get_neighbors(current_id, EdgeType.CALLS)
            for neighbor_id, _ in neighbors:
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, depth + 1))
        
        if len(steps) < 2:
            return None
        
        workflow_id = f"{self.repository_id}:cron:{cron_node.name}"
        return Workflow(
            id=workflow_id,
            repository_id=self.repository_id,
            name=f"Cron: {cron_node.name}",
            workflow_type=WorkflowType.CRON_JOB,
            description=f"Cron job flow for {cron_node.name}",
            steps=steps,
            entry_point=cron_node.name,
            exit_points=[steps[-1].symbol_name] if steps else [],
            confidence=0.65,
            evidence=[f"Traced {len(steps)} steps from {cron_node.name}"],
        )
    
    def get_workflow_by_id(self, workflow_id: str) -> Optional[Workflow]:
        """Get a workflow by ID."""
        for workflow in self.workflows:
            if workflow.id == workflow_id:
                return workflow
        return None
    
    def get_workflows_by_type(self, workflow_type: WorkflowType) -> List[Workflow]:
        """Get all workflows of a specific type."""
        return [w for w in self.workflows if w.workflow_type == workflow_type]
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get workflow extraction statistics."""
        type_counts = {}
        for workflow in self.workflows:
            type_counts[workflow.workflow_type.value] = type_counts.get(workflow.workflow_type.value, 0) + 1
        
        return {
            "repository_id": self.repository_id,
            "total_workflows": len(self.workflows),
            "workflow_types": type_counts,
            "average_steps": sum(len(w.steps) for w in self.workflows) / len(self.workflows) if self.workflows else 0,
        }
