from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    supabase_url: str
    supabase_key: str
    dashscope_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o"
    upload_password: str = "jkgnb"

    class Config:
        env_file = ".env"

    @property
    def vision_api_key(self) -> str:
        """优先用 OpenAI，没有则回退到 Dashscope"""
        return self.openai_api_key or self.dashscope_api_key

    @property
    def vision_model(self) -> str:
        return self.openai_model if self.openai_api_key else "qwen-vl-plus"

    @property
    def vision_base_url(self) -> str:
        if self.openai_api_key:
            return self.openai_base_url
        return "https://dashscope.aliyuncs.com/compatible-mode/v1"

settings = Settings()
