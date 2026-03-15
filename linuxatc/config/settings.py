from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    xplane_host: str = "127.0.0.1"
    xplane_port: int = 49000
    xplane_poll_hz: int = 10

    whisper_model: str = "base"
    whisper_language: str = "en"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    mic_sample_rate: int = 16000
    mic_silence_threshold: float = 0.02
    mic_silence_duration: float = 1.2

    piper_bin: str = "./bin/piper/piper"
    piper_model: str = "./models/piper/en_US-lessac-high.onnx"
    piper_speed: float = 1.1

    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "mistral"
    ollama_enabled: bool = True

    ws_host: str = "0.0.0.0"
    ws_port: int = 8765

    airport_icao: str = "LIRF"
    atc_callsign: str = "Roma Ground"
    aircraft_callsign: str = "ITY101"
    aircraft_type: str = "A320"

    log_level: str = "INFO"
    dashboard_enabled: bool = True

    class Config:
        env_file = ".env"
        env_prefix = "LATC_"


settings = Settings()
