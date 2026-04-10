from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "MyApp"
    app_env: str = "development"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = "mysql+aiomysql://root:123456@127.0.0.1:3306/school?charset=utf8"

    # 通义大模型
    tongyi_api_key: str = "sk-b5c348777e364b2599981eb2528f5b2a"
    tongyi_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    tongyi_model: str = "qwen-plus"
    tongyi_temperature: float = 0.7
    tongyi_max_tokens: int = 2048

    # Redis 上下文记忆
    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_history_key_prefix: str = "chat_history:"
    redis_history_ttl_seconds: int = 120

    # PostgreSQL + pgvector 向量数据库
    pgvector_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/interview"

    class Config:
        env_file = ".env"


settings = Settings()
