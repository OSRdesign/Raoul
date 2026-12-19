"""Compare speech-to-text settings on French requests spoken by the Piper voices, unpitched, over room noise.

Synthetic speech, so it ranks settings; it does not predict the error rate on a real voice.
"""
import difflib
import pathlib
import re
import sys
import time

import numpy as np
from faster_whisper import WhisperModel
from piper import PiperVoice, SynthesisConfig

HUB = pathlib.Path(__file__).resolve().parent.parent / "hub"
sys.path.insert(0, str(HUB))
from hub import ascii_text
SENTENCES = [
    "Raoul, quelles sont les entités de type énergie dans Home Assistant ?",
    "Raoul, redémarre le serveur Home Assistant.",
    "Raoul, quelle est la température du congélateur ?",
    "Raoul, éteins la cloche et allume la prise du salon.",
    "Raoul, combien consomme la maison en ce moment ?",
    "Raoul, on en est où de ton projet ?",
]
HINTS = "Raoul, Home Assistant, prise, salon, salle à manger, garage"


def clips():
    out, rng = [], np.random.default_rng(3)
    for name, speakers in (("fr_FR-siwis-medium", [None]), ("fr_FR-upmc-medium", ["pierre", "jessica"])):
        voice = PiperVoice.load(HUB / "voices" / f"{name}.onnx")
        for speaker in speakers:
            cfg = SynthesisConfig(speaker_id=voice.config.speaker_id_map[speaker]) if speaker else None
            for text in SENTENCES:
                chunks = list(voice.synthesize(text, cfg))
                pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in chunks]).astype(np.float32)
                n = int(len(pcm) * 16000 / chunks[0].sample_rate)
                a = np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm) / 32768
                a = np.convolve(a, np.r_[1, np.zeros(600), 0.35, np.zeros(900), 0.2])[: len(a)]  # a room
                a = a * 0.35 + rng.normal(0, 0.008, len(a))  # quieter, noisy
                out.append((text, a.astype(np.float32)))
    return out


def words(s):
    return re.findall(r"[a-z0-9]+", ascii_text(s).lower())


def main():
    data = clips()
    for size, beam, hints in (("base", 1, "Raoul"), ("base", 5, HINTS), ("small", 1, HINTS), ("small", 5, HINTS)):
        model = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=8)
        right = total = 0
        start = time.time()
        for text, audio in data:
            segs, _ = model.transcribe(audio, language="fr", beam_size=beam, hotwords=hints, vad_filter=True,
                                       temperature=0.0, condition_on_previous_text=False)
            heard = words(" ".join(s.text for s in segs))
            said = words(text)
            right += sum(b.size for b in difflib.SequenceMatcher(None, said, heard).get_matching_blocks())
            total += len(said)
        noise = np.random.default_rng(1).normal(0, 0.01, 32000).astype(np.float32)
        ghost = " ".join(s.text for s in model.transcribe(noise, language="fr", hotwords=hints, vad_filter=True)[0])
        print(f"{size:6} beam {beam} {'names' if hints == HINTS else 'base setting'}: {100 * right / total:.0f}% of words, "
              f"{(time.time() - start) / len(data):.2f}s per request, on noise: {ghost!r}", flush=True)


if __name__ == "__main__":
    main()
