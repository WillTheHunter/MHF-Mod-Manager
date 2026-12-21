"""Game data files (mhfpac.bin, mhfdat.bin ...): ECD (encrypted) around JKR (compressed).  Decode, change bytes, encode again.
The JKR encoder writes plain literals (no LZ) with a flat Huffman table - the same type-4 stream the game's own decoder reads, just not small."""
import struct, zlib

# ---------------------------------------------------------------- ECD (key 4 = LCG 0x19660D+3; the other keys are handled too)
_KEYS = [(0x4A4B522E, 1), (0x00010DCD, 1), (0x00010DCD, 1), (0x00010DCD, 1), (0x0019660D, 3), (0x7D2B89DD, 1)]

def _round(r11, xp):
    r12 = (r11 >> 4) & 0xFF
    for _ in range(8):
        r10 = xp ^ r11; r11 = r12; r12 = (r12 ^ r10) & 0xFF; xp >>= 4
    return ((r11 & 0xF) << 4) | (r12 & 0xF)

def ecd_decode(data):
    assert data[:4] == b"ecd\x1a", "not an ECD file"
    key = struct.unpack_from("<H", data, 4)[0]; n = struct.unpack_from("<I", data, 8)[0]; crc = struct.unpack_from("<I", data, 12)[0]; m, c = _KEYS[key]
    rnd = (((crc << 16) | (crc >> 16)) & 0xFFFFFFFF) | 1; rnd = (rnd * m + c) & 0xFFFFFFFF; r8 = rnd & 0xFF; out = bytearray(n)
    for i in range(n):
        rnd = (rnd * m + c) & 0xFFFFFFFF; r8 = _round(data[16 + i] ^ r8, rnd); out[i] = r8
    return bytes(out)

def _tables():
    """the 8 rounds are XOR/shift only: out = A(r11) ^ B(xp), A an invertible 8x8 bit matrix, B linear in xp -> table lookups"""
    inv = [0] * 256
    for r in range(256): inv[_round(r, 0)] = r
    bt = [[_round(0, v << (8 * k)) for v in range(256)] for k in range(4)]
    return inv, bt

def ecd_encode(plain, like):
    """encrypt `plain` with the same key/header as the original file `like` (bytes 4..7 kept); crc is recomputed"""
    key = struct.unpack_from("<H", like, 4)[0]; m, c = _KEYS[key]; crc = zlib.crc32(plain) & 0xFFFFFFFF; inv, bt = _tables(); b0, b1, b2, b3 = bt
    rnd = (((crc << 16) | (crc >> 16)) & 0xFFFFFFFF) | 1; rnd = (rnd * m + c) & 0xFFFFFFFF; prev = rnd & 0xFF; out = bytearray(16 + len(plain)); out[:8] = like[:8]
    struct.pack_into("<II", out, 8, len(plain), crc); p = 16
    for v in plain:
        rnd = (rnd * m + c) & 0xFFFFFFFF
        r11 = inv[v ^ b0[rnd & 255] ^ b1[(rnd >> 8) & 255] ^ b2[(rnd >> 16) & 255] ^ b3[rnd >> 24]]
        out[p] = r11 ^ prev; p += 1; prev = v
    return bytes(out)

