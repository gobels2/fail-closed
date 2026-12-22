# fail-closed

Cinco travas pequenas em Python para quem cria agentes que agem sem nenhum clique: um botão de desligar, um registro, uma conferência do plano, um disjuntor e uma trava de cópia.

English: [README.md](README.md)

![Uma planilha de preços com um custo errado entra, e a demonstração mostra que o disjuntor parou a execução com 0 preços alterados](assets/cover.png)

Aponte para as ações do seu agente e ele vai:

1. **Limitar.** A execução para quando um valor se move demais ou quando valores demais mudam.
2. **Registrar.** Cada ação tem uma linha no disco antes de acontecer, e uma segunda linha com o resultado.
3. **Desligar.** Você apaga um arquivo, e a próxima execução é uma simulação.

Python 3.10 ou mais novo. Sem dependência. Sem rede. Sem conta.

## Por que isso existe

Um agente que muda preços pode errar a qualquer hora, e não tem ninguém ali para clicar em "cancelar". Minha regra é: "A IA não decide. Quem decide é a regra. Nada vai ao ar sem um limite, um registro e um botão de desligar."

Estas são as travas que eu uso em agentes que mudam preços. Eu escrevi tudo de novo como uma biblioteca pequena. É para quem cria agentes e quer que eles parem na dúvida.

## O que você precisa

