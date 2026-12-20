"""C++ frontend for ALGO(qed) backed by Clang `-Xclang -ast-dump=json`."""

from algo_qed.frontends.cpp.frontend import CppFrontend

__all__ = ["CppFrontend"]
