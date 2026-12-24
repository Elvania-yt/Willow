"""Transcription : voix → texte, avec Whisper small (ONNX, sur le processeur).

Whisper est lancé via onnx-asr sur onnxruntime (signé par Microsoft) : le
« Contrôle intelligent des applications » de Windows bloque ctranslate2, le
moteur de faster-whisper. Le modèle reconnaît lui-même la langue ; on ne
garde que le français et l'anglais.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Callable

import numpy as np

from willow.brain.normalize import normalize_text
from willow.voice import models

log = logging.getLogger("willow.stt")

LANGUAGES = ("fr", "en")
MIN_SECONDS = 0.25
MIN_RMS = 0.002  # environ -54 dB

# Phrases que Whisper invente sur du silence ou du bruit (sous-titres de vidéos).
HALLUCINATIONS = (
    "sous titres realises par", "sous titrage", "merci d avoir regarde",
    "merci de votre attention", "abonnez vous", "thanks for watching",
    "thank you for watching", "subtitles by", "amara org", "please subscribe",
)
NOISE_ONLY = re.compile(r"^[\W_♪]*$")

# Whisper ne connaît pas « Willow » : il l'entend souvent autrement en début
# de phrase. Formes normalisées (minuscules, sans accents ni ponctuation).
WILLOW_MISHEARD = (
    "oui l eau", "ou il eau", "ou il a", "ouilot", "ouilo", "ouelo", "ou elo", "oui lo", "ou illo",
    "willo", "wilo", "vilo", "villo", "billow", "wellow", "we low", "will oh",
)
# Jamais corrigé : « oui le premier », « où est le fichier »… sont de vraies phrases.


# « Mets » est souvent entendu « Mais » / « Met » / « Mer » : corrigé seulement
# devant un article ou un mot de commande (« mais non » reste une vraie réponse).
METS_MISHEARD = {"mais", "met", "mes", "mer"}
COMMAND_NOUNS = {"minuteur", "minuterie", "timer", "chrono", "alarme", "rappel", "musique",
                 "son", "volume", "luminosite", "pause"}
ARTICLES = {"un", "une", "la", "le", "les", "l", "du", "des", "de", "en", "a", "moi", "toi",
            "ma", "mon", "ce", "cette"}

# Phrase d'exemple donnée à Whisper avant d'écouter : elle lui apprend « Willow »
# et l'aide sur les mots très courts (« oui », « non »). Jamais transcrite.
PROMPT = (" Willow, ouvre Spotify. Lance Word. Trouve mon CV. Mets la musique. Monte le son."
          " Mets un minuteur. Ferme Discord. Mes raccourcis. Oui. Non."
          " Willow, open Spotify. Find my file. My shortcuts. Yes. No.")


def clean_transcript(text: str) -> str:
    """Texte utilisable, ou "" si c'est du bruit ou une phrase inventée."""
    return fix_mets(_fix_willow(drop_noise(text)))


def drop_noise(text: str) -> str:
    """Comme clean_transcript, mais sans corriger les mots mal entendus."""
    text = (text or "").strip().strip('"').lstrip("-– ").strip()
    if NOISE_ONLY.match(text):
        return ""
    plain = normalize_text(text)
    if any(h in plain for h in HALLUCINATIONS):
        return ""
    return text.rstrip(".…").strip()


def fix_mets(text: str) -> str:
    prefix = "Willow, " if text.startswith("Willow, ") else ""
    words = text[len(prefix):].split(" ", 2)
    if len(words) >= 2 and normalize_text(words[0]) in METS_MISHEARD:
        second = normalize_text(words[1]).split(" ")[0]
        if second in ARTICLES | COMMAND_NOUNS or words[1].lower().startswith("l'"):
            return prefix + " ".join(["Mets", *words[1:]])
    return text


def _fix_willow(text: str) -> str:
    """« Où il a pause ? » → « Willow, pause ? »."""
    words = re.findall(r"\S+", text)
    for size in (3, 2, 1):
        if len(words) <= size:
            continue
        head = normalize_text(" ".join(words[:size]))
        if head in WILLOW_MISHEARD:
            return "Willow, " + " ".join(words[size:])
    return text


