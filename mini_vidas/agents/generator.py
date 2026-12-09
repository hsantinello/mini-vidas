"""Gera uma população realista: famílias, idades, profissões, personalidades."""
from __future__ import annotations

import random

from ..world.city import City, Household
from .person import Body, Mind, Needs, Person, Personality, Relationship, clamp

MALE = ["João", "José", "Antônio", "Francisco", "Carlos", "Paulo", "Pedro", "Lucas", "Luiz", "Marcos",
        "Gabriel", "Rafael", "Daniel", "Marcelo", "Bruno", "Eduardo", "Felipe", "Raimundo", "Rodrigo", "Manoel",
        "Mateus", "André", "Fernando", "Fábio", "Leonardo", "Gustavo", "Guilherme", "Leandro", "Tiago", "Anderson",
        "Ricardo", "Márcio", "Jorge", "Sebastião", "Alexandre", "Roberto", "Edson", "Diego", "Vitor", "Sérgio",
        "Cícero", "Davi", "Arthur", "Heitor", "Bernardo", "Miguel", "Samuel", "Enzo", "Benedito", "Valdir"]
FEMALE = ["Maria", "Ana", "Francisca", "Antônia", "Adriana", "Juliana", "Márcia", "Fernanda", "Patrícia", "Aline",
          "Sandra", "Camila", "Amanda", "Bruna", "Jéssica", "Letícia", "Júlia", "Luciana", "Vanessa", "Mariana",
          "Gabriela", "Vera", "Vitória", "Larissa", "Cláudia", "Beatriz", "Rita", "Luana", "Sônia", "Renata",
          "Eliane", "Josefa", "Simone", "Natália", "Cristina", "Carla", "Rosângela", "Helena", "Alice", "Laura",
          "Valentina", "Sophia", "Isabela", "Manuela", "Lúcia", "Tereza", "Raimunda", "Conceição", "Daniela", "Débora"]
SURNAMES = ["Silva", "Santos", "Oliveira", "Souza", "Rodrigues", "Ferreira", "Alves", "Pereira", "Lima", "Gomes",
            "Costa", "Ribeiro", "Martins", "Carvalho", "Almeida", "Lopes", "Soares", "Fernandes", "Vieira", "Barbosa",
            "Rocha", "Dias", "Nascimento", "Andrade", "Moreira", "Nunes", "Marques", "Machado", "Mendes", "Freitas",
            "Cardoso", "Ramos", "Gonçalves", "Santana", "Teixeira", "Araújo", "Moura", "Batista", "Campos", "Pinto"]

# profissão: (peso, habilidades principais, renda diária base, local de trabalho)
PROFESSIONS = {
    "agricultor": (14, {"agricultura": 0.8, "sobrevivência": 0.5}, 6, "farm"),
    "operário": (14, {"mecânica": 0.5, "força": 0.6}, 7, "factory"),
    "comerciante": (9, {"negociação": 0.8}, 8, "market"),
    "professor": (5, {"ensino": 0.8, "liderança": 0.4}, 8, "school"),
    "médico": (1.2, {"medicina": 0.9}, 20, "hospital"),
    "enfermeiro": (3, {"medicina": 0.6}, 9, "hospital"),
    "policial": (3, {"combate": 0.7, "liderança": 0.4}, 9, "police"),
    "mecânico": (4, {"mecânica": 0.85, "engenharia": 0.4}, 8, "factory"),
    "eletricista": (2.5, {"engenharia": 0.7, "mecânica": 0.6}, 9, "factory"),
    "pedreiro": (6, {"construção": 0.8, "força": 0.6}, 7, "square"),
    "padre/pastor": (1, {"liderança": 0.7, "ensino": 0.5}, 5, "church"),
    "costureira": (4, {"artesanato": 0.8}, 5, "factory"),
    "cozinheiro": (4, {"culinária": 0.8}, 6, "market"),
    "motorista": (5, {"mecânica": 0.4}, 7, "market"),
    "caçador/pescador": (2, {"sobrevivência": 0.9, "combate": 0.4}, 5, "forest"),
    "funcionário público": (6, {"administração": 0.7}, 9, "square"),
    "programador": (2, {"engenharia": 0.6, "tecnologia": 0.9}, 15, "square"),
    "desempregado": (8, {}, 0, "square"),
}
EDUCATION = ["fundamental incompleto", "fundamental", "médio", "superior"]
RELIGIONS = ["católica"] * 50 + ["evangélica"] * 30 + ["sem religião"] * 12 + ["espírita"] * 4 + ["umbanda"] * 4
CHRONIC = ["hipertensão", "diabetes", "asma", "problema cardíaco", "depressão"]
LONG_GOALS = [
    "dar uma vida melhor para os filhos", "juntar dinheiro e abrir um negócio", "ser respeitado na cidade",
    "encontrar um grande amor", "sair desta cidade um dia", "ajudar os mais pobres", "ter uma casa própria",
    "aprender coisas novas", "viver em paz e sem confusão", "ficar rico", "cuidar dos pais idosos",
    "ser um líder na comunidade", "servir a Deus", "ter uma família grande",
]


