class BusinessRuleError(Exception):
    code = "BUSINESS_RULE_ERROR"
    http_status = 400

    def __init__(self, message: str, code: str | None = None, http_status: int | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if http_status:
            self.http_status = http_status
        self.details = details or {}


class CreditLimitExceededError(BusinessRuleError):
    code = "CREDIT_LIMIT_EXCEEDED"
    http_status = 422


class InsufficientStockError(BusinessRuleError):
    code = "INSUFFICIENT_STOCK"
    http_status = 422


class InvalidStateError(BusinessRuleError):
    code = "INVALID_STATE"
    http_status = 409
