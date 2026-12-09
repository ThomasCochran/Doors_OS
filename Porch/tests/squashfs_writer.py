# SPDX-License-Identifier: GPL-3.0-or-later
"""A tiny SquashFS 4.0 *writer* for tests (uncompressed, no fragments).

Builds images from ``{"path": bytes | ("symlink", target)}`` so the reader
in ``porch.core.squashfs`` can be tested without external tools.
"""

import struct

BLOCK = 131072
UNCOMPRESSED = 1 << 24


def _meta(data: bytes) -> bytes:
    """Wrap ``data`` in uncompressed metadata blocks."""
    out = b""
    for i in range(0, len(data), 8192):
        chunk = data[i : i + 8192]
        out += struct.pack("<H", len(chunk) | 0x8000) + chunk
    return out or struct.pack("<H", 0x8000)


def build(files: dict, compression: int = 1) -> bytes:
    tree: dict[str, dict] = {"": {}}
    for path in files:
        parts = path.strip("/").split("/")
        for i in range(1, len(parts)):
            tree.setdefault("/".join(parts[:i]), {})
        for i in range(1, len(parts) + 1):
            parent = "/".join(parts[: i - 1])
            tree.setdefault(parent, {})[parts[i - 1]] = "/".join(parts[:i])
    nodes = {p: c for p, c in files.items()}
    for d in tree:
        nodes.setdefault(d, None)  # None = directory

    # data blocks right after the superblock
    data = b""
    file_data = {}
    for path, content in files.items():
        if isinstance(content, bytes):
            sizes = []
            start = 96 + len(data)
            for i in range(0, len(content), BLOCK):
                chunk = content[i : i + BLOCK]
                data += chunk
                sizes.append(len(chunk) | UNCOMPRESSED)
            file_data[path] = (start, sizes)

    # post-order: children before parents, root last
    order: list[str] = []

    def visit(d):
        for name in sorted(tree.get(d, {})):
            child = tree[d][name]
            if nodes[child] is None:
                visit(child)
            else:
                order.append(child)
        order.append(d)

    visit("")
    number = {p: i + 1 for i, p in enumerate(order)}

    def inode_size(p):
        c = nodes[p]
        if c is None:
            return 32
        if isinstance(c, bytes):
            return 32 + 4 * len(file_data[p][1])
        return 24 + len(c[1].encode())

    offsets, pos = {}, 0
    for p in order:
        offsets[p] = pos
        pos += inode_size(p)
    assert pos < 8192, "test images must fit one metadata block"

    # directory table
    dir_table, dir_pos = b"", {}
    for p in order:
        if nodes[p] is not None:
            continue
        listing = b""
        names = sorted(tree.get(p, {}))
        if names:
            listing += struct.pack("<IIi", len(names) - 1, 0, number[tree[p][names[0]]])
            for name in names:
                child = tree[p][name]
                kind = 1 if nodes[child] is None else (2 if isinstance(nodes[child], bytes) else 3)
                enc = name.encode()
                listing += (
                    struct.pack(
                        "<HhHH",
                        offsets[child],
                        number[child] - number[tree[p][names[0]]],
                        kind,
                        len(enc) - 1,
                    )
                    + enc
                )
        dir_pos[p] = (len(dir_table), len(listing))
        dir_table += listing

    inodes = b""
    for p in order:
        c = nodes[p]
        if c is None:
            off, size = dir_pos[p]
            parent = (
                number.get("/".join(p.split("/")[:-1]), len(order) + 1) if p else len(order) + 1
            )
            inodes += struct.pack("<HHHHII", 1, 0o755, 0, 0, 0, number[p])
            inodes += struct.pack("<IIHHI", 0, 2, size + 3, off, parent)
        elif isinstance(c, bytes):
            start, sizes = file_data[p]
            inodes += struct.pack("<HHHHII", 2, 0o644, 0, 0, 0, number[p])
            inodes += struct.pack("<IIII", start, 0xFFFFFFFF, 0, len(c))
            inodes += struct.pack(f"<{len(sizes)}I", *sizes)
        else:
            target = c[1].encode()
            inodes += struct.pack("<HHHHII", 3, 0o777, 0, 0, 0, number[p])
            inodes += struct.pack("<II", 1, len(target)) + target

    inode_table = 96 + len(data)
    inode_bytes = _meta(inodes)
    dir_start = inode_table + len(inode_bytes)
    dir_bytes = _meta(dir_table)
    id_start = dir_start + len(dir_bytes)
    id_block = _meta(struct.pack("<I", 0))
    id_table = id_start + len(id_block)
    tail = id_block + struct.pack("<Q", id_start)
    frag_table = id_table + 8
    total = frag_table
    superblock = struct.pack(
        "<IIIIIHHHHHHQQQQQQQQ",
        0x73717368,
        len(order),
        0,
        BLOCK,
        0,
        compression,
        17,
        0,
        1,
        4,
        0,
        offsets[""],
        total,
        id_table,
        0xFFFFFFFFFFFFFFFF,
        inode_table,
        dir_start,
        frag_table,
        0xFFFFFFFFFFFFFFFF,
    )
    return superblock + data + inode_bytes + dir_bytes + tail


def fake_appimage(files: dict, runtime_marker: bytes = b"fusermount3") -> bytes:
    """A minimal 'type 2 AppImage': an ELF64 header with the AppImage magic + SquashFS."""
    header = bytearray(64)
    header[0:4] = b"\x7fELF"
    header[4] = 2  # 64-bit
    header[5] = 1  # little endian
    header[8:11] = b"AI\x02"
    padding = runtime_marker.ljust(64, b"\0")
    sq_offset = 64 + len(padding)
    struct.pack_into("<Q", header, 0x28, sq_offset)  # e_shoff
    struct.pack_into("<HH", header, 0x3A, 0, 0)  # e_shentsize, e_shnum
    return bytes(header) + padding + build(files)
