# SPDX-License-Identifier: GPL-3.0-or-later
"""A small, read-only SquashFS 4.0 reader.

AppImages are an ELF program with a SquashFS image appended. Porch reads the
name, icon and metadata straight out of that image. It **never runs** the
AppImage just to look at it, and needs no extra tools.

Supports gzip, xz/lzma and zstd compression, directories, regular files
(blocks + fragments) and symlinks. That covers what AppImages use.
"""

from __future__ import annotations

import lzma
import posixpath
import struct
import zlib
from dataclasses import dataclass

from porch.core.errors import BadFileError

MAGIC = 0x73717368  # "hsqs"
SUPERBLOCK = struct.Struct("<IIIIIHHHHHHQQQQQQQQ")
NO_FRAGMENT = 0xFFFFFFFF
UNCOMPRESSED_BLOCK = 1 << 24
DIR, FILE, SYMLINK = 1, 2, 3
EXT_DIR, EXT_FILE, EXT_SYMLINK = 8, 9, 10
MAX_FILE = 16 * 1024 * 1024  # Porch only ever reads small files (icons, .desktop)


MAX_BLOCK_SIZE = 1 << 20  # the format's limit for data blocks (1 MiB)
METADATA_BLOCK_SIZE = 8192  # metadata blocks hold at most 8 KiB


# Every decompressor takes ``(data, limit)`` and never produces more than ``limit``
# bytes: a few kilobytes of crafted input must not be able to unpack into gigabytes.
# A block that would be bigger than the format allows is damaged (ValueError).


def _gzip_decompress(data: bytes, limit: int) -> bytes:
    stream = zlib.decompressobj()
    out = stream.decompress(data, limit)
    if not stream.eof:
        raise ValueError("compressed block is cut short or larger than the format allows")
    return out


def _xz_decompress(data: bytes, limit: int) -> bytes:
    stream = lzma.LZMADecompressor()
    out = stream.decompress(data, limit)
    if not stream.eof:
        raise ValueError("compressed block is cut short or larger than the format allows")
    return out


def _zstd_decompress(data: bytes, limit: int) -> bytes:
    try:
        from compression import zstd  # Python 3.14+
    except ImportError:
        zstd = None
    if zstd is not None:
        stream = zstd.ZstdDecompressor()
        out = stream.decompress(data, limit)
        if not stream.eof:
            raise ValueError("compressed block is cut short or larger than the format allows")
        return out
    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise BadFileError(
            "Porch can't read this AppImage (it uses zstd compression).",
            "Needs Python 3.14+ or the 'zstandard' module.",
        ) from exc
    import io

    out = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)).read(limit + 1)
    if len(out) > limit:
        raise ValueError("compressed block is larger than the format allows")
    return out


DECOMPRESSORS = {
    1: _gzip_decompress,
    2: _xz_decompress,
    4: _xz_decompress,
    6: _zstd_decompress,
}
COMPRESSION_NAMES = {1: "gzip", 2: "lzma", 3: "lzo", 4: "xz", 5: "lz4", 6: "zstd"}


@dataclass(frozen=True)
class Inode:
    kind: int  # DIR, FILE or SYMLINK
    size: int = 0
    dir_block: int = 0
    dir_offset: int = 0
    blocks_start: int = 0
    block_sizes: tuple[int, ...] = ()
    frag_index: int = NO_FRAGMENT
    frag_offset: int = 0
    target: str = ""


def _guarded(method):
    """Malformed images must surface as BadFileError, never as a crash."""
    import functools

    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except (
            struct.error,
            IndexError,
            ValueError,
            OverflowError,
            RecursionError,
            MemoryError,
        ) as exc:
            raise BadFileError("This file is damaged.", f"{type(exc).__name__}: {exc}") from exc

    return wrapper


