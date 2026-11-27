from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://central:central@db:5432/central"

    # sessão
    cookie_nome: str = "sessao"
    cookie_seguro: bool = False  # True em produção (HTTPS)
    sessao_horas: int = 12

    # canal de mensagens: "simulador" (demo), "evolution" (grátis, não oficial) ou "cloud_api" (oficial da Meta)
    canal: str = "simulador"
    simulador_ativo: bool = False
    # por enquanto, um número de WhatsApp por instalação: as mensagens que chegam vão para esta empresa
    whatsapp_empresa_id: int = 1

    # Evolution API
    evolution_url: str = "http://evolution:8080"
    evolution_api_key: str = ""
    evolution_instancia: str = "central"
    # endereço em que a Evolution acha a nossa API (rede interna do Docker)
    evolution_webhook_url: str = "http://api:8000/api/webhooks/evolution"
    # segredo que a Evolution manda no cabeçalho de todo webhook; vazio = webhook desligado
    webhook_token: str = ""

    # Cloud API oficial da Meta
    meta_token: str = ""
    meta_phone_number_id: str = ""
    meta_app_secret: str = ""      # confere a assinatura de cada webhook
    meta_verify_token: str = ""    # usado uma vez, quando a Meta valida a URL do webhook
    meta_api_versao: str = "v21.0"

    # proteção contra força bruta no login
    login_max_falhas: int = 5
    login_janela_min: int = 15


settings = Settings()
