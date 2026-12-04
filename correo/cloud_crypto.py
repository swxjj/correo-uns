"""Authenticated application encryption. No plaintext fallback or key logging."""
import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CloudCipher:
    VERSION = b'CU1'

    def __init__(self, key):
        try:
            raw = base64.b64decode(key.encode('ascii') if isinstance(key,str) else key,
                                   altchars=b'-_',validate=True)
        except (ValueError,UnicodeError,binascii.Error):
            raise ValueError('CORREO_ENCRYPTION_KEY debe ser una clave base64 de 32 bytes.') from None
        if len(raw)!=32:
            raise ValueError('CORREO_ENCRYPTION_KEY debe ser una clave base64 de 32 bytes.')
        self._cipher=AESGCM(raw)

    def encrypt(self,data,context):
        nonce=os.urandom(12)
        return self.VERSION+nonce+self._cipher.encrypt(nonce,bytes(data),self.VERSION+context.encode('utf-8'))

    def decrypt(self,data,context):
        value=bytes(data)
        if len(value)<31 or not value.startswith(self.VERSION):
            raise ValueError('El contenido cifrado no tiene un formato válido.')
        try:
            return self._cipher.decrypt(value[3:15],value[15:],self.VERSION+context.encode('utf-8'))
        except Exception:
            raise ValueError('No se pudo verificar el contenido cifrado.') from None

    seal=encrypt
    open=decrypt
