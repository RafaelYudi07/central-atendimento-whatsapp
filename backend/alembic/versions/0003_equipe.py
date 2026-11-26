"""participantes, acompanhamentos, notas internas e transferência

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-25
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

tipo_mensagem = sa.Enum("texto", "nota", "sistema", name="tipo_mensagem")


def upgrade() -> None:
    op.create_table(
        "participantes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("conversa_id", sa.Integer, sa.ForeignKey("conversas.id"), nullable=False),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("adicionado_por_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("entrou_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("saiu_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("CREATE UNIQUE INDEX uq_participantes_ativo ON participantes (conversa_id, usuario_id) "
               "WHERE saiu_em IS NULL")
    op.create_index("ix_participantes_usuario", "participantes", ["usuario_id"])

    op.create_table(
        "acompanhamentos",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("conversa_id", sa.Integer, sa.ForeignKey("conversas.id"), nullable=False),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("oculto", sa.Boolean, nullable=False),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("encerrado_em", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute("CREATE UNIQUE INDEX uq_acompanhamentos_ativo ON acompanhamentos (conversa_id, usuario_id) "
               "WHERE encerrado_em IS NULL")

    op.add_column("conversas", sa.Column("na_fila_desde", sa.DateTime(timezone=True),
                                         server_default=sa.func.now(), nullable=False))
    op.execute("UPDATE conversas SET na_fila_desde = aberta_em")

    tipo_mensagem.create(op.get_bind())
    op.add_column("mensagens", sa.Column("tipo", tipo_mensagem, server_default="texto", nullable=False))
    op.alter_column("mensagens", "direcao", nullable=True)
    op.alter_column("mensagens", "status", nullable=True)
    # nota e aviso do sistema não têm direção nem id do canal: o banco não deixa virarem mensagem do cliente
    op.create_check_constraint(
        "ck_mensagens_internas", "mensagens",
        "CASE WHEN tipo = 'texto' THEN direcao IS NOT NULL AND status IS NOT NULL "
        "ELSE direcao IS NULL AND status IS NULL AND id_externo IS NULL END")


def downgrade() -> None:
    op.drop_constraint("ck_mensagens_internas", "mensagens")
    op.execute("DELETE FROM mensagens WHERE tipo <> 'texto'")
    op.alter_column("mensagens", "status", nullable=False)
    op.alter_column("mensagens", "direcao", nullable=False)
    op.drop_column("mensagens", "tipo")
    tipo_mensagem.drop(op.get_bind())
    op.drop_column("conversas", "na_fila_desde")
    op.drop_table("acompanhamentos")
    op.drop_table("participantes")
