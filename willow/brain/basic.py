"""Cerveau basique : mots-clés tolérants aux fautes (RapidFuzz).

Chaque formulation déclarée par les plugins devient un patron de mots
(« ouvre {target} » → [ouvre, <target>]). La commande est alignée mot à mot
sur chaque patron :
- un mot du patron accepte une faute de frappe (« spotfy ») ou une autre
  conjugaison (« ouvre » / « ouvrir ») ;
- un paramètre absorbe un ou plusieurs mots ;
- les petits mots (le, la, the…) et la politesse sont ignorés.

Une phrase fixe l'emporte sur une phrase à paramètre de même qualité
(« ouvre les réglages » n'est pas « ouvre {target} »), et un patron plus précis
sur un patron plus vague (« cherche {q} sur youtube » plutôt que « cherche {q} »).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from willow.brain.base import ACCEPT_SCORE, SUGGEST_SCORE, Brain, ParseResult
from willow.brain.normalize import (
    STOPWORDS,
    Token,
    clean_tokens,
    content_tokens,
    normalize_word,
    tokenize,
)
from willow.plugins.base import IntentSpec

log = logging.getLogger("willow.brain")

_SLOT = re.compile(r"\{(\w+)\}")
SLOT_FACTOR = 0.95  # une phrase à paramètre vaut un peu moins qu'une phrase fixe
ADDRESS_PENALTY = 2  # « willow » retiré du début : légère pénalité
MAX_TOKENS = 30  # mots comparés aux formulations ; au-delà, le dernier paramètre prend tout
MIN_JOINED_LENGTH = 5  # en dessous, comparaison mot à mot exacte seulement
_TRAILING = " \t\r\n?!.,;:«»\"'"


def token_similarity(expected: str, got: str) -> float:
    """Ressemblance de deux mots (0 = différents)."""
    if expected == got:
        return 100.0
    shorter = min(len(expected), len(got))
    if shorter < 4:
        return 0.0  # trop court pour deviner une faute sans se tromper
    prefix = 0
    for a, b in zip(expected, got):
        if a != b:
            break
        prefix += 1
    if prefix >= 4 and prefix >= shorter - 1:
        return 90.0  # même racine : ouvre / ouvrir, lance / lancer
    ratio = fuzz.ratio(expected, got)
    return ratio if ratio >= 75 else 0.0


@dataclass(frozen=True)
class _Slot:
    name: str


@dataclass
class _Pattern:
    spec: IntentSpec
    text: str
    elements: list  # str (mot normalisé) ou _Slot
    order: int
    # Petit mot écrit juste avant chaque paramètre (« à {level} », « de {step} »).
    lead_words: dict[str, str]

    @property
    def literal_count(self) -> int:
        return sum(1 for e in self.elements if isinstance(e, str))

    @property
    def has_slot(self) -> bool:
        return any(isinstance(e, _Slot) for e in self.elements)


def _compile(spec: IntentSpec, text: str, order: int) -> _Pattern:
    elements: list = []
    leads: dict[str, str] = {}
    position = 0
    for match in _SLOT.finditer(text):
        literal = text[position:match.start()]
        elements.extend(t.norm for t in content_tokens(tokenize(literal)) if literal.strip())
        before = tokenize(literal)
        if before and before[-1].norm in STOPWORDS:
            leads[match.group(1)] = before[-1].norm
        elements.append(_Slot(match.group(1)))
        position = match.end()
    tail = text[position:]
    if tail.strip():
        elements.extend(t.norm for t in content_tokens(tokenize(tail)))
    return _Pattern(spec, text, elements, order, leads)


@dataclass
class _Candidate:
    pattern: _Pattern
    score: float
    params: dict[str, str]
    leads: int = 0  # petits mots retrouvés : « monte le son à 80 » / « de 20 »

    def rank(self) -> tuple:
        return (self.score, self.pattern.literal_count, self.leads, -self.pattern.order)


class BasicBrain(Brain):
    def __init__(self, intents: list[IntentSpec]):
        self._patterns: list[_Pattern] = []
        for spec in intents:
            for phrase in spec.phrases:
                pattern = _compile(spec, phrase, len(self._patterns))
                if pattern.literal_count == 0:
                    log.warning("Formulation sans mot-clé ignorée : %s (%s)", phrase, spec.name)
                    continue
                self._patterns.append(pattern)
        self._forbidden = {
            spec.name: {normalize_word(w) for w in spec.forbidden_words} for spec in intents
        }
        self._required = {
            spec.name: {normalize_word(w) for w in spec.required_words} for spec in intents
        }

    def parse(self, text: str) -> ParseResult:
        try:
            return self._parse(text)
        except Exception:
            log.exception("Erreur du cerveau sur une commande")
            return ParseResult(text)

    # --- Analyse ----------------------------------------------------------------

    def _parse(self, text: str) -> ParseResult:
        tokens = clean_tokens(tokenize(text))
        if not tokens:
            return ParseResult(text)

        variants = [(tokens, 0.0)]
        if len(tokens) > 1 and token_similarity("willow", tokens[0].norm) >= 80:
            variants.append((tokens[1:], ADDRESS_PENALTY))

        best: _Candidate | None = None
        for variant_tokens, penalty in variants:
            words = {t.norm for t in variant_tokens}
            content = content_tokens(variant_tokens)
            for pattern in self._patterns:
                if words & self._forbidden[pattern.spec.name]:
                    continue
                required = self._required[pattern.spec.name]
                if required and not words & required:
                    continue
                candidate = self._match(pattern, content, variant_tokens, text)
                if candidate is None:
                    continue
                candidate.score -= penalty
                if best is None or candidate.rank() > best.rank():
                    best = candidate

        if best is None or best.score < SUGGEST_SCORE:
            return ParseResult(text, score=best.score if best else 0.0)
        if best.score < ACCEPT_SCORE:
            return ParseResult(text, score=best.score, suggestion=self._fill(best))
        return ParseResult(text, best.pattern.spec.name, best.params, best.score,
                           matched=self._fill(best))

    def _match(self, pattern: _Pattern, tokens: list[Token], all_tokens: list[Token],
               text: str) -> _Candidate | None:
        alignment = _align(pattern.elements, tokens[:MAX_TOKENS])
        score = None
        params: dict[str, str] = {}
        leads = 0
        if alignment is not None:
            sims, spans = alignment
            score = sum(sims) / len(sims)
            if pattern.has_slot:
                score *= SLOT_FACTOR
                params = {name: _slot_text(text, tokens[a], tokens[b - 1])
                          for name, (a, b) in spans.items()}
                last = pattern.elements[-1]
                if isinstance(last, _Slot):
                    params[last.name] = _last_slot_text(text, pattern, tokens,
                                                        spans[last.name][0], all_tokens)
                if any(not value for value in params.values()):
                    return None
                for name, word in pattern.lead_words.items():
                    index = all_tokens.index(tokens[spans[name][0]])
                    leads += index > 0 and all_tokens[index - 1].norm == word
        if not pattern.has_slot and not pattern.spec.confirm:
            # Rattrape les espaces oubliés ou en trop (« eteinstoi »). Jamais sur
            # un texte court (« ou » ne doit pas devenir « oui »), ni pour une
            # action dangereuse : cette comparaison tolère des mots manquants,
            # et « éteins » seul ne doit pas devenir « éteins le pc ».
            said = " ".join(t.norm for t in tokens)
            expected = " ".join(pattern.elements)
            if min(len(said), len(expected)) >= MIN_JOINED_LENGTH:
                score = max(score or 0.0, fuzz.ratio(said, expected))
        if score is None:
            return None
        return _Candidate(pattern, score, params, leads)

    @staticmethod
    def _fill(candidate: _Candidate) -> str:
        return _SLOT.sub(lambda m: candidate.params.get(m.group(1), m.group(0)), candidate.pattern.text)


def _align(elements: list, tokens: list[Token]):
    """Meilleur alignement patron ↔ mots : (ressemblances, {paramètre: (début, fin)})."""
    best: list = [None]
    literals_after = [sum(1 for e in elements[i + 1:] if isinstance(e, str)) for i in range(len(elements))]

    def walk(ei: int, tj: int, sims: list[float], spans: dict) -> None:
        if ei == len(elements):
            if tj == len(tokens) and sims:
                score = sum(sims) / len(sims)
                if best[0] is None or score > sum(best[0][0]) / len(best[0][0]):
                    best[0] = (list(sims), dict(spans))
            return
        element = elements[ei]
        if isinstance(element, _Slot):
            for end in range(tj + 1, len(tokens) - literals_after[ei] + 1):
                spans[element.name] = (tj, end)
                walk(ei + 1, end, sims, spans)
                del spans[element.name]
        elif tj < len(tokens):
            sim = token_similarity(element, tokens[tj].norm)
            if sim > 0:
                sims.append(sim)
                walk(ei + 1, tj + 1, sims, spans)
                sims.pop()

    walk(0, 0, [], {})
    return best[0]


def _last_slot_text(text: str, pattern: _Pattern, tokens: list[Token], first: int,
                    all_tokens: list[Token]) -> str:
    """Le paramètre qui termine la phrase va jusqu'au dernier mot dit, même au-delà
    des mots comparés. Texte libre : il commence juste après la formulation."""
    if not pattern.spec.free_text or first == 0:
        return _slot_text(text, tokens[first], tokens[-1])
    index = all_tokens.index(tokens[first - 1]) + 1
    if (all_tokens[index].norm == pattern.lead_words.get(pattern.elements[-1].name)
            and all_tokens[index] != tokens[first]):
        index += 1  # « fais-moi penser à {text} » : ce « à » est à la formulation
    return _slot_text(text, all_tokens[index], all_tokens[-1])


def _slot_text(text: str, first: Token, last: Token) -> str:
    """Texte d'origine d'un paramètre, ponctuation interne comprise (« Notepad++ »)."""
    start, stop = first.start, last.end
    # Garde les symboles collés au dernier mot (« ++ », « # »), pas ce qui suit
    # après un espace (politesse retirée, autre mot du patron…).
    while stop < len(text) and not text[stop].isspace() and not text[stop].isalnum():
        stop += 1
    return text[start:stop].strip(_TRAILING)
