"""Bounded graph traversal for immutable native candidate versions."""

from collections import deque
from dataclasses import replace

from cloud_memory_hub.chat_graph import PREFIX as CHAT_PREFIX
from cloud_memory_hub.governance_journal import GovernanceError
from cloud_memory_hub.governance_plan import RelationNode
from cloud_memory_hub.reconcile_evidence import encode
from cloud_memory_hub.source_history import PREFIX as ORIGINAL


class VersionInputGraph:
    def __init__(self, graph, chat):
        self.graph, self.chat = graph, chat
        self.captures, self.nodes = {}, {}
        self.edges, self.bytes = 0, 0

    def stage_parents(self, receipt):
        return {ORIGINAL + receipt}

    def _resolve_node(self, identity):
        if identity in self.nodes:
            return self.nodes[identity]
        graph = self.graph
        receipt = identity[len(self.prefix) :]
        capture = self.capture(receipt)
        if capture is None or not capture["stages"]:
            raise GovernanceError("governance_memory_stage_missing")
        parents = self.stage_parents(receipt)
        for item in capture["stages"][0]["inputs"]:
            parents.update(self.producer(item, receipt))
        node = RelationNode(
            identity,
            "raw",
            encode(capture),
            self.layer,
            "retained",
            frozenset(parents),
        )
        self.nodes[identity] = node
        self.edges += len(parents)
        self.bytes += len(node.content.encode())
        if (
            len(self.nodes) > graph.record_limit
            or self.edges > graph.edge_limit
            or self.bytes + graph.bytes > graph.byte_limit
        ):
            raise GovernanceError("governance_scan_limit")
        return node

    def build(self, initial):
        pending = deque(initial)
        graph = self.graph
        while pending:
            identity = pending.popleft()
            if identity in self.nodes:
                continue
            node = self._resolve_node(identity)
            pending.extend(parent for parent in node.parents if parent.startswith(self.prefix))
        graph._acyclic(self.nodes)
        return self.nodes

    def original_parents(self, outputs, *, limit=None, existing=None):
        roots = sorted(
            {root for receipt, target in outputs for root in self.output_parents(receipt, target)}
        )
        if limit is None:
            nodes = self.build(roots)
            parents = {parent for node in nodes.values() for parent in node.parents}
            for node in self.chat.nodes.values():
                if node is not None and node.record_id in parents:
                    parents.update(node.parents)
            return {parent for parent in parents if parent.startswith(ORIGINAL)}
        found = set(existing) if existing is not None else set()
        if not roots or len(found) >= limit:
            return found
        pending, visited = deque(roots), {}
        while pending and len(found) < limit:
            identity = pending.popleft()
            if identity in visited:
                continue
            node = self._resolve_node(identity)
            visited[identity] = node
            for parent in sorted(node.parents):
                if parent.startswith(ORIGINAL):
                    found.add(parent)
                elif parent.startswith(CHAT_PREFIX):
                    chat_node = self.chat.nodes.get(parent[len(CHAT_PREFIX) :])
                    if chat_node is not None:
                        found.update(p for p in chat_node.parents if p.startswith(ORIGINAL))
                elif parent.startswith(self.prefix) and parent not in visited:
                    pending.append(parent)
        self.graph._acyclic(visited)
        return found

    def merge(self, records, receipts):
        roots = set()
        for receipt in receipts:
            capture = self.capture(receipt)
            if capture is None or not capture["stages"]:
                continue
            roots.add(self.prefix + receipt)
            for target in self.outputs(receipt):
                if target not in records or records[target].kind != "memory":
                    raise GovernanceError("governance_reference_unresolved")
                node = records[target]
                records[target] = replace(
                    node, parents=node.parents | self.output_parents(receipt, target)
                )
        additions = self.build(roots)
        if records.keys() & additions.keys():
            raise GovernanceError("governance_record_identity_mismatch")
        records.update(additions)
        # ChatGraph adds the referenced history stages and checks combined limits/cycles.
        return records