# ---------------------------------------------------------------- JKR
def jkr_decode(data):
    magic, ver, typ, start, outsz = struct.unpack_from("<4sHHIi", data, 0)
    assert magic == b"JKR\x1a", "not a JKR stream"
    if typ == 0: return bytes(data[start:start + outsz])
    assert typ == 4, "JKR type %d is not supported" % typ
    out = bytearray(outsz); pos = start; tl = struct.unpack_from("<h", data, pos)[0]; toff = pos + 2; hd = toff + tl * 4 - 0x3FC
    tab = struct.unpack_from("<%dh" % (tl * 2 + 0x200), data, toff) if toff + (tl * 2 + 0x200) * 2 <= len(data) else struct.unpack_from("<%dh" % ((len(data) - toff) // 2), data, toff)
    hs = 0; hf = 0; s = 0; f = 0; oi = 0
    def hfb():
        nonlocal hs, hf, hd
        node = tl
        while node >= 0x100:
            hs -= 1
            if hs < 0: hs = 7; hf = data[hd]; hd += 1
            node = tab[node * 2 - 0x200 + ((hf >> hs) & 1)]
        return node
    def bit():
        nonlocal s, f
        s -= 1
        if s < 0: s = 7; f = hfb()
        return (f >> s) & 1
    def cp(off, ln):
        nonlocal oi
        if off + 1 >= ln:
            a = oi - off - 1; out[oi:oi + ln] = out[a:a + ln]; oi += ln
        else:
            for _ in range(ln): out[oi] = out[oi - off - 1]; oi += 1
    while oi < outsz:
        if bit() == 0: out[oi] = hfb(); oi += 1; continue
        if bit() == 0:
            ln = (bit() << 1) | bit(); off = hfb(); cp(off, ln + 3); continue
        hi = hfb(); lo = hfb(); ln = (hi & 0xE0) >> 5; off = ((hi & 0x1F) << 8) | lo
        if ln: cp(off, ln + 2); continue
        if bit() == 0:
            ln = 0
            for i in range(3, -1, -1): ln |= bit() << i
            cp(off, ln + 2 + 8); continue
        t = hfb()
        if t == 0xFF:
            i = 0
            while i < off + 0x1B and oi < outsz: out[oi] = hfb(); oi += 1; i += 1
            continue
        cp(off, t + 0x1A)
    return bytes(out)

def jkr_encode(plain):
    """JKR type 4, every byte a literal; the Huffman tree is a flat 8-bit one (code = the byte's own bits)"""
    tl = 0x1FE; ids = list(range(256)); nxt = 0x100; table = []
    while len(ids) > 1:
        new = []
        for k in range(0, len(ids), 2): table += [ids[k], ids[k + 1]]; new.append(nxt); nxt += 1
        ids = new
    assert nxt - 1 == tl and len(table) == 510
    head = struct.pack("<4sHHIi", b"JKR\x1a", 0x108, 4, 16, len(plain)) + struct.pack("<h", tl) + struct.pack("<510h", *table)
    # bits: before every 8 literals a flag byte 0x00 (all 8 "literal" flags), then the literal bytes - all through the same 8-bit code
    n = len(plain); body = bytearray(); full = n // 8
    for g in range(full): body.append(0); body += plain[g * 8:g * 8 + 8]
    if n % 8: body.append(0); body += plain[full * 8:]
    return head + bytes(body)


def jkr_patch(data, target):
    """Re-encode `target` (same length as the game's own decoded data, only a few bytes changed) keeping the ORIGINAL token stream of the file `data`:
    unchanged literals / matches are re-emitted as they were, a match that would now copy wrong bytes is cut into shorter matches + literals.
    Only the Huffman tree is rebuilt (it may need a symbol it did not have).  The result is about as big as the original file."""
    import heapq
    from array import array
    from collections import Counter
    magic, ver, typ, start, outsz = struct.unpack_from("<4sHHIi", data, 0)
    assert magic == b"JKR\x1a" and typ == 4, "only JKR type 4 can be patched"
    assert len(target) == outsz, "patched data must keep its length"
    T = memoryview(bytes(target)); ev = array("H"); E = ev.append
    pos = start; tl = struct.unpack_from("<h", data, pos)[0]; toff = pos + 2; hd = toff + tl * 4 - 0x3FC
    tab = struct.unpack_from("<%dh" % ((tl - 0xFF) * 2 + 0x200), data, toff) if toff + ((tl - 0xFF) * 2 + 0x200) * 2 <= len(data) else struct.unpack_from("<%dh" % ((len(data) - toff) // 2), data, toff)
    hs = 0; hf = 0; s = 0; f = 0; oi = 0
    def hfb():
        nonlocal hs, hf, hd
        node = tl
        while node >= 0x100:
            hs -= 1
            if hs < 0: hs = 7; hf = data[hd]; hd += 1
            node = tab[node * 2 - 0x200 + ((hf >> hs) & 1)]
        return node
    def bit():
        nonlocal s, f
        s -= 1
        if s < 0: s = 7; f = hfb()
        return (f >> s) & 1
    def put_match(kind, off, ln):
        if kind == "S": E(257); E(256); E(257 if (ln - 3) >> 1 else 256); E(257 if (ln - 3) & 1 else 256); E(off)
        elif kind == "M": E(257); E(257); E(((ln - 2) << 5) | (off >> 8)); E(off & 255)
        elif kind == "X":
            E(257); E(257); E(off >> 8); E(off & 255); E(256)
            for i in range(3, -1, -1): E(257 if ((ln - 10) >> i) & 1 else 256)
        else: E(257); E(257); E(off >> 8); E(off & 255); E(257); E(ln - 0x1A)
    def kind_for(ln, off, pref=None):
        if pref in ("S", "M", "X", "T"):
            if pref == "S" and 3 <= ln <= 6 and off <= 255: return "S"
            if pref == "M" and 3 <= ln <= 9: return "M"
            if pref == "X" and 10 <= ln <= 25: return "X"
            if pref == "T" and 26 <= ln <= 280: return "T"
        if 3 <= ln <= 6 and off <= 255: return "S"
        if ln <= 9: return "M"
        return "X" if ln <= 25 else "T"
    def put_lit(p): E(256); E(T[p])
    def put_run(p, off, ln, pref=None):
        """T[p:p+ln] equals the copy at distance off+1: emit as one or more matches (pieces < 3 bytes become literals)"""
        while ln > 0:
            if ln < 3:
                for i in range(ln): put_lit(p + i)
                return
            n = min(ln, 280)
            if ln - n in (1, 2): n -= 3
            put_match(kind_for(n, off, pref if n == ln else None), off, n); p += n; ln -= n
    def do_match(kind, off, ln):
        nonlocal oi
        a = oi - off - 1
        if a >= 0 and T[a:a + ln] == T[oi:oi + ln]: put_match(kind, off, ln)          # nothing changed here: keep the token as it was
        else:
            j = 0
            while j < ln:
                if a + j >= 0 and T[a + j] == T[oi + j]:
                    k = j
                    while k < ln and a + k >= 0 and T[a + k] == T[oi + k]: k += 1
                    put_run(oi + j, off, k - j); j = k
                else: put_lit(oi + j); j += 1
        oi += ln
    while oi < outsz:
        if bit() == 0: hfb(); put_lit(oi); oi += 1; continue
        if bit() == 0:
            ln = (bit() << 1) | bit(); off = hfb(); do_match("S", off, ln + 3); continue
        hi = hfb(); lo = hfb(); ln = (hi & 0xE0) >> 5; off = ((hi & 0x1F) << 8) | lo
        if ln: do_match("M", off, ln + 2); continue
        if bit() == 0:
            ln = 0
            for i in range(3, -1, -1): ln |= bit() << i
            do_match("X", off, ln + 10); continue
        t = hfb()
        if t == 0xFF:
            n = off + 0x1B; E(257); E(257); E(hi); E(lo); E(257); E(255)
            for i in range(n):
                if oi >= outsz: break
                hfb(); E(T[oi]); oi += 1
            continue
        do_match("T", off, t + 0x1A)
    # flag bytes: every 8 bit events one byte, emitted when its first bit is needed
    bits = bytearray(1 if e == 257 else 0 for e in ev if e >= 256); nb = len(bits)
    flags = bytearray(); 
    for g in range(0, nb, 8):
        v = 0; chunk = bits[g:g + 8]
        for b in chunk: v = (v << 1) | b
        flags.append(v << (8 - len(chunk)))
    syms = bytearray(); bi = 0
    for e in ev:
        if e >= 256:
            if bi % 8 == 0: syms.append(flags[bi >> 3])
            bi += 1
        else: syms.append(e)
    # Huffman tree over the symbols that occur
    freq = Counter(syms); heap = [(c, i, sym) for i, (sym, c) in enumerate(sorted(freq.items()))]
    if len(heap) < 2: heap.append((0, 1000, 0 if heap[0][2] else 1))
    heapq.heapify(heap); nxt = 0x100; uid = 2000; table = []
    while len(heap) > 1:
        c1, _, n1 = heapq.heappop(heap); c2, _, n2 = heapq.heappop(heap)
        table += [n1, n2]; heapq.heappush(heap, (c1 + c2, uid, nxt)); uid += 1; nxt += 1
    tl2 = nxt - 1; root = heap[0][2]; codes = {}
    stack = [(root, "")]
    while stack:
        n, c = stack.pop()
        if n < 0x100: codes[n] = c; continue
        a, b = table[(n - 0x100) * 2], table[(n - 0x100) * 2 + 1]; stack.append((a, c + "0")); stack.append((b, c + "1"))
    bitstr = "".join([codes[x] for x in syms]); pad = (-len(bitstr)) % 8; bitstr += "0" * pad
    body = int(bitstr, 2).to_bytes(len(bitstr) // 8, "big") if bitstr else b""
    return data[:start] + struct.pack("<h", tl2) + struct.pack("<%dh" % len(table), *table) + body