def _trait(rng: random.Random, mean: float = 0.5, sd: float = 0.18) -> float:
    return clamp(rng.gauss(mean, sd), 0.02, 0.98)


def random_personality(rng: random.Random) -> Personality:
    p = Personality(**{f: _trait(rng) for f in Personality.__dataclass_fields__})
    # correlações simples e plausíveis
    p.empathy = clamp((p.empathy + p.agreeableness) / 2 + rng.gauss(0, 0.05))
    p.impulsivity = clamp((p.impulsivity + (1 - p.conscientiousness)) / 2 + rng.gauss(0, 0.05))
    p.resilience = clamp((p.resilience + (1 - p.neuroticism)) / 2 + rng.gauss(0, 0.05))
    p.leadership = clamp((p.leadership + p.extraversion + p.courage) / 3 + rng.gauss(0, 0.08))
    return p


def _pick_profession(rng: random.Random, age: float) -> str:
    if age < 14:
        return "criança"
    if age < 18:
        return "estudante"
    if age >= 65:
        return "aposentado"
    names = list(PROFESSIONS)
    weights = [PROFESSIONS[n][0] for n in names]
    return rng.choices(names, weights)[0]


def make_person(rng: random.Random, pid: int, age: float, sex: str, surname: str, hh: int,
                first: str | None = None) -> Person:
    first = first or rng.choice(MALE if sex == "M" else FEMALE)
    prof = _pick_profession(rng, age)
    skills = dict(PROFESSIONS.get(prof, (0, {}, 0, ""))[1])
    for s in ("agricultura", "sobrevivência", "medicina", "combate", "negociação", "mecânica", "culinária", "construção"):
        skills.setdefault(s, round(clamp(rng.gauss(0.2, 0.12)), 2))
    if age < 18:
        skills = {k: v * 0.4 for k, v in skills.items()}
    pers = random_personality(rng)
    edu = "criança" if age < 7 else rng.choices(EDUCATION, [20, 25, 38, 17])[0]
    if prof in ("médico", "professor", "programador") and age >= 22:
        edu = "superior"
    body = Body(health=clamp(1 - max(0, age - 55) * 0.006 + rng.gauss(0, 0.04), 0.5, 1))
    if age > 35 and rng.random() < (age - 30) / 120:
        body.chronic.append(rng.choice(CHRONIC))
    mind = Mind(
        mood=_trait(rng, 0.62, 0.12), stress=_trait(rng, 0.25, 0.1),
        morality=clamp(0.55 + pers.agreeableness * 0.25 + pers.empathy * 0.2 - pers.greed * 0.25 + rng.gauss(0, 0.08)),
        trust_institutions=_trait(rng, 0.55, 0.15),
    )
    religion = rng.choice(RELIGIONS)
    if religion == "sem religião":
        pers.faith = min(pers.faith, 0.25)
    goals = [] if age < 12 else rng.sample(LONG_GOALS, 2)
    return Person(
        id=pid, name=f"{first} {surname}", age=age, sex=sex, household_id=hh, profession=prof,
        education=edu, religion=religion, skills=skills, personality=pers, body=body,
        needs=Needs(), mind=mind, goals=goals,
        money=max(0.0, rng.gauss(150, 120)) if age >= 18 else 0.0,
        employed=prof not in ("desempregado", "criança", "estudante", "aposentado"),
    )


def link_family(a: Person, b: Person, kind_ab: str, kind_ba: str, affinity: float = 0.7) -> None:
    a.relations[b.id] = Relationship(kind=kind_ab, affinity=affinity, trust=0.8, respect=0.6)
    b.relations[a.id] = Relationship(kind=kind_ba, affinity=affinity, trust=0.8, respect=0.6)