class SquashFS:
    def __init__(self, data, offset: int = 0):
        """``data`` is the whole file: ``bytes`` or a read-only ``mmap``."""
        self.data = data
        self.base = offset
        if len(data) < offset + SUPERBLOCK.size:
            raise BadFileError("This file is cut short.", "no room for a SquashFS superblock")
        fields = SUPERBLOCK.unpack_from(data, offset)
        (
            magic,
            _inodes,
            _mtime,
            self.block_size,
            self.frag_count,
            self.compression,
            _block_log,
            _flags,
            _ids,
            major,
            _minor,
            self.root_ref,
            _bytes_used,
            _id_table,
            _xattr,
            self.inode_table,
            self.dir_table,
            self.frag_table,
            _export,
        ) = fields
        if magic != MAGIC:
            raise BadFileError(
                "This file is damaged (no SquashFS image found).", f"bad magic at {offset}"
            )
        if major != 4:
            raise BadFileError(
                "This file uses an old format Porch can't read.", f"SquashFS {major}.x"
            )
        if self.compression not in DECOMPRESSORS:
            name = COMPRESSION_NAMES.get(self.compression, str(self.compression))
            raise BadFileError(f"Porch can't read this file's {name} compression.", name)
        if not 0 < self.block_size <= MAX_BLOCK_SIZE:
            raise BadFileError("This file is damaged.", f"bad block size {self.block_size}")
        self._decompress = DECOMPRESSORS[self.compression]
        self._meta_cache: dict[int, tuple[bytes, int]] = {}
        self._fragments: list[tuple[int, int]] | None = None

    # --- low level ---------------------------------------------------------

    def _abs(self, pos: int) -> int:
        return self.base + pos

    def _metadata_block(self, pos: int) -> tuple[bytes, int]:
        """Decompressed metadata block at absolute ``pos``, and the next block's position."""
        if pos in self._meta_cache:
            return self._meta_cache[pos]
        if pos + 2 > len(self.data):
            raise BadFileError("This file is damaged.", f"metadata past end at {pos}")
        (header,) = struct.unpack_from("<H", self.data, pos)
        size = header & 0x7FFF
        raw = self.data[pos + 2 : pos + 2 + size]
        try:
            block = raw if header & 0x8000 else self._decompress(raw, METADATA_BLOCK_SIZE)
        except BadFileError:
            raise  # e.g. zstd support is missing: keep that explanation
        except Exception as exc:  # noqa: BLE001 - any codec error = damaged file
            raise BadFileError("This file is damaged.", f"metadata block at {pos}: {exc}") from exc
        result = (block, pos + 2 + size)
        self._meta_cache[pos] = result
        return result

    def _read_metadata(self, table: int, block: int, offset: int, length: int) -> bytes:
        pos = self._abs(table + block)
        out = bytearray()
        while len(out) < length:
            data, nxt = self._metadata_block(pos)
            chunk = data[offset:]
            if not chunk and offset >= len(data):
                raise BadFileError("This file is damaged.", "ran out of metadata")
            out += chunk
            offset = 0
            pos = nxt
        return bytes(out[:length])

    def _read_inode_raw(self, ref: int, length: int) -> bytes:
        return self._read_metadata(self.inode_table, ref >> 16, ref & 0xFFFF, length)

    @_guarded
    def inode(self, ref: int) -> Inode:
        head = self._read_inode_raw(ref, 16)
        kind = struct.unpack_from("<H", head)[0]
        if kind == DIR:
            raw = self._read_inode_raw(ref, 32)
            block, _links, size, offset, _parent = struct.unpack_from("<IIHHI", raw, 16)
            return Inode(DIR, size=size, dir_block=block, dir_offset=offset)
        if kind == EXT_DIR:
            raw = self._read_inode_raw(ref, 40)
            _links, size, block, _parent, _count, offset, _x = struct.unpack_from(
                "<IIIIHHI", raw, 16
            )
            return Inode(DIR, size=size, dir_block=block, dir_offset=offset)
        if kind in (FILE, EXT_FILE):
            if kind == FILE:
                raw = self._read_inode_raw(ref, 32)
                start, frag, frag_off, size = struct.unpack_from("<IIII", raw, 16)
                header = 32
            else:
                raw = self._read_inode_raw(ref, 56)
                start, size, _sparse, _links, frag, frag_off, _x = struct.unpack_from(
                    "<QQQIIII", raw, 16
                )
                header = 56
            if size > MAX_FILE:
                return Inode(FILE, size=size)
            count = size // self.block_size if frag != NO_FRAGMENT else -(-size // self.block_size)
            raw = self._read_inode_raw(ref, header + 4 * count)
            sizes = struct.unpack_from(f"<{count}I", raw, header) if count else ()
            return Inode(
                FILE,
                size=size,
                blocks_start=start,
                block_sizes=tuple(sizes),
                frag_index=frag,
                frag_offset=frag_off,
            )
        if kind in (SYMLINK, EXT_SYMLINK):
            raw = self._read_inode_raw(ref, 24)
            _links, target_size = struct.unpack_from("<II", raw, 16)
            raw = self._read_inode_raw(ref, 24 + target_size)
            return Inode(SYMLINK, target=raw[24:].decode("utf-8", "replace"))
        return Inode(kind)

    def _entries(self, inode: Inode) -> dict[str, int]:
        """Directory entries: name → inode reference."""
        if inode.size <= 3:
            return {}
        raw = self._read_metadata(self.dir_table, inode.dir_block, inode.dir_offset, inode.size - 3)
        entries: dict[str, int] = {}
        pos = 0
        while pos + 12 <= len(raw):
            count, start, _inode_number = struct.unpack_from("<IIi", raw, pos)
            pos += 12
            if count > 255:  # the format allows at most 256 entries per header
                raise BadFileError("This file is damaged.", "bad directory header")
            for _ in range(count + 1):
                offset, _delta, _type, name_size = struct.unpack_from("<HhHH", raw, pos)
                pos += 8
                name = raw[pos : pos + name_size + 1].decode("utf-8", "replace")
                pos += name_size + 1
                entries[name] = (start << 16) | offset
        return entries

    def _fragment(self, index: int) -> tuple[int, int]:
        if self._fragments is None:
            tables = -(-self.frag_count // 512)
            pointers = struct.unpack_from(f"<{tables}Q", self.data, self._abs(self.frag_table))
            frags: list[tuple[int, int]] = []
            for ptr in pointers:
                block, _ = self._metadata_block(self.base + ptr)
                for i in range(0, len(block) - 15, 16):
                    start, size, _unused = struct.unpack_from("<QII", block, i)
                    frags.append((start, size))
            self._fragments = frags
        return self._fragments[index]

    def _block(self, start: int, size_field: int) -> bytes:
        size = size_field & ~UNCOMPRESSED_BLOCK & 0xFFFFFFFF
        if size == 0:
            return b"\0" * self.block_size
        raw = self.data[self._abs(start) : self._abs(start) + size]
        if size_field & UNCOMPRESSED_BLOCK:
            return raw
        try:
            return self._decompress(raw, self.block_size)
        except BadFileError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise BadFileError("This file is damaged.", f"data block: {exc}") from exc

    # --- high level --------------------------------------------------------

    @_guarded
    def lookup(self, path: str, follow: bool = True) -> Inode:
        parts = [p for p in posixpath.normpath("/" + path).split("/") if p]
        walked: list[str] = []
        inode = self.inode(self.root_ref)
        hops = 0
        while parts:
            if inode.kind != DIR:
                raise FileNotFoundError(path)
            name = parts.pop(0)
            if name == "..":
                walked = walked[:-1]
                inode = self.lookup("/".join(walked)) if walked else self.inode(self.root_ref)
                continue
            ref = self._entries(inode).get(name)
            if ref is None:
                raise FileNotFoundError(path)
            inode = self.inode(ref)
            if inode.kind == SYMLINK and (follow or parts):
                hops += 1
                if hops > 8 or inode.target.startswith("/"):
                    raise FileNotFoundError(f"{path}: link leaves the image")
                # Restart from the root with the link's target spliced in.
                parts = walked + [p for p in inode.target.split("/") if p and p != "."] + parts
                walked = []
                inode = self.inode(self.root_ref)
                continue
            walked.append(name)
        return inode

    @_guarded
    def listdir(self, path: str = "/") -> list[str]:
        inode = self.lookup(path)
        if inode.kind != DIR:
            raise NotADirectoryError(path)
        return sorted(self._entries(inode))

    @_guarded
    def read_file(self, path: str, limit: int = MAX_FILE) -> bytes:
        inode = self.lookup(path)
        if inode.kind != FILE:
            raise FileNotFoundError(path)
        if inode.size > limit:
            raise BadFileError("A file inside this app is unexpectedly large.", path)
        out = bytearray()
        pos = inode.blocks_start
        for size_field in inode.block_sizes:
            out += self._block(pos, size_field)
            pos += size_field & ~UNCOMPRESSED_BLOCK & 0xFFFFFFFF
        if inode.frag_index != NO_FRAGMENT:
            start, size_field = self._fragment(inode.frag_index)
            frag = self._block(start, size_field)
            remaining = inode.size - len(out)
            out += frag[inode.frag_offset : inode.frag_offset + remaining]
        return bytes(out[: inode.size])
