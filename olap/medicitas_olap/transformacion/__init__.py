"""Transformaciones Spark del warehouse (Etapas 5 a 7).

Regla del módulo: todo se expresa como operaciones de DataFrame. Nada de pandas, toPandas ni bucles Python por fila;
.collect() solo para metadatos pequeños (un mínimo, un máximo, la primera colisión).
"""
