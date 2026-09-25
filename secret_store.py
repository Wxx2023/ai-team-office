"""Current-Windows-user credential storage for the single-company local pilot.

Only ciphertext is written under DATA/protected. Exclude that directory from
ordinary exports: a restored installation must configure its own credentials.
Call migrate() before starting any worker. A SecretStoreError is a startup
failure, not permission to fall back to a plaintext database key.

The optional protector argument exists for isolated tests. Production callers
must omit it; there is deliberately no plaintext or non-Windows fallback.
"""
import base64
import ctypes
from ctypes import wintypes
import hmac
import json
import os
from pathlib import Path
import tempfile
import threading

SECRET_KEYS = ('deepseek_api_key','connector_imap_password','typesafe_api_key','wechat_app_secret')
_LOCK = threading.RLock()
_ENTROPY = b'AI-Office/current-user-model-credentials/v1'
_FORMAT = 'ai-office-windows-dpapi-v1'
_MAX_FILE = 128 * 1024


class SecretStoreError(RuntimeError):
    """Safe, non-secret-bearing message suitable for local diagnostics."""


class _Blob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD),
                ('pbData', ctypes.POINTER(ctypes.c_ubyte))]


class WindowsDPAPI:
    """DPAPI with UI forbidden and without CRYPTPROTECT_LOCAL_MACHINE."""
    def __init__(self):
        if os.name != 'nt':
            raise SecretStoreError('此版本的密钥存储仅支持 Windows 当前用户 DPAPI。')
        self._crypt = ctypes.WinDLL('crypt32', use_last_error=True)
        self._kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self._crypt.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR,
            ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(_Blob)]
        self._crypt.CryptProtectData.restype = wintypes.BOOL
        self._crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p,
            ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(_Blob)]
        self._crypt.CryptUnprotectData.restype = wintypes.BOOL
        self._kernel.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel.LocalFree.restype = ctypes.c_void_p

    @staticmethod
    def _blob(raw):
        buf = ctypes.create_string_buffer(raw)
        return _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))), buf

    def _transform(self, raw, encrypt):
        inp, in_buffer = self._blob(raw)
        entropy, entropy_buffer = self._blob(_ENTROPY)
        out = _Blob()
        try:
            if encrypt:
                ok = self._crypt.CryptProtectData(ctypes.byref(inp),
                    'AI Office model credential v1', ctypes.byref(entropy),
                    None, None, 1, ctypes.byref(out))
            else:
                ok = self._crypt.CryptUnprotectData(ctypes.byref(inp), None,
                    ctypes.byref(entropy), None, None, 1, ctypes.byref(out))
            if not ok:
                raise SecretStoreError('Windows 密钥保护失败；请使用原 Windows 账号或重新配置密钥。')
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            if out.pbData:
                self._kernel.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
            # Retain the input buffers until the native call has completed.
            del in_buffer, entropy_buffer

    def protect(self, raw):
        return self._transform(raw, True)

    def unprotect(self, raw):
        return self._transform(raw, False)


def path(data):
    return Path(data) / 'protected' / 'credentials.dpapi.json'


def _key(key):
    if key not in SECRET_KEYS:
        raise SecretStoreError('不支持的密钥名称。')


def _read(data):
    p = path(data)
    if not p.exists():
        return {'format': _FORMAT, 'keys': {}}
    try:
        if p.stat().st_size > _MAX_FILE:
            raise ValueError()
        doc = json.loads(p.read_text('utf-8'))
        if not isinstance(doc, dict) or doc.get('format') != _FORMAT:
            raise ValueError()
        keys = doc.get('keys')
        if not isinstance(keys, dict) or set(keys) - set(SECRET_KEYS):
            raise ValueError()
        for value in keys.values():
            if not isinstance(value, str) or not value:
                raise ValueError()
            base64.b64decode(value, validate=True)
        return doc
    except Exception:
        raise SecretStoreError('受保护的密钥文件无法读取；自动任务必须暂停，请修复或重新配置密钥。') from None


def _decode(value, protector):
    try:
        plain = protector.unprotect(base64.b64decode(value, validate=True))
        text = plain.decode('utf-8')
        if not text or len(text) > 16384:
            raise ValueError()
        return text
    except Exception:
        raise SecretStoreError('密钥无法解密；请使用原 Windows 账号或重新配置密钥。') from None


def _atomic_write(p, raw):
    p.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=p.parent, prefix='.credentials-',
                                         suffix='.tmp', delete=False) as f:
            name = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, p)
    finally:
        if name is not None and name.exists():
            name.unlink()


def load(data, key, *, protector=None):
    """Return a secret in memory; absent keys return an empty string.

    A nonempty/corrupt store never falls back to settings or plaintext.
    """
    _key(key)
    with _LOCK:
        doc = _read(data)
        encrypted = doc['keys'].get(key)
        if not encrypted:
            return ''
        return _decode(encrypted, protector if protector is not None else WindowsDPAPI())


