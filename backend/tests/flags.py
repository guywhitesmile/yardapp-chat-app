import pytest
from dotenv import dotenv_values

TASKS_ON = (dotenv_values("/app/backend/.env").get("FEATURE_TASK_MANAGEMENT") or "").strip().lower() in ("1", "true", "on", "yes")
requires_tasks = pytest.mark.skipif(not TASKS_ON, reason="Formal task management is disabled in V1 (FEATURE_TASK_MANAGEMENT=off)")