def generate_population(city: City, n: int, rng: random.Random) -> dict[int, Person]:
    people: dict[int, Person] = {}
    pid = 0
    hh_id = 0
    while pid < n:
        surname = rng.choice(SURNAMES)
        hh = Household(id=hh_id, money=max(0, rng.gauss(300, 250)), food=rng.uniform(8, 25),
                       water=rng.uniform(5, 15), has_garden=rng.random() < 0.25, has_well=rng.random() < 0.06,
                       has_generator=rng.random() < 0.04, tools=rng.randint(0, 4),
                       weapons=1 if rng.random() < 0.12 else 0, security=rng.uniform(0.2, 0.8))
        kind = rng.choices(["casal_filhos", "casal", "solteiro", "mae_solo", "idosos", "multi"],
                           [38, 16, 16, 12, 8, 10])[0]
        members: list[Person] = []

        def add(age, sex, first=None):
            nonlocal pid
            p = make_person(rng, pid, age, sex, surname, hh_id, first)
            people[pid] = p
            members.append(p)
            pid += 1
            return p

        if kind in ("casal_filhos", "casal", "multi"):
            a1 = rng.uniform(22, 60)
            m = add(a1, "M")
            f = add(clamp(a1 + rng.gauss(-2, 4), 18, 70), "F")
            link_family(m, f, "cônjuge", "cônjuge", 0.6 + rng.random() * 0.35)
            if kind != "casal":
                for _ in range(rng.choices([1, 2, 3, 4], [30, 40, 20, 10])[0]):
                    if pid >= n:
                        break
                    ca = rng.uniform(0, max(0.5, min(a1 - 18, 25)))
                    c = add(ca, rng.choice("MF"))
                    for parent in (m, f):
                        link_family(c, parent, "pai" if parent.sex == "M" else "mãe",
                                    "filho" if c.sex == "M" else "filha", 0.8)
            if kind == "multi" and pid < n:
                g = add(rng.uniform(65, 90), rng.choice("MF"))
                link_family(g, m, "filho", "pai" if g.sex == "M" else "mãe", 0.7)
        elif kind == "solteiro":
            add(rng.uniform(18, 75), rng.choice("MF"))
        elif kind == "mae_solo":
            mom = add(rng.uniform(19, 45), "F")
            for _ in range(rng.randint(1, 3)):
                if pid >= n:
                    break
                c = add(rng.uniform(0, max(0.5, mom.age - 18)), rng.choice("MF"))
                link_family(c, mom, "mãe", "filho" if c.sex == "M" else "filha", 0.85)
        elif kind == "idosos":
            a = add(rng.uniform(65, 88), "M")
            b = add(clamp(a.age + rng.gauss(-2, 3), 60, 95), "F")
            link_family(a, b, "cônjuge", "cônjuge", 0.8)

        # irmãos se conhecem
        kids = [p for p in members if p.relations and any(r.kind in ("pai", "mãe") for r in p.relations.values())]
        for i, k1 in enumerate(kids):
            for k2 in kids[i + 1:]:
                link_family(k1, k2, "irmão" if k2.sex == "M" else "irmã", "irmão" if k1.sex == "M" else "irmã", 0.6)

        hh.members = [p.id for p in members]
        city.households[hh_id] = hh
        hh_id += 1

    _seed_social_network(people, rng)
    return people


def _seed_social_network(people: dict[int, Person], rng: random.Random) -> None:
    """Amizades, colegas, vizinhos e algumas rivalidades."""
    adults = [p for p in people.values() if p.age >= 12]
    for p in adults:
        for _ in range(rng.randint(2, 6) + int(p.personality.extraversion * 5)):
            o = rng.choice(adults)
            if o.id == p.id or o.id in p.relations:
                continue
            similar_age = abs(o.age - p.age) < 15
            if rng.random() < 0.08:
                kind, aff = "rival", rng.uniform(-0.7, -0.2)
            elif o.profession == p.profession and p.profession not in ("criança", "estudante"):
                kind, aff = "colega", rng.uniform(0.0, 0.5)
            elif abs(o.household_id - p.household_id) <= 3:
                kind, aff = "vizinho", rng.uniform(-0.1, 0.5)
            elif similar_age:
                kind, aff = "amigo", rng.uniform(0.3, 0.8)
            else:
                kind, aff = "conhecido", rng.uniform(-0.1, 0.3)
            trust = clamp(0.3 + aff * 0.5)
            p.relations[o.id] = Relationship(kind, aff, trust, 0.3)
            o.relations.setdefault(p.id, Relationship(kind, aff * rng.uniform(0.6, 1.1), trust, 0.3))
