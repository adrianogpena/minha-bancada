# Lista de porte da reconstrução

Mudança de coletor feita na `develop` durante a reconstrução entra aqui para ser levada ao coletor novo.

| Data | Commit na develop | Coletor antigo | O que portar | Feito |
|---|---|---|---|---|
| 2026-12-07 | 3d9ffbca | scripts/coletar_congresso.py | Ajuste de 2 linhas no coletor (com o passo do workflow que publica o site com os dados anteriores quando a coleta da Câmara falha); ver o diff do commit | sim (e9e19ef): com mais de 20% de falhas ninguém sai da lista. A parte do workflow o desenho novo já cobre: a base fica na branch de dados e `publicar` roda mesmo com a coleta falhando |
