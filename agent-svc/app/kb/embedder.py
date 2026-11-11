"""文本向量。ONNX bge-small-zh-v1.5 为主，环境不可用时降级。

FakeEmbedder 用确定性哈希向量：同文本同向量、近文本不保证相似，
仅支撑测试与检索链路的连通性验证，不用于语义质量评估。
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

EMBED_DIM = 512


class Embedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """查询侧向量。默认与文档侧一致，语义模型可覆写加指令前缀。"""
        return self.embed(texts)


class FakeEmbedder(Embedder):
    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vec = [digest[i % len(digest)] / 255.0 for i in range(EMBED_DIM)]
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class BgeOnnxEmbedder(Embedder):
    """ONNX Runtime 推理。模型目录需含 model.onnx 与 tokenizer.json。"""

    def __init__(self, model_dir: str, max_length: int = 256) -> None:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._np = np
        path = Path(model_dir)
        self._session = ort.InferenceSession(
            str(path / "model.onnx"), providers=["CPUExecutionProvider"])
        self._tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self._max_length = max_length
        # bge 系列需要 CLS 池化 + 归一化；查询侧加指令前缀提升检索质量
        self._query_prefix = "为这个句子生成表示以用于检索相关条款："

    def _mean_pool(self, last_hidden, attention_mask):
        mask = self._np.expand_dims(attention_mask, -1)
        summed = (last_hidden * mask).sum(axis=1)
        counts = self._np.clip(mask.sum(axis=1), a_min=1e-9, a_max=None)
        return summed / counts

    def _to_vectors(self, texts: list[str]) -> list[list[float]]:
        encoded = self._tokenizer.encode_batch(
            texts, add_special_tokens=True)
        input_ids = self._np.array([
            e.ids[:self._max_length] for e in encoded], dtype=self._np.int64)
        attention = self._np.array([
            e.attention_mask[:self._max_length] for e in encoded], dtype=self._np.int64)
        outputs = self._session.run(None, {
            "input_ids": input_ids,
            "attention_mask": attention,
        })
        hidden = outputs[0]
        pooled = self._mean_pool(hidden, attention)
        norms = self._np.linalg.norm(pooled, axis=1, keepdims=True)
        pooled = pooled / self._np.clip(norms, a_min=1e-12, a_max=None)
        return pooled.tolist()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._to_vectors(texts)

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return self._to_vectors([f"{self._query_prefix}{t}" for t in texts])


def build_embedder(model_dir: str) -> Embedder:
    if model_dir:
        try:
            return BgeOnnxEmbedder(model_dir)
        except Exception:
            pass
    return FakeEmbedder()
