# -*- coding: utf-8 -*-
"""教学级签名工具：规范 JSON + HMAC-SHA256。

议程台读案记录、确认回执、席位簿票券与选票哈希链都用同一套结构，
使“签出可核查”可以在不引入第三方依赖的前提下被独立复验。

注意：与 seal.py 一样仅为教学工程结构；生产环境应替换为平台密钥库
与成熟签名方案（Ed25519/ECDSA 等）。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any


def canonical_json(obj: Any) -> bytes:
    """稳定序列化：键排序、无多余空白、非 ASCII 原样保留。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class DeskSigner:
    """持有一把 HMAC 密钥的签名器（密钥格式与 seal.new_key 相同）。"""

    def __init__(self, key: str | bytes | None = None):
        if key is None:
            key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
        if isinstance(key, str):
            try:
                self.key_bytes = base64.urlsafe_b64decode(key.encode("ascii"))
            except Exception:
                # 允许直接传入任意口令式密钥（测试/排演用）
                self.key_bytes = key.encode("utf-8")
        else:
            self.key_bytes = key
        self.key = key if isinstance(key, str) else \
            base64.urlsafe_b64encode(self.key_bytes).decode("ascii")

    def sign(self, message: bytes | str) -> str:
        if isinstance(message, str):
            message = message.encode("utf-8")
        return hmac.new(self.key_bytes, message, hashlib.sha256).hexdigest()

    def sign_object(self, obj: Any) -> str:
        return self.sign(canonical_json(obj))

    def verify(self, message: bytes | str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(message), signature or "")

    def verify_object(self, obj: Any, signature: str) -> bool:
        return self.verify(canonical_json(obj), signature)


def new_opaque_id(prefix: str, nbytes: int = 6) -> str:
    """生成不透明编号，如 BN-7Q2K9X、READ-A1B2C3。"""
    return f"{prefix}-{secrets.token_hex(nbytes).upper()}"
