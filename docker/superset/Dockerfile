# Superset with the DuckDB driver.
# The Superset image runs Python 3.10, and DuckDB 2.0 needs 3.11+, so Superset gets DuckDB 1.5.6 as a
# read-only client. The pipeline (DuckDB 2.0.0) writes data/solarskies.duckdb in the v1.1 storage format
# (see solarskies.analysis.publish_duckdb), which 1.5.6 reads.
FROM apache/superset:latest
USER root
RUN uv pip install --no-cache --python /app/.venv/bin/python duckdb==1.5.6 duckdb-engine==0.17.0 \
 && /app/.venv/bin/python -c "import duckdb, duckdb_engine; print('duckdb', duckdb.__version__)"
COPY --chmod=755 bootstrap.sh /app/solarskies-bootstrap.sh
USER superset
CMD ["/app/solarskies-bootstrap.sh"]
