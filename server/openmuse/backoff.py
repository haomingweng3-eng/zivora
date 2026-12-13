"""退避重试参数，对齐原版协调器：

```js
Pj = { none: 0, equal: 0.5, full: 1 }          // jitter 三档
i = min(maxDelayMs, backoffFactor ** (n - 1))
u = min(maxDelayMs, initialDelayMs * i)
lowMs = u * (1 - jitter); highMs = u
```

原版按 jitter 档位给出一个区间（lowMs..highMs），实际等待在区间内取值。
"""
from __future__ import annotations

import random
from dataclasses import dataclass

JITTER = {"none": 0.0, "equal": 0.5, "full": 1.0}


@dataclass(frozen=True)
class Backoff:
    initial_ms: float = 500.0
    factor: float = 2.0
    max_ms: float = 30_000.0
    jitter: str = "full"

    def window(self, attempt: int) -> tuple[float, float]:
        """第 attempt 次重试的等待区间（毫秒）。attempt 从 1 开始。"""
        step = min(self.max_ms, self.factor ** (max(1, attempt) - 1))
        upper = min(self.max_ms, self.initial_ms * step)
        ratio = JITTER.get(self.jitter, 1.0)
        return upper * (1 - ratio), upper

    def delay(self, attempt: int, rand: random.Random | None = None) -> float:
        low, high = self.window(attempt)
        if high <= 0:
            return 0.0
        rng = rand or random
        return low if low == high else rng.uniform(low, high)

    def seconds(self, attempt: int, rand: random.Random | None = None) -> float:
        return self.delay(attempt, rand) / 1000.0
