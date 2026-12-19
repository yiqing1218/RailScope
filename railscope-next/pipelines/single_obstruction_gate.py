"""Read-only enumeration of single blocked states in a directed topology.

The caller constructs states from the allowed directions and switch moves.
Finding a witness is diagnostic evidence; it never changes the input graph,
approves a blocked state or validates a railway route for publication.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class CutResult:
    baseline: bool
    witnesses: tuple


class SingleObstructionGate:
    def __init__(self, successors, blocked):
        self.successors = {key: tuple(dict.fromkeys(adj)) for key, adj in successors.items()}
        incoming = defaultdict(list)
        for node, neighbors in self.successors.items():
            for nxt in neighbors:
                incoming[nxt].append(node)
        self.incoming = {key: tuple(adj) for key, adj in incoming.items()}
        self.blocked = frozenset(blocked)

    @lru_cache(maxsize=128)
    def _walk(self, start, backward):
        parent = {start: start}
        todo = deque([start])
        graph = self.incoming if backward else self.successors
        while todo:
            here = todo.popleft()
            for nxt in graph.get(here, ()):
                if nxt not in parent and nxt not in self.blocked:
                    parent[nxt] = here
                    todo.append(nxt)
        return parent

    @staticmethod
    def _trace(parent, state):
        result = [state]
        while parent[state] != state:
            state = parent[state]
            result.append(state)
        return tuple(result)

    def analyze(self, start, finish):
        if start in self.blocked or finish in self.blocked:
            return CutResult(False, ())
        forward = self._walk(start, False)
        if finish in forward:
            return CutResult(True, ())
        backward = self._walk(finish, True)
        # Only states on the strict forward boundary can be single blockers.
        # Finish is unreachable, so the forward and backward sets are disjoint.
        candidate = {}
        for left in forward:
            for node in self.successors.get(left, ()):
                if node not in self.blocked or node in candidate:
                    continue
                right = next((v for v in self.successors.get(node, ()) if v in backward), None)
                if right is not None:
                    candidate[node] = (
                        self._trace(forward, left)[::-1] + (node,) + self._trace(backward, right)
                    )
        return CutResult(False, tuple(candidate.items()))


def analyze(successors, start, finish, blocked):
    return SingleObstructionGate(successors, blocked).analyze(start, finish)
