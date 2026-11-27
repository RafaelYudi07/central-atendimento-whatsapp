from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import Direcao, Perfil, StatusConversa, StatusMensagem, TipoMensagem

Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                      pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Senha = Annotated[str, StringConstraints(min_length=8, max_length=200)]
Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


class LoginIn(BaseModel):
    email: Email
    senha: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class TrocarSenhaIn(BaseModel):
    senha_atual: str = Field(max_length=200)
    nova_senha: Senha


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    empresa_id: int
    nome: str
    email: str
    perfil: Perfil
    ativo: bool


class UsuarioAdminOut(UsuarioOut):
    """O que o gestor vê na tela de usuários."""
    ultimo_acesso: datetime | None
    sessoes_ativas: int
    online: bool


class ColegaOut(BaseModel):
    """O que a tela de transferência mostra para escolher alguém."""
    id: int
    nome: str
    perfil: Perfil
    online: bool
    em_atendimento: int


class UsuarioCriarIn(BaseModel):
    nome: Nome
    email: Email
    senha: Senha
    perfil: Perfil


class UsuarioAtualizarIn(BaseModel):
    nome: Nome | None = None
    perfil: Perfil | None = None
    ativo: bool | None = None


class RedefinirSenhaIn(BaseModel):
    nova_senha: Senha


class AuditoriaOut(BaseModel):
    id: int
    acao: str
    ator_id: int | None
    ator_nome: str | None
    alvo_tipo: str | None
    alvo_id: str | None
    detalhes: dict[str, Any]
    ip: str | None
    criado_em: datetime


# ---------- conversas ----------

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
Telefone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{10,15}$")]


class ContatoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str | None
    telefone: str | None


class PessoaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str


class ConversaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusConversa
    contato: ContatoOut
    responsavel: PessoaOut | None
    aberta_em: datetime
    na_fila_desde: datetime
    assumida_em: datetime | None
    primeira_resposta_em: datetime | None
    encerrada_em: datetime | None
    ultima_mensagem_em: datetime
    ultima_mensagem: str | None = None
    ultima_direcao: Direcao | None = None
    sem_resposta: int = 0  # mensagens do cliente depois da última resposta da empresa
    participantes: list[PessoaOut] = []
    acompanhantes: list[PessoaOut] = []  # só os visíveis: quem está oculto nunca aparece aqui
    meu_acompanhamento: Literal["visivel", "oculto"] | None = None
    pode_ler: bool = True


class MensagemOut(BaseModel):
    id: int
    conversa_id: int
    tipo: TipoMensagem
    direcao: Direcao | None
    autor_id: int | None
    autor_nome: str | None
    conteudo: str
    status: StatusMensagem | None
    criado_em: datetime


class EnviarMensagemIn(BaseModel):
    texto: Texto


class TransferirIn(BaseModel):
    para_usuario_id: int | None = Field(description="null devolve para a fila")
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    continuar: bool = Field(False, description="quem transfere continua na conversa como participante")


class ParticipanteIn(BaseModel):
    usuario_id: int


class AcompanharIn(BaseModel):
    oculto: bool


class SimularMensagemIn(BaseModel):
    telefone: Telefone
    nome: Nome | None = None
    texto: Texto


class MensagemSimuladaOut(BaseModel):
    conversa_id: int
    mensagem_id: int
