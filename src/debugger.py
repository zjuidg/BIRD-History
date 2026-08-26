import logging
from typeguard import typechecked
from pathlib import Path
from sqlglot.expressions import Expression

class CustomFormatter(logging.Formatter):
    grey = "\x1b[38;20m"
    yellow = "\x1b[33;20m"
    red = "\x1b[31;20m"
    bold_red = "\x1b[31;1m"
    reset = "\x1b[0m"
    str_format = "%(asctime)s - [%(filename)s:%(lineno)d] %(levelname)s: %(message)s "

    FORMATS = {
        logging.DEBUG: grey + str_format + reset,
        logging.INFO: grey + str_format + reset,
        logging.WARNING: yellow + str_format + reset,
        logging.ERROR: red + str_format + reset,
        logging.CRITICAL: bold_red + str_format + reset
    }

    @typechecked
    def format(self, record):
        log_fmt = self.FORMATS.get(record.levelno)
        formatter = logging.Formatter(log_fmt)
        return formatter.format(record)
  
@typechecked
def initLogger():
    logger = logging.getLogger("My_app")
    logger.setLevel(logging.DEBUG)

    # create console handler with a higher log level
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG)

    ch.setFormatter(CustomFormatter())

    logger.addHandler(ch)
    return logger

def initDebugFile(debug_folder_path: str):
    Path(debug_folder_path).mkdir(parents=True, exist_ok=True)
    debug_file = Path(debug_folder_path) / "prompt&Resp.txt"
    if not debug_file.exists():
        with open(debug_file, 'w', encoding='utf-8') as f:
            f.write("")
            f.close()

@typechecked
def debugInfo2File(debug_info: str, file_path: Path, on: bool = True):
    if on:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, 'a', encoding='utf-8') as f:
            f.write(debug_info)

debugger = initLogger()