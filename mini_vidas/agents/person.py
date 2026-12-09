"""A "vida" de cada habitante."""
from __future__ import annotations

from dataclasses import dataclass, field


FEMININE = {
    "agricultor": "agricultora", "operário": "operária", "professor": "professora", "médico": "médica",
    "enfermeiro": "enfermeira", "mecânico": "mecânica", "pedreiro": "pedreira", "padre/pastor": "pastora",
    "cozinheiro": "cozinheira", "caçador/pescador": "caçadora/pescadora", "funcionário público": "funcionária pública",
    "programador": "programadora", "desempregado": "desempregada", "aposentado": "aposentada",
}
MASCULINE = {"costureira": "costureiro"}


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x


@dataclass
class Personality:
    """Big Five + traços extras, todos em 0..1."""
    openness: float = 0.5
    conscientiousness: float = 0.5
    extraversion: float = 0.5
    agreeableness: float = 0.5
    neuroticism: float = 0.5
    empathy: float = 0.5
    impulsivity: float = 0.5
    greed: float = 0.5
    courage: float = 0.5
    resilience: float = 0.5
    leadership: float = 0.5
    faith: float = 0.5

    def describe(self) -> str:
        traits = []
        def t(v, hi, lo):
            if v > 0.68:
                traits.append(hi)
            elif v < 0.32:
                traits.append(lo)
        t(self.openness, "curioso e criativo", "tradicional e prático")
        t(self.conscientiousness, "disciplinado e organizado", "desorganizado")
        t(self.extraversion, "extrovertido", "reservado")
        t(self.agreeableness, "gentil e cooperativo", "desconfiado e competitivo")
        t(self.neuroticism, "ansioso", "emocionalmente estável")
        t(self.empathy, "muito empático", "frio com os outros")
        t(self.impulsivity, "impulsivo", "cauteloso")
        t(self.greed, "ganancioso", "desapegado")
        t(self.courage, "corajoso", "medroso")
        t(self.resilience, "resiliente", "frágil diante de crises")
        t(self.leadership, "líder nato", "prefere seguir")
        t(self.faith, "muito religioso", "cético")
        return ", ".join(traits) or "temperamento equilibrado"


@dataclass
class Body:
    health: float = 1.0       # 0 = morto
    energy: float = 1.0
    hunger: float = 0.0       # 0 = saciado, 1 = morrendo de fome
    thirst: float = 0.0
    illness: str | None = None
    illness_severity: float = 0.0
    chronic: list[str] = field(default_factory=list)   # diabetes, hipertensão, asma...
    pregnant_days: int = 0
    injured: float = 0.0
    addiction: float = 0.0
    immune: dict = field(default_factory=dict)
    untreated_days: int = 0      # dias seguidos sem tratamento da doença crônica          # doença -> dia até quando está imune


@dataclass
class Needs:
    """Maslow: 0 = totalmente satisfeita, 1 = carência máxima."""
    safety: float = 0.2
    belonging: float = 0.3
    esteem: float = 0.3
    purpose: float = 0.3


@dataclass
class Mind:
    mood: float = 0.6         # 0 triste .. 1 feliz
    stress: float = 0.2
    fear: float = 0.1
    hope: float = 0.6
    trauma: float = 0.0
    morality: float = 0.7     # limiar moral: alto = resiste a roubar/ferir
    trust_institutions: float = 0.6
    beliefs: list[str] = field(default_factory=list)


@dataclass
class Memory:
    day: int
    text: str
    importance: int           # 1..10
    tags: list[str] = field(default_factory=list)
    people: list[int] = field(default_factory=list)


@dataclass
class Relationship:
    kind: str = "conhecido"   # cônjuge, filho, pai/mãe, irmão, amigo, rival, colega, vizinho
    affinity: float = 0.0     # -1..1
    trust: float = 0.3        # 0..1
    respect: float = 0.3


@dataclass
class Person:
    id: int
    name: str
    age: float
    sex: str                  # "M" / "F"
    household_id: int
    profession: str
    education: str
    religion: str
    skills: dict[str, float] = field(default_factory=dict)
    personality: Personality = field(default_factory=Personality)
    body: Body = field(default_factory=Body)
    needs: Needs = field(default_factory=Needs)
    mind: Mind = field(default_factory=Mind)
    memories: list[Memory] = field(default_factory=list)
    relations: dict[int, Relationship] = field(default_factory=dict)
    goals: list[str] = field(default_factory=list)
    money: float = 0.0
    alive: bool = True
    left_city: bool = False
    death_day: int | None = None
    death_cause: str | None = None
    group_id: int | None = None
    employed: bool = True
    featured: bool = False
    last_action: str = "-"
    last_thought: str = ""
    llm_calls_this_month: int = 0
    crimes: int = 0
    days_hungry: int = 0
    days_since_crime: int = 999
    asked_help: int = 0          # quantas vezes pediu ajuda recentemente (cai com o tempo)
    reputation: float = 0.0      # 0 = ficha limpa; 1 = todo mundo sabe que é ladrão/violento
    born_day: int | None = None

    @property
    def active(self) -> bool:
        return self.alive and not self.left_city

    @property
    def is_child(self) -> bool:
        return self.age < 14

    @property
    def is_elder(self) -> bool:
        return self.age >= 70

    @property
    def wellbeing(self) -> float:
        b = self.body
        phys = 1 - max(b.hunger, b.thirst) * 0.7 - (1 - b.health) * 0.5
        psy = self.mind.mood * 0.6 + (1 - self.mind.stress) * 0.4
        n = 1 - (self.needs.safety + self.needs.belonging + self.needs.esteem + self.needs.purpose) / 4
        return clamp(phys * 0.4 + psy * 0.4 + n * 0.2)

    def family_ids(self) -> list[int]:
        fam = {"cônjuge", "filho", "filha", "pai", "mãe", "irmão", "irmã"}
        return [pid for pid, r in self.relations.items() if r.kind in fam]

    def rel(self, other_id: int) -> Relationship:
        r = self.relations.get(other_id)
        if r is None:
            r = Relationship()
            self.relations[other_id] = r
        return r

    @property
    def job(self) -> str:
        """Profissão flexionada no gênero da pessoa."""
        if self.sex == "F":
            return FEMININE.get(self.profession, self.profession)
        return MASCULINE.get(self.profession, self.profession)

    def short(self) -> str:
        return f"{self.name} ({int(self.age)} anos, {self.job})"
