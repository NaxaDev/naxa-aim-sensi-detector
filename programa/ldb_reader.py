"""Lector minimo de LevelDB (localStorage de Chromium/Electron). Solo lectura."""
import os
import struct

try:
    import cramjam

    def _snappy(b):
        return bytes(cramjam.snappy.decompress_raw(b))
except ImportError:  # pragma: no cover
    _snappy = None


def _varint(b, p):
    r = s = 0
    while True:
        c = b[p]
        p += 1
        r |= (c & 0x7F) << s
        if c < 0x80:
            return r, p
        s += 7


def _batch(rec, out):
    if len(rec) < 12:
        return
    seq = struct.unpack_from("<Q", rec, 0)[0]
    cnt = struct.unpack_from("<I", rec, 8)[0]
    p = 12
    for i in range(cnt):
        tag = rec[p]
        p += 1
        kl, p = _varint(rec, p)
        k = rec[p:p + kl]
        p += kl
        if tag == 1:
            vl, p = _varint(rec, p)
            v = rec[p:p + vl]
            p += vl
        else:
            v = None
        out.append((seq + i, k, v))


def _safe_batch(rec, out):
    tmp = []
    try:
        _batch(rec, tmp)
    except Exception:
        return  # registro a medio escribir: se ignora
    out.extend(tmp)


def read_log(path, out):
    b = open(path, "rb").read()
    buf = b""
    for bs in range(0, len(b), 32768):
        blk = b[bs:bs + 32768]
        p = 0
        while p + 7 <= len(blk):
            ln = struct.unpack_from("<H", blk, p + 4)[0]
            typ = blk[p + 6]
            if typ == 0 and ln == 0:
                break
            data = blk[p + 7:p + 7 + ln]
            p += 7 + ln
            if typ == 1:
                _safe_batch(data, out)
            elif typ == 2:
                buf = data
            elif typ == 3:
                buf += data
            elif typ == 4:
                buf += data
                _safe_batch(buf, out)
                buf = b""


def _block(b, off, size):
    raw = b[off:off + size]
    if b[off + size] == 1:
        raw = _snappy(raw)
    return raw


def _entries(blk):
    nr = struct.unpack_from("<I", blk, len(blk) - 4)[0]
    end = len(blk) - 4 - 4 * nr
    p = 0
    key = b""
    while p < end:
        sh, p = _varint(blk, p)
        ns, p = _varint(blk, p)
        vl, p = _varint(blk, p)
        key = key[:sh] + blk[p:p + ns]
        p += ns
        v = blk[p:p + vl]
        p += vl
        yield key, v


def read_table(path, out):
    b = open(path, "rb").read()
    foot = b[-48:]
    p = 0
    _, p = _varint(foot, p)
    _, p = _varint(foot, p)
    io, p = _varint(foot, p)
    isz, p = _varint(foot, p)
    for _, h in _entries(_block(b, io, isz)):
        q = 0
        off, q = _varint(h, q)
        sz, q = _varint(h, q)
        for ik, v in _entries(_block(b, off, sz)):
            tail = struct.unpack("<Q", ik[-8:])[0]
            seq, typ = tail >> 8, tail & 0xFF
            out.append((seq, ik[:-8], v if typ == 1 else None))


def _decode(x):
    if not x:
        return ""
    if x[0] == 0:
        return x[1:].decode("utf-16-le", "replace")
    return x[1:].decode("latin-1")


def read_local_storage(folder, with_seq=False):
    """Devuelve {(origen, clave): valor} con el valor mas reciente.
    Con with_seq=True el valor es (secuencia, valor)."""
    recs = []
    for f in sorted(os.listdir(folder)):
        fp = os.path.join(folder, f)
        try:
            if f.endswith(".log"):
                read_log(fp, recs)
            elif f.endswith(".ldb") or f.endswith(".sst"):
                read_table(fp, recs)
        except Exception:
            continue
    latest = {}
    for seq, k, v in recs:
        if k in latest and latest[k][0] >= seq:
            continue
        latest[k] = (seq, v)
    res = {}
    for k, (seq, v) in latest.items():
        if v is None or not k.startswith(b"_"):
            continue
        i = k.find(b"\x00")
        if i < 0:
            continue
        origin = k[1:i].decode("latin-1")
        val = _decode(v)
        res[(origin, _decode(k[i + 1:]))] = (seq, val) if with_seq else val
    return res
