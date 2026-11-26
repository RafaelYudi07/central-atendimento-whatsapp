"""base: empresas, usuários, sessões e auditoria imutável

Revision ID: 0001
Revises:
Create Date: 2026-11-24
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

perfil = sa.Enum("atendente", "supervisor", "gestor", name="perfil")


def upgrade() -> None:
    op.create_table(
        "empresas",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("senha_hash", sa.String(255), nullable=False),
        sa.Column("perfil", perfil, nullable=False),
        sa.Column("ativo", sa.Boolean, server_default=sa.true(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_usuarios_empresa_id", "usuarios", ["empresa_id"])

    op.create_table(
        "sessoes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revogada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
    )
    op.create_index("ix_sessoes_usuario_id", "sessoes", ["usuario_id"])

    op.create_table(
        "auditoria",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("empresa_id", sa.Integer, sa.ForeignKey("empresas.id"), nullable=True),
        sa.Column("ator_id", sa.Integer, sa.ForeignKey("usuarios.id"), nullable=True),
        sa.Column("acao", sa.String(60), nullable=False),
        sa.Column("alvo_tipo", sa.String(40), nullable=True),
        sa.Column("alvo_id", sa.String(64), nullable=True),
        sa.Column("detalhes", postgresql.JSONB, server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_auditoria_empresa_id_id", "auditoria", ["empresa_id", sa.text("id DESC")])
    op.create_index("ix_auditoria_acao", "auditoria", ["acao"])
    # acelera a contagem de falhas de login por e-mail (proteção contra força bruta)
    op.execute(
        "CREATE INDEX ix_auditoria_login_falhou_email ON auditoria ((detalhes->>'email'), criado_em) "
        "WHERE acao = 'login_falhou'"
    )

    # Auditoria somente-inserção: nem a própria aplicação consegue alterar ou apagar.
    op.execute("""
        CREATE FUNCTION auditoria_imutavel() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'auditoria é somente inserção (% bloqueado)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_auditoria_imutavel
        BEFORE UPDATE OR DELETE ON auditoria
        FOR EACH ROW EXECUTE FUNCTION auditoria_imutavel();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_auditoria_imutavel ON auditoria")
    op.execute("DROP FUNCTION IF EXISTS auditoria_imutavel()")
    op.drop_table("auditoria")
    op.drop_table("sessoes")
    op.drop_table("usuarios")
    op.drop_table("empresas")
    perfil.drop(op.get_bind(), checkfirst=True)
