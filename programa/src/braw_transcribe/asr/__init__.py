"""Backends de ASR.

Esta e a unica abstracao plugavel que sobreviveu ao Spike 0. Ela existe por causa de uma
incerteza que segue aberta: o Parakeet TDT v3 e muito mais rapido, mas foi treinado em
portugues EUROPEU (docs/03). Qual backend ganha em pt-BR so se decide medindo, na Fase 4.
"""

from .base import ASRBackend, get_backend

__all__ = ["ASRBackend", "get_backend"]
