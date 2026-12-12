# Élise Investigator 0.3.0-rc.16

Candidate amd64 dérivée de la RC15 pour le repli de lecture des traces avec HA-MCP 9.5. Le lecteur utilise `entity_id`, n’envoie plus `deduplicate` et exploite `trace` sans accepter un autre équipement ou une autre exécution comme preuve.

La RC15 et son image restent inchangées. Le manifeste RC16 utilise un identifiant distinct et ne démarre pas automatiquement ; ne pas faire tourner les deux versions ensemble. Aucune configuration ni mise à jour de Home Assistant n’est requise pour publier cette candidate. Après publication, l’installation et la recette sur une instance existante sont une étape séparée.
