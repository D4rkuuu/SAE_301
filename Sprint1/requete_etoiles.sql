SELECT 
    c.nom AS commune,
    cu.nom AS culture,
    cu.seuil_gel_c,
    h.label AS horizon,
    m.nom_modele AS modele,
    ROUND(AVG(f.gdd_cumul_moyen), 1) AS gdd_cumul_moyen
FROM Fact_Indicateur f
JOIN Dim_Commune c ON f.code_insee = c.code_insee
JOIN Dim_Culture cu ON f.id_culture = cu.id_culture
JOIN Dim_Horizon h ON f.id_horizon = h.id_horizon
JOIN Dim_Modele m ON f.id_modele = m.id_modele
WHERE c.code_insee = '21231'
  AND h.id_horizon = 3
GROUP BY c.nom, cu.nom, cu.seuil_gel_c, h.label, m.nom_modele;