class Transcriber:
    """Interface : transcribe(audio 16 kHz float32) → texte (ou "")."""

    def transcribe(self, audio: np.ndarray) -> str:
        raise NotImplementedError

    def transcribe_ambient(self, audio: np.ndarray) -> str:
        """Phrase captée par l'écoute permanente : mots tels qu'entendus, pas de journal."""
        return self.transcribe(audio)

    def warm_up(self) -> None:
        """Chargement anticipé (facultatif)."""


class WhisperTranscriber(Transcriber):
    def __init__(self, fallback_language: Callable[[], str] = lambda: "fr"):
        self.fallback_language = fallback_language
        self._model = None
        self._prompt_ids: list[int] | None = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                import onnx_asr
                import onnxruntime as ort

                started = time.monotonic()
                options = ort.SessionOptions()
                # La moitié des cœurs (8 au plus) : le plus rapide mesuré, et le
                # jeu ou les applis en cours gardent le reste.
                options.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 2) // 2))
                self._model = onnx_asr.load_model(
                    "whisper", models.WHISPER_SMALL.folder, quantization="int8",
                    sess_options=options, providers=["CPUExecutionProvider"])
                log.info("Modèle de transcription chargé en %.1f s",
                         time.monotonic() - started)
            return self._model

    def warm_up(self) -> None:
        self._load()

    def transcribe(self, audio: np.ndarray) -> str:
        started = time.monotonic()
        text = self._recognize(audio)
        log.info("Transcription en %.2f s", time.monotonic() - started)  # jamais le texte
        return clean_transcript(text)

    def transcribe_ambient(self, audio: np.ndarray) -> str:
        return drop_noise(self._recognize(audio))

    def _recognize(self, audio: np.ndarray) -> str:
        if len(audio) < MIN_SECONDS * 16_000:
            return ""
        # Quasi-silence : Whisper inventerait une phrase (souvent un mot de
        # l'exemple, « Oui »…). Le détecteur de parole filtre déjà en amont.
        if float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))) < MIN_RMS:
            return ""
        model = self._load()
        sound = audio.astype(np.float32)
        try:
            return self._recognize_with_prompt(model.asr, sound)
        except Exception as exc:  # onnx-asr a changé : reconnaissance simple
            log.warning("Reconnaissance guidée indisponible (%s)", type(exc).__name__)
            return model.recognize(sound, language=self.fallback_language())

    def _recognize_with_prompt(self, asr, sound: np.ndarray) -> str:
        """Whisper avec la phrase d'exemple et une langue limitée au français et à l'anglais.

        Utilise l'intérieur d'onnx-asr (version figée) ; en cas de souci,
        transcribe() repasse par l'API publique."""
        tokens = asr._tokens
        features = asr._encode(sound[None, :], np.array([len(sound)], dtype=np.int64))
        detected = int(asr._decoding(features, asr._detect_lang_input, 3)[0, 1])
        allowed = {tokens[f"<|{code}|>"] for code in LANGUAGES}
        if detected not in allowed:
            # Phrase très courte : Whisper hésite (japonais, « pas de sous-titres »…).
            detected = tokens[f"<|{self.fallback_language()}|>"]
        if self._prompt_ids is None:
            self._prompt_ids = [tokens["<|startofprev|>"], *_tokenize(PROMPT, tokens)]
        head = [tokens["<|startoftranscript|>"], detected, tokens["<|transcribe|>"],
                tokens["<|notimestamps|>"]]
        ids = np.array([self._prompt_ids + head], dtype=np.int64)
        out = asr._decoding(features, ids)[0][len(self._prompt_ids):]
        return asr._decode_tokens(out).text


def _tokenize(text: str, vocab: dict[str, int]) -> list[int]:
    """Découpe en jetons Whisper (plus long morceau connu d'abord : valide et suffisant
    pour une phrase d'exemple ; le vrai découpage demanderait un fichier de plus)."""
    from onnx_asr.models.whisper import bytes_to_unicode

    table = bytes_to_unicode()
    chars = "".join(table[b] for b in text.encode("utf-8"))
    ids, i = [], 0
    while i < len(chars):
        for j in range(len(chars), i, -1):
            piece = chars[i:j]
            if piece in vocab and not piece.startswith("<|"):
                ids.append(vocab[piece])
                i = j
                break
        else:
            raise ValueError("caractère inconnu du vocabulaire")
    return ids