- [Python](https://www.python.org/downloads/) 3.10 ou mais novo
- [Git](https://git-scm.com/downloads), para copiar o repositório
- Um agente, ou qualquer script, que muda alguma coisa. A demonstração traz a própria loja, então dá para começar sem um.

## Instalação

```
git clone https://github.com/gobels2/fail-closed
cd fail-closed
python demo/run_demo.py
```

Deu certo quando a janela mostra seis cenas (em inglês), e cada cena termina com o número de preços que mudaram. No macOS e no Linux, escreva `python3` no lugar de `python`.

Depois copie a pasta `fail_closed` para dentro do seu projeto. Nas duas linhas, troque `~/my-project` pela pasta do seu projeto. Essa pasta precisa existir antes de você começar.

```
cp -r fail_closed ~/my-project
cd ~/my-project
python -c "import fail_closed; print(fail_closed.__file__)"
```

Deu certo quando a última linha mostra um caminho que termina com `fail_closed` e `__init__.py`, dentro do seu projeto. Se aparecer `ModuleNotFoundError`, a pasta do projeto não existia ou tem outro nome.

### Nunca usou um terminal?

**Windows**

1. Aperte a tecla Windows, digite `powershell` e aperte Enter.
2. Copie o primeiro bloco acima, clique com o botão direito na janela para colar e aperte Enter.
3. Espere aparecer uma nova linha vazia. Compare o texto com a frase abaixo do bloco.

**macOS**

1. Aperte Command e Espaço, digite `terminal` e aperte Enter.
2. Copie o primeiro bloco acima, aperte Command e V para colar e aperte Enter.
3. Espere aparecer uma nova linha vazia. Compare o texto com a frase abaixo do bloco.

## Como usar

![A saída completa da demonstração: seis cenas, e em cada uma uma trava para o agente de preços](assets/demo.png)

| Trava | Ela para a execução quando |
|---|---|
| `read_switch(path)` | o arquivo do botão está vazio, diz `0` ou diz algo que ela não conhece. Sem arquivo, é uma simulação. `3` quer dizer 3 ações no máximo. `live` quer dizer sem teto. |
| `AuditLog(path)` | a linha não pode ser escrita antes da ação. `pending()` lista cada ação que ficou sem resultado, e cada linha do registro que uma queda cortou. |
| `check_plan_agreement(plan, path)` | o plano não é o plano que você revisou, ou não existe plano revisado. |
| `check_moves(changes, ...)` | um valor se move demais, linhas demais mudam, ou um valor está faltando ou é zero. |
| `exit_if_mirror(what)` | um arquivo com o nome `MIRROR` marca esta cópia do projeto, ou a trava não consegue verificar a pasta. Vale também para os worktrees do git. |

Uma pessoa cria os dois arquivos, na pasta do projeto. Estes comandos funcionam no PowerShell, no macOS e no Linux:

| Comando | O que ele faz |
|---|---|
| `echo 3 > SWITCH` | A próxima execução é real, com 3 ações no máximo. |
| `echo live > SWITCH` | A próxima execução é real, sem teto. |
| `rm SWITCH` | A próxima execução é uma simulação. Uma execução em andamento para antes da próxima ação. |
| `echo mirror > MIRROR` | Esta cópia nunca roda o agente. Faça isso em cada segunda cópia. |
| `python -c "import fail_closed; print(fail_closed.is_mirror())"` | Mostra `True` em uma cópia marcada. Confira cada cópia uma vez. |

O Bloco de Notas pode colocar `.txt` no nome, e o Windows esconde isso. O marcador é `MIRROR` ou `MIRROR.txt`, em maiúsculas ou não, e nenhum outro nome. `SWITCH.txt` não é o botão: a execução continua sendo uma simulação.

Depois de uma execução que parou no teto, os preços antigos já não são os que você revisou. O resto precisa de um plano novo e de uma revisão nova. Antes disso, a conferência do plano recusa.

Este é um agente completo. Você escreve as três funções com "your" no comentário: a sua regra, a sua ação e a sua leitura de volta.

```python
from fail_closed import (AuditLog, check_moves, check_plan_agreement, exit_if_mirror, read_switch,
                         write_reviewed_plan)

def plan_run():
    exit_if_mirror("The price agent")
    plan = compute_plan()                       # your rule: [{"id": "P-01", "old": 48.0, "new": 52.0}, ...]
    check_moves(plan, max_move_pct=30, max_changed_share=0.5)
    write_reviewed_plan(plan, "reviewed_plan.json")

def live_run():
    exit_if_mirror("The price agent")
    log = AuditLog("audit.jsonl")
    if log.pending():
        raise SystemExit("An action has no result. Look at it first.")
    plan = compute_plan()
    check_moves(plan, max_move_pct=30, max_changed_share=0.5)
    check_plan_agreement(plan, "reviewed_plan.json")
    moves = [row for row in plan if row["old"] != row["new"]]
    if not read_switch("SWITCH").live:
        print(f"Simulation, no switch file. Prices that would change: {len(moves)}")
        return
    for done, row in enumerate(moves):
        switch = read_switch("SWITCH")          # read it again before each action
        if not switch.live or (switch.cap is not None and done >= switch.cap):
            break
        intent_id = log.intent("set_price", product=row["id"], new=row["new"])
        set_price(row["id"], row["new"])        # your action
        found = read_price(row["id"])           # your read back
        log.outcome(intent_id, ok=found == row["new"], read_back=found)
        if found != row["new"]:
            raise SystemExit("The price did not change. Look at it first.")
```

O registro fica em `audit.jsonl` e o plano fica em `reviewed_plan.json`, na pasta em que você inicia o agente. O método, passo a passo, está em [docs/guardrails.md](docs/guardrails.md) (em inglês).

Para rodar os testes: `python -m unittest discover tests`. Eles passam no Windows com Python 3.12. Uma versão anterior do código também passou no Linux com Python 3.14. Eu não rodei no macOS, nem com Python 3.10, 3.11 e 3.13.

## O que ele não faz

- Ele não sabe qual é o preço bom. Você escreve a regra e escolhe os limites.
- Ele não segura um código que nunca chama as travas. Um agente que pode escrever o arquivo do botão pode se ligar sozinho.
- Ele não prova que uma pessoa leu o plano. Ele prova que o plano é o mesmo.
- Ele não desfaz uma ação. Ele mostra qual ação você precisa olhar.
- Ele não impede duas execuções que começam juntas. O registro aceita um escritor por vez, mas o seu agendador precisa iniciar uma execução por vez.
- Ele não percebe que um registro foi apagado, foi cortado para 0 bytes ou perdeu as últimas linhas completas. O registro fica parecendo um registro mais curto. Guarde uma cópia em outro lugar.
- Ele não mantém o registro curto. Cada `outcome()` lê o registro inteiro, então o custo cresce com ele. Comece um arquivo de registro novo a cada execução ou a cada dia, mas só quando o `pending()` do antigo estiver vazio. Um registro novo não conhece as intenções abertas do antigo.
- Ele não vê como cópia um repositório git separado dentro de uma cópia marcada, nem uma pasta que um link ou uma junção leva para fora dela. Coloque um arquivo `MIRROR` lá também.
- Ele não roda em um projeto sem `.git` quando uma pasta acima do projeto não pode ser listada. A trava de cópia olha todas as pastas até a raiz, e nesse caso recusa sempre.
- Ele não segue um worktree quando a pasta do git da cópia principal tem outro nome que não `.git`. Coloque um arquivo `MIRROR` nesse worktree também.

## Como funciona

Cada trava falha fechada: quando não dá para saber, ela para. Um arquivo do botão que não pode ser lido para a execução com um erro. Um preço que não pôde ser lido é um valor que falta, não um zero. A linha do registro está no disco antes de a ação começar. Se o programa para no meio, o registro mostra uma intenção sem resultado, e a próxima execução pode se recusar a começar.

## Créditos e licença

MIT. Veja [LICENSE](LICENSE).

O nome Ohna, a marca e a arte da capa não fazem parte da licença MIT.

Feito por [Leo Göbel](https://github.com/gobels2) com Claude Code · [ohna.net](https://ohna.net)
