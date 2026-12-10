import type { EngineSource, PresetDefinition, UserConfig } from "../types/domain";
import type { EngineAdapter } from "./engineAdapter";
import { HttpEngineAdapter } from "./httpAdapter";
import { MockEngineAdapter } from "./mockAdapter";

const mockSingleton = new MockEngineAdapter();
const httpSingleton = new HttpEngineAdapter();

/**
 * Adapter factory. Swap engines in one place without touching UI modules.
 */
export function getEngineAdapter(source: EngineSource): EngineAdapter {
  return source === "api" ? httpSingleton : mockSingleton;
}

export const DEFAULT_USER_CONFIG: UserConfig = {
  username: "alex_dev",
  targetElo: 1950,
  stretchElo: 60,
  companyWindow: "3m",
  companyWeights: {
    Google: 1.0,
    Meta: 0.9,
  },
  freshVsRepeat: 0.3,
  fireTransfer: 0.7,
  antiTrap: true,
  topicWeights: {},
  preset: "balanced",
};

export const PRESETS: PresetDefinition[] = [
  {
    id: "balanced",
    label: "Balanced",
    description: "Steady Elo growth + spaced review + high-signal classics",
    patch: {
      preset: "balanced",
      targetElo: 1950,
      stretchElo: 60,
      freshVsRepeat: 0.3,
      fireTransfer: 0.7,
      antiTrap: true,
      companyWindow: "3m",
    },
  },
  {
    id: "interview",
    label: "Interview Crunch",
    description: "Tight 30d company frequency, higher recall repeat, strict anti-trap",
    patch: {
      preset: "interview",
      targetElo: 1850,
      stretchElo: 10,
      freshVsRepeat: 0.65,
      fireTransfer: 0.55,
      antiTrap: true,
      companyWindow: "30d",
      companyWeights: {
        Meta: 1.0,
        Google: 0.9,
        Amazon: 0.85,
        Stripe: 0.75,
      },
    },
  },
  {
    id: "contest",
    label: "Contest",
    description: "High Elo stretch, fresh unsolved problems, traps & math allowed",
    patch: {
      preset: "contest",
      targetElo: 2250,
      stretchElo: 165,
      freshVsRepeat: 0.08,
      fireTransfer: 0.85,
      antiTrap: false,
      companyWindow: "all",
      companyWeights: {},
    },
  },
];
