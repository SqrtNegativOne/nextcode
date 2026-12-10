import type { ModuleDefinition } from "../types/domain";
import { ControlsModule } from "./ControlsModule";
import { InspectorModule } from "./InspectorModule";
import { PatternMatrixModule } from "./PatternMatrixModule";
import { QueueModule } from "./QueueModule";

/**
 * Pluggable Module Registry.
 * Add a new workspace panel simply by appending a ModuleDefinition here —
 * TopBar toggles, localStorage persistence, collapse/expand, and reordering
 * pick it up automatically.
 */
export const MODULE_REGISTRY: ModuleDefinition[] = [
  {
    id: "queue",
    title: "Recommendation Queue",
    shortTitle: "Queue",
    defaultVisible: true,
    defaultOrder: 0,
    defaultSpan: 8,
    component: QueueModule,
  },
  {
    id: "inspector",
    title: "Problem Inspector",
    shortTitle: "Inspector",
    defaultVisible: true,
    defaultOrder: 1,
    defaultSpan: 4,
    component: InspectorModule,
  },
  {
    id: "patterns",
    title: "Pattern Elo Matrix",
    shortTitle: "Patterns",
    defaultVisible: true,
    defaultOrder: 2,
    defaultSpan: 8,
    component: PatternMatrixModule,
  },
  {
    id: "controls",
    title: "Engine Controls",
    shortTitle: "Controls",
    defaultVisible: true,
    defaultOrder: 3,
    defaultSpan: 4,
    component: ControlsModule,
  },
];
