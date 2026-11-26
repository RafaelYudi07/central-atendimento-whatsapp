import enum
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _enum(tipo, nome):
    return Enum(tipo, name=nome, values_callable=lambda e: [x.value for x in e])


class Perfil(str, enum.Enum):
    atendente = "atendente"
    supervisor = "supervisor"
    gestor = "gestor"


class StatusConversa(str, enum.Enum):
    aguardando = "aguardando"          # na fila, sem responsável
    em_atendimento = "em_atendimento"
    encerrada = "encerrada"


class Direcao(str, enum.Enum):
    entrada = "entrada"   # cliente -> empresa
    saida = "saida"       # empresa -> cliente


class TipoMensagem(str, enum.Enum):
    texto = "texto"       # trocada com o cliente
    nota = "nota"         # só a equipe vê
    sistema = "sistema"   # aviso automático ("Ana transferiu..."), só a equipe vê


class StatusMensagem(str, enum.Enum):
    recebida = "recebida"
    enviada = "enviada"
    entregue = "entregue"
    lida = "lida"
    falhou = "falhou"


class Empresa(Base):
    """Cada empresa é isolada das outras: toda consulta é filtrada por empresa_id."""

    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    senha_hash: Mapped[str] = mapped_column(String(255))
    perfil: Mapped[Perfil] = mapped_column(_enum(Perfil, "perfil"))
    ativo: Mapped[bool] = mapped_column(Boolean, server_default="true", default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    empresa: Mapped[Empresa] = relationship()


class Sessao(Base):
    """Sessão de login. O cookie guarda um token aleatório; no banco fica só o hash dele."""

    __tablename__ = "sessoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revogada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Auditoria(Base):
    """Registro somente-inserção: um gatilho no banco bloqueia UPDATE e DELETE."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), nullable=True)
    ator_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    acao: Mapped[str] = mapped_column(String(60))
    alvo_tipo: Mapped[str | None] = mapped_column(String(40), nullable=True)
    alvo_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detalhes: Mapped[dict] = mapped_column(JSONB, server_default="{}", default=dict)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ator: Mapped[Usuario | None] = relationship()


class Contato(Base):
    """Cliente do lado do WhatsApp. wa_id é o identificador no canal (número ou ID @lid)."""

    __tablename__ = "contatos"
    __table_args__ = (UniqueConstraint("empresa_id", "wa_id", name="uq_contatos_empresa_wa_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    wa_id: Mapped[str] = mapped_column(String(64))
    nome: Mapped[str | None] = mapped_column(String(120), nullable=True)
    telefone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversa(Base):
    """Um atendimento. Cada contato tem no máximo uma conversa não encerrada (índice único parcial)."""

    __tablename__ = "conversas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    contato_id: Mapped[int] = mapped_column(ForeignKey("contatos.id"))
    status: Mapped[StatusConversa] = mapped_column(_enum(StatusConversa, "status_conversa"))
    responsavel_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    aberta_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assumida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    primeira_resposta_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    encerrada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    na_fila_desde: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ultima_mensagem_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    contato: Mapped[Contato] = relationship()
    responsavel: Mapped[Usuario | None] = relationship()


class Mensagem(Base):
    __tablename__ = "mensagens"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    conversa_id: Mapped[int] = mapped_column(ForeignKey("conversas.id"))
    tipo: Mapped[TipoMensagem] = mapped_column(_enum(TipoMensagem, "tipo_mensagem"), server_default="texto",
                                               default=TipoMensagem.texto)
    direcao: Mapped[Direcao | None] = mapped_column(_enum(Direcao, "direcao_mensagem"), nullable=True)
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    conteudo: Mapped[str] = mapped_column(Text)
    id_externo: Mapped[str | None] = mapped_column(String(128), nullable=True)  # id no canal (dedup de webhook)
    status: Mapped[StatusMensagem | None] = mapped_column(_enum(StatusMensagem, "status_mensagem"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    autor: Mapped[Usuario | None] = relationship()


class Participante(Base):
    """Colega chamado para ajudar: vê a conversa e responde, mas o responsável continua sendo um só."""

    __tablename__ = "participantes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversa_id: Mapped[int] = mapped_column(ForeignKey("conversas.id"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    adicionado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    entrou_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    saiu_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Acompanhamento(Base):
    """Supervisor ou gestor lendo a conversa de outra pessoa. Oculto: a equipe não fica sabendo."""

    __tablename__ = "acompanhamentos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversa_id: Mapped[int] = mapped_column(ForeignKey("conversas.id"))
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    oculto: Mapped[bool] = mapped_column(Boolean)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    encerrado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
