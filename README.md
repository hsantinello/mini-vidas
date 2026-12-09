# MINI VIDAS

Simulador de cidade onde cada habitante é uma "vida" completa: corpo, mente, personalidade, memória,
relações, família, trabalho, crenças e objetivos. Você define um cenário ("uma cidade sem energia elétrica")
e observa o que cada pessoa faz e o que emerge na sociedade: fome, crimes, ajuda mútua, grupos, migração,
nascimentos e mortes.

## Instalação

Precisa de Python 3.11 ou mais novo.

```powershell
git clone https://github.com/hsantinello/mini-vidas.git
cd mini-vidas
pip install -r requirements.txt
```

## Como a IA é usada (escolha um jeito)

A simulação roda inteira **sem IA** (só regras). A IA do Claude entra nos momentos importantes: dilemas,
diários e crônicas. Ela pode ser acessada de dois jeitos, sempre com a **sua própria conta**:

1. **Pelo Claude Code (padrão):** usa o login e o plano Claude de quem está rodando (Pro ou Max), sem chave e sem
   pagar por chamada; o uso sai da cota do seu plano. Instale o Claude Code (https://claude.com/claude-code), rode
   `claude` uma vez no terminal e entre com `/login` (confira com `claude auth status`). Quando o plano bate o
   limite de uso, a simulação continua só com regras. É mais lento que a API: cada chamada abre o Claude Code
   (50 habitantes por 6 meses levam uns 12 minutos, ~110 chamadas). A simulação pede os modelos pelos apelidos
   `haiku` e `sonnet`, que apontam para o mais novo que o seu Claude Code conhece; mantenha-o atualizado com
   `claude update`.
2. **Pela API da Anthropic:** paga por uso. Crie uma chave em console.anthropic.com, copie `.env.example` para
   `.env`, preencha `ANTHROPIC_API_KEY` e rode com `--ia api` (use `--budget` para limitar o gasto).

## Uso

```powershell
# 1) Só regras, grátis e rápido (bom para testar cenários)
python run.py run --scenario no_electricity --pop 100 --years 3 --no-llm

# 2) Com IA pelo Claude Code (seu plano)
python run.py run --scenario no_electricity --pop 50 --years 0.5

# 3) Com IA pela API (teto de gasto em US$)
python run.py run --scenario no_electricity --pop 100 --years 1 --ia api --budget 1.00

# Estimar o tamanho do uso da IA, sem chamar nada
python run.py run --scenario no_electricity --pop 100 --years 1 --dry-run

# Ver resultados no navegador (gráficos, relatórios, linha do tempo, ficha e diário de cada pessoa)
python run.py serve          # abre em http://127.0.0.1:8000

# Listar cenários
python run.py scenarios
```

Cada execução fica em `runs/<data>_<cenário>/`: `sim.db` (tudo) e `relatorios/*.md` (crônica mensal).

Opções úteis de `run`: `--seed` (repetir/variar a simulação), `--featured` (quantos personagens têm diário),
`--quota` (decisões com IA por pessoa/mês), `--calls-per-day`, `--model`, `--narrator`, `--city`.

## Como funciona (motor híbrido)

- **1 tick = 1 dia.** Todo dia, cada pessoa tem fome, sede, energia, doenças, necessidades (segurança,
  pertencimento, estima, propósito), humor, estresse, medo, esperança, trauma e firmeza moral atualizados por regras.
- **Decisão por regras (grátis):** cada pessoa avalia ~17 ações (trabalhar, plantar, caçar, comprar comida,
  buscar água, socializar, ajudar, rezar, organizar a comunidade, roubar, assaltar, saquear, ir embora...),
  pesando personalidade, corpo, mente, família e situação.
- **Decisão por IA (em momentos-chave):** dilemas morais, fome extrema, luto, ter sido vítima, pensar em ir embora,
  chance de liderar. Nesses casos o Claude Haiku recebe a ficha completa da pessoa (memórias, relações, crenças)
  e escolhe a ação, com pensamento, fala, nova crença e novo objetivo. **A IA só escolhe a intenção. Quem decide
  se dá certo são as regras do mundo.** Se ela responder algo fora do cardápio de ações, a resposta é descartada.
- **Diários:** os personagens em destaque escrevem diário em 1ª pessoa (com IA) e tiram conclusões que viram crenças.
- **Narrador:** a cada mês, o Claude Haiku escreve a crônica da cidade com base nos dados reais; no último mês
  de cada ano, o Claude Sonnet escreve a crônica e um balanço do ano. Sem IA, o relatório sai num formato automático.
- **Orçamento:** existem teto de gasto, teto de chamadas por dia e cota por pessoa. Quando o teto é atingido,
  a simulação continua só com regras.

Para gastar menos: pela API, o Haiku responde sem "raciocínio" (que seria cobrado como saída; pelo Claude Code ele fica no esforço mínimo); as instruções e a situação
da cidade do dia formam um bloco igual para todos os habitantes, lido do cache a 10% do preço; e a IA só é chamada
em momentos que importam (não em dias comuns, que o diário mensal já cobre).

Estimativas (modo `--dry-run`): 50 pessoas por 6 meses ≈ US$0,05 · 100 pessoas por 1 ano ≈ US$0,25.
Com mais gente, o teto `--calls-per-day` (padrão 40) é o que segura o custo.

## Doenças contagiosas e combustível de cozinha

- **Contágio:** gripe, pneumonia, diarreia e cólera passam de pessoa para pessoa, dentro de casa, no trabalho, na
  escola (dias úteis, enquanto há governo), no mercado, na igreja, no hospital e entre quem conversou ou ajudou alguém.
  Quem se cura fica imune por um tempo. Fome, idade, inverno e casa sem água tratada aumentam o risco.
- **Gás, lenha ou cru:** cada casa começa com o seu botijão (e às vezes um reserva). Os botijões chegam ao mercado
  junto com as importações; quando faltam, o preço dispara. Sem gás, a família busca lenha na mata em volta da
  cidade (que vai sendo desmatada; depois é preciso ir longe e voltar com menos). Sem gás nem lenha, come cru:
  alimenta menos e dá mais diarreia. Fogão a lenha dentro de casa aumenta a pneumonia em crianças e idosos;
  quem tem fogo pode ferver a água.
- **Rede de proteção:** enquanto há governo, famílias pobres com filhos recebem auxílio, quem passa fome sem dinheiro
  recebe cesta básica, e crianças que ficam sem adulto em casa são acolhidas por parentes ou vizinhos.

## Adaptação no longo prazo (a cidade se reinventa)

Em crises longas, as pessoas não só sobrevivem: se reorganizam. A simulação tem três mecanismos para isso:

- **Conselho comunitário:** meses depois de o governo sumir, os moradores fazem uma assembleia e elegem um conselho
  (a chance depende da coesão da cidade: moral, confiança, tensão). O conselho organiza vigia noturna (uma polícia
  fraca), redistribui parte da sobra de comida para quem passa fome, escolhe as obras e tem eleição todo ano.
  **Caminho sombrio:** se uma gangue estiver forte, ela pode tomar o controle como milícia: impõe "ordem", cobra taxa
  das casas e não faz eleição, até um eventual levante dos moradores.
- **Obras comunitárias (mutirões):** poços, fogões eficientes, hortas coletivas, roda d'água e moinho, bosque de
  lenha, energia solar no posto de saúde (insulina e vacinas na geladeira), posto de saúde com remédios de plantas,
  saneamento e filtros, escola comunitária, rota de comércio com cidades vizinhas. Cada obra precisa de alguém com a
  habilidade certa, de dias de trabalho voluntário (a ação "mutirão") e às vezes de condições da cidade (ter rio, ter
  peças solares). Obras paradas são abandonadas e podem ser retomadas. Cada obra pronta muda as regras da simulação.
- **Gente chegando:** refugiados da capital no primeiro ano (cidades grandes sofrem mais sem energia) e, depois,
  famílias atraídas quando a cidade se reorganiza.

Inspirado em: hortas urbanas, tração animal e "medicina verde" em Cuba nos anos 90; microrredes solares e cozinhas
comunitárias em Porto Rico depois do Maria; fogões improvisados e hortas nos parques em Sarajevo; conselhos comunais
na Venezuela. Para ver o arco completo, rode 10 anos:

```powershell
python run.py batch --scenario no_electricity --pop 100 --years 10 --runs 30
```

## Calibragem com dados reais

```powershell
python run.py calibrate --runs 40
```

Roda a cidade normal e o cenário de crise 40 vezes cada e compara 14 indicadores com números reais, cada um com
fonte e força da evidência (forte, média ou fraca):

- **Cidade normal × Brasil de hoje:** mortalidade e natalidade (IBGE), homicídios (Atlas da Violência), roubos e
  furtos (Anuário de Segurança Pública), mortes por fome.
- **Crise × crises reais:** excesso de mortes e quem foi embora (Porto Rico depois do furacão Maria), peso das
  doenças crônicas sem tratamento (pesquisa de Harvard em Porto Rico), fome sem mortes em massa (Cuba nos anos 90),
  saques (apagão da Venezuela em 2019), desmatamento para lenha (cerco de Sarajevo).

O relatório fica em `runs/calibragem_<data>_<cenário>.md`, com ✅/⬆️/⬇️ por indicador. Para checar que o ajuste não
"decorou" as sementes, rode também com sementes novas: `python run.py calibrate --runs 40 --seed0 101`.

Mecanismos que entraram na calibragem: rede de apoio de parentes e vizinhos, sopão com a sobra da feira, pedir ajuda
antes de roubar, controle social de cidade pequena (o ladrão costuma ser descoberto e às vezes apanha), violência
interpessoal de fundo, migração mensal de quem tem para onde ir, insulina que dura ~1 mês sem geladeira, e fome que
só mata abaixo de ~40% da comida necessária (Experimento de Minnesota, 1945; cerco de Leningrado).

## Várias rodadas (lote) — para conclusões confiáveis

Uma simulação isolada é uma anedota: só trocar a semente aleatória muda bastante o resultado. O modo lote roda o
mesmo cenário dezenas de vezes (em paralelo, só com regras) e compara com a cidade normal:

```powershell
python run.py batch --scenario no_electricity --pop 100 --years 3 --runs 30
```

Ele mostra, para cada indicador, a **mediana** e a **faixa p10–p90** (onde caíram 8 em cada 10 rodadas), além da
frequência de eventos ("houve saque ao mercado em 70% das rodadas"). Também salva a **rodada representativa** (a mais
próxima da mediana) completa, com pessoas, diários e relatórios, para virar a história do vídeo. Com `--rep-llm`, essa
rodada roda com o Claude (diários e crônica com IA). Tudo aparece no painel, em "Lotes", com gráficos de faixa, e
fica em `runs/<data>_<cenário>_lote/resumo.md`.

Opções: `--runs`, `--seed0`, `--vs` (cenário de controle, padrão `baseline`; `--vs ""` para nenhum), `--workers`,
`--no-representative`.

## Rotina diária pelo Jev (opcional, experimental)

O [Jev](https://typesafe.ai) (TypeSafe AI) é um modelo que só faz escolhas estruturadas: não escreve texto, mas é
muito barato. Com `--daily-model jev`, ele substitui a fórmula de regras na rotina: todo dia, cada adulto tem a
ficha lida pelo Jev, que dá uma probabilidade para cada ação possível, e a ação é sorteada segundo essas
probabilidades. O Claude continua com os momentos-chave, pensamentos, diários e a crônica.

```powershell
# no .env: TYPESAFE_API_KEY=sua_chave  (console.typesafe.ai/keys)
python run.py run --scenario no_electricity --pop 100 --years 1 --no-llm --daily-model jev

# mesmo cenário e mesma população, regras × Jev, com relatório lado a lado em runs/comparacao_*.md
python run.py compare --scenario no_electricity --pop 100 --years 1 --no-llm
```

Custo estimado (preço anunciado de US$0,042 por milhão de tokens de entrada; a saída é grátis):
100 pessoas por 1 ano ≈ US$0,90 (25 mil chamadas) · 1000 pessoas por 1 ano ≈ US$10 (250 mil chamadas).
Opções: `--jev-budget` (teto, padrão US$5), `--jev-share 0.3` (só 30% das pessoas por dia vão para o Jev, o resto
usa regras), `--jev-model`. Se a chave for inválida, o teto for atingido ou houver muitas falhas seguidas, a rotina
volta automaticamente para as regras.

## Criando cenários sem programar

Crie um `.yaml` em `mini_vidas/scenarios/` (veja `isolated_city.yaml` e `no_government.yaml`):

```yaml
name: seca
title: Dois anos de seca
description: Não chove e o rio está secando.
announcement: "A defesa civil declarou estado de seca extrema."
rules:
  farm_productivity: 0.3
  water_scarcity: 0.6
timeline:
  - when: "mes 6"
    event: "O rio secou completamente."
    rules: { running_water: false, water_scarcity: 0.9 }
```

Depois rode `python run.py run --scenario seca ...`. Regras disponíveis: `electricity`, `running_water`,
`government`, `market_open`, `imports`, `farm_productivity`, `factory_productivity`, `food_spoilage`,
`hospital_efficiency`, `police_strength`, `disease_rate`, `night_danger`, `birth_rate`, `price_level`,
`water_scarcity`, `market_food_multiplier`, `medicine_multiplier`, `generators_fail`.
Para cenários com lógica própria, escreva uma classe como `scenarios/no_electricity.py`.

## Estrutura

```
mini_vidas/
  agents/   person (a vida), generator (população e famílias), body, mind, memory, behavior
  ai/       llm (cliente, orçamento, dry-run), prompts, triggers (quando pensar com IA), brain
  sim/      engine (loop diário, economia, nascimentos, mortes), actions, society (grupos), events
  world/    city, clock, resources (regras do mundo)
  scenarios/ base + no_electricity + *.yaml
  output/   store (SQLite), stats, report
  web/      painel (FastAPI + Chart.js)
tests/      pytest
```

## Testes

```powershell
python -m pytest -q tests
```
