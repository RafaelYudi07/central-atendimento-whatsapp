from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://central:central@db:5432/central"

    # sessão
    cookie_nome: str = "sessao"
    cookie_seguro: bool = False  # True em produção (HTTPS)
    sessao_horas: int = 12

    # canal de mensagens: "simulador" (demo); Evolution/Cloud API entram depois
    canal: str = "simulador"
    simulador_ativo: bool = False

    # proteção contra força bruta no login
    login_max_falhas: int = 5
    login_janela_min: int = 15


settings = Settings()
