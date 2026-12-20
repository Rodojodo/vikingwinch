def resolve_db_password(environment: str, configured_password: str | None) -> str | None:
    """Return the configured database password, failing fast when production has none."""
    if environment == "production" and not configured_password:
        raise RuntimeError(
            "DB_PASSWORD, MYSQLPASSWORD or MYSQL_PASSWORD must be set when ENVIRONMENT=production"
        )
    return configured_password
