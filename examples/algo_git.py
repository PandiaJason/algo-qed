"""ALGO(git) formal verification examples.

Verifies blob framing byte-length correctness and object storage capacity
invariants (note: cryptographic hash collision resistance is NOT claimed).
"""

from algo_qed import ensures, requires


@requires("payload_len >= 0")
@requires("header_len > 0")
@ensures("result == header_len + 1 + payload_len")
@ensures("result > payload_len")
def git_blob_frame_size(header_len: int, payload_len: int) -> int:
    """Total framed size of a git blob object: <header>\\0<payload>."""
    return header_len + 1 + payload_len


@requires("payload_len >= 0")
@requires("header_len > 0")
@ensures("result == header_len + 1 + payload_len")
def git_blob_frame_size_buggy(header_len: int, payload_len: int) -> int:
    """BUGGY: omits the NUL delimiter byte between header and payload."""
    return header_len + payload_len


@requires("header_len > 0")
@requires("total_len >= header_len + 1")
@ensures("result >= 0")
@ensures("header_len + 1 + result == total_len")
def git_blob_extract_payload_len(header_len: int, total_len: int) -> int:
    """Inverse framing length calculation (serialization round-trip size)."""
    return total_len - header_len - 1


@requires("len(obj_type) > 0")
@ensures("len(result) == len(obj_type) + len(payload) + 1")
def git_frame_header(obj_type: str, payload: str) -> str:
    """Concatenates object type, space delimiter, and payload string."""
    return obj_type + " " + payload