def save(data, key, value, *, protector=None):
    """Encrypt, verify and atomically save; an empty string deletes the key.

    The previous ciphertext is retained if preparation or readback fails.
    No value is ever written in plaintext, including temporary files.
    """
    _key(key)
    if not isinstance(value, str) or len(value) > 16384:
        raise SecretStoreError('密钥必须为不超过 16384 个字符的字符串。')
    with _LOCK:
        crypt = protector if protector is not None else WindowsDPAPI()
        p = path(data)
        previous = None
        changed = False
        try:
            doc = _read(data)
            previous = p.read_bytes() if p.exists() else None
            # An explicit save can replace this one credential after a user or
            # machine change. Migration separately verifies the original store
            # before calling save(), so it cannot silently bypass a failure.
            for stored_key, encrypted in doc['keys'].items():
                if stored_key != key:
                    _decode(encrypted, crypt)
            if value:
                cipher = crypt.protect(value.encode('utf-8'))
                encoded = base64.b64encode(cipher).decode('ascii')
                if not hmac.compare_digest(_decode(encoded, crypt).encode('utf-8'), value.encode('utf-8')):
                    raise ValueError()
                doc['keys'][key] = encoded
            else:
                doc['keys'].pop(key, None)
            raw = json.dumps(doc, ensure_ascii=True, sort_keys=True).encode('utf-8')
            _atomic_write(p, raw)
            changed = True
            if not hmac.compare_digest(load(data, key, protector=crypt).encode('utf-8'), value.encode('utf-8')):
                raise ValueError()
        except Exception:
            if changed:
                try:
                    if previous is None:
                        p.unlink(missing_ok=True)
                    else:
                        _atomic_write(p, previous)
                except OSError:
                    pass
            raise SecretStoreError('密钥保存或验证失败；任务不得继续使用数据库明文密钥。') from None


def migrate(c, data, *, protector=None):
    """Migrate known settings credentials before workers start.

    Leaves transaction commit to the caller. Ciphertext is verified before the
    database value is cleared. secure_delete reduces remaining SQLite pages, but
    old WAL files, previous backups and filesystem snapshots may retain history.
    A raised error leaves the database key unchanged; the caller must not start.
    """
    migrated = []
    with _LOCK:
        for key in SECRET_KEYS:
            # Validate an existing protected entry even if the database is empty.
            load(data, key, protector=protector)
            row = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
            if row is None:
                continue
            try:
                value = json.loads(row[0])
                if not isinstance(value, str):
                    raise ValueError()
            except Exception:
                raise SecretStoreError('旧密钥设置格式无效；自动任务必须暂停后修复配置。') from None
            if value:
                save(data, key, value, protector=protector)
                if not hmac.compare_digest(load(data, key, protector=protector).encode('utf-8'), value.encode('utf-8')):
                    raise SecretStoreError('迁移后密钥验证失败；自动任务必须暂停。')
                c.execute('PRAGMA secure_delete=ON')
                c.execute('UPDATE settings SET value=? WHERE key=?', (json.dumps(''), key))
                migrated.append(key)
    return {'migrated': migrated, 'storage': 'windows-dpapi-current-user',
            'history_cleanup_guaranteed': False}


def status(data, *, protector=None):
    """Non-secret health summary for local administrator/UI diagnostics."""
    result = {'storage': 'windows-dpapi-current-user', 'scope': 'current_windows_user',
              'supported': os.name == 'nt' or protector is not None,
              'backup_included': False, 'configured': {}, 'readable': True,
              'history_cleanup_guaranteed': False}
    try:
        for key in SECRET_KEYS:
            result['configured'][key] = bool(load(data, key, protector=protector))
    except SecretStoreError:
        result['readable'] = False
        result['error'] = '密钥存储无法读取；请在本机管理员设置中处理，自动任务应暂停。'
    if not result['supported']:
        result['error'] = '此版本仅支持 Windows DPAPI；没有明文备用存储。'
    return result


def sanitize_backup(c):
    """Remove credential settings from a disposable SQLite BACKUP COPY only.

    This commits and vacuums the supplied connection; never pass the live DB.
    The export assembler must also exclude the protected/ directory. This only
    removes registered credential settings, not secrets a user put in documents.
    """
    try:
        c.execute('PRAGMA secure_delete=ON')
        for key in SECRET_KEYS:
            c.execute('DELETE FROM settings WHERE key=?', (key,))
        c.commit()
        c.execute('VACUUM')
        c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    except Exception:
        raise SecretStoreError('备份密钥清理失败；此备份不得下载或交付。') from None
