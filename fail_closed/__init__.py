"""Five guards for an agent that acts with no click from a person. Each one stops on doubt."""

from .audit_log import AuditLog, LogCorrupt, read_log
from .circuit_breaker import CircuitBreakerTripped, check_moves
from .mirror_guard import exit_if_mirror, is_mirror
from .plan_gate import PlanMismatch, check_plan_agreement, plan_digest, write_reviewed_plan
from .switch import Switch, SwitchError, read_switch

__version__ = "0.1.0"

__all__ = [
    "AuditLog", "LogCorrupt", "read_log",
    "CircuitBreakerTripped", "check_moves",
    "exit_if_mirror", "is_mirror",
    "PlanMismatch", "check_plan_agreement", "plan_digest", "write_reviewed_plan",
    "Switch", "SwitchError", "read_switch",
]
