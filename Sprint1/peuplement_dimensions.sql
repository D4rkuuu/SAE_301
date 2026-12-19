USE sae301ambprz_bdd;

-- Nettoyage propre respectant les clés étrangères
DELETE FROM Fact_Indicateur;
DELETE FROM Dim_Modele;
DELETE FROM Dim_Horizon;
DELETE FROM Dim_Culture;
DELETE FROM Dim_Commune;

-- 1. Dim_Commune (4 communes de commune.csv)
INSERT INTO Dim_Commune (code_insee, nom, latitude, longitude, altitude_m, zone_climatique) VALUES
('59350', 'Lille',            50.63,  3.06,   25, 'Océanique dégradé'),
('35238', 'Rennes',           48.11, -1.68,   30, 'Océanique'),
('67482', 'Strasbourg',       48.58,  7.75,  140, 'Semi-continental'),
('21231', 'Dijon',            47.32,  5.04,  245, 'Semi-continental'),
('63113', 'Clermont-Ferrand', 45.78,  3.08,  330, 'Semi-continental'),
('69123', 'Lyon',             45.76,  4.84,  170, 'Semi-continental'),
('33063', 'Bordeaux',         44.84, -0.58,   10, 'Océanique aquitain'),
('31555', 'Toulouse',         43.60,  1.44,  150, 'Océanique aquitain'),
('84007', 'Avignon',          43.95,  4.81,   25, 'Méditerranéen'),
('34172', 'Montpellier',      43.61,  3.88,   30, 'Méditerranéen'),
('05023', 'Briançon',         44.90,  6.64, 1326, 'Montagnard');

-- 2. Dim_Culture (5 cultures de la section 2.3 du PDF J2)
INSERT INTO Dim_Culture (id_culture, nom, t_base_c, gdd_maturite_cj, seuil_gel_c, besoin_eau_mm, t_opt_min_c, t_opt_max_c, seuil_stress_c) VALUES
(1, 'Blé tendre (hiver)',      0.0, 2150, -4.0, 450, 15.0, 22.0, 30.0),
(2, 'Colza (hiver)',           5.0, 2200, -4.0, 450, 12.0, 22.0, 27.0),
(3, 'Maïs grain',              6.0, 1600,  0.0, 550, 20.0, 30.0, 35.0),
(4, 'Pomme de terre',          7.0, 1500, -1.0, 600, 15.0, 20.0, 28.0),
(5, 'Vigne (raisin de cuve)', 10.0, 1300, -2.0, 400, 20.0, 30.0, 35.0);

-- 3. Dim_Horizon (3 horizons décennaux exacts du contrat d'interface v1.9)
INSERT INTO Dim_Horizon (id_horizon, label, annee_debut, annee_fin) VALUES
(1, '2020-2029', 2020, 2029),
(2, '2030-2039', 2030, 2039),
(3, '2040-2049', 2040, 2049);

-- 4. Dim_Modele (2 modèles CMIP6 avec l'ordre exact des IDs du contrat v1.9)
INSERT INTO Dim_Modele (id_modele, nom_modele, organisme) VALUES
(1, 'MRI_AGCM3_2_S', 'MRI (Meteorological Research Institute)'),
(2, 'EC_Earth3P_HR', 'EC-Earth Consortium');