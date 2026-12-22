import os
import unicodedata
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from google.adk.agents.llm_agent import Agent
from google.adk.models.google_llm import Gemini
from google.genai import types
from trello import TrelloClient
from trello.exceptions import ResourceUnavailable, Unauthorized

load_dotenv(Path(__file__).with_name(".env"))

NOME_DO_QUADRO = os.getenv("TRELLO_BOARD", "DIO")
FUSO = ZoneInfo(os.getenv("TIMEZONE", "America/Sao_Paulo"))

# CORREÇÃO: o modelo saiu do código e foi para o .env.
# Motivo: o Google está aposentando a linha 2.5, usada no projeto original.
MODELO = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# CORREÇÃO: se o Gemini estiver ocupado, o agente espera e tenta de novo.
# Motivo: um pico de uso no Google (erro 503) derrubava a conversa no "oi".
# O 429 fica de fora: é limite de cota, e insistir não resolve.
TENTATIVAS = types.HttpRetryOptions(
    attempts=4, initial_delay=2, max_delay=15, http_status_codes=[500, 502, 503, 504]
)

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]

# Cada status e os nomes de lista que valem para ele, sem acento e em minúsculas.
STATUS = {
    "a fazer": {"a fazer", "to do", "todo", "pendente"},
    "em andamento": {"em andamento", "andamento", "doing", "fazendo"},
    "concluido": {"concluido", "concluida", "done", "feito", "feita",
                  "pronto", "finalizado", "finalizada"},
}


# --- Funções de apoio (o agente não enxerga estas) ---

def _normalizar(texto: str) -> str:
    # CORREÇÃO: a comparação agora ignora acento, maiúscula e espaço sobrando.
    # Motivo: "concluído", com acento, voltava como status inválido.
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def _identificar_status(texto: str) -> str | None:
    nome = _normalizar(texto)
    return next((s for s, nomes in STATUS.items() if nome in nomes), None)


def _obter_listas() -> list:
    # CORREÇÃO: a conexão com o Trello mora só aqui.
    # Motivo: o mesmo bloco estava copiado em três ferramentas.
    cliente = TrelloClient(
        api_key=os.getenv("TRELLO_API_KEY"),
        api_secret=os.getenv("TRELLO_API_SECRET"),
        token=os.getenv("TRELLO_TOKEN"),
    )
    for quadro in cliente.list_boards(board_filter="open"):
        if _normalizar(quadro.name) == _normalizar(NOME_DO_QUADRO):
            return quadro.list_lists(list_filter="open")
    raise ValueError(f"Quadro '{NOME_DO_QUADRO}' não encontrado no Trello.")


def _achar_lista(listas: list, status: str):
    for lista in listas:
        if _identificar_status(lista.name) == status:
            return lista
    raise ValueError(f"O quadro não tem uma lista para o status '{status}'.")


def _data_para_trello(texto: str) -> str:
    """Converte a data da tarefa para UTC, o formato que o Trello guarda."""
    texto = texto.strip()
    data = None
    so_o_dia = False

    if not texto:
        data, so_o_dia = datetime.now(FUSO), True
    else:
        for formato in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y"):
            try:
                data, so_o_dia = datetime.strptime(texto, formato), True
                break
            except ValueError:
                continue
    if data is None:
        try:
            data = datetime.fromisoformat(texto)
        except ValueError:
            raise ValueError(f"Data '{texto}' inválida. Use AAAA-MM-DD.") from None

    # CORREÇÃO: a data ganha o fuso local antes de ir para o Trello.
    # Motivo: sem fuso, o dia 22 é lido como 22 à 0h em UTC. No Brasil ainda
    # são 21h do dia 21, e o card aparecia com um dia a menos.
    if so_o_dia:
        data = datetime.combine(data.date(), time(23, 59), tzinfo=FUSO)
    elif data.tzinfo is None:
        data = data.replace(tzinfo=FUSO)
    return data.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _data_do_trello(texto: str | None) -> str | None:
    # CORREÇÃO: na leitura, a data faz o caminho de volta para o fuso local.
    # Motivo: 23:59 no Brasil já é o dia seguinte em UTC, e a lista sairia
    # com um dia a mais.
    if not texto:
        return None
    data = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return data.astimezone(FUSO).strftime("%d/%m/%Y %H:%M")


def _explicar_erro(erro: Exception) -> str:
    # CORREÇÃO: todas as ferramentas passam seus erros por aqui.
    # Motivo: só a de mudar status tinha try/except. O texto cru do erro fica
    # de fora porque pode trazer a URL da chamada, com dados da conta.
    if isinstance(erro, ValueError):
        return f"❌ {erro}"
    if isinstance(erro, Unauthorized):
        return "❌ O Trello recusou as credenciais. Confira a chave e o token no .env."
    if isinstance(erro, ResourceUnavailable):
        return "❌ O Trello recusou o pedido. Tente de novo daqui a pouco."
    return f"❌ Falha ao falar com o Trello ({type(erro).__name__})."


