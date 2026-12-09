"""Cenário em código: a cidade fica sem energia elétrica por tempo indeterminado."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import Scenario

if TYPE_CHECKING:
    from ..sim.engine import World


class NoElectricity(Scenario):
    name = "no_electricity"
    title = "Uma cidade sem energia elétrica"
    description = ("Um apagão total e permanente atinge a cidade. Sem geladeiras, bombas d'água, fábricas, "
                   "internet nem iluminação. O resto do país também foi afetado e a ajuda externa é incerta.")

    def on_start(self, world: "World") -> None:
        r = world.city.rules
        r.electricity = False
        r.factory_productivity = 0.0
        r.food_spoilage = 0.05          # sem refrigeração
        r.hospital_efficiency = 0.45
        r.night_danger = 1.6
        r.imports = 0.6
        self.announce(world, "A energia elétrica acabou em toda a cidade. Ninguém sabe quando vai voltar.", 9,
                      "A luz acabou na cidade inteira. Disseram que vai voltar logo, mas ninguém sabe ao certo.")

    def on_day(self, world: "World") -> None:
        d, r, s = world.day, world.city.rules, world.city.stock
        if d == 3:
            r.running_water = False
            self.announce(world, "As bombas pararam: a água encanada acabou. Agora é preciso buscar água no poço ou no rio.", 8)
        if d == 20:
            for hh in world.city.households.values():
                hh.has_generator = False
            self.announce(world, "O combustível dos geradores acabou. Nem quem tinha gerador tem mais energia.", 6)
        if d == 30:
            r.imports = 0.3
            r.price_level = 1.8
            self.announce(world, "Os caminhões de abastecimento ficaram raros. Os preços dispararam.", 8)
        if d == 45:
            r.food_spoilage = 0.025
            self.announce(world, "Os moradores reaprenderam a salgar, secar e defumar alimentos para não estragarem.", 5)
        if d == 60:
            r.police_strength = 0.5
            r.hospital_efficiency = 0.3
            self.announce(world, "Sem salário, metade dos policiais e enfermeiros deixou de trabalhar.", 8)
        if d == 120:
            r.imports = 0.08
            r.government = False
            r.police_strength = 0.15
            self.announce(world, "A prefeitura parou de funcionar. Não há mais governo nem polícia organizada.", 10)
        if d == 180:
            s.medicine = min(s.medicine, 5)
            self.announce(world, "Os remédios do hospital praticamente acabaram.", 8)
        if d == 360:
            r.price_level = 3.0
            self.announce(world, "Um ano inteiro sem energia. Muitos já não acreditam que ela vai voltar.", 9)
        # o mercado vai desaparecendo conforme o dinheiro perde valor
        if d > 200 and r.market_open and s.market_food < len(world.active_people()) * 0.2:
            r.market_open = False
            self.announce(world, "O Mercado Central fechou as portas. Sobrou a feira: o que a roça produz, caro, e muito escambo.", 9)
