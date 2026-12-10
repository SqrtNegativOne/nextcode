"""Quick ablation testing Samejima 3-category Ordinal Hierarchical Glicko (M10)
on the cached Codeforces longitudinal sample (cf_sample.json).

Categories:
  0: Fail (is_ac == 0)                     -> P(fail)      = 1 - P1
  1: Struggled AC (is_ac == 1, wa >= 1)    -> P(struggled) = P1 - P2
  2: Clean 1-shot AC (is_ac == 1, wa == 0) -> P(clean)     = P2

where:
  P1 = sigmoid(Q * g * (theta_eff - beta))           [Eventual AC threshold]
  P2 = sigmoid(Q * g * (theta_eff - (beta + tau)))   [Clean 1-shot threshold]
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from benchmarks import cf_benchmark as cb


class OrdinalHierarchicalGlicko(cb.HierarchicalGlickoModel):
    def __init__(self, name: str, tau_elo: float = 250.0, **kwargs) -> None:
        super().__init__(name, **kwargs)
        self.tau_elo = tau_elo

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        phi0_eff = self._inflated_global_phi(timestamp)
        v0 = phi0_eff * phi0_eff
        weights = self._tag_weights(tags)

        theta_eff = self.theta0
        v_tags: list[tuple[str, float, float]] = []
        v_skill = v0
        for t, w in weights:
            d_t = self.delta.get(t, 0.0)
            ph_t = self._inflated_tag_phi(t, timestamp)
            vt = ph_t * ph_t
            theta_eff += w * d_t
            v_skill += (w * w) * vt
            v_tags.append((t, w, vt))

        g_p = cb._glicko_g(cb.PROBLEM_RD)
        s = cb.Q * g_p
        p1 = cb._sigmoid(s * (theta_eff - problem_rating))
        p2 = cb._sigmoid(s * (theta_eff - (problem_rating + self.tau_elo)))

        if is_ac == 0:
            score = -s * p1
            tau_obs = (s * s) * p1 * (1.0 - p1)
        elif wa_count == 0:
            if self.eta > 0.0:
                p_obs = self.eta + (1.0 - self.eta) * p2
                w_un = ((1.0 - self.eta) * p2) / p_obs
                score = s * w_un * (1.0 - p2)
                tau_obs = (s * s) * ((1.0 - self.eta) * p2 * p2 * (1.0 - p2) / p_obs)
            else:
                score = s * (1.0 - p2)
                tau_obs = (s * s) * p2 * (1.0 - p2)
        else:
            # Exact derivative of log(p1 - p2) = s * (1 - p1 - p2)
            score = s * (1.0 - p1 - p2)
            tau_obs = (s * s) * (p1 * (1.0 - p1) + p2 * (1.0 - p2))

        denom = 1.0 + tau_obs * v_skill
        self.theta0 += (v0 / denom) * score
        v0_new = max(1.0, v0 * (1.0 - (tau_obs * v0) / denom))
        self.phi0 = max(self.phi0_min, math.sqrt(v0_new))
        self.last_global_ts = timestamp

        for t, w, vt in v_tags:
            d_new = self.delta.get(t, 0.0) + ((w * vt) / denom) * score
            self.delta[t] = max(-500.0, min(500.0, d_new))
            vt_new = max(1.0, vt * (1.0 - (tau_obs * (w * w) * vt) / denom))
            self.phi_tag[t] = max(self.phi_tag_min, math.sqrt(vt_new))
            self.last_tag_ts[t] = timestamp

        n_seen = len(self.delta)
        if n_seen >= 3:
            prec_sum = sum(1.0 / (self.phi_tag.get(t, self.phi_tag_init) ** 2) for t in self.delta)
            w_sum = sum(
                d_val / (self.phi_tag.get(t, self.phi_tag_init) ** 2)
                for t, d_val in self.delta.items()
            )
            if prec_sum > 0.0:
                md = (w_sum / prec_sum) * (n_seen / (n_seen + 3.0))
                self.theta0 += md
                for t in self.delta:
                    self.delta[t] -= md

        self.theta0 = max(400.0, min(3600.0, self.theta0))


def main() -> None:
    cache_path = Path(__file__).resolve().parent / "data" / "cf_sample.json"
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    tag_spec = cb.build_tag_specificity(data)
    users_eps = [
        cb.reconstruct_episodes(u["handle"], u["rating"], u["band"], u["submissions"])
        for u in data["users"]
    ]

    models: list[cb.SkillModel] = [
        cb.HierarchicalGlickoModel("M5  (Binary, eta=0)", tag_specificity=tag_spec, eta=0.0),
        cb.HierarchicalGlickoModel("M7  (Binary, eta=0.03)", tag_specificity=tag_spec, eta=0.03),
        cb.HierarchicalGlickoModel("M6  (4-Bucket WA)", tag_specificity=tag_spec, use_wa_friction=True),
    ]
    for tau in (150.0, 225.0, 300.0, 375.0, 450.0):
        models.append(
            OrdinalHierarchicalGlicko(
                f"M10 (Ord tau={int(tau)}, eta=0)", tau_elo=tau, tag_specificity=tag_spec, eta=0.0
            )
        )
        models.append(
            OrdinalHierarchicalGlicko(
                f"M10b(Ord tau={int(tau)}, eta=0.03)", tau_elo=tau, tag_specificity=tag_spec, eta=0.03
            )
        )

    header = (
        f"{'Model':<34} | {'All LL':>7} {'All ECE':>7} | "
        f"{'Con LL':>7} {'Con Br':>7} {'Con AUC':>7} {'Con Bias':>8} {'Con ECE':>7}"
    )
    print(header)
    print("-" * len(header))

    for m in models:
        all_p: list[float] = []
        all_y: list[int] = []
        con_p: list[float] = []
        con_y: list[int] = []
        for eps in users_eps:
            m.reset()
            for e in eps:
                p = m.predict(e.problem_rating, e.tags, e.timestamp)
                if e.episode_idx >= 10:
                    all_p.append(p)
                    all_y.append(e.is_ac)
                    if e.is_contest:
                        con_p.append(p)
                        con_y.append(e.is_ac)
                m.update(e.problem_rating, e.tags, e.timestamp, e.is_ac, e.wa_count)
        ma = cb.compute_metrics(all_p, all_y)
        mc = cb.compute_metrics(con_p, con_y)
        print(
            f"{m.name:<34} | {ma.log_loss:7.5f} {ma.ece:7.5f} | "
            f"{mc.log_loss:7.5f} {mc.brier:7.5f} {mc.roc_auc:7.5f} {mc.mean_bias:+8.5f} {mc.ece:7.5f}"
        )


if __name__ == "__main__":
    main()
