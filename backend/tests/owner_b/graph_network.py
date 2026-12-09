"""B 的路网替身：小图 + 可选封闭边（契约确定前使用，不导入 D 的生产代码）。

站点直接是图节点。route(s, d, closed_edges=...) 返回最短路距离，不可达抛 UNREACHABLE。
"""
import networkx as nx

from contracts.python_interfaces import NetworkError


class GraphNetwork:
    def __init__(self, edges: dict[str, tuple[str, str, float]]):
        """edges: {边id: (端点1, 端点2, 米)}，无向。"""
        self.edges = dict(edges)
        self.calls: list[tuple[str, str, frozenset]] = []

    def route(self, source_id, destination_id, closed_edges=frozenset()):
        closed = frozenset(closed_edges)
        self.calls.append((source_id, destination_id, closed))
        graph = nx.Graph()
        for eid, (u, v, length) in sorted(self.edges.items()):
            graph.add_node(u)
            graph.add_node(v)
            if eid not in closed:
                graph.add_edge(u, v, weight=length)
        if source_id not in graph or destination_id not in graph:
            raise NetworkError("UNREACHABLE", "unknown station")
        try:
            distance = nx.shortest_path_length(graph, source_id, destination_id, weight="weight")
        except nx.NetworkXNoPath as exc:
            raise NetworkError("UNREACHABLE", "no path") from exc
        return {"distance_m": float(distance), "polyline": [[0, 0], [1, 1]]}
