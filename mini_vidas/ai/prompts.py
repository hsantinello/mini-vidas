"""Prompts: decisão, diário/reflexão e narrador."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from pydantic import BaseModel, Field

from ..agents.behavior import ACTIONS
from ..agents.memory import retrieve
from ..agents.person import Person

if TYPE_CHECKING:
    from ..sim.engine import World


# ---------------------------------------------------------------- esquemas
class Decision(BaseModel):
    pensamento: str = Field(description="O que passa pela cabeça da pessoa agora, em 1ª pessoa, 1-3 frases.")
    acao: str = Field(description="Exatamente um dos códigos de ação oferecidos.")
    alvo: Optional[str] = Field(default=None, description="Nome da pessoa envolvida, se a ação envolver alguém da lista.")
    fala: Optional[str] = Field(default=None, description="Algo que a pessoa diz em voz alta hoje (opcional).")
    humor_delta: float = Field(description="Mudança no humor, de -0.3 a 0.3.")
    estresse_delta: float = Field(description="Mudança no estresse, de -0.3 a 0.3.")
    nova_crenca: Optional[str] = Field(default=None, description="Uma convicção nova que surgiu, se houver.")
    novo_objetivo: Optional[str] = Field(default=None, description="Um objetivo novo, se a situação mudou suas prioridades.")


class DiaryEntry(BaseModel):
    texto: str = Field(description="Entrada de diário em 1ª pessoa, 80-180 palavras, com a voz da pessoa.")
    crencas: list[str] = Field(description="0 a 2 conclusões que a pessoa tirou do período.")
    humor_delta: float = Field(description="Mudança de humor após refletir, de -0.2 a 0.2.")


# ------------------------------------------------------------------ system
AGENT_SYSTEM = """Você dá vida a um morador de uma cidade simulada para um canal de YouTube sobre simulações sociais.
Você recebe a ficha completa de UMA pessoa (corpo, mente, personalidade, memórias, relações, recursos) e a situação da cidade.

Seu papel: decidir de forma realista o que ESTA pessoa faria, como um ser humano de verdade com essa história faria.
- Seja fiel à personalidade, às crenças, ao estado físico e emocional e aos laços da pessoa. Não a torne heroica nem vilã sem motivo.
- Pessoas com fome extrema, medo ou desespero podem tomar decisões ruins, até crimes; pessoas íntegras resistem mais; laços familiares pesam muito.
- Leve em conta as consequências que a própria pessoa conseguiria prever (ser presa, ferida, julgada pelos vizinhos).
- Escolha apenas uma das ações oferecidas, usando o código exato. Se a ação envolver alguém, use um nome da lista de pessoas próximas.
- O pensamento e a fala devem soar naturais, em português brasileiro coloquial, de acordo com a idade e a escolaridade.
- Você não cria recursos nem resultados: só decide a intenção. O mundo decide se dá certo.

