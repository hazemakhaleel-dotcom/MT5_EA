"""Registry of built-in plug-and-play Block 3 Edge modules."""
from __future__ import annotations

from ..contracts import BaseEdge
from .fast_f3_rth_open import CbotRthOpenEdge
from .module_a_breakout import DonchianBreakoutEdge, TrendlineBreakoutEdge
from .module_b_snapback import KeltnerSnapbackEdge
from .module_c_range_fade import SidewaysKeltnerFadeEdge
from .module_d_calendar import TurnOfMonthEdge
from .template_edge import TemplateEdge

EDGE_REGISTRY: dict[str, type[BaseEdge]] = {
    "A_CTA_DON55_B": DonchianBreakoutEdge,
    "A_TL_H4H1_B": TrendlineBreakoutEdge,
    "B_DKELT15_B": KeltnerSnapbackEdge,
    "C_D1_KELT_S5": SidewaysKeltnerFadeEdge,
    "D_TOM_LS": TurnOfMonthEdge,
    "F3_CBOT_RTH_K10": CbotRthOpenEdge,
    "TEMPLATE_EDGE": TemplateEdge,
}


def make_edge(edge_id: str, **params) -> BaseEdge:
    if edge_id not in EDGE_REGISTRY:
        raise KeyError(f"Unknown edge_id {edge_id!r}. Known: {sorted(EDGE_REGISTRY)}")
    return EDGE_REGISTRY[edge_id](**params)


__all__ = [
    "CbotRthOpenEdge",
    "DonchianBreakoutEdge",
    "EDGE_REGISTRY",
    "KeltnerSnapbackEdge",
    "SidewaysKeltnerFadeEdge",
    "TemplateEdge",
    "TrendlineBreakoutEdge",
    "TurnOfMonthEdge",
    "make_edge",
]
