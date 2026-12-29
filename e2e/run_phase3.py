"""Run phase3_test/e2e_phase3.py with e2e/.env.test and backend/.env."""

from pathlib import Path
import runpy
import sys
import time

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
TEST_ENV = ROOT / "e2e" / ".env.test"
BACKEND_ENV = ROOT / "backend" / ".env"
CONTROL_FILE = ROOT / "e2e" / "e2e_input.txt"

load_dotenv(TEST_ENV, override=True)
load_dotenv(BACKEND_ENV, override=False)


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
sys.argv = [str(ROOT / "phase3_test" / "e2e_phase3.py")]
runpy.run_path(
    str(ROOT / "phase3_test" / "e2e_phase3.py"),
    run_name="__main__",
)
