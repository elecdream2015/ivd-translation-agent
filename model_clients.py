# 多模型API客户端 - 支持OpenAI、Anthropic、Kimi

import os
import json
from typing import Iterator, Optional, Dict, Any
from dataclasses import dataclass
from abc import ABC, abstractmethod

@dataclass
class ModelResponse:
    """模型响应"""
    content: str
    model: str
    usage: Dict[str, int]  # prompt_tokens, completion_tokens, total_tokens
    finish_reason: str

class BaseModelClient(ABC):
    """模型客户端基类"""
    
    def __init__(self, api_key: str, model: str, **kwargs):
        self.api_key = api_key
        self.model = model
        self.config = kwargs
    
    @abstractmethod
    def chat(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ModelResponse:
        pass
    
    @abstractmethod
    def chat_stream(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Iterator[str]:
        pass


class OpenAIClient(BaseModelClient):
    """OpenAI API客户端"""
    
    def __init__(self, api_key: str, model: str = "gpt-4", base_url: Optional[str] = None, **kwargs):
        super().__init__(api_key, model, **kwargs)
        try:
            from openai import OpenAI
            self.client = OpenAI(api_key=api_key, base_url=base_url)
        except ImportError:
            raise ImportError("请安装OpenAI客户端: pip install openai")
    
    def chat(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ModelResponse:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temperature,
            max_tokens=self.config.get("max_tokens", 4000)
        )
        
        return ModelResponse(
            content=response.choices[0].message.content,
            model=response.model,
            usage={
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            },
            finish_reason=response.choices[0].finish_reason
        )
    
    def chat_stream(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Iterator[str]:
        stream = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temperature,
            max_tokens=self.config.get("max_tokens", 4000),
            stream=True
        )
        
        for chunk in stream:
            if chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class AnthropicClient(BaseModelClient):
    """Anthropic Claude API客户端"""
    
    def __init__(self, api_key: str, model: str = "claude-3-opus-20240229", **kwargs):
        super().__init__(api_key, model, **kwargs)
        try:
            from anthropic import Anthropic
            self.client = Anthropic(api_key=api_key)
        except ImportError:
            raise ImportError("请安装Anthropic客户端: pip install anthropic")
    
    def chat(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ModelResponse:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.config.get("max_tokens", 4000),
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}]
        )
        
        return ModelResponse(
            content=response.content[0].text,
            model=response.model,
            usage={
                "prompt_tokens": response.usage.input_tokens,
                "completion_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.input_tokens + response.usage.output_tokens
            },
            finish_reason=response.stop_reason
        )
    
    def chat_stream(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Iterator[str]:
        with self.client.messages.stream(
            model=self.model,
            max_tokens=self.config.get("max_tokens", 4000),
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}]
        ) as stream:
            for text in stream.text_stream:
                yield text


class KimiClient(BaseModelClient):
    """Kimi API客户端 (Moonshot AI)"""
    
    def __init__(self, api_key: str, model: str = "kimi-k2.5", **kwargs):
        super().__init__(api_key, model, **kwargs)
        try:
            from openai import OpenAI
            # Kimi使用OpenAI兼容接口
            self.client = OpenAI(
                api_key=api_key,
                base_url="https://api.moonshot.cn/v1"
            )
        except ImportError:
            raise ImportError("请安装OpenAI客户端: pip install openai")
    
    def chat(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ModelResponse:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temperature,
            max_tokens=self.config.get("max_tokens", 4000)
        )
        
        return ModelResponse(
            content=response.choices[0].message.content,
            model=response.model,
            usage={
                "prompt_tokens": response.usage.prompt_tokens,
                "completion_tokens": response.usage.completion_tokens,
                "total_tokens": response.usage.total_tokens
            },
            finish_reason=response.choices[0].finish_reason
        )
    
    def chat_stream(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Iterator[str]:
        stream = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=temperature,
            max_tokens=self.config.get("max_tokens", 4000),
            stream=True
        )
        
        for chunk in stream:
            if chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class ModelClientFactory:
    """模型客户端工厂"""
    
    _clients = {
        "openai": OpenAIClient,
        "anthropic": AnthropicClient,
        "kimi": KimiClient,
    }
    
    @classmethod
    def create(cls, provider: str, api_key: str, model: str, **kwargs) -> BaseModelClient:
        """创建模型客户端"""
        provider = provider.lower()
        if provider not in cls._clients:
            raise ValueError(f"不支持的模型提供商: {provider}，支持: {list(cls._clients.keys())}")
        
        return cls._clients[provider](api_key, model, **kwargs)
    
    @classmethod
    def create_from_config(cls, config: Dict[str, Any]) -> BaseModelClient:
        """从配置创建客户端"""
        return cls.create(
            provider=config["provider"],
            api_key=config["api_key"],
            model=config.get("model", "gpt-4"),
            max_tokens=config.get("max_tokens", 4000)
        )


# ============ 使用示例 ============

if __name__ == "__main__":
    # 测试各模型客户端
    
    # 1. OpenAI
    # client = ModelClientFactory.create("openai", "sk-...", "gpt-4")
    
    # 2. Claude
    # client = ModelClientFactory.create("anthropic", "sk-ant-...", "claude-3-opus-20240229")
    
    # 3. Kimi
    # client = ModelClientFactory.create("kimi", "sk-...", "kimi-k2.5")
    
    print("模型客户端工厂已就绪")
    print(f"支持的提供商: {list(ModelClientFactory._clients.keys())}")