# --- Ferramentas do agente ---

def get_temporal_context() -> str:
    """Informa a data, o dia da semana e a hora de agora no fuso do usuário."""
    agora = datetime.now(FUSO)
    return f"{agora:%Y-%m-%d %H:%M:%S} ({DIAS[agora.weekday()]})"


def adicionar_tarefa(nome_da_task: str, descricao_da_task: str, due_date: str = "") -> str:
    """Cria um card na lista A fazer.

    Args:
        nome_da_task: Nome curto da tarefa.
        descricao_da_task: Descrição da tarefa.
        due_date: Data no formato AAAA-MM-DD, ou AAAA-MM-DDTHH:MM se o usuário
            disser a hora. Vazio significa hoje.
    """
    try:
        vencimento = _data_para_trello(due_date)
        lista = _achar_lista(_obter_listas(), "a fazer")
        lista.add_card(name=nome_da_task, desc=descricao_da_task, due=vencimento)
        return f"✅ '{nome_da_task}' criada em {lista.name} para {_data_do_trello(vencimento)}"
    except Exception as erro:
        return _explicar_erro(erro)


def listar_tarefas(status: str = "todas") -> dict:
    """Lista as tarefas do quadro.

    Args:
        status: "todas", "a fazer", "em andamento" ou "concluído".
    """
    try:
        filtro = None
        if _normalizar(status) not in ("", "todas", "todos"):
            filtro = _identificar_status(status)
            # CORREÇÃO: status desconhecido agora avisa o erro.
            # Motivo: antes a ferramenta devolvia o quadro inteiro, como se
            # o filtro tivesse funcionado.
            if filtro is None:
                raise ValueError("Status inválido. Use: a fazer, em andamento ou concluído.")

        listas = _obter_listas()
        if filtro:
            listas = [_achar_lista(listas, filtro)]
        return {"tarefas": [
            {
                "nome": card.name,
                "descricao": card.desc,
                "vencimento": _data_do_trello(card.due),
                "status": lista.name,
            }
            for lista in listas
            for card in lista.list_cards()
        ]}
    except Exception as erro:
        return {"erro": _explicar_erro(erro)}


def mudar_status_tarefa(nome_da_task: str, novo_status: str) -> str:
    """Move o card de uma tarefa para a lista do novo status.

    Args:
        nome_da_task: Nome do card como aparece no quadro.
        novo_status: "a fazer", "em andamento" ou "concluído".
    """
    try:
        status = _identificar_status(novo_status)
        if status is None:
            raise ValueError("Status inválido. Use: a fazer, em andamento ou concluído.")

        listas = _obter_listas()
        destino = _achar_lista(listas, status)
        procurado = _normalizar(nome_da_task)
        ja_no_destino = False

        for origem in listas:
            for card in origem.list_cards():
                if _normalizar(card.name) != procurado:
                    continue
                if origem.id == destino.id:
                    ja_no_destino = True
                    continue
                card.change_list(destino.id)
                return f"✅ '{card.name}': {origem.name} → {destino.name}"

        if ja_no_destino:
            return f"'{nome_da_task}' já está em {destino.name}."
        raise ValueError(f"Card '{nome_da_task}' não encontrado.")
    except Exception as erro:
        return _explicar_erro(erro)


# CORREÇÃO: a instrução só promete o que as ferramentas fazem.
# Motivo: o texto original oferecia remover tarefas, mas essa função não existe.
root_agent = Agent(
    model=Gemini(model=MODELO, retry_options=TENTATIVAS),
    name="root_agent",
    description="Agente de Organização de Tarefas",
    instruction="""
        Você organiza as tarefas do dia do usuário em um quadro do Trello.
        Converse em português, de forma breve.

        Na sua primeira resposta, chame get_temporal_context, informe a data
        de hoje e pergunte quais são as tarefas do dia. Se a primeira mensagem
        já trouxer um pedido, atenda ao pedido também.

        Para cada tarefa, chame adicionar_tarefa com nome, descrição e data.
        Se faltar a descrição, escreva uma frase curta a partir do nome.
        Sem data informada, use hoje. Calcule "amanhã" ou "sexta" a partir de
        get_temporal_context. Depois pergunte se há mais alguma tarefa, até o
        usuário dizer que acabou.

        Use listar_tarefas para mostrar todas as tarefas ou as de um status.

        Quando o usuário contar que começou ou terminou algo, use
        mudar_status_tarefa. Se não souber o nome exato do card, consulte
        listar_tarefas antes. Na dúvida entre dois cards, pergunte.

        Só confirme uma ação depois que a ferramenta responder com sucesso.
        Se ela devolver erro, explique o que houve.
        Você não remove tarefas: se pedirem, oriente a arquivar o card no Trello.
    """,
    tools=[get_temporal_context, adicionar_tarefa, listar_tarefas, mudar_status_tarefa],
)
