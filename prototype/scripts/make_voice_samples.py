# SPDX-License-Identifier: Apache-2.0
"""Make en.wav, de.wav and mixed.wav in tests/samples with the Piper voices,
for the slow Whisper test. Real phone recordings are better: put en.m4a,
de.m4a and mixed.m4a there instead, and they are used first.

Usage: python scripts/make_voice_samples.py voices/en_US-lessac-medium.onnx voices/de_DE-thorsten-medium.onnx
"""

import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from onsaemiro.adapters.piper import PiperSpeech  # noqa: E402

EN = "We decided the kitchen tiles will be white. I need to order them by Friday."
DE = "Ich schlafe besser, wenn ich abends nicht mehr trainiere. Ich muss einen Termin beim Hausarzt ausmachen."


def main(en_voice: str, de_voice: str) -> None:
    out = Path(__file__).resolve().parent.parent / "tests" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    tts = PiperSpeech({"en": en_voice, "de": de_voice})
    en, de = tts.synthesize(EN, "en"), tts.synthesize(DE, "de")
    (out / "en.wav").write_bytes(en)
    (out / "de.wav").write_bytes(de)
    # mixed: German first, then English, at the English voice's sample rate if they match
    with wave.open(str(out / "en.wav")) as a, wave.open(str(out / "de.wav")) as b:
        if a.getframerate() == b.getframerate():
            with wave.open(str(out / "mixed.wav"), "wb") as m:
                m.setparams(b.getparams())
                m.writeframes(b.readframes(b.getnframes()) + a.readframes(a.getnframes()))
    print(f"samples written to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
