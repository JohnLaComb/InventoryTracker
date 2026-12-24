import contextvars
import functools
from django.db import connections, transaction
from django.core.exceptions import ImproperlyConfigured

# Thread-safe and async-safe context variable for the active database environment.
# Allowed values: 'default' (Business Database) and 'demo' (Demonstration Database).
_active_environment: contextvars.ContextVar[str] = contextvars.ContextVar(
    "active_environment", default="default"
)

VALID_ENVIRONMENTS = ("default", "demo")


def set_active_environment(env_alias: str) -> contextvars.Token:
    """Set the active database environment context and return the token for restoration."""
    if env_alias not in VALID_ENVIRONMENTS:
        raise ValueError(f"Invalid database environment '{env_alias}'. Must be one of {VALID_ENVIRONMENTS}.")
    return _active_environment.set(env_alias)


def get_active_environment() -> str:
    """Return the active database environment alias ('default' or 'demo')."""
    return _active_environment.get()


def reset_active_environment(token: contextvars.Token) -> None:
    """Reset the active environment context using the provided token."""
    _active_environment.reset(token)


def close_demo_connections():
    """Explicitly closes all open connections to the demonstration database."""
    if "demo" in connections:
        connections["demo"].close()


class EnvironmentDatabaseRouter:
    """
    Database router that dynamically routes ORM read and write queries to the
    explicitly selected environment database:
    - 'default': Business Database (db.sqlite3)
    - 'demo': Demonstration Database (data/demo.sqlite3)

    Strict Protection: An unroutable or invalid environment raises an exception
    rather than silently falling back to the business database.
    Note: Browser sessions are pinned to 'default' to guarantee persistent
    session state across environment navigations.
    """

    def db_for_read(self, model, **hints):
        if model._meta.app_label == "sessions":
            return "default"
        env = get_active_environment()
        if env not in VALID_ENVIRONMENTS:
            raise ImproperlyConfigured(f"Router received invalid active environment: {env}")
        return env

    def db_for_write(self, model, **hints):
        if model._meta.app_label == "sessions":
            return "default"
        env = get_active_environment()
        if env not in VALID_ENVIRONMENTS:
            raise ImproperlyConfigured(f"Router received invalid active environment: {env}")
        return env

    def allow_relation(self, obj1, obj2, **hints):
        # Allow relations if either model is sessions or both objects reside in the same database
        if obj1._meta.app_label == "sessions" or obj2._meta.app_label == "sessions":
            return True
        if obj1._state.db in VALID_ENVIRONMENTS and obj2._state.db in VALID_ENVIRONMENTS:
            return obj1._state.db == obj2._state.db
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        # Allow migrations on both databases so both environments stay schema-synchronized
        return True


def env_atomic(using_or_func=None):
    """
    Dynamic atomic transaction decorator and context manager.
    Unlike standard @transaction.atomic() which hardcodes DEFAULT_DB_ALIAS ('default'),
    @env_atomic resolves the currently active environment at runtime via
    get_active_environment().
    """
    if using_or_func is None or callable(using_or_func):
        func = using_or_func

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            active_db = get_active_environment()
            with transaction.atomic(using=active_db):
                return func(*args, **kwargs)

        return wrapper if func is not None else env_atomic

    # If called with an explicit alias, act like standard transaction.atomic
    return transaction.atomic(using=using_or_func)
