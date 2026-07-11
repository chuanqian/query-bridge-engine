import subprocess
import sys

from query_bridge_engine import (
    SQLGenerationContext,
    execute_sql,
    fix_sql,
    generate_sql,
    mysql_execute_sql,
    mysql_fix_sql,
    mysql_generate_sql,
)
from query_bridge_engine.sql.context import SQLGenerationContext as CanonicalContext
from query_bridge_engine.sql.execution import (
    execute_sql as canonical_execute_sql,
    mysql_execute_sql as canonical_mysql_execute_sql,
)
from query_bridge_engine.sql.generation import (
    generate_sql as canonical_generate_sql,
    mysql_generate_sql as canonical_mysql_generate_sql,
)
from query_bridge_engine.sql.repair import (
    fix_sql as canonical_fix_sql,
    mysql_fix_sql as canonical_mysql_fix_sql,
)


def test_root_sql_imports_point_to_canonical_implementations() -> None:
    assert SQLGenerationContext is CanonicalContext
    assert generate_sql is canonical_generate_sql
    assert mysql_generate_sql is canonical_mysql_generate_sql
    assert fix_sql is canonical_fix_sql
    assert mysql_fix_sql is canonical_mysql_fix_sql
    assert execute_sql is canonical_execute_sql
    assert mysql_execute_sql is canonical_mysql_execute_sql


def test_importing_settings_does_not_eagerly_load_runtime_modules() -> None:
    script = """
import sys
import query_bridge_engine.settings

assert "query_bridge_engine.agent" not in sys.modules
assert "query_bridge_engine.sse" not in sys.modules
assert "query_bridge_engine.sql.execution" not in sys.modules
"""

    subprocess.run([sys.executable, "-c", script], check=True)
