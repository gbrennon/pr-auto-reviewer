"""Tests for PythonLoggerAdapter."""

import logging

import pytest

from pr_auto_reviewer.infrastructure.python_logger_adapter import (
    PythonLoggerAdapter,
)


class TestPythonLoggerAdapter:
    """Map logger methods to distinct Linux priorities."""

    @pytest.mark.parametrize(
        ("method_name", "priority", "level", "level_name"),
        [
            ("emerg", 0, 60, "EMERG"),
            ("alert", 1, 55, "ALERT"),
            ("crit", 2, 51, "CRIT"),
            ("err", 3, 41, "ERR"),
            ("warning", 4, 31, "WARNING"),
            ("notice", 5, 25, "NOTICE"),
            ("info", 6, 20, "INFO"),
            ("debug", 7, 10, "DEBUG"),
        ],
    )
    def test_each_method_emits_message_at_its_linux_priority(
        self,
        caplog,
        method_name: str,
        priority: int,
        level: int,
        level_name: str,
    ) -> None:
        logger_name = "test_python_logger_adapter"
        caplog.set_level(logging.DEBUG, logger=logger_name)
        adapter = PythonLoggerAdapter(logging.getLogger(logger_name))
        message = f"message for {method_name}"

        getattr(adapter, method_name)(message)

        record = caplog.records[-1]
        assert record.message == message
        assert record.levelno == level
        assert record.levelname == level_name
        assert record.syslog_priority == priority

    def test_standard_python_level_names_are_preserved(self) -> None:
        assert logging.getLevelName(logging.CRITICAL) == "CRITICAL"
        assert logging.getLevelName(logging.ERROR) == "ERROR"
        assert logging.getLevelName(logging.WARNING) == "WARNING"
        assert logging.getLevelName(logging.INFO) == "INFO"
        assert logging.getLevelName(logging.DEBUG) == "DEBUG"
