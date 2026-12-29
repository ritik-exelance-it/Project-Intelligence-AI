"""Run e2e_phase3.py with file-controlled worker-stop prompts."""

from pathlib import Path
import runpy
import sys
import time


CONTROL_FILE = Path(__file__).with_name("e2e_input.txt")


class ControlledStdin:
    def readline(self) -> str:
        while True:
            if CONTROL_FILE.exists():
                text = CONTROL_FILE.read_text(encoding="utf-8")
                if text:
                    CONTROL_FILE.write_text("", encoding="utf-8")
                    return text.splitlines()[0] + "\n"
            time.sleep(0.2)

    def read(self, *_args) -> str:
        return self.readline()

    def isatty(self) -> bool:
        return False


sys.stdin = ControlledStdin()
runpy.run_path(
    str(Path(__file__).with_name("e2e_phase3.py")),
    run_name="__main__",
)
