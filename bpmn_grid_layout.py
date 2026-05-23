#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Grid-based BPMN-DI layout tool.

Purpose
-------
Updates BPMN 2.0 XML diagram interchange (BPMN-DI) coordinates from a YAML layout.
It does not redesign BPMN semantics. It places existing BPMN elements on a regular
coordinate grid and rebuilds BPMNEdge waypoints for selected flows/associations.

Usage
-----
    pip install pyyaml
    python bpmn_grid_layout.py input.bpmn layout.yaml output.bpmn

Core idea
---------
Each logical node is assigned to:
    lane + column + slot
The tool converts that assignment into dc:Bounds centered in the corresponding grid cell.
Pools/participants are computed after all nodes are placed, but from the grid/lane frame,
not from the first element in each participant lane.

YAML schema is demonstrated in annexB_main_grid_layout_v0.yaml.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit("PyYAML is required. Install it with: pip install pyyaml") from exc

NS = {
    "bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL",
    "bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
    "dc": "http://www.omg.org/spec/DD/20100524/DC",
    "di": "http://www.omg.org/spec/DD/20100524/DI",
}

for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)


SIDE_ALIASES = {
    "w": "left",
    "west": "left",
    "left": "left",
    "e": "right",
    "east": "right",
    "right": "right",
    "n": "top",
    "north": "top",
    "top": "top",
    "s": "bottom",
    "south": "bottom",
    "bottom": "bottom",
    "c": "center",
    "center": "center",
}

PORT_PREFIX_TO_SIDE = {
    "w": "left",
    "e": "right",
    "n": "top",
    "s": "bottom",
    "c": "center",
}


def split_port(port: str) -> Tuple[str, int]:
    """Parse a port name such as E0, E-1, W+1, N0 or a legacy side name.

    The returned tuple is `(side, index)`. The index shifts the connection point
    along the selected side, using `port_gap` as a step. For vertical sides
    (E/W), negative indices move upward and positive indices move downward. For
    horizontal sides (N/S), negative indices move left and positive indices move
    right.
    """
    raw = str(port or "center").strip().lower()
    if raw in SIDE_ALIASES:
        return SIDE_ALIASES[raw], 0
    prefix = raw[:1]
    if prefix not in PORT_PREFIX_TO_SIDE:
        raise ValueError(f"Unknown port: {port}")
    suffix = raw[1:]
    if suffix in {"", "0", "+0", "-0"}:
        index = 0
    else:
        index = int(suffix)
    return PORT_PREFIX_TO_SIDE[prefix], index


@dataclass(frozen=True)
class Bounds:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    def point(self, side: str) -> Tuple[float, float]:
        """Return the central connection point on the selected element side."""
        return self.port(side, port_gap=0)

    def port(self, port: str, port_gap: float = 10) -> Tuple[float, float]:
        """Return a virtual connection port on the element boundary.

        Supported examples:
            E0, E-1, E+1, W0, N0, S0
        Legacy side names are also supported:
            left, right, top, bottom, center
        """
        side, index = split_port(port)
        if side == "left":
            return (self.x, self.cy + index * port_gap)
        if side == "right":
            return (self.x + self.w, self.cy + index * port_gap)
        if side == "top":
            return (self.cx + index * port_gap, self.y)
        if side == "bottom":
            return (self.cx + index * port_gap, self.y + self.h)
        return (self.cx, self.cy)


