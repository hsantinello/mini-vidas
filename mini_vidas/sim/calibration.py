"""Calibragem: compara o que a simulação produz com números do mundo real.

Duas famílias de metas:
- "normal": a cidade sem cenário deve se parecer com uma cidade brasileira comum (IBGE, Atlas da Violência).
- "crise": o cenário (padrão: sem energia) deve cair dentro do que crises reais mostraram — Porto Rico depois do
  furacão Maria (2017), Venezuela no apagão de 2019, Cuba no Período Especial (anos 90), o cerco de Sarajevo.
  Nenhuma crise real é igual à simulada, então essas metas são faixas largas de ordem de grandeza, e cada uma
  diz a força da evidência.

Os valores da simulação são somados sobre todas as rodadas (muitas pessoas-ano) e vêm com intervalo de 80%
por bootstrap (reamostrando rodadas).
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

Runs = list[dict]


@dataclass
class Target:
    id: str
    group: str            # "normal" ou "crise"
    title: str
    unit: str
    low: float
    high: float
    real: str             # valor real, em texto
    source: str           # fonte (markdown)
    strength: str         # forte | média | fraca
    metric: Callable[[Runs, Runs], float]   # (rodadas normal, rodadas crise) -> valor
    note: str = ""
    scored: bool = True   # metas só informativas não entram na nota


# ------------------------------------------------------------------ medidas
def _py(runs: Runs, d0: int = 0, d1: int | None = None) -> float:
    """Pessoas-ano vividas na cidade."""
    tot = 0.0
    for r in runs:
        pop = r["series"]["population"][d0:d1]
        tot += sum(pop) / 360
    return max(tot, 1e-9)


def _deaths(runs: Runs, d0=0, d1=10 ** 9, causes: tuple | None = None, prefix: str | None = None) -> int:
    n = 0
    for r in runs:
        for day, cause in r["deaths_list"]:
            if d0 <= day < d1 and (causes is None or cause in causes) and (prefix is None or cause.startswith(prefix)):
                n += 1
    return n


def _events(runs: Runs, kind: str, d0=0, d1=10 ** 9) -> int:
    return sum(sum(1 for d in r["event_days"][kind] if d0 <= d < d1) for r in runs)


def death_rate(b, c):
    return 1000 * _deaths(b) / _py(b)


def birth_rate(b, c):
    return 1000 * sum(r["births_total"] for r in b) / _py(b)


def homicide_rate(b, c):
    return 1e5 * _deaths(b, causes=("assassinato",)) / _py(b)


def property_crime_rate(b, c):
    return 1e5 * (_events(b, "roubo") + _events(b, "assalto")) / _py(b)


def starvation_rate(b, c):
    return 1e5 * _deaths(b, causes=("fome", "desidratação")) / _py(b)


def migration_rate(b, c):
    return 100 * sum(len(r["migrants_list"]) for r in b) / _py(b)


def excess_6m(b, c):
    base = _deaths(b, 0, 180) / _py(b, 0, 180)
    cris = _deaths(c, 0, 180) / _py(c, 0, 180)
    return 100 * (cris / max(base, 1e-9) - 1)


def excess_y1(b, c):
    base = _deaths(b, 0, 360) / _py(b, 0, 360)
    cris = _deaths(c, 0, 360) / _py(c, 0, 360)
    return 100 * (cris / max(base, 1e-9) - 1)


def violence_share_y1(b, c):
    return 100 * _deaths(c, 0, 360, causes=("assassinato", "ferimentos")) / max(1, _deaths(c, 0, 360))


def care_share_y1(b, c):
    chronic = _deaths(c, 0, 360, prefix="complicações de")
    return 100 * chronic / max(1, _deaths(c, 0, 360))


def starvation_share_y1(b, c):
    return 100 * _deaths(c, 0, 360, causes=("fome", "desidratação")) / max(1, _deaths(c, 0, 360))


def migration_y1(b, c):
    start = sum(r["series"]["population"][0] for r in c)
    return 100 * sum(sum(1 for d in r["migrants_list"] if d is not None and d < 360) for r in c) / max(1, start)


def theft_ratio_y1(b, c):
    rb = (_events(b, "roubo", 0, 360) + _events(b, "assalto", 0, 360)) / _py(b, 0, 360)
    rc = (_events(c, "roubo", 0, 360) + _events(c, "assalto", 0, 360)) / _py(c, 0, 360)
    return rc / max(rb, 1e-9)


def looting_prob_y1(b, c):
    return 100 * sum(1 for r in c if any(d < 360 for d in r["event_days"]["saque"])) / max(1, len(c))


def wood_left_y2(b, c):
    vals = [r["series"]["wood_left"][min(719, len(r["series"]["wood_left"]) - 1)] for r in c]
    return 100 * sum(vals) / max(1, len(vals))


IBGE = "[IBGE, Registro Civil / Boletim 2022](https://biblioteca.ibge.gov.br/visualizacao/periodicos/2/bn_2022_v30_art03.pdf)"
ATLAS = "[Atlas da Violência 2024 (Ipea/FBSP)](https://www.ipea.gov.br/portal/categories/45-todas-as-noticias/noticias/15781-atlas-da-violencia-brasil-registrou-45-747-homicidios-em-2023-menor-taxa-em-11-anos-mas-violencia-contra-criancas-ainda-preocupa)"
FBSP = "[Anuário Brasileiro de Segurança Pública](https://forumseguranca.org.br/)"
GWU = "[GWU/UPR 2018 — Lancet Planetary Health](https://hsrc.himmelfarb.gwu.edu/sphhs_global_facpubs/635)"
KISHORE = "[Kishore et al., NEJM 2018](https://dash.harvard.edu/bitstream/1/37309252/1/nejmsa1803972.pdf)"
CENSUS_PR = "[US Census 2018 — Porto Rico](https://www.bloomberg.com/news/articles/2018-12-19/puerto-rico-lost-130-000-residents-after-maria-hit-u-s-census)"
VENEZUELA = "[Apagão da Venezuela 2019](https://www.foxbusiness.com/markets/venezuelan-city-devastated-by-looting-during-power-outages)"
CUBA = "[Franco et al., Am J Epidemiol 2007 / BMJ 2013](https://pubmed.ncbi.nlm.nih.gov/17881386/)"
SARAJEVO = "[Cerco de Sarajevo — FAMA Collection](https://famacollection.org/sarajevo-eng/ktmsa-4-19)"

TARGETS: list[Target] = [
    # -------------------------------------------------------------- cidade normal
    Target("mortalidade", "normal", "Taxa de mortalidade", "por mil/ano", 4.5, 9.5,
           "6,6 por mil (Brasil, 2021)", IBGE, "forte", death_rate,
           "faixa larga: cidade pequena tem estrutura etária variável"),
    Target("natalidade", "normal", "Taxa de natalidade", "por mil/ano", 9, 17,
           "13,8 por mil (2021) e caindo", IBGE, "forte", birth_rate),
    Target("homicidio", "normal", "Homicídios", "por 100 mil/ano", 5, 60,
           "21,7 por 100 mil (2022); Bahia 45", ATLAS, "forte", homicide_rate,
           "com 100 habitantes, espera-se ~2 homicídios a cada 9.000 pessoas-ano"),
    Target("crime_patrimonio", "normal", "Roubos e furtos", "por 100 mil/ano", 400, 4000,
           "só celulares: 371–461 por 100 mil registrados; o total (com subnotificação) é várias vezes maior",
           FBSP, "média", property_crime_rate),
    Target("fome_normal", "normal", "Mortes por fome/sede", "por 100 mil/ano", 0, 2,
           "quase zero no Brasil atual", IBGE, "forte", starvation_rate),
    Target("migracao_normal", "normal", "Mudança para outra cidade", "% ao ano", 0.5, 4,
           "sem número oficial anual verificado; censos indicam mobilidade de poucos % ao ano", IBGE, "fraca",
           migration_rate, scored=False),
    # -------------------------------------------------------------- crise
    Target("excesso_6m", "crise", "Excesso de mortes nos 6 primeiros meses", "% acima do normal", 20, 200,
           "Porto Rico/Maria: +22% em 6 meses (com ajuda federal e energia voltando aos poucos); "
           "pesquisa domiciliar estimou bem mais em 3 meses", f"{GWU}; {KISHORE}", "forte", excess_6m,
           "o cenário simulado é mais duro (sem energia nunca, sem ajuda de fora), então espera-se acima de +22%"),
    Target("excesso_1ano", "crise", "Excesso de mortes no 1º ano", "% acima do normal", 15, 250,
           "mesma referência; Cuba nos anos 90 teve aumento pequeno da mortalidade total", f"{GWU}; {CUBA}",
           "média", excess_y1),
    Target("violencia_1ano", "crise", "Mortes violentas entre as mortes do 1º ano", "%", 0, 15,
           "em Porto Rico e Cuba o excesso veio de saúde, não de violência", f"{GWU}; {CUBA}", "média",
           violence_share_y1),
    Target("cronicos_1ano", "crise", "Mortes por doença crônica sem tratamento no 1º ano", "% das mortes", 15, 70,
           "Porto Rico: ~1/3 das mortes ligadas a falta de atendimento médico", KISHORE, "média", care_share_y1),
    Target("fome_1ano", "crise", "Mortes por fome/sede no 1º ano", "% das mortes", 0, 10,
           "Cuba perdeu ~36% das calorias (2.899→1.863/dia) sem mortes em massa por fome", CUBA, "média",
           starvation_share_y1),
    Target("migracao_1ano", "crise", "Pessoas que foram embora no 1º ano", "% da população", 2, 15,
           "Porto Rico perdeu ~3,9% da população em 1 ano depois do Maria", CENSUS_PR, "forte", migration_y1,
           "o cenário simulado não tem fim previsto, então espera-se igual ou maior"),
    Target("roubo_multiplicador", "crise", "Roubos no 1º ano vs. cidade normal", "vezes", 1.5, 10,
           "sem estatística confiável; relatos de Cuba (roubo de gado dobrou) e Argentina 2001 indicam alta de poucas vezes, não dezenas",
           CUBA, "fraca", theft_ratio_y1),
    Target("saque", "crise", "Rodadas com saque ao mercado no 1º ano", "%", 20, 95,
           "Venezuela 2019: 350–500 comércios saqueados em Maracaibo em dias; Porto Rico: pouco saque",
           VENEZUELA, "fraca", looting_prob_y1),
    Target("mata_2anos", "crise", "Mata/árvores restantes perto da cidade depois de 2 anos", "%", 10, 70,
           "Sarajevo: mais de 3/4 das árvores urbanas cortadas para lenha durante o cerco", SARAJEVO, "média",
           wood_left_y2, "cidade do interior tem mais mata em volta do que Sarajevo tinha de árvores urbanas"),
]


def evaluate(baseline: Runs, crisis: Runs, boot: int = 300, seed: int = 0) -> list[dict]:
    rng = random.Random(seed)
    out = []
    n = len(baseline)
    for t in TARGETS:
        val = t.metric(baseline, crisis)
        samples = []
        for _ in range(boot):
            idx = [rng.randrange(n) for _ in range(n)]
            samples.append(t.metric([baseline[i] for i in idx], [crisis[i] for i in idx]))
        samples.sort()
        lo, hi = samples[int(0.1 * boot)], samples[int(0.9 * boot) - 1]
        ok = t.low <= val <= t.high
        status = "ok" if ok else ("baixo" if val < t.low else "alto")
        out.append({"target": t, "value": val, "ci": (lo, hi), "status": status})
    return out


def _fmt(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".") if abs(v) >= 100 else f"{v:.1f}".replace(".", ",")


def report_markdown(results: list[dict], meta: dict) -> str:
    scored = [r for r in results if r["target"].scored]
    ok = sum(r["status"] == "ok" for r in scored)
    L = [f"# Calibragem — {meta['title']}", "",
         f"**{ok} de {len(scored)} metas dentro da faixa real.** {meta['runs']} rodadas por cenário, "
         f"{meta['population']} habitantes, {meta['years']} anos (sementes {meta['seed0']}–{meta['seed0'] + meta['runs'] - 1}). "
         "Simulação = valor somado sobre todas as rodadas, com intervalo de 80% entre colchetes.", ""]
    for group, title in (("normal", "Cidade normal (comparada com o Brasil de hoje)"),
                         ("crise", f"Crise: {meta['title']} (comparada com crises reais)")):
        L += [f"## {title}", "", "| | Indicador | Simulação | Faixa aceita | Mundo real | Evidência |", "|---|---|---|---|---|---|"]
        for r in results:
            t = r["target"]
            if t.group != group:
                continue
            icon = {"ok": "✅", "baixo": "⬇️", "alto": "⬆️"}[r["status"]] if t.scored else "ℹ️"
            lo, hi = r["ci"]
            L.append(f"| {icon} | {t.title} ({t.unit}) | **{_fmt(r['value'])}** [{_fmt(lo)}–{_fmt(hi)}] | "
                     f"{_fmt(t.low)}–{_fmt(t.high)} | {t.real} | {t.strength} |")
        L.append("")
    L += ["## Fontes", ""]
    seen = []
    for r in results:
        for s in r["target"].source.split("; "):
            if s not in seen:
                seen.append(s)
    L += [f"- {s}" for s in seen]
    notes = [f"- **{r['target'].title}:** {r['target'].note}" for r in results if r["target"].note]
    if notes:
        L += ["", "## Observações", ""] + notes
    L += ["", "_⬇️ = abaixo da faixa real, ⬆️ = acima, ℹ️ = só informativo (evidência fraca demais para dar nota)._"]
    return "\n".join(L)
