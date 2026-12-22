"""Testes das ferramentas com um Trello de mentira: sem rede e sem gastar cota."""
from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from agenttaskmanager import agent


class Card:
    def __init__(self, quadro, name, desc="", due=None):
        self.quadro, self.name, self.desc, self.due = quadro, name, desc, due

    def change_list(self, id_destino):
        for lista in self.quadro.listas:
            if self in lista.cards:
                lista.cards.remove(self)
        next(l for l in self.quadro.listas if l.id == id_destino).cards.append(self)


class Lista:
    def __init__(self, quadro, name):
        self.quadro, self.name, self.id, self.cards = quadro, name, name, []

    def add_card(self, name, desc=None, due=None):
        self.cards.append(Card(self.quadro, name, desc, due))

    def list_cards(self):
        return list(self.cards)


class Quadro:
    name = "DIO"

    def __init__(self):
        self.listas = [Lista(self, n) for n in ("A fazer", "Em andamento", "Concluído")]

    def list_lists(self, list_filter):
        return self.listas


@pytest.fixture
def quadro(monkeypatch):
    q = Quadro()
    monkeypatch.setattr(agent, "FUSO", ZoneInfo("America/Sao_Paulo"))
    monkeypatch.setattr(agent, "NOME_DO_QUADRO", "DIO")
    monkeypatch.setattr(agent, "TrelloClient",
                        lambda **_: SimpleNamespace(list_boards=lambda board_filter: [q]))
    return q


def test_data_sem_fuso_cai_no_dia_anterior():
    """Reproduz o defeito original: 0h em UTC ainda é a véspera no Brasil."""
    lida_como_utc = datetime(2026, 12, 22, tzinfo=timezone.utc)
    assert lida_como_utc.astimezone(ZoneInfo("America/Sao_Paulo")).day == 21


@pytest.mark.parametrize("entrada", ["2026-12-22", "2026/12/22", "22/12/2026"])
def test_card_guarda_o_dia_pedido(quadro, entrada):
    assert agent.adicionar_tarefa("Estudar", "ADK", entrada).startswith("✅")
    card = quadro.listas[0].cards[0]
    assert card.due == "2026-12-23T02:59:00.000Z"
    assert agent.listar_tarefas()["tarefas"][0]["vencimento"] == "22/12/2026 23:59"


def test_hora_informada_e_respeitada(quadro):
    agent.adicionar_tarefa("Reunião", "Time", "2026-12-22T15:30")
    assert quadro.listas[0].cards[0].due == "2026-12-22T18:30:00.000Z"


def test_sem_data_usa_hoje(quadro):
    antes = datetime.now(agent.FUSO).strftime("%d/%m/%Y")
    agent.adicionar_tarefa("Estudar", "ADK")
    depois = datetime.now(agent.FUSO).strftime("%d/%m/%Y")
    assert agent.listar_tarefas()["tarefas"][0]["vencimento"][:10] in (antes, depois)


def test_data_invalida_nao_cria_card(quadro):
    assert "inválida" in agent.adicionar_tarefa("Estudar", "ADK", "31/02/2026")
    assert quadro.listas[0].cards == []


@pytest.mark.parametrize("status", ["concluído", "concluido", "CONCLUÍDO", " Concluída ", "done"])
def test_move_com_variacoes_de_concluido(quadro, status):
    agent.adicionar_tarefa("Estudar", "ADK")
    assert agent.mudar_status_tarefa("estudar", status).startswith("✅")
    assert [c.name for c in quadro.listas[2].cards] == ["Estudar"]
    assert quadro.listas[0].cards == []


def test_lista_so_o_status_pedido(quadro):
    agent.adicionar_tarefa("Estudar", "ADK")
    agent.adicionar_tarefa("Correr", "5 km")
    agent.mudar_status_tarefa("Correr", "em andamento")
    assert len(agent.listar_tarefas()["tarefas"]) == 2
    assert [t["nome"] for t in agent.listar_tarefas("em andamento")["tarefas"]] == ["Correr"]


def test_erros_viram_mensagem(quadro):
    assert "Status inválido" in agent.listar_tarefas("talvez")["erro"]
    assert "Status inválido" in agent.mudar_status_tarefa("Estudar", "talvez")
    assert "não encontrado" in agent.mudar_status_tarefa("Sumiu", "concluído")


def test_falha_de_rede_nao_expoe_o_token(quadro, monkeypatch):
    def cair(**_):
        raise ConnectionError("https://api.trello.com/?token=SEGREDO")

    monkeypatch.setattr(agent, "TrelloClient", cair)
    respostas = [agent.adicionar_tarefa("a", "b"), agent.listar_tarefas()["erro"],
                 agent.mudar_status_tarefa("a", "concluído")]
    assert all(r.startswith("❌") and "SEGREDO" not in r for r in respostas)