TODAS AS AÇÕES QUE EXISTEM NA SIMULAÇÃO (a cada momento a pessoa só pode escolher entre as oferecidas na mensagem):
""" + "\n".join(f"- {a}: {d}" for a, d in ACTIONS.items())

DIARY_SYSTEM = """Você escreve o diário íntimo de um morador de uma cidade simulada, em 1ª pessoa, em português brasileiro.
Use a voz da própria pessoa (idade, escolaridade, personalidade, fé). Fale do que aconteceu, do que sente, de quem ama ou teme,
e do que pretende fazer. Seja concreto e humano, sem melodrama exagerado. Não invente acontecimentos importantes que não estejam
nas memórias: você pode interpretar e sentir, mas os fatos vêm da ficha."""

YEAR_EXTRA = """
Este é o último mês do ano: depois da crônica do mês, acrescente uma seção "Balanço do ano" (2 a 3 parágrafos)
usando os INDICADORES DO ANO, contando como a cidade mudou do começo ao fim do ano."""

NARRATOR_SYSTEM = """Você é o narrador de um canal de YouTube que simula cidades sob situações extremas.
A partir dos dados e acontecimentos de um mês da simulação, escreva uma crônica em português brasileiro, em Markdown:
- Título com o mês e o ano da simulação.
- 3 a 5 parágrafos contando o que mudou na cidade, com tom de documentário envolvente, mas fiel aos dados.
- Uma seção "Personagens do mês" com 3 a 5 pessoas reais da lista, contando o que viveram.
- Uma seção "Números do mês" com os indicadores mais importantes.
- Feche com uma frase de gancho para o próximo mês.
Nunca invente mortes, crimes ou fatos que não estejam nos dados."""


# ---------------------------------------------------------------- fichas
def _pct(x: float) -> str:
    return f"{x:.0%}"


def character_sheet(world: "World", p: Person, mem_k: int = 8) -> str:
    b, m, n, pers = p.body, p.mind, p.needs, p.personality
    hh = world.city.households[p.household_id]
    fam = []
    for fid in p.family_ids():
        f = world.people[fid]
        status = "falecido(a)" if not f.alive else "foi embora" if f.left_city else \
            f"{int(f.age)} anos" + (", doente" if f.body.illness else "") + (", com fome" if f.body.hunger > 0.6 else "")
        fam.append(f"{p.relations[fid].kind}: {f.name.split()[0]} ({status})")
    close = sorted(((i, r) for i, r in p.relations.items() if r.kind not in ("cônjuge", "filho", "filha", "pai", "mãe",
                    "irmão", "irmã") and world.people[i].active), key=lambda x: -abs(x[1].affinity))[:6]
    rels = [f"{world.people[i].name} ({r.kind}, {'gosta' if r.affinity > 0.3 else 'detesta' if r.affinity < -0.3 else 'neutro'}"
            f", confiança {_pct(r.trust)})" for i, r in close]
    mems = retrieve(p, world.day, mem_k)
    group = world.groups.get(p.group_id) if p.group_id else None
    lines = [
        f"NOME: {p.name} | {int(p.age)} anos | {'homem' if p.sex == 'M' else 'mulher'} | {p.job} | "
        f"escolaridade: {p.education} | religião: {p.religion}",
        f"PERSONALIDADE: {pers.describe()}.",
        f"OBJETIVOS DE VIDA: {'; '.join(p.goals) or 'nenhum definido'}",
        f"CRENÇAS: {'; '.join(m.beliefs[-6:]) or 'nenhuma ainda'}",
        f"CORPO: saúde {_pct(b.health)}, fome {_pct(b.hunger)}, sede {_pct(b.thirst)}, energia {_pct(b.energy)}"
        + (f", doença: {b.illness} ({_pct(b.illness_severity)})" if b.illness else "")
        + (f", ferido ({_pct(b.injured)})" if b.injured > 0.1 else "")
        + (f", doenças crônicas: {', '.join(b.chronic)}" if b.chronic else "")
        + (f", grávida ({b.pregnant_days // 30} meses)" if b.pregnant_days else "")
        + (f", passando fome há {p.days_hungry} dias" if p.days_hungry > 3 else ""),
        f"MENTE: humor {_pct(m.mood)}, estresse {_pct(m.stress)}, medo {_pct(m.fear)}, esperança {_pct(m.hope)}, "
        f"trauma {_pct(m.trauma)}, firmeza moral {_pct(m.morality)}",
        f"NECESSIDADES (carência): segurança {_pct(n.safety)}, pertencimento {_pct(n.belonging)}, "
        f"estima {_pct(n.esteem)}, propósito {_pct(n.purpose)}",
        f"CASA: {len([i for i in hh.members if world.people[i].active])} moradores, comida para "
        f"{hh.food / max(1, len(hh.members)):.1f} dias por pessoa, água {hh.water:.0f}, dinheiro R${hh.money:.0f}"
        + (", tem horta" if hh.has_garden else "") + (", tem poço" if hh.has_well else "")
        + (", tem arma" if hh.weapons else "")
        + {"gás": f", cozinha com gás (resta {hh.gas:.0f} kg)", "lenha": f", sem gás: cozinha com lenha ({hh.firewood:.0f} kg guardados)",
           "cru": ", sem gás nem lenha: está comendo comida crua", "nada": ""}.get(hh.cooking, ""),
        f"FAMÍLIA: {'; '.join(fam) or 'sozinho(a) no mundo'}",
        f"PESSOAS PRÓXIMAS: {'; '.join(rels) or 'quase ninguém'}",
        f"GRUPO: {group.name} ({group.kind})" if group else "GRUPO: nenhum",
        "MEMÓRIAS MAIS MARCANTES/RECENTES:",
    ]
    lines += [f"- [{world.city.clock.label(x.day)}] {x.text}" for x in mems] or ["- nada marcante"]
    return "\n".join(lines)


def city_situation(world: "World") -> str:
    recent = [e for e in world.log.events[-300:] if world.day - e.day <= 7 and e.importance >= 6][-8:]
    txt = world.city.describe()
    txt += f" Nível de crise: {_pct(world.crisis_level())}. Pessoas vivas na cidade: {len(world.active_people())}."
    s, c = world.city.stock, world.city
    txt += (f" Botijões de gás à venda: {int(s.gas_bottles)} a R${s.gas_price:.0f}."
            f" Mata com lenha perto da cidade: {_pct(c.wood / max(1.0, c.wood_capacity))} do original."
            f" Doentes hoje: {sum(1 for p in world.active_people() if p.body.illness)}.")
    from ..sim.adaptation import PROJECTS
    if world.council:
        boss = world.people[world.council["leader"]]
        txt += (f" Quem manda na cidade é a milícia de {boss.name}, que cobra 'taxa' das casas."
                if world.council.get("kind") == "milícia" else
                f" A cidade tem um Conselho Comunitário eleito, coordenado por {boss.name}, com vigia noturna.")
    done = [PROJECTS[k].name for k, st in world.projects.items() if st["done"] is not None]
    doing = [PROJECTS[k].name for k, st in world.projects.items() if st["done"] is None]
    if done:
        txt += " Obras comunitárias já prontas: " + ", ".join(done) + "."
    if doing:
        txt += " Mutirão em andamento: " + ", ".join(doing) + " (precisa de voluntários)."
    if recent:
        txt += "\nÚltimos acontecimentos na cidade:\n" + "\n".join(f"- {e.text}" for e in recent)
    return txt


def agent_system(world: "World") -> str:
    """Instruções + situação da cidade hoje: igual para todos os habitantes no mesmo dia, então fica no cache."""
    return f"{AGENT_SYSTEM}\n\nSITUAÇÃO DA CIDADE HOJE:\n{city_situation(world)}"


def decision_prompt(world: "World", p: Person, options: list[str], targets: list[Person], reason: str) -> str:
    opts = "\n".join(f"- {a}: {ACTIONS[a]}" for a in options)
    tg = "\n".join(f"- {t.name} ({int(t.age)} anos, {t.job}, relação: {p.rel(t.id).kind})" for t in targets) or "- ninguém"
    return (f"FICHA:\n{character_sheet(world, p)}\n\n"
            f"MOMENTO: {reason}\n\nAÇÕES POSSÍVEIS HOJE:\n{opts}\n\nPESSOAS QUE PODEM SER ENVOLVIDAS:\n{tg}\n\n"
            f"O que {p.name.split()[0]} decide fazer hoje?")


def diary_prompt(world: "World", p: Person) -> str:
    return (f"SITUAÇÃO DA CIDADE:\n{city_situation(world)}\n\nFICHA:\n{character_sheet(world, p, mem_k=12)}\n\n"
            f"Último pensamento registrado: {p.last_thought or '-'}\n\n"
            f"Escreva a entrada de diário de {p.name.split()[0]} sobre as últimas semanas.")


def narrator_prompt(world: "World", d0: int, d1: int, st: dict, events, causes: dict, characters: list[str],
                    year_st: dict | None = None) -> str:
    ev = "\n".join(f"- [{world.city.clock.label(e.day)}] ({e.kind}) {e.text}" for e in events) or "- nenhum evento grave"
    return (f"CIDADE: {world.city.name}. CENÁRIO: {world.scenario.title} — {world.scenario.description}\n"
            f"PERÍODO: {world.city.clock.label(d0)} até {world.city.clock.label(d1 - 1)}\n"
            f"SITUAÇÃO ATUAL: {world.city.rules.describe()}\n\nINDICADORES DO MÊS: {st}\n"
            f"CAUSAS DE MORTE: {causes or 'nenhuma'}\n\nACONTECIMENTOS:\n{ev}\n\n"
            + (f"INDICADORES DO ANO: {year_st}\n\n" if year_st else "")
            + f"PENSAMENTOS E DIÁRIOS DE MORADORES NESTE MÊS:\n" + ("\n".join(characters) or "- nenhum"))
