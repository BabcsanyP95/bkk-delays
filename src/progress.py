import sys
import time
from dataclasses import dataclass, field


@dataclass
class StepLogger:
    enabled: bool = True
    start_time: float = field(default_factory=time.perf_counter)
    step_start: float = field(default_factory=time.perf_counter)

    def step(self, message: str) -> None:
        if not self.enabled:
            return
        now = time.perf_counter()
        since_start = now - self.start_time
        since_step = now - self.step_start
        self.step_start = now
        print(f"[{since_start:5.1f}s | +{since_step:4.1f}s] {message}", file=sys.stderr, flush=True)

    def done(self, message: str = "Done") -> None:
        if not self.enabled:
            return
        total = time.perf_counter() - self.start_time
        print(f"[{total:5.1f}s] {message}", file=sys.stderr, flush=True)