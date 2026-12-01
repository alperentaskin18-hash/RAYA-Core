"""Local microphone gain and level measurements. No sample retention."""

from array import array
import math
from .voice import FRAME
from .core import require


class InputGain:
    def __init__(self, cfg):
        self.gain = 10 ** (cfg.get("gain_db", 0) / 20)
        self.auto = cfg.get("agc", False)
        self.multiplier = 1.0
        self.floor = 40.0

    def process(self, pcm):
        x = array("h", pcm)
        require(len(x) == FRAME, "Expected 20 ms of mono PCM")
        rms = math.sqrt(sum(v * v for v in x) / FRAME)
        if rms < max(120, 2 * self.floor):
            self.floor = 0.94 * self.floor + 0.06 * rms
        target = (
            min(4, max(1, 2400 / max(1, rms * self.gain)))
            if self.auto and rms > max(80, 2 * self.floor)
            else 1
        )
        self.multiplier += 0.2 * (target - self.multiplier)
        gain = self.gain * self.multiplier
        clipped = sum(abs(v * gain) >= 32767 for v in x)
        out = (
            pcm
            if gain == 1
            else array(
                "h", (max(-32768, min(32767, round(v * gain))) for v in x)
            ).tobytes()
        )
        return out, dict(
            dbfs=round(20 * math.log10(max(1, rms) / 32768), 1),
            clipped=clipped,
            gain_db=round(20 * math.log10(gain), 1),
            noise_floor=round(self.floor, 1),
        )


def level(pcm):
    """Peak amplitude of a bounded sample of actual 16-bit playback or input."""
    samples = memoryview(pcm).cast("h")
    return (
        max((abs(x) for x in samples[:: max(1, len(samples) // 160)]), default=0)
        / 32768
    )
