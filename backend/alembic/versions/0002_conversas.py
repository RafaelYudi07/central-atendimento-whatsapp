"""contatos, conversas e mensagens

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-25
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

status_conversa = sa.Enum("aguardando", "em_atendimento", "encerrada", name="status_conversa")
direcao = sa.Enum("entrada", "saida", name="direcao_mensagem")
status_mensagem = sa.Enum("recebida", "enviada", "entregue", "lida", "falhou", name="status_mensagem")


def upgrade() -> None:
    op.create_table(
        "contatos",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("wa_id", sa.String(64), nullable=False),
        sa.Column("nome", sa.String(120), nullable=True),
        sa.Column("telefone", sa.String(20), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("empresa_id", "wa_id", name="uq_contatos_empresa_wa_id"),
    )

    op.create_table(
        "conversas",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("contato_id", sa.Integer, sa.ForeignKey("contatos.id"), nullable=False),
        sa.Column("status", status_conversa, nullable=False),
        sa.Column("responsavel_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("aberta_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("assumida_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("primeira_resposta_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("encerrada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultima_mensagem_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        # o banco garante a coerência entre status e responsável
        sa.CheckConstraint("(status = 'aguardando') = (responsavel_id IS NULL AND encerrada_em IS NULL)",
                           name="ck_conversas_status_coerente"),
    )
    op.create_index("ix_conversas_lista", "conversas",
                    ["empresa_id", "status", sa.text("ultima_mensagem_em DESC")])
    op.create_index("ix_conversas_responsavel", "conversas", ["responsavel_id"])
    # um contato só pode ter UMA conversa não encerrada
    op.execute("CREATE UNIQUE INDEX uq_conversas_contato_aberta ON conversas (contato_id) "
               "WHERE status <> 'encerrada'")

    op.create_table(
        "mensagens",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("conversa_id", sa.Integer, sa.ForeignKey("conversas.id"), nullable=False),
        sa.Column("direcao", direcao, nullable=False),
        sa.Column("autor_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("conteudo", sa.Text, nullable=False),
        sa.Column("id_externo", sa.String(128), nullable=True),
        sa.Column("status", status_mensagem, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mensagens_conversa_id_id", "mensagens", ["conversa_id", "id"])
    # webhooks podem repetir a mesma mensagem: o banco impede duplicar
    op.execute("CREATE UNIQUE INDEX uq_mensagens_id_externo ON mensagens (empresa_id, id_externo) "
               "WHERE id_externo IS NOT NULL")


def downgrade() -> None:
    op.drop_table("mensagens")
    op.drop_table("conversas")
    op.drop_table("contatos")
    for e in (status_mensagem, direcao, status_conversa):
        e.drop(op.get_bind(), checkfirst=True)
