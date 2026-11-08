"""three tables and user scoped sessions

Revision ID: 386949381e74
Revises: e76c6ade9bf8
Create Date: 2026-11-07 17:36:40.472695

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '386949381e74'
down_revision: Union[str, Sequence[str], None] = 'e76c6ade9bf8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'chat_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('extra', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['session_id'], ['chat_sessions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_chat_messages_session_id'), 'chat_messages', ['session_id'], unique=False)

    op.add_column('ai_users', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.alter_column('ai_users', 'username',
                    existing_type=sa.VARCHAR(length=50),
                    type_=sa.String(length=64),
                    existing_nullable=False)
    op.alter_column('ai_users', 'api_key',
                    existing_type=sa.VARCHAR(length=100),
                    type_=sa.Text(),
                    existing_nullable=True)
    op.execute("ALTER TABLE ai_users ALTER COLUMN created_at TYPE timestamptz "
               "USING created_at AT TIME ZONE 'Asia/Shanghai'")
    op.execute("ALTER TABLE ai_users ALTER COLUMN created_at SET NOT NULL")
    op.create_index(op.f('ix_ai_users_phone'), 'ai_users', ['phone'], unique=False)
    op.create_index(op.f('ix_ai_users_username'), 'ai_users', ['username'], unique=True)

    op.add_column('chat_sessions', sa.Column('session_key', sa.String(length=64), nullable=True))
    op.execute("UPDATE chat_sessions SET session_key = 'legacy-' || id WHERE session_key IS NULL")
    op.alter_column('chat_sessions', 'session_key',
                    existing_type=sa.String(length=64),
                    nullable=False)
    op.add_column('chat_sessions', sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.execute("ALTER TABLE chat_sessions ALTER COLUMN created_at TYPE timestamptz "
               "USING created_at AT TIME ZONE 'Asia/Shanghai'")
    op.create_index(op.f('ix_chat_sessions_session_key'), 'chat_sessions', ['session_key'], unique=False)
    op.create_index(op.f('ix_chat_sessions_user_id'), 'chat_sessions', ['user_id'], unique=False)
    op.create_unique_constraint('uq_chat_sessions_user_session', 'chat_sessions', ['user_id', 'session_key'])
    op.drop_constraint('chat_sessions_user_id_fkey', 'chat_sessions', type_='foreignkey')
    op.create_foreign_key('chat_sessions_user_id_fkey', 'chat_sessions', 'ai_users',
                          ['user_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('chat_sessions_user_id_fkey', 'chat_sessions', type_='foreignkey')
    op.create_foreign_key('chat_sessions_user_id_fkey', 'chat_sessions', 'ai_users',
                          ['user_id'], ['id'])
    op.drop_constraint('uq_chat_sessions_user_session', 'chat_sessions', type_='unique')
    op.drop_index(op.f('ix_chat_sessions_user_id'), table_name='chat_sessions')
    op.drop_index(op.f('ix_chat_sessions_session_key'), table_name='chat_sessions')
    op.execute("ALTER TABLE chat_sessions ALTER COLUMN created_at TYPE timestamp "
               "USING created_at AT TIME ZONE 'Asia/Shanghai'")
    op.drop_column('chat_sessions', 'updated_at')
    op.drop_column('chat_sessions', 'session_key')
    op.drop_index(op.f('ix_ai_users_username'), table_name='ai_users')
    op.drop_index(op.f('ix_ai_users_phone'), table_name='ai_users')
    op.execute("ALTER TABLE ai_users ALTER COLUMN created_at DROP NOT NULL")
    op.execute("ALTER TABLE ai_users ALTER COLUMN created_at TYPE timestamp "
               "USING created_at AT TIME ZONE 'Asia/Shanghai'")
    op.alter_column('ai_users', 'api_key',
                    existing_type=sa.Text(),
                    type_=sa.VARCHAR(length=100),
                    existing_nullable=True)
    op.alter_column('ai_users', 'username',
                    existing_type=sa.String(length=64),
                    type_=sa.VARCHAR(length=50),
                    existing_nullable=False)
    op.drop_column('ai_users', 'updated_at')
    op.drop_index(op.f('ix_chat_messages_session_id'), table_name='chat_messages')
    op.drop_table('chat_messages')
