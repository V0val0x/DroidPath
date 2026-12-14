import type { MacroExecutionEvent } from "./types";

export type RouteStatus = "idle" | "running" | "awaiting" | "done" | "failed";
export type RouteEdgeState = "planned" | "active" | "awaiting" | "done" | "failed";

/** Progress of one A* route over the edges of the Spatial Graph. */
export interface RouteHighlight {
  planned: string[];
  done: string[];
  active: string | null;
  status: RouteStatus;
}

export const IDLE_ROUTE: RouteHighlight = { planned: [], done: [], active: null, status: "idle" };

/** Pure reducer: the next highlight after a HUD event. */
export function reduceRoute(route: RouteHighlight, event: MacroExecutionEvent): RouteHighlight {
  switch (event.type) {
    case "pathComputed":
      return { planned: event.edgeIds ?? [], done: [], active: null, status: "running" };
    case "willExecuteAction":
      return { ...route, active: route.planned[event.stepIndex] ?? null, status: "running" };
    case "stepSettled": {
      const id = event.report.edgeId;
      const done = route.done.includes(id) ? route.done : [...route.done, id];
      return { ...route, done, active: route.active === id ? null : route.active };
    }
    case "awaitingConfirmation":
      return {
        ...route,
        active: route.planned[event.stepIndex] ?? route.active,
        status: "awaiting",
      };
    case "completed":
      return { ...route, active: null, status: "done" };
    case "failed":
      return route.status === "idle" ? route : { ...route, status: "failed" };
    default:
      return route;
  }
}

/** How one edge should look, or null when it is not part of the route. */
export function routeEdgeState(route: RouteHighlight, edgeId: string): RouteEdgeState | null {
  if (edgeId === route.active) {
    if (route.status === "awaiting") return "awaiting";
    if (route.status === "failed") return "failed";
    return "active";
  }
  if (route.done.includes(edgeId)) return "done";
  return route.planned.includes(edgeId) ? "planned" : null;
}

/** Marks the drawn edges and their screens. Safe to call after every redraw. */
export function applyRoute(svg: SVGSVGElement, route: RouteHighlight): void {
  const lit = new Map<string, RouteEdgeState>();
  const firstNode = svg.querySelector(".graph-node");
  for (const line of Array.from(svg.querySelectorAll<SVGLineElement>("line[data-edge-id]"))) {
    const state = routeEdgeState(route, line.dataset.edgeId ?? "");
    if (!state) {
      delete line.dataset.route;
      continue;
    }
    line.dataset.route = state;
    // Parallel edges share one line on screen: the route goes on top.
    if (firstNode) svg.insertBefore(line, firstNode);
    for (const hash of [line.dataset.from, line.dataset.to]) {
      if (hash && lit.get(hash) !== "done") lit.set(hash, state);
    }
  }
  for (const node of Array.from(svg.querySelectorAll<SVGGElement>(".graph-node"))) {
    const state = lit.get(node.dataset.hash ?? "");
    if (state) node.dataset.route = state;
    else delete node.dataset.route;
  }
}
