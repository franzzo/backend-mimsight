"""Domain exceptions — raised by services, translated to HTTP by routers."""

from uuid import UUID


class DomainException(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class EntityNotFound(DomainException):
    def __init__(self, entity_type: str, entity_id: UUID | str):
        super().__init__(f"{entity_type} not found: {entity_id}")
        self.entity_type = entity_type
        self.entity_id = entity_id


class TenantIsolationViolation(DomainException):
    def __init__(self) -> None:
        super().__init__("Cross-tenant data access denied")


class PermissionDenied(DomainException):
    def __init__(self, action: str, role: str):
        super().__init__(f"Role '{role}' is not permitted to: {action}")
        self.action = action
        self.role = role


class BusinessRuleViolation(DomainException):
    def __init__(self, rule_code: str, message: str, references: list[dict] | None = None):
        super().__init__(f"[{rule_code}] {message}")
        self.rule_code = rule_code
        self.references: list[dict] = references or []


class IngestionError(DomainException):
    def __init__(self, message: str, failed_rows: int = 0, total_rows: int = 0):
        super().__init__(message)
        self.failed_rows = failed_rows
        self.total_rows = total_rows