def qn(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


def fmt(value: float) -> str:
    if abs(value - round(value)) < 0.001:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def find_bpmn_element(root: ET.Element, element_id: str) -> Optional[ET.Element]:
    for elem in root.iter():
        if elem.get("id") == element_id:
            return elem
    return None


def collect_source_target(root: ET.Element) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    result: Dict[str, Tuple[Optional[str], Optional[str]]] = {}
    for elem in root.iter():
        element_id = elem.get("id")
        if not element_id:
            continue
        local = elem.tag.split("}", 1)[-1]
        if local in {"sequenceFlow", "messageFlow", "association"}:
            result[element_id] = (elem.get("sourceRef"), elem.get("targetRef"))
        elif local in {"dataInputAssociation", "dataOutputAssociation"}:
            # BPMN data associations usually contain sourceRef/targetRef child elements.
            sources = [x.text for x in elem.findall("./bpmn:sourceRef", NS) if x.text]
            target = elem.find("./bpmn:targetRef", NS)
            result[element_id] = (sources[0] if sources else None, target.text if target is not None else None)
    return result


def get_or_create_diagram(root: ET.Element, diagram_id: str, plane_element: str) -> ET.Element:
    diagram = None
    for d in root.findall("./bpmndi:BPMNDiagram", NS):
        if d.get("id") == diagram_id:
            diagram = d
            break
    if diagram is None:
        diagram = ET.SubElement(root, qn("bpmndi", "BPMNDiagram"), {"id": diagram_id})
    plane = diagram.find("./bpmndi:BPMNPlane", NS)
    if plane is None:
        plane = ET.SubElement(diagram, qn("bpmndi", "BPMNPlane"), {
            "id": f"{diagram_id}_Plane",
            "bpmnElement": plane_element,
        })
    else:
        if plane_element:
            plane.set("bpmnElement", plane_element)
    return plane


def ensure_shape(plane: ET.Element, element_id: str) -> ET.Element:
    for shape in plane.findall("./bpmndi:BPMNShape", NS):
        if shape.get("bpmnElement") == element_id:
            return shape
    return ET.SubElement(plane, qn("bpmndi", "BPMNShape"), {
        "id": f"Shape_{element_id}",
        "bpmnElement": element_id,
    })


def set_bounds(shape: ET.Element, bounds: Bounds) -> None:
    b = shape.find("./dc:Bounds", NS)
    if b is None:
        b = ET.SubElement(shape, qn("dc", "Bounds"))
    b.set("x", fmt(bounds.x))
    b.set("y", fmt(bounds.y))
    b.set("width", fmt(bounds.w))
    b.set("height", fmt(bounds.h))


def ensure_edge(plane: ET.Element, element_id: str) -> ET.Element:
    for edge in plane.findall("./bpmndi:BPMNEdge", NS):
        if edge.get("bpmnElement") == element_id:
            return edge
    return ET.SubElement(plane, qn("bpmndi", "BPMNEdge"), {
        "id": f"Edge_{element_id}",
        "bpmnElement": element_id,
    })


def dedupe_points(points: Iterable[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Remove duplicate and unnecessary collinear waypoints.

    StormBPMN renders every waypoint as a bend handle. If a nominally straight
    segment contains extra collinear waypoints, the editor can display small
    artificial kinks. Keeping only real bend points makes straight routes truly
    straight while preserving orthogonal turns.
    """
    deduped: List[Tuple[float, float]] = []
    for x, y in points:
        point = (float(x), float(y))
        if not deduped or abs(deduped[-1][0] - point[0]) > 0.001 or abs(deduped[-1][1] - point[1]) > 0.001:
            deduped.append(point)

    if len(deduped) <= 2:
        return deduped

    simplified: List[Tuple[float, float]] = [deduped[0]]
    for i in range(1, len(deduped) - 1):
        prev = simplified[-1]
        cur = deduped[i]
        nxt = deduped[i + 1]
        same_x = abs(prev[0] - cur[0]) <= 0.001 and abs(cur[0] - nxt[0]) <= 0.001
        same_y = abs(prev[1] - cur[1]) <= 0.001 and abs(cur[1] - nxt[1]) <= 0.001
        if same_x or same_y:
            continue
        simplified.append(cur)
    simplified.append(deduped[-1])
    return simplified


def set_waypoints(edge: ET.Element, points: Iterable[Tuple[float, float]]) -> None:
    for wp in list(edge.findall("./di:waypoint", NS)):
        edge.remove(wp)
    for x, y in dedupe_points(points):
        ET.SubElement(edge, qn("di", "waypoint"), {"x": fmt(x), "y": fmt(y)})


def node_size(node_cfg: dict, defaults: dict) -> Tuple[float, float]:
    typ = str(node_cfg.get("type", "task"))
    if "width" in node_cfg or "height" in node_cfg:
        return (
            float(node_cfg.get("width", defaults.get("task_width", 140))),
            float(node_cfg.get("height", defaults.get("task_height", 80))),
        )
    if typ in {"exclusiveGateway", "parallelGateway", "gateway"}:
        s = float(defaults.get("gateway_size", 56))
        return s, s
    if typ in {"startEvent", "endEvent", "event"}:
        s = float(defaults.get("event_size", 36))
        return s, s
    if typ == "dataObjectReference":
        return (
            float(defaults.get("data_object_width", defaults.get("data_width", 48))),
            float(defaults.get("data_object_height", defaults.get("data_height", 60))),
        )
    if typ == "dataStoreReference":
        return (
            float(defaults.get("data_store_width", defaults.get("data_width", 58))),
            float(defaults.get("data_store_height", defaults.get("data_height", 54))),
        )
    if typ in {"data"}:
        return float(defaults.get("data_width", 48)), float(defaults.get("data_height", 60))
    if typ in {"participant", "pool"}:
        return (
            float(node_cfg.get("width", defaults.get("pool_width", 2000))),
            float(node_cfg.get("height", defaults.get("lane_height", 340))),
        )
    return float(defaults.get("task_width", 150)), float(defaults.get("task_height", 80))


def compute_node_bounds(layout: dict) -> Dict[str, Bounds]:
    grid = layout.get("grid", {})
    defaults = layout.get("defaults", {})
    lanes = layout.get("lanes", {})
    slots = layout.get("slots", {})
    nodes = layout.get("nodes", {})

    origin_x = float(grid.get("origin_x", 120))
    origin_y = float(grid.get("origin_y", 120))
    cell_width = float(grid.get("cell_width", 220))
    lane_height = float(grid.get("lane_height", 360))
    default_slot = grid.get("default_slot", "main")

    bounds_by_id: Dict[str, Bounds] = {}
    for element_id, cfg in nodes.items():
        if cfg.get("skip"):
            continue
        lane_key = cfg.get("lane")
        if lane_key not in lanes:
            raise ValueError(f"Node {element_id}: unknown lane {lane_key!r}")
        lane = lanes[lane_key]
        lane_index = float(lane.get("index", 0))
        slot_key = cfg.get("slot", default_slot)
        slot_y = float(slots.get(slot_key, {}).get("y", 0))
        col = float(cfg.get("col", cfg.get("column", 0)))
        dx = float(cfg.get("dx", 0))
        dy = float(cfg.get("dy", 0))
        center_x = origin_x + col * cell_width + dx
        center_y = origin_y + lane_index * lane_height + slot_y + dy
        w, h = node_size(cfg, {**defaults, **grid})
        bounds_by_id[element_id] = Bounds(center_x - w / 2, center_y - h / 2, w, h)
    return bounds_by_id


def add_pools_from_lanes(layout: dict, bounds_by_id: Dict[str, Bounds]) -> Dict[str, Bounds]:
    """Add participant pool bounds from the common grid frame.

    Earlier versions used min/max coordinates inside each lane. That made lower pools
    start later than the upper pool when their first process element was placed in a
    later column. For normative BPMN diagrams all participant pools should share one
    common left boundary and one common width.
    """
    grid = layout.get("grid", {})
    pools = layout.get("pools", {})
    lanes = layout.get("lanes", {})
    result = dict(bounds_by_id)
    if not pools:
        return result

    origin_y = float(grid.get("origin_y", 120))
    lane_height = float(grid.get("lane_height", 360))
    pad_left = float(grid.get("pool_padding_left", 120))
    pad_right = float(grid.get("pool_padding_right", 120))

    pool_members = [element_id for element_id in bounds_by_id if element_id not in pools]
    if not pool_members:
        return result

    min_x = min(bounds_by_id[e].x for e in pool_members)
    max_x = max(bounds_by_id[e].x + bounds_by_id[e].w for e in pool_members)
    common_x = float(grid.get("pool_x", min_x - pad_left))
    common_w = float(grid.get("pool_width", (max_x - min_x) + pad_left + pad_right))
    pool_h = float(grid.get("pool_height", lane_height))
    pool_y_offset = float(grid.get("pool_y_offset", 0))

    for pool_id, cfg in pools.items():
        lane_key = cfg["lane"]
        lane_index = float(lanes[lane_key].get("index", 0))
        x = float(cfg.get("x", common_x))
        y = float(cfg.get("y", origin_y + lane_index * lane_height + pool_y_offset))
        w = float(cfg.get("width", common_w))
        h = float(cfg.get("height", pool_h))
        result[pool_id] = Bounds(x, y, w, h)
    return result


def offset_point(point: Tuple[float, float], port_or_side: str, distance: float) -> Tuple[float, float]:
    """Move a point outward from an element boundary along the selected side/port."""
    x, y = point
    side, _index = split_port(port_or_side)
    if side == "left":
        return (x - distance, y)
    if side == "right":
        return (x + distance, y)
    if side == "top":
        return (x, y - distance)
    if side == "bottom":
        return (x, y + distance)
    return (x, y)


def edge_port(cfg: dict, key: str, legacy_key: str, default: str) -> str:
    """Read a modern source_port/target_port with fallback to legacy side keys."""
    if key in cfg:
        return str(cfg[key])
    if legacy_key in cfg:
        return str(cfg[legacy_key])
    return default


def channel_axis_value(channel: dict, layout: dict, axis: str, extra_offset: float = 0) -> float:
    """Resolve a virtual channel axis to an absolute diagram coordinate."""
    grid = layout.get("grid", {})
    slots = layout.get("slots", {})
    lanes = layout.get("lanes", {})

    if axis == "x":
        if "x" in channel:
            return float(channel["x"]) + extra_offset
        if "col" in channel:
            return (
                float(grid.get("origin_x", 120))
                + float(channel["col"]) * float(grid.get("cell_width", 220))
                + float(channel.get("dx", 0))
                + extra_offset
            )
        raise ValueError(f"X-channel requires either x or col: {channel}")

    if axis == "y":
        if "y" in channel:
            return float(channel["y"]) + extra_offset
        lane_key = channel.get("lane")
        slot_key = channel.get("slot", layout.get("grid", {}).get("default_slot", "main"))
        if lane_key not in lanes:
            raise ValueError(f"Y-channel requires a known lane: {channel}")
        lane_index = float(lanes[lane_key].get("index", 0))
        slot_y = float(slots.get(slot_key, {}).get("y", 0))
        return (
            float(grid.get("origin_y", 120))
            + lane_index * float(grid.get("lane_height", 360))
            + slot_y
            + float(channel.get("offset", 0))
            + extra_offset
        )

    raise ValueError(f"Unsupported channel axis: {axis}")


def channel_route(
    source: Bounds,
    target: Bounds,
    cfg: dict,
    layout: dict,
    preferred_axis: str,
    default_source_port: str,
    default_target_port: str,
) -> List[Tuple[float, float]]:
    """Route an edge through a declared virtual channel.

    For axis=y, the channel is a horizontal traffic lane.
    For axis=x, the channel is a vertical traffic lane.
    """
    grid = layout.get("grid", {})
    routing = layout.get("routing", {})
    channels = layout.get("channels", {})
    port_gap = float(cfg.get("port_gap", routing.get("port_gap", 10)))
    edge_stub = float(cfg.get("stub", grid.get("edge_stub", 36)))

    source_port = edge_port(cfg, "source_port", "source_side", default_source_port)
    target_port = edge_port(cfg, "target_port", "target_side", default_target_port)
    source_point = source.port(source_port, port_gap)
    target_point = target.port(target_port, port_gap)

    # Do not force channel geometry on an already straight segment unless explicitly
    # requested. This prevents small visual bends on ordinary left-to-right flow.
    auto_straight = bool(cfg.get("auto_straight", True))
    force_channel = bool(cfg.get("force_channel", False))
    if auto_straight and not force_channel:
        if preferred_axis == "y" and abs(source_point[1] - target_point[1]) < 1:
            return [source_point, target_point]
        if preferred_axis == "x" and abs(source_point[0] - target_point[0]) < 1:
            return [source_point, target_point]

    source_out = offset_point(source_point, source_port, float(cfg.get("source_stub", edge_stub)))
    target_out = offset_point(target_point, target_port, float(cfg.get("target_stub", edge_stub)))

    channel_id = cfg.get("channel")
    channel = channels.get(channel_id, {}) if channel_id else {}
    axis = str(cfg.get("axis", channel.get("axis", preferred_axis))).lower()
    channel_offset = float(cfg.get("_channel_offset", 0))

    if axis == "x":
        if channel:
            axis_value = channel_axis_value(channel, layout, "x", channel_offset)
        else:
            gap = float(cfg.get("channel_gap", grid.get("message_channel_gap", 44)))
            side = str(cfg.get("channel_side", "right")).lower()
            if side == "left":
                axis_value = min(source.x, target.x) - gap + channel_offset
            else:
                axis_value = max(source.x + source.w, target.x + target.w) + gap + channel_offset
        return [source_point, source_out, (axis_value, source_out[1]), (axis_value, target_out[1]), target_out, target_point]

    if axis == "y":
        if channel:
            axis_value = channel_axis_value(channel, layout, "y", channel_offset)
        else:
            if "mid_y" in cfg:
                axis_value = float(cfg["mid_y"]) + channel_offset
            else:
                axis_value = (source_out[1] + target_out[1]) / 2 + channel_offset
        return [source_point, source_out, (source_out[0], axis_value), (target_out[0], axis_value), target_out, target_point]

    raise ValueError(f"Unsupported channel route axis: {axis}")


def route_points(route: str, source: Bounds, target: Bounds, cfg: dict, layout: dict) -> List[Tuple[float, float]]:
    route = route or "orthogonal"
    grid = layout.get("grid", {})
    routing = layout.get("routing", {})
    edge_stub = float(cfg.get("stub", grid.get("edge_stub", 36)))
    port_gap = float(cfg.get("port_gap", routing.get("port_gap", 10)))

    if route == "straight":
        source_port = edge_port(cfg, "source_port", "source_side", "E0")
        target_port = edge_port(cfg, "target_port", "target_side", "W0")
        return [source.port(source_port, port_gap), target.port(target_port, port_gap)]

    if route == "horizontal":
        source_port = edge_port(cfg, "source_port", "source_side", "E0")
        target_port = edge_port(cfg, "target_port", "target_side", "W0")
        sx, sy = source.port(source_port, port_gap)
        tx, ty = target.port(target_port, port_gap)
        if abs(sy - ty) < 1:
            return [(sx, sy), (tx, ty)]
        mid_x = float(cfg.get("mid_x", (sx + tx) / 2))
        return [(sx, sy), (mid_x, sy), (mid_x, ty), (tx, ty)]

    if route == "orthogonal":
        source_port = edge_port(cfg, "source_port", "source_side", "E0")
        target_port = edge_port(cfg, "target_port", "target_side", "W0")
        sx, sy = source.port(source_port, port_gap)
        tx, ty = target.port(target_port, port_gap)
        if abs(sy - ty) < 1:
            return [(sx, sy), (tx, ty)]
        if "mid_x" in cfg:
            mid_x = float(cfg["mid_x"])
            return [(sx, sy), (mid_x, sy), (mid_x, ty), (tx, ty)]
        if "mid_y" in cfg:
            mid_y = float(cfg["mid_y"])
            return [(sx, sy), (sx, mid_y), (tx, mid_y), (tx, ty)]
        first_x = sx + edge_stub if tx >= sx else sx - edge_stub
        return [(sx, sy), (first_x, sy), (first_x, ty), (tx, ty)]

    if route in {"orthogonal_channel", "branch_down", "branch_up", "loop_channel"}:
        default_source_port = "E0"
        default_target_port = "W0"
        if route == "branch_down":
            default_source_port = "S0"
            default_target_port = "N0"
        elif route == "branch_up":
            default_source_port = "N0"
            default_target_port = "S0"
        elif route == "loop_channel":
            default_source_port = "S0"
            default_target_port = "S0"
        return channel_route(source, target, cfg, layout, "y", default_source_port, default_target_port)

    if route in {"message_channel", "vertical_message"}:
        return channel_route(source, target, cfg, layout, "x", "S0", "N0")

    if route in {"data_short", "data_local"}:
        # Choose a local route by relative position.
        if target.cy > source.cy:
            return [source.point("bottom"), target.point("top")]
        if target.cy < source.cy:
            return [source.point("top"), target.point("bottom")]
        if target.cx > source.cx:
            return [source.point("right"), target.point("left")]
        return [source.point("left"), target.point("right")]

    if route == "bottom_loop":
        source_port = edge_port(cfg, "source_port", "source_side", "S0")
        target_port = edge_port(cfg, "target_port", "target_side", "S0")
        sx, sy = source.port(source_port, port_gap)
        tx, ty = target.port(target_port, port_gap)
        default_loop_y = max(source.y + source.h, target.y + target.h) + float(grid.get("loop_offset", 80))
        loop_y = float(cfg.get("loop_y", default_loop_y))
        return [(sx, sy), (sx, loop_y), (tx, loop_y), (tx, ty)]

    if route == "top_loop":
        source_port = edge_port(cfg, "source_port", "source_side", "N0")
        target_port = edge_port(cfg, "target_port", "target_side", "N0")
        sx, sy = source.port(source_port, port_gap)
        tx, ty = target.port(target_port, port_gap)
        default_loop_y = min(source.y, target.y) - float(grid.get("loop_offset", 80))
        loop_y = float(cfg.get("loop_y", default_loop_y))
        return [(sx, sy), (sx, loop_y), (tx, loop_y), (tx, ty)]

    raise ValueError(f"Unsupported route: {route}")


def apply_layout(input_bpmn: Path, layout_yaml: Path, output_bpmn: Path) -> None:
    layout = load_yaml(layout_yaml)
    tree = ET.parse(input_bpmn)
    root = tree.getroot()

    diagram_id = layout.get("diagram", {}).get("id", "BPMNDiagram_Grid")
    plane_element = layout.get("diagram", {}).get("plane_bpmn_element", "Collaboration_Main")
    plane = get_or_create_diagram(root, diagram_id, plane_element)

    # Optional: clear existing DI on this plane, keeping only what is generated below.
    if layout.get("diagram", {}).get("clear_plane", False):
        for child in list(plane):
            plane.remove(child)

    node_bounds_by_id = compute_node_bounds(layout)
    bounds_by_id = add_pools_from_lanes(layout, node_bounds_by_id)

    # Draw pools first so that StormBPMN renders them as background containers.
    pool_ids = set(layout.get("pools", {}).keys())
    ordered_shape_ids = [eid for eid in bounds_by_id if eid in pool_ids]
    ordered_shape_ids.extend(eid for eid in bounds_by_id if eid not in pool_ids)

    missing: List[str] = []
    for element_id in ordered_shape_ids:
        bounds = bounds_by_id[element_id]
        if find_bpmn_element(root, element_id) is None:
            missing.append(element_id)
            continue
        shape = ensure_shape(plane, element_id)
        set_bounds(shape, bounds)
        if layout.get("nodes", {}).get(element_id, {}).get("is_expanded") is not None:
            shape.set("isExpanded", str(bool(layout["nodes"][element_id]["is_expanded"])).lower())

    source_target = collect_source_target(root)
    edge_cfgs = layout.get("edges", {})
    routing = layout.get("routing", {})
    edge_gap = float(routing.get("edge_gap", 14))

    # Group edges by declared virtual channel. If several edges share the same
    # channel, shift them symmetrically around the channel axis.
    channel_groups: Dict[str, List[str]] = {}
    for edge_id, cfg in edge_cfgs.items():
        channel_id = cfg.get("channel")
        if channel_id:
            channel_groups.setdefault(str(channel_id), []).append(edge_id)

    channel_offsets: Dict[str, float] = {}
    for _channel_id, edge_ids in channel_groups.items():
        n = len(edge_ids)
        for i, edge_id in enumerate(edge_ids):
            channel_offsets[edge_id] = (i - (n - 1) / 2) * edge_gap

    for edge_id, cfg in edge_cfgs.items():
        if find_bpmn_element(root, edge_id) is None:
            missing.append(edge_id)
            continue
        src_id = cfg.get("source")
        tgt_id = cfg.get("target")
        if not src_id or not tgt_id:
            src_id, tgt_id = source_target.get(edge_id, (src_id, tgt_id))
        if not src_id or not tgt_id:
            raise ValueError(f"Edge {edge_id}: cannot infer source/target; specify source and target in YAML")
        if src_id not in bounds_by_id or tgt_id not in bounds_by_id:
            raise ValueError(f"Edge {edge_id}: source/target has no bounds: {src_id} -> {tgt_id}")
        cfg_for_route = dict(cfg)
        cfg_for_route["_channel_offset"] = channel_offsets.get(edge_id, 0)
        points = route_points(
            cfg_for_route.get("route", "orthogonal"),
            bounds_by_id[src_id],
            bounds_by_id[tgt_id],
            cfg_for_route,
            layout,
        )
        edge = ensure_edge(plane, edge_id)
        set_waypoints(edge, points)

    tree.write(output_bpmn, encoding="UTF-8", xml_declaration=True)

    if missing:
        print("WARNING: Some layout IDs were not found in BPMN:", file=sys.stderr)
        for item in missing:
            print(f"  - {item}", file=sys.stderr)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Apply grid-based BPMN-DI layout from YAML")
    parser.add_argument("input_bpmn", type=Path)
    parser.add_argument("layout_yaml", type=Path)
    parser.add_argument("output_bpmn", type=Path)
    args = parser.parse_args(argv)
    apply_layout(args.input_bpmn, args.layout_yaml, args.output_bpmn)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
