"""Sets up the log. Every entry is one line of JSON, which log tools can search."""

import json
import logging


class JsonFormatter(logging.Formatter):
    """Turns a log entry into one line of JSON."""

    def format(self, record: logging.LogRecord) -> str:
        """Build the line for one log entry.

        Args:
            record: The log entry.

        Returns:
            The entry as JSON.
        """
        logEntry = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            logEntry["error"] = self.formatException(record.exc_info)
        return json.dumps(logEntry, ensure_ascii=False)


def setUpLogging() -> None:
    """Send the application's own log entries to the console as JSON."""
    consoleHandler = logging.StreamHandler()
    consoleHandler.setFormatter(JsonFormatter())
    applicationLogger = logging.getLogger("app")
    applicationLogger.setLevel(logging.INFO)
    applicationLogger.handlers = [consoleHandler]
