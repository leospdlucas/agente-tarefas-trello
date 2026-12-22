# Agente de tarefas no Trello

## O que o agente faz

Você conta o que tem para fazer no dia e o agente monta os cards no Trello. Quando termina alguma coisa, é só avisar na conversa que ele move o card. Foi feito em Python, com o Agent Development Kit (ADK) do Google e o Gemini.

| Ferramenta | O que faz |
|---|---|
| `get_temporal_context` | Informa a data, o dia da semana e a hora |
| `adicionar_tarefa` | Cria um card em A fazer com nome, descrição e data |
| `listar_tarefas` | Lista todas as tarefas ou só as de um status |
| `mudar_status_tarefa` | Move o card entre A fazer, Em andamento e Concluído |

## Como configurar e rodar

### 1. Trello

1. Crie um quadro chamado `DIO` com as listas `A fazer`, `Em andamento` e `Concluído`.
2. Registre um aplicativo em <https://trello.com/power-ups/admin/>.
3. Na seção de chave de API, copie a chave e o segredo.
4. Troque `SUA_CHAVE` no endereço abaixo, abra no navegador, clique em Permitir e copie o token:

```text
https://trello.com/1/authorize?expiration=30days&name=AgenteTarefas&scope=read,write&response_type=token&key=SUA_CHAVE
```

### 2. Instalação

Use Python 3.11 ou mais novo. No PowerShell:

```powershell
git clone https://github.com/leospdlucas/agente-tarefas-trello.git
cd agente-tarefas-trello
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

### 3. Credenciais

```powershell
Copy-Item agenttaskmanager\.env.exemplo agenttaskmanager\.env
```

Abra o `.env` e preencha a chave do [Google AI Studio](https://aistudio.google.com/apikey) em `GOOGLE_API_KEY` e as três credenciais do Trello. O Git ignora esse arquivo, então suas chaves ficam só na sua máquina.

### 4. Execução

```powershell
.\.venv\Scripts\adk web
```

Abra <http://127.0.0.1:8000>, escolha `agenttaskmanager` e mande um "oi".

## A melhoria: a data com um dia a menos

No projeto original, uma tarefa marcada para o dia 22 podia aparecer no Trello no dia 21. O agente mandava só o dia, sem dizer o fuso. Meia-noite do dia 22 em UTC ainda é 21h do dia 21 no Brasil, e era essa data que o card mostrava.

Agora a função `_data_para_trello`, em [`agent.py`](agenttaskmanager/agent.py), põe o fuso local na data antes de converter para UTC:

| | Enviado ao Trello | No Brasil (UTC-3) |
|---|---|---|
| Antes | `2026-12-22` | 21/12 às 21:00 |
| Depois | `2026-12-23T02:59:00.000Z` | 22/12 às 23:59 |

Tarefa sem hora vence às 23:59. Se você disser um horário, vale o seu.

### Como testei

Contei ao agente que ia terminar uma música e continuar meu livro depois do trabalho, e que já tinha ido à academia. Ele criou os três cards com a data certa, 22 de dezembro.

![Conversa no adk web ao lado do quadro, com três cards criados em A fazer](ev_agente_trello.png)

Depois pedi um card de trabalho em "Em andamento" e a academia em "Concluído".

![Quadro com Trabalho em Em andamento e Ir à academia em Concluído](ev_agente_trello2.png)

Faltava o caso do erro original, a tarefa sem hora. Pedi três para o dia seguinte sem dizer horário, e as três ficaram em 23 de dezembro.

![Três tarefas sem horário criadas com a data de 23 de dezembro](ev_agente_trello3.png)

Para fechar, pedi a lista completa. As datas da conversa bateram com as do quadro.

![Lista de tarefas por status na conversa, com as mesmas datas do quadro](ev_agente_trello4.png)

A correção também tem testes automáticos em [`tests/test_agent.py`](tests/test_agent.py), com um Trello simulado:

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
```
