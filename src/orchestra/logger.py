import logging
import sys
from pathlib import Path
from datetime import datetime

LOG_DIR = Path(__file__).resolve().parent.parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
ORCHESTRA_LOG_FILE = LOG_DIR / "orchestra.log"

RESET  = "\033[0m"
BOLD   = "\033[1m"
CYAN   = "\033[96m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
MAGENTA= "\033[95m"
RED    = "\033[91m"
DIM    = "\033[2m"

NODE_COLORS = {
    "SUPERVISOR  ": CYAN,
    "OFFER_AGENT ": GREEN,
    "ANALYTICS   ": YELLOW,
    "DOC_QA      ": MAGENTA,
}


class _ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


class _PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def _build_logger() -> logging.Logger:
    logger = logging.getLogger("orchestra")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if not logger.handlers:
        ch = logging.StreamHandler(sys.stdout)
        ch.setFormatter(_ColorFormatter())
        logger.addHandler(ch)

        fh = logging.FileHandler(ORCHESTRA_LOG_FILE, encoding="utf-8")
        fh.setFormatter(_PlainFormatter())
        logger.addHandler(fh)

    return logger


_logger = _build_logger()


def log(node: str, message: str) -> None:
    """
    Emit a structured orchestration log line to both stdout (with color)
    and logs/orchestra.log (plain text).

    Args:
        node:    One of SUPERVISOR, OFFER_AGENT, ANALYTICS, DOC_QA
        message: The event description
    """
    padded = f"{node:<12}"
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    color = NODE_COLORS.get(padded, RESET)

    plain_line = f"[ORCHESTRA][{padded}] ── {message}"
    color_line = (
        f"{DIM}[{timestamp}]{RESET} "
        f"{BOLD}[ORCHESTRA]{RESET}"
        f"[{color}{padded}{RESET}] ── {message}"
    )

    for handler in _logger.handlers:
        if isinstance(handler, logging.StreamHandler) and handler.stream is sys.stdout:
            handler.stream.write(color_line + "\n")
            handler.stream.flush()
        else:
            handler.stream.write(plain_line + "\n")
            handler.stream.flush()
