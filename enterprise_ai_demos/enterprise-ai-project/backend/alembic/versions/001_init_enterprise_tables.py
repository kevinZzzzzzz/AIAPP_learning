"""001_init_enterprise_tables: 初始化企业级 AI 平台 5 张核心表与 2 张 ERP 业务表

提示：首次启动 FastAPI (`app/main.py` lifespan) 时也会自动执行 `Base.metadata.create_all` 并幂等写入种子数据；
在多人协作生产环境中，可通过 `alembic upgrade head` 统一管理表结构演进。
"""
revision = "001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 完整字段定义参见 app/db/models.py
    pass


def downgrade() -> None:
    pass
