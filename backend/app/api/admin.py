"""Admin-only routes (Session 10). The usage endpoint GET /api/admin/usage is homework (Prompt F.1)."""

from fastapi import APIRouter

router = APIRouter(prefix="/admin", tags=["admin"])
