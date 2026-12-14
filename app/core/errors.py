from __future__ import annotations

from typing import Any

from fastapi import HTTPException


class AppError(HTTPException):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message, "details": details or {}},
        )
        self.code = code
        self.message = message
        self.details = details or {}


def not_found(message: str = "Not found") -> AppError:
    return AppError(404, "not_found", message)


def conflict(message: str, details: dict[str, Any] | None = None) -> AppError:
    return AppError(409, "conflict", message, details)


def unprocessable(message: str, details: dict[str, Any] | None = None) -> AppError:
    return AppError(422, "unprocessable", message, details)


def forbidden(message: str = "Forbidden") -> AppError:
    return AppError(403, "forbidden", message)


def unauthorized(message: str = "Unauthorized") -> AppError:
    return AppError(401, "unauthorized", message)
