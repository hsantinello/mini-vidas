"""Regras do mundo: parâmetros que os cenários podem alterar."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class WorldRules:
    """Tudo que um cenário pode mexer. Valores 1.0 = normal."""
    electricity: bool = True
    running_water: bool = True
    government: bool = True          # polícia, salários públicos, ordem
    market_open: bool = True
    imports: float = 1.0             # comida/remédio vindo de fora (0 = isolada)

    farm_productivity: float = 1.0
    factory_productivity: float = 1.0
    food_spoilage: float = 0.01      # fração do estoque que estraga por dia
    hospital_efficiency: float = 1.0
    police_strength: float = 1.0     # chance de punir crimes
    disease_rate: float = 1.0        # multiplica chance de adoecer
    night_danger: float = 1.0        # multiplica risco de violência
    birth_rate: float = 1.0
    price_level: float = 1.0         # inflação
    water_scarcity: float = 0.0      # 0..1, dificulta conseguir água
    extra: dict = field(default_factory=dict)

    def describe(self) -> str:
        """Descrição curta usada nos prompts."""
        parts = []
        parts.append("há energia elétrica" if self.electricity else "NÃO há energia elétrica")
        parts.append("água encanada funcionando" if self.running_water else "SEM água encanada (precisa buscar em poços/rio)")
        parts.append("governo e polícia atuando" if self.government else "SEM governo nem polícia")
        parts.append("mercado aberto" if self.market_open else "mercado fechado")
        if self.imports < 0.3:
            parts.append("a cidade está praticamente isolada, quase nada chega de fora")
        if self.hospital_efficiency < 0.5:
            parts.append("o hospital mal funciona")
        return "; ".join(parts)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Stock:
    """Estoques compartilhados da cidade."""
    market_food: float = 0.0     # porções de comida à venda
    market_price: float = 3.0    # preço de 1 porção
    medicine: float = 0.0        # doses no hospital
    water_quality: float = 1.0   # 0..1 (baixa = doenças)
    public_treasury: float = 0.0
    gas_bottles: float = 0.0     # botijões de gás à venda
    gas_price: float = 11.0      # ~1,5 dia de salário
