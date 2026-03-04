# 接入真实模型API的配置模板
# 复制为 config.py 并填入你的API密钥

# 模型A - 初译 (推荐: GPT-4 / Claude)
MODEL_A_CONFIG = {
    "provider": "openai",  # 或 "anthropic"
    "model": "gpt-4",
    "api_key": "your-openai-api-key-here",
    "temperature": 0.1,  # 低温度确保遵循指令
    "max_tokens": 4000
}

# 模型B - 准确性校核 (推荐: Claude / Gemini)
MODEL_B_CONFIG = {
    "provider": "anthropic",
    "model": "claude-3-opus-20240229",
    "api_key": "your-anthropic-api-key-here",
    "temperature": 0.2,
    "max_tokens": 4000
}

# 模型C - 合规性终审 (推荐: GPT-4 / Claude)
MODEL_C_CONFIG = {
    "provider": "openai",
    "model": "gpt-4",
    "api_key": "your-openai-api-key-here",
    "temperature": 0.1,
    "max_tokens": 4000
}

# 法规区域配置
REGULATORY_CONFIG = {
    "default_region": "CE",  # CE / FDA / NMPA
    "warning_symbols": {
        "CE": {
            "警告": "WARNING",
            "注意": "CAUTION", 
            "禁忌": "CONTRAINDICATION",
            "警示": "ATTENTION"
        },
        "FDA": {
            "警告": "WARNING",
            "注意": "PRECAUTION",
            "禁忌": "CONTRAINDICATION",
            "警示": "ATTENTION"
        },
        "NMPA": {
            # 中文到中文，用于一致性检查
            "警告": "警告",
            "注意": "注意",
            "禁忌": "禁忌",
            "警示": "警示"
        }
    }
}
