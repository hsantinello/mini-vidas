"""A cidade: locais, casas (famílias), estoques e regras."""
from __future__ import annotations

from dataclasses import dataclass, field

from .clock import Clock
from .resources import Stock, WorldRules


@dataclass
class Place:
    id: str
    name: str
    kind: str          # home, market, farm, factory, hospital, school, church, square, police, well, river
    capacity: int = 50


@dataclass
class Household:
    id: int
    members: list[int] = field(default_factory=list)
    food: float = 10.0       # porções guardadas em casa
    water: float = 10.0      # litros/porções de água
    money: float = 100.0
    has_garden: bool = False
    has_well: bool = False
    has_generator: bool = False
    tools: int = 1
    weapons: int = 0
    security: float = 0.5    # 0..1 (trancas, cães...)
    gas: float = 0.0         # kg de gás de cozinha (botijão P13 = 13 kg)
    firewood: float = 0.0    # kg de lenha
    cooking: str = "gás"     # como cozinhou hoje: gás, lenha ou cru


DEFAULT_PLACES = [
    Place("market", "Mercado Central", "market", 200),
    Place("farm", "Fazendas do Vale", "farm", 300),
    Place("factory", "Fábrica Têxtil", "factory", 200),
    Place("hospital", "Hospital Municipal", "hospital", 60),
    Place("school", "Escola Estadual", "school", 300),
    Place("church", "Igreja Matriz", "church", 300),
    Place("square", "Praça da Matriz", "square", 500),
    Place("police", "Delegacia", "police", 40),
    Place("well", "Poço Comunitário", "well", 100),
    Place("river", "Rio Claro", "river", 500),
    Place("forest", "Mata do Morro", "forest", 500),
]


@dataclass
class City:
    name: str
    rules: WorldRules = field(default_factory=WorldRules)
    stock: Stock = field(default_factory=Stock)
    clock: Clock = field(default_factory=Clock)
    places: dict[str, Place] = field(default_factory=lambda: {p.id: p for p in DEFAULT_PLACES})
    households: dict[int, Household] = field(default_factory=dict)
    wild_food: float = 0.0       # caça/pesca/coleta disponível (renova lentamente)
    wild_food_capacity: float = 0.0
    wood: float = 0.0            # lenha seca ao alcance a pé (kg); acaba se a mata for desmatada
    wood_capacity: float = 0.0

    def describe(self) -> str:
        return (f"{self.name}, cidade pequena do interior. Hoje é {self.clock.label()} ({self.clock.season}). "
                f"Situação: {self.rules.describe()}. "
                f"Comida à venda no mercado: {int(self.stock.market_food)} porções a R${self.stock.market_price:.2f}.")
