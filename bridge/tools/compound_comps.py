#!/usr/bin/env python3
"""Read the Fusion comps inside a compound clip (read-only), from a timeline DRT export.

No script can open a compound in Resolve, but a DRT export holds its nested sequence:
  compound_comps.py <timeline.drt> <compound name> <out folder>
writes <out>/<n>-<clip name>.setting for every Fusion comp inside it (paste-ready text).
Make the DRT through the bridge (fusion_run, no item, timeline named):
  return ctx.timeline:Export("/tmp/t.drt", ctx.resolve.EXPORT_DRT, ctx.resolve.EXPORT_NONE)
Method found by Codex on the Chapter 3 title (china sv usa, 2026-11-29).
"""
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path


def sequence_id(pool_xml, name):
    """The Sm2Sequence id of the compound clip called `name` in MediaPool/Master/MpFolder.xml."""
    for block in re.findall(r"<Sm2MpCompoundClip .*?</Sm2MpCompoundClip>", pool_xml, re.S):
        if f"<Name>{name}</Name>" in block:
            found = re.search(r'<Sm2Sequence DbId="([0-9a-f-]+)"', block)
            if found:
                return found.group(1)
    raise SystemExit(f"no compound named {name!r} in the export")


def decode_comp(hex_blob):
    """CompositionBA hex -> the comp's tool text (.setting body)."""
    payload = zlib.decompress(bytes.fromhex(hex_blob)[4:])
    start = payload.index(b"Composition {")
    length = struct.unpack_from(">I", payload, start - 4)[0]
    comp = payload[start:start + length]
    return zlib.decompress(comp[comp.index(b"\x00") + 5:])


def extract(drt, name, out):
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(drt) as z:
        seq = sequence_id(z.read("MediaPool/Master/MpFolder.xml").decode("utf-8", "replace"), name)
        containers = [n for n in z.namelist() if n.startswith("SeqContainer/")
                      and f"<Sequence>{seq}</Sequence>".encode() in z.read(n)]
        if not containers:
            raise SystemExit(f"compound {name!r} has no sequence container in the export")
        xml = z.read(containers[0]).decode("utf-8", "replace")
    written = []
    for i, clip in enumerate(re.findall(r"<Sm2TiVideoClip .*?</Sm2TiVideoClip>", xml, re.S)):
        clip_name = (re.search(r"<Name>(.*?)</Name>", clip) or [None, f"clip{i}"])[1]
        for k, blob in enumerate(re.findall(r"<CompositionBA>(.*?)</CompositionBA>", clip, re.S)):
            safe = re.sub(r"[^\w.-]+", "_", clip_name)[:60]
            path = out / f"{i:02d}-{k}-{safe}.setting"
            path.write_bytes(decode_comp(blob.strip()))
            written.append(path)
    return written


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    for p in extract(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])):
        print(p)
