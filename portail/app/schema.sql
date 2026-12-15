-- Portail public MemeAtlas : schéma de la base (devoir 2, section 2).
-- Idempotent : appliqué au démarrage de chaque processus.
-- Les règles sont portées par la base elle-même, pas seulement par l'interface.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

DO $$ BEGIN
    CREATE TYPE version_statut AS ENUM ('recue', 'verifiee', 'rejetee', 'en_ligne', 'retiree');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE demande_statut AS ENUM ('en_attente', 'en_cours', 'terminee', 'echouee', 'annulee');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS version (
    id                 bigserial PRIMARY KEY,
    numero             text NOT NULL UNIQUE,
    build_id           text NOT NULL,
    sha256             text NOT NULL,          -- annoncée par le manifeste
    sha256_calculee    text NOT NULL,          -- calculée à la réception
    taille_octets      bigint NOT NULL,
    triplets_annonces  bigint NOT NULL,
    triplets_charges   bigint,
    statut             version_statut NOT NULL DEFAULT 'recue',
    raison_rejet       text,
    chargee            boolean NOT NULL DEFAULT false,  -- graphe nommé présent dans Fuseki
    fichier            text NOT NULL,
    manifeste          jsonb NOT NULL,
    recue_le           timestamptz NOT NULL DEFAULT now(),
    verifiee_le        timestamptz,
    en_ligne_le        timestamptz,
    retiree_le         timestamptz,
    CHECK (statut <> 'rejetee' OR raison_rejet IS NOT NULL)
);

-- E3 : au plus une version en ligne.
CREATE UNIQUE INDEX IF NOT EXISTS une_seule_version_en_ligne
    ON version ((true)) WHERE statut = 'en_ligne';

CREATE TABLE IF NOT EXISTS requete (
    id              bigserial PRIMARY KEY,
    jeton_visiteur  text NOT NULL,             -- empreinte SHA-256 du jeton du cookie
    titre           text NOT NULL CHECK (char_length(btrim(titre)) BETWEEN 3 AND 100),
    description     text NOT NULL DEFAULT '',
    texte_sparql    text NOT NULL CHECK (char_length(texte_sparql) BETWEEN 1 AND 20000),
    creee_le        timestamptz NOT NULL DEFAULT now(),
    modifiee_le     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS requete_par_visiteur ON requete (jeton_visiteur, modifiee_le DESC);

CREATE TABLE IF NOT EXISTS demande (
    id                bigserial PRIMARY KEY,
    -- la version interrogée : celle en ligne au démarrage de la demande ;
    -- vide tant qu'elle attend, ou si la version a été supprimée depuis.
    version_id        bigint REFERENCES version (id) ON DELETE SET NULL,
    numero_version    text,                    -- gardé pour l'historique
    requete_id        bigint REFERENCES requete (id) ON DELETE SET NULL,
    jeton_visiteur    text NOT NULL,
    empreinte_ip      text NOT NULL,
    texte_sparql      text NOT NULL CHECK (char_length(texte_sparql) BETWEEN 1 AND 20000),
    forme             text NOT NULL,           -- SELECT, ASK, CONSTRUCT, DESCRIBE
    statut            demande_statut NOT NULL DEFAULT 'en_attente',
    message           text,                    -- raison d'un échec
    soumise_le        timestamptz NOT NULL DEFAULT clock_timestamp(),
    commencee_le      timestamptz,
    terminee_le       timestamptz,
    duree_ms          integer,
    lignes            integer,
    tronque           boolean NOT NULL DEFAULT false,
    fichier_resultat  text
);

-- E10 : une seule demande vivante par visiteur, par jeton comme par adresse IP.
CREATE UNIQUE INDEX IF NOT EXISTS une_demande_vivante_par_jeton
    ON demande (jeton_visiteur) WHERE statut IN ('en_attente', 'en_cours');
CREATE UNIQUE INDEX IF NOT EXISTS une_demande_vivante_par_ip
    ON demande (empreinte_ip) WHERE statut IN ('en_attente', 'en_cours');
-- E9 : l'ordre de la file.
CREATE INDEX IF NOT EXISTS file_fifo
    ON demande (soumise_le, id) WHERE statut = 'en_attente';
CREATE INDEX IF NOT EXISTS demande_par_visiteur ON demande (jeton_visiteur, soumise_le DESC);

-- Index de recherche (E7), rempli à la vérification d'une version : la recherche
-- n'interroge pas Fuseki, qui n'exécute ainsi que les demandes de la file.
CREATE TABLE IF NOT EXISTS fiche (
    version_id  bigint NOT NULL REFERENCES version (id) ON DELETE CASCADE,
    iri         text NOT NULL,
    titre       text NOT NULL,
    categorie   text,
    annee       integer,
    origine     text,
    wikidata    text,
    wikidata_label text,
    a_propos    text,
    etiquettes  text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (version_id, iri)
);
CREATE INDEX IF NOT EXISTS fiche_titre_trgm ON fiche USING gin (lower(titre) gin_trgm_ops);

-- E9 : réveille les processus de file dès qu'une demande est soumise.
CREATE OR REPLACE FUNCTION signaler_demande() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('file_demandes', NEW.id::text);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS demande_soumise ON demande;
CREATE TRIGGER demande_soumise AFTER INSERT ON demande
    FOR EACH ROW EXECUTE FUNCTION signaler_demande();

CREATE OR REPLACE FUNCTION signaler_version() RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('versions_recues', NEW.id::text);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS version_recue ON version;
CREATE TRIGGER version_recue AFTER INSERT ON version
    FOR EACH ROW EXECUTE FUNCTION signaler_version();
