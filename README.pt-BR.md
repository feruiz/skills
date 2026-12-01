# Skills

Skills para o [Claude Code](https://claude.com/claude-code), de [Felipe Ruiz](https://feruiz.com). [Read in English](README.md).

| Skill | O que faz |
|---|---|
| [team-productivity](skills/team-productivity) | Compara o que uma equipe de engenharia entregou em dois ou mais períodos, a partir do GitHub e do Linear. |

## Instalação

Como plugin (atualiza com `/plugin marketplace update`):

```
/plugin marketplace add feruiz/skills
/plugin install team-productivity@feruiz-skills
```

Ou copie um skill só para a sua pasta pessoal de skills:

```bash
git clone https://github.com/feruiz/skills.git ~/src/feruiz-skills
ln -s ~/src/feruiz-skills/skills/team-productivity ~/.claude/skills/team-productivity
```

## team-productivity

Pergunte ao Claude como a equipe está indo, e ele compara os últimos 30 dias com os 30 dias anteriores, a partir do histórico do GitHub e das tarefas do Linear. Qualquer recorte funciona: "compare o terceiro trimestre com o segundo", "este mês até hoje contra o mês passado", "mês a mês desde janeiro", "como a gente mudou desde março de 2025?".

Ele nasceu de [Medindo o impacto da IA numa equipe de engenharia](https://feruiz.com/pt/casos/ai-team-productivity), em que a mesma contagem mostrou uma equipe indo de 70 para 579 commits por mês depois de adotar o Claude Code, em dois degraus. O skill transforma aquele estudo pontual em algo que qualquer equipe pode rodar.

**O que ele mede.** Commits (a medida principal), as pessoas e os dias por trás deles, o tamanho de um commit típico, as linhas de código de produto, teste, documentação e infraestrutura, os pull requests e as revisões, os reverts, os commits feitos com um agente de IA, o trabalho fora do horário e, no Linear, as tarefas criadas e concluídas e quanto tempo levaram. Num período longo, ele também acha as semanas em que o patamar de trabalho mudou.

**Como ele lê os números.** Toda medida muda com o jeito de a equipe registrar o trabalho: pedir entregas diárias gera mais commits, e menores; passar a usar pull request multiplica os pull requests; escrever mais tarefas faz mais tarefas serem concluídas. O relatório confere esses efeitos antes de dizer que uma mudança é real, e avisa quando 30 dias são pouco para saber.

**Só a equipe.** O relatório nunca mostra números por pessoa. Contagem por pessoa premia quem fatia o trabalho, pune o trabalho que não vira commit (revisão, investigação, ajudar os outros), e a equipe vai ler o relatório.

**Do que ele precisa.**

- Claude Code, `git`, Python 3.9 ou mais novo e o GitHub CLI (`gh`) logado com acesso de leitura aos repositórios. Não precisa do servidor MCP do GitHub: o roteiro lê direto o histórico de todas as branches e pull requests.
- Para o Linear, o [servidor MCP do Linear](https://linear.app/docs/mcp) (`/plugin install linear@claude-plugins-official`, depois `/mcp` para entrar) ou, para equipes com muitas tarefas, uma chave de API do Linear só de leitura em `LINEAR_API_KEY`.

O skill confere tudo isso antes de começar e diz o que falta. Passo a passo da configuração: [setup.md](skills/team-productivity/references/setup.md). O que cada número significa: [metrics.md](skills/team-productivity/references/metrics.md).

**Privacidade.** Os roteiros rodam na sua máquina. Os repositórios são clonados em `~/.cache/team-productivity/`, e só os totais (e, pelo servidor MCP do Linear, as chaves e datas das tarefas) entram na conversa com o Claude.

**Rodar os roteiros sem o Claude.** Os dois roteiros funcionam sozinhos; `--help` mostra as opções.

```bash
python3 skills/team-productivity/scripts/github_activity.py --owner minha-org --out relatorio
python3 skills/team-productivity/scripts/linear_activity.py --api --team ENG --pages relatorio/linear --github relatorio/summary.json
```

## Licença

MIT
