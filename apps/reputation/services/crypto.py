import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _fernet():
    digest = hashlib.sha256(settings.SECRET_KEY.encode('utf-8')).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_token(raw_token: str) -> str:
    if not raw_token:
        return ''
    return _fernet().encrypt(raw_token.encode('utf-8')).decode('ascii')


def decrypt_token(encrypted_token: str) -> str:
    if not encrypted_token:
        return ''
    try:
        return _fernet().decrypt(encrypted_token.encode('ascii')).decode('utf-8')
    except InvalidToken:
        return ''
